"""口令哈希与 JWT 签发/校验。

- 口令：bcrypt（cost 12）。bcrypt 有 72 字节输入上限，超长口令先做
  SHA-256 预哈希再交给 bcrypt，避免静默截断带来的安全弱化。
- 令牌：HS256 双令牌。access 短（2h，放 httpOnly Cookie + 也返回 Bearer
  给纯 API 调用方），refresh 长（30d，仅 Cookie）。
- 登出：把 access 的 jti 写进 Redis 黑名单直到自然过期。
"""

from __future__ import annotations

import base64
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import bcrypt
import jwt

from app.core.config import settings
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_ALGORITHM = "HS256"
_BCRYPT_ROUNDS = 12

TokenType = Literal["access", "refresh"]


# ------------------------------------------------------------------ 口令
def _prehash(password: str) -> bytes:
    """规避 bcrypt 的 72 字节截断：先 SHA-256 再 base64。"""
    digest = hashlib.sha256(password.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(password), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ------------------------------------------------------------------ JWT
def create_token(
    subject: str | int,
    *,
    token_type: TokenType = "access",
    role: str = "user",
    extra: dict[str, Any] | None = None,
) -> tuple[str, datetime]:
    """返回 (token, 过期时间)。"""
    now = datetime.now(timezone.utc)
    ttl = (
        timedelta(minutes=settings.access_token_ttl_minutes)
        if token_type == "access"
        else timedelta(days=settings.refresh_token_ttl_days)
    )
    expires_at = now + ttl
    payload: dict[str, Any] = {
        "sub": str(subject),
        "typ": token_type,
        "role": role,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": "frontier",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM), expires_at


def decode_token(token: str, *, expected_type: TokenType | None = None) -> dict[str, Any] | None:
    """校验签名与过期；类型不匹配也视为无效（防止用 refresh 直接访问接口）。"""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[_ALGORITHM],
            issuer="frontier",
            options={"require": ["exp", "sub", "jti"]},
        )
    except jwt.PyJWTError:
        return None
    if expected_type and payload.get("typ") != expected_type:
        return None
    return payload


# ------------------------------------------------------------- 令牌黑名单
def _blacklist_key(jti: str) -> str:
    return f"frontier:jwt:revoked:{jti}"


async def revoke_token(payload: dict[str, Any]) -> None:
    """登出：把 jti 记入黑名单，TTL 与令牌自然过期对齐（不留垃圾键）。"""
    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti or not exp:
        return
    ttl = int(exp - datetime.now(timezone.utc).timestamp())
    if ttl <= 0:
        return
    try:
        await get_redis().setex(_blacklist_key(jti), ttl, "1")
    except Exception as exc:
        # Redis 不可用时无法吊销。access 只有 2h，风险可接受，但要留痕。
        logger.warning("令牌吊销失败（Redis 不可用），将在 %ss 后自然过期：%s", ttl, exc)


async def is_token_revoked(payload: dict[str, Any]) -> bool:
    jti = payload.get("jti")
    if not jti:
        return True
    try:
        return await get_redis().exists(_blacklist_key(jti)) == 1
    except Exception:
        return False  # 降级放行，优先保证可用性
