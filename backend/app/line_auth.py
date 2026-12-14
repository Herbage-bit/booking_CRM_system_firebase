"""客戶（LINE LIFF）的身分：驗證前端以 liff.getIDToken() 取得的 LINE ID token，取出 LINE userId（line_id）。

- LIFF 的 ID token 以 ES256 簽章，公鑰在 LINE 的 JWKS（會輪替，依 kid 取用並快取），在後端自己驗證，
  每個請求不用再呼叫 LINE 的 verify API。用不到 Channel secret（那只用在 HS256 的 token）。
- 檢查：簽章、iss = https://access.line.me、aud = 我們的 Channel ID、到期時間；sub 就是 LINE userId。
- 前端不傳 line_id：只有從驗證過的 token 取得的值才可信。
- LINE_CHANNEL_ID 沒設定時整個功能不啟用。
"""

import logging
import re
from typing import Any

import jwt

from .config import settings

LINE_ISSUER = "https://access.line.me"
_LINE_CERTS_URL = "https://api.line.me/oauth2/v2.1/certs"
# 與 usp_bind_client_line 的格式檢查相同：U + 32 個十六進位字元
_LINE_USER_ID = re.compile(r"U[0-9a-f]{32}")

_jwk_client: jwt.PyJWKClient | None = None

logger = logging.getLogger(__name__)


class LineUnavailableError(RuntimeError):
    """連不上 LINE 取得公鑰（不是 token 本身的問題）。"""


def enabled() -> bool:
    return bool(settings.line_channel_id)


def _signing_key(token: str) -> Any:
    global _jwk_client
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(_LINE_CERTS_URL, cache_keys=True, lifespan=3600, timeout=10)
    try:
        return _jwk_client.get_signing_key_from_jwt(token).key
    except jwt.PyJWKClientConnectionError as exc:
        raise LineUnavailableError("無法取得 LINE 的公鑰") from exc


def verify_id_token(token: str) -> str | None:
    """驗證 LINE ID token，有效時回傳 LINE userId（line_id），無效時回傳 None。"""
    try:
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=["ES256"],
            audience=settings.line_channel_id,
            issuer=LINE_ISSUER,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as exc:
        # PyJWKClientError：token 格式錯、或 kid 不是 LINE 的公鑰（例如拿員工的 JWT 來打）。
        # 只記原因（例如 InvalidAudienceError、ExpiredSignatureError），不記 token 本身
        logger.warning("LINE ID token 驗證失敗：%s: %s", type(exc).__name__, exc)
        return None
    sub = claims.get("sub")
    if not (isinstance(sub, str) and _LINE_USER_ID.fullmatch(sub)):
        logger.warning("LINE ID token 的 sub 不是 LINE userId 格式")
        return None
    return sub
