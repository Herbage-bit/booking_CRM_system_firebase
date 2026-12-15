"""SP 以 THROW 5xxxx 回報的業務錯誤 → HTTP 回應。代碼定義見 db/error_codes.md。"""

import re

import pyodbc
from fastapi import Request
from fastapi.responses import JSONResponse

# pyodbc 的錯誤訊息長這樣：
#   [42000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]該時段與既有預約重疊 (50005) (SQLExecDirectW)
_SQL_SERVER_ERROR = re.compile(r"\[SQL Server\](?P<message>.*?) \((?P<code>\d+)\)", re.S)

# 操作者不存在或已離職（各 SP 的第一個檢查）；51001 另含「不是管理員」
FORBIDDEN_CODES = {50001, 50108, 50201, 50301, 50401, 50701, 50801, 50901, 51001, 51101, 51201, 51301}
# 網址上的資源不存在（預約、客戶、購買紀錄、員工）
NOT_FOUND_CODES = {50101, 50206, 50302, 50607, 50703, 50802, 50903, 51112, 51203}
# 不是使用者輸入造成的格式錯誤：51401 的 line_id 由後端驗證 LINE ID token 取得
BAD_REQUEST_CODES = {51401}


class BusinessError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status_code(self) -> int:
        if self.code in BAD_REQUEST_CODES:
            return 400
        if self.code in FORBIDDEN_CODES:
            return 403
        if self.code in NOT_FOUND_CODES:
            return 404
        return 409


def parse_db_error(exc: pyodbc.Error) -> BusinessError | None:
    """自訂錯誤（代碼 ≥ 50000）回傳 BusinessError；其他資料庫錯誤回傳 None。"""
    text = " ".join(str(a) for a in exc.args)
    for match in _SQL_SERVER_ERROR.finditer(text):
        code = int(match.group("code"))
        if code >= 50000:
            return BusinessError(code, match.group("message").strip())
    return None


async def business_error_handler(_: Request, exc: BusinessError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})
