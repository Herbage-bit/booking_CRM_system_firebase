"""資料庫存取。讀取只查 view / function，寫入只呼叫 SP；參數一律用 ? 綁定。"""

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


# 客戶（LINE LIFF）：告訴資料庫目前是哪位客戶，dbo.client 的 RLS 依這個值過濾（db/repeatable/rls/rls_client.sql）。
# 每個 batch 開頭都重新設定，而且和查詢在同一個 batch：連線池會把同一條連線輪流給不同客戶，
# Linux 的 unixODBC 連線池取回時「不會」重置連線（Windows 會），上一位客戶的 line_id 還留在連線上。
# 所以不能用 @read_only = 1：第二位客戶在同一條連線上改不掉（15664），每個請求都失敗。
# 每次先覆蓋再查詢，就不會沿用到上一位的值；設定出錯時 _execute 丟出例外，查詢結果不會回傳
_CLIENT_CONTEXT = "SET NOCOUNT ON; EXEC sp_set_session_context @key = N'line_id', @value = ?; "


def run_client(line_id: str, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """以客戶的身分執行（連線用 client_db_connection_string）；其餘同 run。
    呼叫端照樣要加 WHERE line_id = ?：留白沿用員工的連線時沒有 RLS。"""
    connection_string = settings.client_db_connection_string or settings.db_connection_string
    return _execute(connection_string, _CLIENT_CONTEXT + sql, [line_id, *params])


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
        # 連線回到連線池後，下一個請求會一直失敗（Connection is busy with results for another command）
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
    rows = run(_procedure_batch(name, params, outputs or {}), list(params.values()))
    return rows[0] if rows else {}


def call_client_procedure(
    line_id: str,
    name: str,
    params: dict[str, Any],
    outputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    """以客戶的身分呼叫 dbo.<name>（見 run_client）；其餘同 call_procedure。"""
    rows = run_client(line_id, _procedure_batch(name, params, outputs or {}), list(params.values()))
    return rows[0] if rows else {}


def _procedure_batch(name: str, params: dict[str, Any], outputs: dict[str, str]) -> str:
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
