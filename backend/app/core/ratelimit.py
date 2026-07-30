"""应用层限流与登录失败锁定。

nginx 已按 IP 做了粗粒度限流；这一层负责 nginx 看不到的语义：
「同一账号」的登录失败次数、「同一用户」的写操作频率。
两层互补，缺一不可（nginx 挡不住分布式撞库的账号维度）。

实现用 Redis 固定窗口计数（INCR + EXPIRE）：比滑动窗口省内存，
对本站量级足够精确。Redis 不可用时放行——可用性优先于限流。
"""

from __future__ import annotations

import contextlib
import logging

from fastapi import Request

from app.core.errors import TooManyRequests
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_LOGIN_MAX_FAILURES = 5
_LOGIN_LOCK_SECONDS = 15 * 60


def client_ip(request: Request) -> str:
    """取真实客户端 IP。

    只信任 X-Forwarded-For 的第一跳，因为本站的唯一入口是自己的 nginx，
    由它负责重写该头。直接暴露后端时该头不可信，但那不是支持的部署形态。
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(
    bucket: str,
    identity: str,
    *,
    limit: int,
    window_seconds: int,
    message: str = "操作过于频繁，请稍后再试",
) -> None:
    """超限抛 TooManyRequests。"""
    key = f"frontier:rl:{bucket}:{identity}"
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > limit:
            ttl = await redis.ttl(key)
            raise TooManyRequests(
                message,
                detail={"retry_after_seconds": max(ttl, 1), "limit": limit},
            )
    except TooManyRequests:
        raise
    except Exception as exc:
        logger.debug("限流检查跳过（Redis 不可用）：%s", exc)


# ------------------------------------------------------- 登录失败锁定
def _fail_key(username: str) -> str:
    return f"frontier:login:fail:{username.lower()}"


async def assert_not_locked(username: str) -> None:
    key = _fail_key(username)
    try:
        redis = get_redis()
        raw = await redis.get(key)
        if raw is not None and int(raw) >= _LOGIN_MAX_FAILURES:
            ttl = await redis.ttl(key)
            raise TooManyRequests(
                f"登录失败次数过多，账号已临时锁定，请 {max(ttl // 60, 1)} 分钟后再试",
                code="account_locked",
                detail={"retry_after_seconds": max(ttl, 1)},
            )
    except TooManyRequests:
        raise
    except Exception:
        pass


async def record_login_failure(username: str) -> int:
    key = _fail_key(username)
    try:
        redis = get_redis()
        count = await redis.incr(key)
        # 每次失败都刷新窗口：持续撞库会一直锁着
        await redis.expire(key, _LOGIN_LOCK_SECONDS)
        return int(count)
    except Exception:
        return 0


async def clear_login_failures(username: str) -> None:
    # 清不掉也无所谓：计数键本身带 TTL，最坏是锁定多持续一个窗口
    with contextlib.suppress(Exception):
        await get_redis().delete(_fail_key(username))
