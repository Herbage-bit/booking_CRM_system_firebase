"""購買、退費可補登時間（purchased_at / refund_at，留白 = 現在）。
和其他測試一樣只送會被驗證或 SP 擋下、不會寫入資料的請求；成功補登在資料庫手動驗證過。"""

from datetime import date, datetime, timedelta

import pytest

CLINIC = 1


def _active_therapy(client) -> dict:
    return client.get("/api/therapies", params={"active": True}).json()[0]


def _one_client(client) -> dict:
    return client.get("/api/clients", params={"clinic_id": CLINIC, "limit": 1}).json()[0]


def _one_purchase(client) -> dict:
    return client.get("/api/purchases", params={"clinic_id": CLINIC, "status": "active", "limit": 1}).json()[0]


def _past_settled_day(client) -> date:
    """今天以前、已經結帳的一天（seed 沒有結帳紀錄，沒有就略過）。"""
    today = date.today().isoformat()
    days = [s["settled_on"] for s in client.get("/api/settlements", params={"clinic_id": CLINIC}).json()]
    past = [d for d in days if d < today]
    if not past:
        pytest.skip("分院沒有今天以前的結帳紀錄")
    return date.fromisoformat(past[0])


def _purchase(client, at: str):
    body = {"purchased_list_id": _active_therapy(client)["list_id"], "purchased_at": at}
    return client.post(f"/api/clients/{_one_client(client)['client_id']}/purchases", json=body)


def test_purchase_rejects_future_time(client):
    r = _purchase(client, (datetime.now() + timedelta(hours=1)).isoformat())
    assert r.status_code == 409
    assert r.json()["code"] == 50705


def test_purchase_rejects_timezone(client):
    assert _purchase(client, "2026-01-01T10:00:00+08:00").status_code == 422


def test_purchase_rejects_settled_day(client):
    day = _past_settled_day(client)
    r = _purchase(client, datetime.combine(day, datetime.min.time()).replace(hour=12).isoformat())
    assert r.status_code == 409
    assert r.json()["code"] == 50706


def test_refund_rejects_future_time(client):
    p = _one_purchase(client)
    at = (datetime.now() + timedelta(hours=1)).isoformat()
    r = client.post(f"/api/purchases/{p['purchased_id']}/refund", json={"refund_at": at})
    assert r.status_code == 409
    assert r.json()["code"] == 50806


def test_refund_rejects_time_before_purchase(client):
    p = _one_purchase(client)
    at = (datetime.fromisoformat(p["purchased_at"]) - timedelta(minutes=1)).isoformat()
    r = client.post(f"/api/purchases/{p['purchased_id']}/refund", json={"refund_at": at})
    assert r.status_code == 409
    assert r.json()["code"] == 50807


def test_refund_rejects_settled_day(client):
    day = _past_settled_day(client)
    rows = client.get(
        "/api/purchases", params={"clinic_id": CLINIC, "to": day.isoformat(), "limit": 1}
    ).json()
    if not rows:
        pytest.skip("結帳日以前沒有購買紀錄")
    at = datetime.combine(day, datetime.min.time()).replace(hour=12).isoformat()
    r = client.post(f"/api/purchases/{rows[0]['purchased_id']}/refund", json={"refund_at": at})
    assert r.status_code == 409
    assert r.json()["code"] == 50808
