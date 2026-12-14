"""客戶（LINE LIFF）的 API。與員工 API 分開：

- 身分：Authorization: Bearer <LINE ID token>（前端 liff.getIDToken()），由 app/line_auth.py 驗證後取得 line_id。
  員工的 JWT 在這裡無效，LINE 的 token 打員工 API 也無效（兩者簽章方式與 aud 都不同）。
- 資料庫：以客戶的身分連線（db.run_client：client_api 帳號 + session context，dbo.client 的 RLS 只放行自己的列），
  查詢仍一律加 WHERE line_id = ?。
- LINE_CHANNEL_ID 沒設定時一律 404。
"""

import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException

from .. import db, line_auth
from ..deps import bearer_token
from ..schemas import LiffBindRequest

router = APIRouter(prefix="/liff", tags=["客戶（LINE LIFF）"])
logger = logging.getLogger(__name__)

LIFF_DISABLED = "未啟用 LINE 功能"
LINE_INVALID = "LINE 登入已過期，請關閉頁面後重新開啟"
LINE_UNAVAILABLE = "暫時無法連線到 LINE，請稍後再試"


def get_line_id(authorization: Annotated[str | None, Header()] = None) -> str:
    if not line_auth.enabled():
        raise HTTPException(status_code=404, detail=LIFF_DISABLED)
    token = bearer_token(authorization)
    if token is None:
        # 前端拿不到 ID token 時（例如 LIFF 的 Scopes 沒勾 openid）不會帶 Authorization
        logger.warning("LIFF 請求沒有帶 LINE ID token")
        raise HTTPException(status_code=401, detail=LINE_INVALID)
    try:
        line_id = line_auth.verify_id_token(token)
    except line_auth.LineUnavailableError:
        raise HTTPException(status_code=503, detail=LINE_UNAVAILABLE) from None
    if line_id is None:
        raise HTTPException(status_code=401, detail=LINE_INVALID)
    return line_id


LineId = Annotated[str, Depends(get_line_id)]


@router.get("/me")
def me(line_id: LineId):
    """這個 LINE 綁了哪些客戶資料。bound = false 時前端顯示綁定畫面。"""
    rows = db.run_client(
        line_id,
        "SELECT client_name, clinic_name FROM dbo.vw_client_line_profile WHERE line_id = ? ORDER BY clinic_visit",
        [line_id],
    )
    return {
        "bound": bool(rows),
        "client_name": rows[0]["client_name"] if rows else None,
        "clinic_names": [r["clinic_name"] for r in rows],
    }


@router.post("/bind")
def bind(body: LiffBindRequest, line_id: LineId):
    """以電話 + 姓名綁定本人在各分院的客戶資料（usp_bind_client_line，錯誤代碼 514xx）。"""
    result = db.call_client_procedure(
        line_id,
        "usp_bind_client_line",
        {"line_id": line_id, "phone": body.phone, "client_name": body.client_name},
        outputs={"bound_count": "INT"},
    )
    return {"bound_count": result["bound_count"]}


@router.get("/bookings")
def bookings(line_id: LineId):
    """還沒開始的已預約（booked）課程，依時間排序。不回傳 line_id、client_id。"""
    return db.run_client(
        line_id,
        "SELECT booking_id, client_name, clinic_name, list_name, employee_name, started_at, ended_at"
        " FROM dbo.vw_client_booking_check"
        " WHERE line_id = ? AND started_at >= ?"
        " ORDER BY started_at, booking_id",
        [line_id, datetime.now().replace(microsecond=0)],
    )
