"""客戶（LINE LIFF）：綁定 LINE 帳號、查自己的預約。

- 身分：Authorization: Bearer <LINE ID token>，由 app/line_auth.py 向 LINE 驗證後取得 line_id（sub）。
  前端不送 line_id；員工的 JWT、AUTH_MODE=dev 的 X-Dev-Employee-Id 在這裡都無效。
- 資料庫：以客戶的帳號（booking_client_api → role_client）連線，同一個 batch 先設定 SESSION_CONTEXT(N'line_id')，
  dbo.client 的 RLS 只看得到這位客戶的列（db.client_run）；查詢仍一律加 WHERE line_id = ?。
- LINE_CHANNEL_ID 沒設定時不啟用，所有 API 回 404。
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException

from .. import db, line_auth
from ..deps import bearer_token
from ..schemas import LiffBind

router = APIRouter(prefix="/liff", tags=["客戶（LINE LIFF）"])

LIFF_DISABLED = "未啟用 LINE 預約查詢"
# 客戶沒有登入頁：token 過期或無效時，重新開啟 LIFF 頁面就會拿到新的 token
LIFF_UNAUTHORIZED = "LINE 登入已過期，請關閉頁面後重新開啟"
LINE_UNAVAILABLE = "暫時無法向 LINE 確認登入，請稍後再試"


def get_line_id(authorization: Annotated[str | None, Header()] = None) -> str:
    if not line_auth.enabled():
        raise HTTPException(status_code=404, detail=LIFF_DISABLED)
    token = bearer_token(authorization)
    if token is None:
        raise HTTPException(status_code=401, detail=LIFF_UNAUTHORIZED)
    try:
        line_id = line_auth.verify_id_token(token)
    except line_auth.LineUnavailableError:
        raise HTTPException(status_code=503, detail=LINE_UNAVAILABLE) from None
    if line_id is None:
        raise HTTPException(status_code=401, detail=LIFF_UNAUTHORIZED)
    return line_id


CurrentLineId = Annotated[str, Depends(get_line_id)]


@router.get("/me")
def me(line_id: CurrentLineId):
    """這個 LINE 綁了哪些客戶資料（本人在各分院各一筆）。bound = false 時前端顯示綁定畫面。"""
    rows = db.client_run(
        line_id,
        "SELECT client_id, client_name, clinic_visit, clinic_name FROM dbo.vw_client_line_profile"
        " WHERE line_id = ? ORDER BY clinic_visit",
        [line_id],
    )
    if not rows:
        return {"bound": False, "client_name": None, "clinic_names": []}
    # 綁定時各分院的姓名都相同；之後櫃台若改了其中一筆，以編號最小的分院為準
    return {"bound": True, "client_name": rows[0]["client_name"], "clinic_names": [r["clinic_name"] for r in rows]}


@router.post("/bind")
def bind(body: LiffBind, line_id: CurrentLineId):
    """以電話 + 姓名綁定本人在各營業中分院的客戶資料（usp_bind_client_line）。
    錯誤代碼 514xx：51401 回 400（line_id 由後端取得，格式錯是後端的問題），其他回 409。"""
    result = db.client_call_procedure(
        line_id,
        "usp_bind_client_line",
        {"line_id": line_id, "phone": body.phone, "client_name": body.client_name},
        outputs={"bound_count": "INT"},
    )
    return {"bound_count": result["bound_count"]}


@router.get("/bookings")
def bookings(line_id: CurrentLineId):
    """本人在各分院還沒開始的已預約課程，依時間排序。已過開始時間、還沒標完課的不列（仍是 booked）。"""
    now = datetime.now().replace(microsecond=0)
    return db.client_run(
        line_id,
        "SELECT booking_id, client_name, clinic_name, list_name, employee_name, started_at, ended_at"
        " FROM dbo.vw_client_booking_check"
        " WHERE line_id = ? AND started_at >= ?"
        " ORDER BY started_at, booking_id",
        [line_id, now],
    )
