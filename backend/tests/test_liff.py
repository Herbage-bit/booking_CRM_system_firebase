"""客戶（LINE LIFF）API。不連 LINE：用測試產生的 EC 金鑰簽 ID token（ES256），並換掉取公鑰的函式。

客戶資料取自 seed（db/seed/seed_mock_data.sql：編號是 3 的倍數的客戶有 line_id，值是 'U' + MD5('seed-line-<編號>')）。
測試這邊的查詢用員工帳號（app_api）讀得到的 view，不直接查表格。
綁定只測會被 SP 擋下的情況（交易 rollback，不改 seed 資料）。

本機的 CLIENT_DB_CONNECTION_STRING 設成 booking_client_api 時，/api/liff 會實際經過 RLS。
"""

import hashlib
import time
from datetime import datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import db, line_auth
from app.config import settings
from tests.conftest import DEV_PASSWORD

CHANNEL_ID = "1234567890"
UNBOUND_LINE_ID = "U" + "0" * 32
_KEY = ec.generate_private_key(ec.SECP256R1())
_OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def line_enabled(client, monkeypatch):
    monkeypatch.setattr(settings, "line_channel_id", CHANNEL_ID)
    monkeypatch.setattr(line_auth, "_signing_key", lambda token: _KEY.public_key())


def _id_token(sub=UNBOUND_LINE_ID, key=_KEY, **overrides):
    now = int(time.time())
    claims = {"iss": "https://access.line.me", "aud": CHANNEL_ID, "sub": sub, "iat": now, "exp": now + 3600}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "test"})


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _seed_line_id(client_id: int) -> str:
    return "U" + hashlib.md5(f"seed-line-{client_id}".encode()).hexdigest()


@pytest.fixture(scope="module")
def bound_client(client):
    """seed 裡已綁 LINE、而且有電話的一位客戶。"""
    rows = db.run(
        "SELECT TOP (1) client_id, client_name, phone, clinic_name FROM dbo.vw_client_details"
        " WHERE is_line_bound = 1 AND phone IS NOT NULL AND client_id % 3 = 0 ORDER BY client_id"
    )
    assert rows, "seed 應該有已綁 LINE 的客戶"
    return {**rows[0], "line_id": _seed_line_id(rows[0]["client_id"])}


@pytest.fixture(scope="module")
def unbound_client(client):
    """還沒綁 LINE、有電話、在營業中分院的客戶（同一支電話沒有任何一筆已綁）。"""
    rows = db.run(
        "SELECT TOP (1) d.client_name, d.phone FROM dbo.vw_client_details AS d"
        " JOIN dbo.vw_clinic_details AS cc ON cc.clinic_id = d.clinic_visit"
        " WHERE d.is_line_bound = 0 AND d.phone IS NOT NULL AND cc.closed_on IS NULL"
        "   AND NOT EXISTS (SELECT 1 FROM dbo.vw_client_details AS o WHERE o.phone = d.phone AND o.is_line_bound = 1)"
        " ORDER BY d.client_id"
    )
    assert rows, "seed 應該有還沒綁 LINE 的客戶"
    return rows[0]


def test_disabled_without_channel_id(anon_client, monkeypatch):
    monkeypatch.setattr(settings, "line_channel_id", "")
    r = anon_client.get("/api/liff/me", headers=_auth(_id_token()))
    assert r.status_code == 404 and r.json()["message"] == "未啟用 LINE 功能"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        _auth(_id_token(key=_OTHER_KEY)),  # 簽章不是 LINE 的
        _auth(_id_token(aud="9999999999")),  # 別的 channel
        _auth(_id_token(iss="https://evil.example.com")),
        _auth(_id_token(exp=int(time.time()) - 60)),  # 過期
        _auth(_id_token(sub="not-a-line-user-id")),
    ],
    ids=["no-token", "wrong-key", "wrong-aud", "wrong-iss", "expired", "bad-sub"],
)
def test_invalid_token_is_401(anon_client, line_enabled, headers):
    r = anon_client.get("/api/liff/me", headers=headers)
    assert r.status_code == 401 and r.json()["message"] == "LINE 登入已過期，請關閉頁面後重新開啟"


