"""客戶（LINE LIFF）API。不連 LINE：換掉 line_auth._post_verify（LINE 的 verify API），token 用測試金鑰簽的 JWT。

seed 的客戶：編號是 3 的倍數的已綁定 LINE，line_id = 'U' + MD5('seed-line-<編號>')；
電話 = '0912' + (編號 × 7919 的後 6 碼)，編號是 7 的倍數的沒有電話。客戶 1、31 是同一個人（同電話、不同分院），都還沒綁定。
綁定只測不會改到資料的情況（錯誤會 rollback；同一個 LINE 重綁不會更新任何一列），測試可以重複執行。
"""

import hashlib
import time
import uuid
from datetime import datetime

import jwt
import pytest

from app import db, line_auth
from app.config import settings
from app.errors import BusinessError

from .conftest import DEV_PASSWORD

CHANNEL_ID = "2009314192"
_SIGNING_SECRET = "pytest-only-line-channel-secret-" + "x" * 32
BOOKING_KEYS = {"booking_id", "client_name", "clinic_name", "list_name", "employee_name", "started_at", "ended_at"}


def _seed_line_id(client_id: int) -> str:
    return "U" + hashlib.md5(f"seed-line-{client_id}".encode()).hexdigest()


def _seed_phone(client_id: int) -> str:
    return "0912" + str(client_id * 7919).zfill(6)[-6:]


def _new_line_id() -> str:
    return "U" + uuid.uuid4().hex


def _token(sub: str, **overrides) -> str:
    now = int(time.time())
    claims = {"iss": line_auth.LINE_ISSUER, "aud": CHANNEL_ID, "sub": sub, "iat": now, "exp": now + 3600, "name": "測試"}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, _SIGNING_SECRET, algorithm="HS256")


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def line(client, monkeypatch):
    """啟用 LIFF，LINE 的 verify API 改成：token 裡有 invalid 就當成 LINE 回 400，否則回傳 token 的內容。
    回傳送去 LINE 驗證的 token 清單。"""
    monkeypatch.setattr(settings, "line_channel_id", CHANNEL_ID)
    calls: list[str] = []

    def fake_verify(token: str):
        calls.append(token)
        claims = jwt.decode(token, _SIGNING_SECRET, algorithms=["HS256"], options={"verify_aud": False, "verify_exp": False})
        return None if claims.get("invalid") else claims

    monkeypatch.setattr(line_auth, "_post_verify", fake_verify)
    line_auth.clear_cache()
    yield calls
    line_auth.clear_cache()


# ---------- 啟用與身分 ----------


@pytest.mark.parametrize("method, path", [("get", "/api/liff/me"), ("post", "/api/liff/bind"), ("get", "/api/liff/bookings")])
def test_disabled_without_channel_id(anon_client, monkeypatch, method, path):
    monkeypatch.setattr(settings, "line_channel_id", "")
    r = getattr(anon_client, method)(path, headers=_auth(_token(_seed_line_id(3))))
    assert r.status_code == 404 and r.json()["message"] == "未啟用 LINE 預約查詢"


def test_requires_token(anon_client, line):
    r = anon_client.get("/api/liff/me")
    assert r.status_code == 401 and r.json()["message"] == "LINE 登入已過期，請關閉頁面後重新開啟"


def test_dev_employee_header_is_not_accepted(anon_client, line):
    # AUTH_MODE=dev 的員工 header 只給員工 API，不能拿來當客戶
    assert anon_client.get("/api/liff/me", headers={"X-Dev-Employee-Id": "1"}).status_code == 401


def test_employee_token_rejected_and_not_sent_to_line(anon_client, line):
    login = anon_client.post("/api/auth/login", json={"username": "sam", "password": DEV_PASSWORD})
    employee_token = login.json()["access_token"]
    r = anon_client.get("/api/liff/me", headers=_auth(employee_token))
    assert r.status_code == 401
    assert line == []  # 員工的 token 不會送到 LINE


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        _token(_seed_line_id(3), aud="1234567890"),  # 別的 channel 的 token
        _token(_seed_line_id(3), iss="https://evil.example.com"),
    ],
)
def test_foreign_token_rejected_without_calling_line(anon_client, line, token):
    assert anon_client.get("/api/liff/me", headers=_auth(token)).status_code == 401
    assert line == []


def test_token_rejected_by_line(anon_client, line):
    r = anon_client.get("/api/liff/me", headers=_auth(_token(_seed_line_id(3), invalid=True)))
    assert r.status_code == 401 and len(line) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"sub": "not-a-line-user-id"},
        {"sub": "U" + "A" * 32},  # 大寫不是 LINE 的格式
        {"exp": int(time.time()) - 10},
        {"exp": None},
    ],
)
def test_verified_claims_are_checked_again(anon_client, line, overrides):
    claims = {"sub": _seed_line_id(3), **overrides}
    assert anon_client.get("/api/liff/me", headers=_auth(_token(**claims))).status_code == 401


def test_line_unavailable_is_503(anon_client, line, monkeypatch):
    def down(token):
        raise line_auth.LineUnavailableError("down")

    monkeypatch.setattr(line_auth, "_post_verify", down)
    r = anon_client.get("/api/liff/me", headers=_auth(_token(_seed_line_id(3))))
    assert r.status_code == 503 and r.json()["message"] == "暫時無法向 LINE 確認登入，請稍後再試"


def test_verified_token_is_cached(anon_client, line):
    token = _token(_seed_line_id(3))
    assert anon_client.get("/api/liff/me", headers=_auth(token)).status_code == 200
    assert anon_client.get("/api/liff/bookings", headers=_auth(token)).status_code == 200
    assert len(line) == 1


