"""請求的 Pydantic 模型。回應直接回傳 view 的欄位（dict），欄位定義見 db/schema.md 與各 view。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from .auth import MAX_PASSWORD_BYTES, MIN_PASSWORD_LENGTH


def _local_minute(value: datetime) -> datetime:
    # DB 存的是本地時間（SYSDATETIME），不接受帶時區的時間，避免前端送 UTC 造成 8 小時誤差
    if value.tzinfo is not None:
        raise ValueError("請傳本地時間，不要帶時區")
    # 預約起訖是 DATETIME2(0)，而且時段以分鐘為單位
    return value.replace(second=0, microsecond=0)


LocalDateTime = Annotated[datetime, AfterValidator(_local_minute)]


def _local(value: datetime) -> datetime:
    if value.tzinfo is not None:
        raise ValueError("請傳本地時間，不要帶時區")
    return value


# 購買、退費時間（DATETIME2(3)），不必是整分鐘
LocalTimestamp = Annotated[datetime, AfterValidator(_local)]
Reason = Annotated[str | None, Field(default=None, max_length=200)]


class SlotTime(BaseModel):
    employee_id: int
    started_at: LocalDateTime
    ended_at: LocalDateTime

    @model_validator(mode="after")
    def _check_order(self) -> "SlotTime":
        if self.ended_at <= self.started_at:
            raise ValueError("結束時間必須晚於開始時間")
        return self


class CreateBooking(SlotTime):
    pass


class CreateBookingBatch(BaseModel):
    items: list[SlotTime] = Field(min_length=1, max_length=100)


class BookClient(BaseModel):
    client_id: int
    purchased_id: int


class Reschedule(SlotTime):
    reason: Reason = None


class ChangePurchase(BaseModel):
    purchased_id: int
    reason: Reason = None


class ChangeStatus(BaseModel):
    status: Literal["completed", "no_show", "canceled"]
    canceled_by: Literal["client", "employee"] | None = None
    reason: Reason = None


class TherapyRecord(BaseModel):
    """這次要補的內容，SP 會接在原本的紀錄後面。空白由 SP 擋（50902）；
    限 2000 字是避免 SQL Server 把過長的參數靜默截斷，接上去後的總長度由 SP 檢查（50905）"""

    therapy_record: str = Field(max_length=2000)


# ---------- 客戶 ----------
# 長度對應 client 表的欄位；格式與重複由 SP 檢查（50509 / 50510 等），這裡只擋超過欄位長度，
# 避免 SQL Server 把過長的參數靜默截斷
Phone = Annotated[str | None, Field(default=None, max_length=20)]
Email = Annotated[str | None, Field(default=None, max_length=254)]
Sex = Literal["male", "female", "unknown"]


class ClientCreate(BaseModel):
    client_name: str = Field(max_length=20)
    clinic_visit: int
    phone: Phone = None
    email: Email = None
    sex: Sex
    birth_on: date
    first_visit_on: date | None = None  # 不給 = 今天


class ClientUpdate(BaseModel):
    """整筆覆蓋：每個欄位都要傳目前的值；phone、email 傳 null 就是清掉。所屬分院不能改。"""

    client_name: str = Field(max_length=20)
    phone: Phone = None
    email: Email = None
    sex: Sex
    birth_on: date
    first_visit_on: date


class PurchaseCourse(BaseModel):
    """purchased_at：留白 = 現在；可補登過去的時間（不能晚於現在、不能落在已結帳的日子，由 SP 檢查 50705 / 50706）。"""

    purchased_list_id: int
    purchased_at: LocalTimestamp | None = None


class Refund(BaseModel):
    """refund_at：留白 = 現在；可補登過去的時間（不能晚於現在、不能早於購買時間、不能落在已結帳的日子，
    由 SP 檢查 50806 / 50807 / 50808）。"""

    refund_reason: Annotated[str | None, Field(default=None, max_length=100)] = None
    refund_at: LocalTimestamp | None = None


# ---------- 每日結帳 ----------


class SettleDaily(BaseModel):
    """short_amount：0 = 金額無誤，> 0 = 實收比系統金額少了多少（對應 DECIMAL(12,2)）。
    結帳日不可晚於今天、同一天不能重複結帳，由 SP 檢查（51303 / 51305）。"""

    clinic_id: int
    settled_on: date
    short_amount: Decimal = Field(default=Decimal(0), ge=0, max_digits=12, decimal_places=2)


class LoginRequest(BaseModel):
    # 只限制長度上限，不檢查密碼強度（強度在設定密碼時檢查）；超過 bcrypt 72 bytes 的一律登入失敗
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class GoogleLoginRequest(BaseModel):
    # Google Identity Services 回傳的 ID token（JWT），通常 1–2 KB
    credential: str = Field(min_length=1, max_length=8192)


# ---------- 客戶（LINE LIFF）----------


class LiffBind(BaseModel):
    # 對應 usp_bind_client_line 的 @phone、@client_name（NVARCHAR(20)）。限制長度：超過會被 SQL Server 截斷，
    # 截斷後的字串可能剛好比對到別人。空白與格式由 SP 檢查（51402、51403）；電話由前端先只留數字
    phone: str = Field(max_length=20)
    client_name: str = Field(max_length=20)


# ---------- 員工 ----------
# 長度對應 employee 表的欄位；格式、重複、職位與分院由 SP 檢查（510xx、511xx）


def _new_password(value: str) -> str:
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"密碼至少 {MIN_PASSWORD_LENGTH} 個字元")
    # bcrypt 只看前 72 bytes（bcrypt 5 超過會丟錯）；中文字一個 3 bytes
    if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("密碼太長（最多 72 個英數字，中文字一個算 3 個）")
    return value


NewPassword = Annotated[str, AfterValidator(_new_password)]


class EmployeeBase(BaseModel):
    employee_name: str = Field(max_length=20)
    position_id: int  # 1 管理員、2 員工（SP 51005 / 51103）
    clinic_id: int
    email: str = Field(max_length=254)
    phone: Phone = None
    sex: Sex
    birth_on: date
    on_board_date: date


class EmployeeCreate(EmployeeBase):
    username: str = Field(max_length=50)
    password: NewPassword  # 後端以 bcrypt 雜湊後才傳給 SP


class EmployeeUpdate(EmployeeBase):
    """整筆覆蓋（usp_update_employee）。帳號與密碼不在這裡改。
    resigned_on 一定要帶（沒有預設值）：null 代表在職，也就是撤銷離職，避免漏傳時誤撤銷"""

    resigned_on: date | None


class PasswordReset(BaseModel):
    password: NewPassword
