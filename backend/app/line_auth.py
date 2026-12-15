"""LINE LIFF：驗證客戶的 LINE ID token，取得 line_id（ID token 的 sub = LINE userId）。

前端以 liff.getIDToken() 取得 ID token，放在 Authorization: Bearer。後端呼叫 LINE 的 verify API
（POST https://api.line.me/oauth2/v2.1/verify，id_token + client_id = channel ID），由 LINE 驗證簽章、aud、到期時間；
line_id 只從驗證結果的 sub 取得，不相信前端傳來的任何值。LINE_CHANNEL_ID 沒設定時整個功能不啟用。

客戶 token 與員工 token 互相不能通用：
- 員工 API 只收我們自己簽的 JWT（HS256、JWT_SECRET、aud = employee），LINE 的 ID token 簽章對不上 → 401。
- 這裡先不驗簽章看 token 的 iss、aud：不是 LINE 發給這個 channel 的（例如員工的 JWT）直接當成無效，
  不送到 LINE，員工的 token 不會外流。
"""

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import jwt

from .config import settings

LINE_ISSUER = "https://access.line.me"
_VERIFY_URL = "https://api.line.me/oauth2/v2.1/verify"
# LINE userId 固定是 U + 32 個十六進位字元（與 usp_bind_client_line 的檢查相同）
LINE_ID_PATTERN = re.compile(r"U[0-9a-f]{32}")

# 驗證過的 token 快取到 token 到期為止：LIFF 開一次頁面會打好幾支 API，不用每次都問 LINE。
# key 是 channel ID + token 的 SHA-256（不存 token 本身）
_CACHE_MAX = 1000
_cache: dict[str, tuple[str, float]] = {}
_cache_lock = threading.Lock()


class LineUnavailableError(RuntimeError):
    """連不上 LINE 的 verify API，或 LINE 回了非預期的錯誤（不是 token 本身的問題）。"""


def enabled() -> bool:
    return bool(settings.line_channel_id)


def _post_verify(token: str) -> dict[str, Any] | None:
    """呼叫 LINE 的 verify API。token 無效（LINE 回 400）時回傳 None；連不上或其他錯誤丟 LineUnavailableError。
    pytest 以 monkeypatch 換掉這個函式，不連 LINE。"""
    data = urllib.parse.urlencode({"id_token": token, "client_id": settings.line_channel_id}).encode()
    request = urllib.request.Request(_VERIFY_URL, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        # 400：過期、簽章不符、client_id 不符等 token 本身的問題
        if exc.code == 400:
            return None
        raise LineUnavailableError(f"LINE verify API 回應 {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise LineUnavailableError("無法連線到 LINE verify API") from exc


def _cache_key(token: str) -> str:
    return hashlib.sha256(f"{settings.line_channel_id}\0{token}".encode()).hexdigest()


def _cached(key: str, now: float) -> str | None:
    with _cache_lock:
        hit = _cache.get(key)
        if hit is None:
            return None
        line_id, exp = hit
        if exp <= now:
            del _cache[key]
            return None
        return line_id


def _remember(key: str, line_id: str, exp: float, now: float) -> None:
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            for k in [k for k, (_, e) in _cache.items() if e <= now]:
                del _cache[k]
            if len(_cache) >= _CACHE_MAX:
                _cache.clear()
        _cache[key] = (line_id, exp)


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def verify_id_token(token: str) -> str | None:
    """驗證 LINE ID token，回傳 line_id；無效時回傳 None。連不上 LINE 丟 LineUnavailableError。"""
    channel_id = settings.line_channel_id
    # 1. 不驗簽章先看 iss、aud：格式不對、不是 LINE 發給這個 channel 的 token 不送到 LINE
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except jwt.InvalidTokenError:
        return None
    if unverified.get("iss") != LINE_ISSUER or unverified.get("aud") != channel_id:
        return None

    now = time.time()
    key = _cache_key(token)
    line_id = _cached(key, now)
    if line_id is not None:
        return line_id

    # 2. 由 LINE 驗證（簽章、aud、到期時間）
    claims = _post_verify(token)
    if claims is None:
        return None

    # 3. 驗證結果再檢查一次：iss、aud、到期時間、sub 的格式
    exp = claims.get("exp")
    sub = claims.get("sub")
    if (
        claims.get("iss") != LINE_ISSUER
        or str(claims.get("aud")) != channel_id
        or not isinstance(exp, int | float)
        or exp <= now
        or not isinstance(sub, str)
        or not LINE_ID_PATTERN.fullmatch(sub)
    ):
        return None

    _remember(key, sub, float(exp), now)
    return sub