def test_line_token_rejected_by_employee_api(anon_client, line):
    token = _token(_seed_line_id(3))
    assert anon_client.get("/api/auth/me", headers=_auth(token)).status_code == 401
    assert anon_client.get("/api/clients", headers=_auth(token)).status_code == 401


# ---------- GET /me ----------


def test_me_unbound(anon_client, line):
    r = anon_client.get("/api/liff/me", headers=_auth(_token(_new_line_id())))
    assert r.status_code == 200
    assert r.json() == {"bound": False, "client_name": None, "clinic_names": []}


def test_me_bound(anon_client, client, line):
    staff_view = client.get("/api/clients/3").json()
    r = anon_client.get("/api/liff/me", headers=_auth(_token(_seed_line_id(3))))
    assert r.status_code == 200
    assert r.json() == {"bound": True, "client_name": staff_view["client_name"], "clinic_names": [staff_view["clinic_name"]]}


# ---------- GET /bookings ----------


def test_bookings_unbound_is_empty(anon_client, line):
    r = anon_client.get("/api/liff/bookings", headers=_auth(_token(_new_line_id())))
    assert r.status_code == 200 and r.json() == []


@pytest.mark.parametrize("client_id", range(3, 31, 3))
def test_bookings_only_own_upcoming(anon_client, client, line, client_id):
    """只回本人、已預約、還沒開始的課；不回 line_id、client_id。"""
    r = anon_client.get("/api/liff/bookings", headers=_auth(_token(_seed_line_id(client_id))))
    assert r.status_code == 200
    rows = r.json()
    now = datetime.now().replace(microsecond=0)
    own =client.get(f"/api/clients/{client_id}/bookings").json()["bookings"]
    expected = sorted(
        (b for b in own if b["status"] == "booked" and datetime.fromisoformat(b["started_at"]) >= now),
        key=lambda b: (b["started_at"], b["booking_id"]),
    )
    assert [b["booking_id"] for b in rows] == [b["booking_id"] for b in expected]
    for b in rows:
        assert set(b) == BOOKING_KEYS


# ---------- POST /bind ----------


def test_bind_no_match(anon_client, line):
    r = anon_client.post(
        "/api/liff/bind", json={"phone": "0900000000", "client_name": "沒有這個人"}, headers=_auth(_token(_new_line_id()))
    )
    assert r.status_code == 409 and r.json()["code"] == 51404


def test_bind_wrong_name(anon_client, client, line):
    me = client.get("/api/clients/1").json()
    r = anon_client.post(
        "/api/liff/bind", json={"phone": me["phone"], "client_name": me["client_name"] + "x"}, headers=_auth(_token(_new_line_id()))
    )
    assert r.status_code == 409 and r.json()["code"] == 51404


def test_bind_blank_phone(anon_client, line):
    r = anon_client.post("/api/liff/bind", json={"phone": "  ", "client_name": "王小明"}, headers=_auth(_token(_new_line_id())))
    assert r.status_code == 409 and r.json()["code"] == 51402


def test_bind_too_long_is_422(anon_client, line):
    # 超過 NVARCHAR(20) 會被截斷，截斷後可能剛好比對到別人，所以先擋
    r = anon_client.post("/api/liff/bind", json={"phone": "0" * 21, "client_name": "王小明"}, headers=_auth(_token(_new_line_id())))
    assert r.status_code == 422


def test_bind_same_line_again_is_ok(anon_client, client, line):
    me = client.get("/api/clients/3").json()
    r = anon_client.post(
        "/api/liff/bind",
        json={"phone": _seed_phone(3), "client_name": me["client_name"]},
        headers=_auth(_token(_seed_line_id(3))),
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"bound_count": 1}


def test_bind_client_already_bound_to_other_line(anon_client, client, line):
    me = client.get("/api/clients/3").json()
    r = anon_client.post(
        "/api/liff/bind", json={"phone": _seed_phone(3), "client_name": me["client_name"]}, headers=_auth(_token(_new_line_id()))
    )
    assert r.status_code == 409 and r.json()["code"] == 51405


def test_bind_line_already_used_by_someone_else(anon_client, client, line):
    # 客戶 3 的 LINE 拿去綁客戶 1（還沒綁定）：一個 LINE 只能屬於一個人
    other = client.get("/api/clients/1").json()
    r = anon_client.post(
        "/api/liff/bind",
        json={"phone": other["phone"], "client_name": other["client_name"]},
        headers=_auth(_token(_seed_line_id(3))),
    )
    assert r.status_code == 409 and r.json()["code"] == 51406
    # rollback：客戶 1 仍未綁定
    assert client.get("/api/clients/1").json()["is_line_bound"] is False


# ---------- 資料庫連線（db.client_run）----------


def test_client_run_sets_line_id_every_batch(client):
    """連線池會重複使用同一個連線（Linux 的 unixODBC 不會 reset）：每個 batch 都要是這次的 line_id，
    中途出錯也不能讓下一個 batch 沿用上一位客戶；batch 結束後清成 NULL。"""
    query = "SELECT CAST(SESSION_CONTEXT(N'line_id') AS NVARCHAR(50)) AS v"
    for _ in range(3):
        line_id = _new_line_id()
        assert db.client_run(line_id, query) == [{"v": line_id}]
    with pytest.raises(db.DatabaseError):
        db.client_run(_new_line_id(), "SELECT 1 / 0 AS boom")
    line_id = _new_line_id()
    assert db.client_run(line_id, query) == [{"v": line_id}]
    # 同一個連線池裡、不經 client_run 的連線看不到留下來的值
    assert db._execute(db._client_connection_string(), query, []) == [{"v": None}]


def test_invalid_line_id_from_sp_is_400():
    assert BusinessError(51401, "LINE 帳號格式不正確").status_code == 400
