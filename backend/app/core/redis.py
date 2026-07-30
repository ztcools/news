"""Redis 客户端 + 分布式锁。

设计前提：Redis 是**可选增强**，不是硬依赖。
缓存、限流、锁在 Redis 不可用时全部优雅降级（缓存穿透到 DB、限流放行、
锁退化为「本进程内互斥」），站点不会因为 Redis 挂掉而 500。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

import redis.asyncio as aioredis
from redis.asyncio.client import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: Redis | None = None
_unavailable_logged = False
# Redis 不可用时的进程内锁兜底，保证单容器场景仍有互斥语义
_local_locks: dict[str, asyncio.Lock] = {}


def get_redis() -> Redis:
    """惰性单例。decode_responses=True，业务层只处理 str。"""
    global _client
    if _client is None:
        _client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            retry_on_timeout=True,
            health_check_interval=30,
            max_connections=24,
        )
    return _client


async def redis_ping() -> bool:
    global _unavailable_logged
    try:
        await get_redis().ping()
        _unavailable_logged = False
        return True
    except Exception as exc:
        if not _unavailable_logged:
            logger.warning("Redis 不可用，缓存/限流进入降级模式：%s", exc)
            _unavailable_logged = True
        return False


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


@asynccontextmanager
async def distributed_lock(
    name: str,
    *,
    ttl_seconds: int = 600,
    blocking: bool = False,
) -> AsyncGenerator[bool, None]:
    """跨容器互斥。

    流水线的每个阶段都用它包一层——API 容器手动触发和 worker 定时触发
    可能同时发生，没有锁就会重复消耗 LLM 额度。

    yield True 表示成功持锁；False 表示已有其他执行者，调用方应直接跳过。
    """
    key = f"frontier:lock:{name}"
    token = str(id(asyncio.current_task()))
    acquired = False

    try:
        redis = get_redis()
        while True:
            acquired = bool(await redis.set(key, token, nx=True, ex=ttl_seconds))
            if acquired or not blocking:
                break
            await asyncio.sleep(1)
    except Exception:
        # Redis 挂了：退化为进程内锁，至少防住同容器内的并发重入
        lock = _local_locks.setdefault(key, asyncio.Lock())
        if lock.locked() and not blocking:
            yield False
            return
        async with lock:
            yield True
        return

    try:
        yield acquired
    finally:
        if acquired:
            # 释放失败也不抛：锁本身带 TTL，最坏是等它自然过期
            with suppress(Exception):
                # 只删自己持有的锁，避免误删已超时后被他人重新获取的锁
                await get_redis().eval(
                    "if redis.call('get', KEYS[1]) == ARGV[1] "
                    "then return redis.call('del', KEYS[1]) else return 0 end",
                    1,
                    key,
                    token,
                )