def test_employee_token_is_rejected(anon_client, line_enabled):
    """員工的 JWT（HS256、aud = employee）不能當成客戶身分。"""
    login = anon_client.post("/api/auth/login", json={"username": "admin", "password": DEV_PASSWORD})
    assert login.status_code == 200
    r = anon_client.get("/api/liff/me", headers=_auth(login.json()["access_token"]))
    assert r.status_code == 401


def test_line_token_cannot_call_employee_api(anon_client, line_enabled):
    r = anon_client.get("/api/clients", headers=_auth(_id_token()))
    assert r.status_code == 401


def test_dev_header_is_not_a_client_identity(anon_client, line_enabled):
    r = anon_client.get("/api/liff/me", headers={"X-Dev-Employee-Id": "1"})
    assert r.status_code == 401


def test_unbound_line(anon_client, line_enabled):
    headers = _auth(_id_token())
    assert anon_client.get("/api/liff/me", headers=headers).json() == {
        "bound": False,
        "client_name": None,
        "clinic_names": [],
    }
    assert anon_client.get("/api/liff/bookings", headers=headers).json() == []


def test_bound_line_profile(anon_client, line_enabled, bound_client):
    r = anon_client.get("/api/liff/me", headers=_auth(_id_token(bound_client["line_id"])))
    assert r.status_code == 200
    body = r.json()
    assert body["bound"] is True
    assert body["client_name"] == bound_client["client_name"]
    # seed 的 line_id 一位客戶一個，所以只有這一間分院
    assert body["clinic_names"] == [bound_client["clinic_name"]]


def test_bound_line_bookings_are_own_and_upcoming(anon_client, line_enabled, bound_client):
    line_id = bound_client["line_id"]
    r = anon_client.get("/api/liff/bookings", headers=_auth(_id_token(line_id)))
    assert r.status_code == 200
    rows = r.json()
    now = datetime.now()
    expected = db.run(
        "SELECT booking_id FROM dbo.vw_booking_detail WHERE client_id = ? AND status = N'booked' AND started_at >= ?",
        [bound_client["client_id"], now.replace(microsecond=0)],
    )
    assert sorted(row["booking_id"] for row in rows) == sorted(row["booking_id"] for row in expected)
    starts = [datetime.fromisoformat(row["started_at"]) for row in rows]
    assert starts == sorted(starts)
    for row in rows:
        assert row["client_name"] == bound_client["client_name"]
        assert "line_id" not in row and "client_id" not in row


def test_bind_not_found(anon_client, line_enabled, unbound_client):
    r = anon_client.post(
        "/api/liff/bind",
        headers=_auth(_id_token()),
        json={"phone": unbound_client["phone"], "client_name": unbound_client["client_name"] + "X"},
    )
    assert r.status_code == 409 and r.json()["code"] == 51404


def test_bind_line_already_used_by_someone_else(anon_client, line_enabled, bound_client, unbound_client):
    """這個 LINE 已綁給別人：整筆擋下，資料不變。"""
    r = anon_client.post(
        "/api/liff/bind",
        headers=_auth(_id_token(bound_client["line_id"])),
        json={"phone": unbound_client["phone"], "client_name": unbound_client["client_name"]},
    )
    assert r.status_code == 409 and r.json()["code"] == 51406
    still_unbound = db.run("SELECT is_line_bound FROM dbo.vw_client_details WHERE phone = ?", [unbound_client["phone"]])
    assert still_unbound and not any(row["is_line_bound"] for row in still_unbound)


def test_bind_validation(anon_client, line_enabled):
    r = anon_client.post("/api/liff/bind", headers=_auth(_id_token()), json={"phone": "0" * 21, "client_name": "王"})
    assert r.status_code == 422


def test_customers_take_turns_on_pooled_connections(client, anon_client, line_enabled, bound_client):
    """連線池會把同一條連線輪流給不同客戶與員工 API。Linux（CI、容器）的連線池取回時不重置連線，
    上一位客戶的 session context 還在：每個請求都要以自己的 line_id 查詢，員工 API 也不能被影響。"""
    bound = _auth(_id_token(bound_client["line_id"]))
    unbound = _auth(_id_token())
    for _ in range(3):
        assert anon_client.get("/api/liff/me", headers=bound).json()["bound"] is True
        assert anon_client.get("/api/liff/me", headers=unbound).json()["bound"] is False
        assert anon_client.get("/api/liff/bookings", headers=unbound).json() == []
        assert client.get("/api/clinics").status_code == 200
