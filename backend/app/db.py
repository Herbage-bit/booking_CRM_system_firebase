"""資料庫存取。讀取只查 view / function，寫入只呼叫 SP；參數一律用 ? 綁定。

員工後台用 run / call_procedure（DB_CONNECTION_STRING，login booking_app_api）。
客戶（LINE LIFF）用 client_run / client_call_procedure（CLIENT_DB_CONNECTION_STRING，login booking_client_api）：
同一個 batch 先以 sp_set_session_context 設定 line_id，dbo.client 的 RLS 才看得到這位客戶的列。
"""

import logging
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

import pyodbc

from .config import settings
from .errors import parse_db_error

logger = logging.getLogger(__name__)

pyodbc.pooling = True


class DatabaseError(Exception):
    """非業務錯誤的資料庫錯誤；訊息只寫 log，不回給前端。"""


def _connect(connection_string: str) -> pyodbc.Connection:
    # autocommit：transaction 由 SP 自己管理
    return pyodbc.connect(connection_string, autocommit=True)


def _rows(cursor: pyodbc.Cursor) -> list[dict[str, Any]]:
    columns = [c[0] for c in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def run(sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """執行一個 batch，回傳第一個結果集（沒有結果集時回傳空 list）。

    會讀完所有結果集：SP 的錯誤有時要讀到後面的結果集才會丟出來。
    SP 的自訂錯誤轉成 BusinessError，其他錯誤轉成 DatabaseError。
    """
    return _execute(settings.db_connection_string, sql, params)


def _execute(connection_string: str, sql: str, params: Sequence[Any]) -> list[dict[str, Any]]:
    conn = _connect(connection_string)
    cursor = conn.cursor()
    try:
        cursor.execute(sql, list(params))
        first: list[dict[str, Any]] | None = None
        while True:
            if cursor.description is not None and first is None:
                first = _rows(cursor)
            if not cursor.nextset():
                break
        return first or []
    except pyodbc.Error as exc:
        # 丟棄還沒讀的結果：batch 中間的語句出錯（不是中止 batch 的錯誤）時，後面語句的結果還留在連線上，
        # Linux 的 unixODBC 連線池取回時不會 reset，下一個拿到這條連線的請求會一直失敗
        # （Connection is busy with results for another command）
        with suppress(pyodbc.Error):
            cursor.cancel()
        business = parse_db_error(exc)
        if business is not None:
            raise business from exc
        logger.exception("database error")
        raise DatabaseError() from exc
    finally:
        conn.close()


def call_procedure(
    name: str,
    params: dict[str, Any],
    outputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    """呼叫 dbo.<name>。outputs 是 OUTPUT 參數名稱 → SQL 型別，回傳 {名稱: 值}。

    pyodbc 不支援 OUTPUT 參數，所以組成一個 batch：
        DECLARE @o_x BIGINT; EXEC dbo.sp @a = ?, @x = @o_x OUTPUT; SELECT @o_x AS x;
    """
    rows = run(_procedure_sql(name, params, outputs), list(params.values()))
    return rows[0] if rows else {}


def _procedure_sql(name: str, params: dict[str, Any], outputs: dict[str, str] | None) -> str:
    outputs = outputs or {}
    if not name.isidentifier():
        raise ValueError(name)
    for key in [*params, *outputs]:
        if not key.isidentifier():
            raise ValueError(key)

    declares = "".join(f"DECLARE @o_{k} {t}; " for k, t in outputs.items())
    args = [f"@{k} = ?" for k in params] + [f"@{k} = @o_{k} OUTPUT" for k in outputs]
    select = ""
    if outputs:
        select = " SELECT " + ", ".join(f"@o_{k} AS {k}" for k in outputs) + ";"
    return f"SET NOCOUNT ON; {declares}EXEC dbo.{name} {', '.join(args)};{select}"


# ---- 客戶（LINE LIFF）----
# 每個 batch 開頭一律重新設定 line_id（蓋掉連線上可能留下的值），結尾清成 NULL。
# 不用 @read_only = 1：Linux（容器）的 unixODBC 連線池重複使用連線時不會 reset（實測；Windows 會），
# 設成唯讀的連線被下一個請求拿到時，再設定會出錯（15664），每兩個請求就有一個 500。
# 唯讀原本是防 batch 內的 SQL injection 改掉 line_id；這裡的 SQL 都是固定字串 + ? 參數，沒有這個風險。
# batch 中途出錯時結尾的清除不會執行，但下一個 batch 開頭會先蓋掉，不會用上一位客戶的 line_id 查詢
_SET_LINE_ID = "SET NOCOUNT ON; EXEC sp_set_session_context @key = N'line_id', @value = ?;\n"
_CLEAR_LINE_ID = "\nEXEC sp_set_session_context @key = N'line_id', @value = NULL;"


def _client_connection_string() -> str:
    return settings.client_db_connection_string or settings.db_connection_string


def client_run(line_id: str, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """以客戶的資料庫帳號執行（RLS 只看得到 line_id 這位客戶的 client 列）。
    line_id 一定是後端驗證 LINE ID token 取得的值；sql 仍要自己加 WHERE line_id = ?（RLS 是第二道防線，
    本機以 Windows 驗證或 dbo 連線時 RLS 不會過濾）。"""
    return _execute(_client_connection_string(), _SET_LINE_ID + sql + _CLEAR_LINE_ID, [line_id, *params])


def client_call_procedure(
    line_id: str,
    name: str,
    params: dict[str, Any],
    outputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    """同 call_procedure，以客戶的資料庫帳號執行（見 client_run）。"""
    rows = client_run(line_id, _procedure_sql(name, params, outputs), list(params.values()))
    return rows[0] if rows else {}


def like_pattern(text: str) -> str:
    """部分比對用的 LIKE 參數：%text%，text 裡的萬用字元（[ % _）當成一般字元。"""
    escaped = text.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
    return f"%{escaped}%"


INT_MAX = 2_147_483_647


def as_id(text: str) -> int | None:
    """搜尋字串是純數字、且在 INT 範圍內時當成編號（例如病歷號 = client_id）；否則 None。
    超出範圍的數字（例如完整的手機號碼）不能拿去比對 INT 欄位，SQL Server 會轉型失敗。"""
    if not text.isascii() or not text.isdigit():
        return None
    value = int(text)
    return value if 0 < value <= INT_MAX else None
