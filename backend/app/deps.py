"""目前操作者：從 Authorization: Bearer <JWT> 讀取。

AUTH_MODE=dev 時，沒有帶 token 的請求另外接受 header X-Dev-Employee-Id（給 pytest 與 curl 用；
前端一律走登入）。正式環境不可設為 dev。

分院資料隔離：資料類 API 一律以 CurrentOperator 取得操作者的職位與分院（main.py 掛在每個資料 router 上）。
管理員（position_id 1）可看全部分院；其他人只能讀寫自己分院的資料，不相信前端傳的 clinic_id。
"""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException

from . import auth, db
from .config import settings

UNAUTHORIZED = "尚未登入或登入已過期，請重新登入"
OTHER_CLINIC = "不能查詢或操作其他分院的資料"

POSITION_ADMIN = 1


def bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def get_current_employee(
    authorization: Annotated[str | None, Header()] = None,
    x_dev_employee_id: Annotated[int | None, Header()] = None,
) -> int:
    token = bearer_token(authorization)
    if token is not None:
        # 只收員工的 token（aud = employee）；之後的客戶 token 拿來打員工 API 一律 401
        claims = auth.decode_token(token, audience=auth.AUDIENCE_EMPLOYEE)
        if claims is None:
            raise HTTPException(status_code=401, detail=UNAUTHORIZED)
        return int(claims["sub"])
    if settings.auth_mode == "dev" and x_dev_employee_id is not None:
        return x_dev_employee_id
    raise HTTPException(status_code=401, detail=UNAUTHORIZED)


CurrentEmployee = Annotated[int, Depends(get_current_employee)]


_PROFILE_SQL = (
    "SELECT employee_id, employee_name, username, position_id, position_name, clinic_id, clinic_name"
    " FROM dbo.vw_employee_details"
    " WHERE {column} = ? AND (resigned_on IS NULL OR resigned_on > ?)"
)


def employee_profile(employee_id: int) -> dict[str, Any] | None:
    """在職員工的基本資料（含職位、分院名稱）；不存在或已離職回傳 None。
    在職的定義與 SP 的操作者檢查相同：到離職日當天才失去權限。"""
    rows = db.run(_PROFILE_SQL.format(column="employee_id"), [employee_id, date.today()])
    return rows[0] if rows else None


def employee_profile_by_email(email: str) -> dict[str, Any] | None:
    """Google 登入的白名單：email 相同的在職員工（email 全系統唯一，比對不分大小寫）；沒有就回傳 None。"""
    rows = db.run(_PROFILE_SQL.format(column="email"), [email, date.today()])
    return rows[0] if rows else None


@dataclass(frozen=True)
class Operator:
    employee_id: int
    position_id: int
    clinic_id: int

    @property
    def is_admin(self) -> bool:
        return self.position_id == POSITION_ADMIN

    def can_access(self, clinic_id: int | None) -> bool:
        """這筆資料（屬於 clinic_id）操作者看得到嗎。"""
        return self.is_admin or clinic_id == self.clinic_id

    def clinic_filter(self, clinic_id: int | None) -> int | None:
        """列表、報表的分院條件。管理員照傳入的值（None = 全部分院）；
        其他人沒傳就是自己的分院，傳了別的分院回 403。"""
        if self.is_admin:
            return clinic_id
        self.require_clinic(clinic_id if clinic_id is not None else self.clinic_id)
        return self.clinic_id

    def require_clinic(self, clinic_id: int | None) -> None:
        """寫入的目標（例如新客戶的分院、時段的治療師所屬分院）不是自己的分院時回 403。"""
        if not self.can_access(clinic_id):
            raise HTTPException(status_code=403, detail=OTHER_CLINIC)


def get_operator(employee_id: CurrentEmployee) -> Operator:
    """每個 request 查一次 vw_employee_details，不用 token 裡的 position_id、clinic_id：
    token 最多有效 8 小時，期間員工可能轉調分院、改職位或登記離職，
    用 token 的值會讓轉出的員工繼續看到原分院的資料。這只是一次主鍵查詢，成本可以接受。
    不存在或已離職的員工回 401（與 /auth/me 相同）。"""
    profile = employee_profile(employee_id)
    if profile is None:
        raise HTTPException(status_code=401, detail=UNAUTHORIZED)
    return Operator(
        employee_id=profile["employee_id"], position_id=profile["position_id"], clinic_id=profile["clinic_id"]
    )


CurrentOperator = Annotated[Operator, Depends(get_operator)]
