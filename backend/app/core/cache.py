"""JSON 缓存与按前缀失效。

首页 / 榜单 / 模型库这类读多写少的接口全部走这里。对 2C4G 机器来说，
缓存不是「优化」而是「容量前提」——命中时一次请求 0 次 SQL。

写路径（发布文章、改配置）调用 invalidate_prefix() 主动失效，
而不是靠短 TTL 硬扛，这样内容更新能立刻可见。
"""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_NS = "frontier:cache:"
T = TypeVar("T")

# 各类内容的默认 TTL（秒）
TTL_FEED = 180
TTL_STORY = 600
TTL_REGISTRY = 900
TTL_STATIC = 3600


def _key(name: str) -> str:
    return f"{_NS}{name}"


async def cache_get(name: str) -> Any | None:
    try:
        raw = await get_redis().get(_key(name))
    except Exception:
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


async def cache_set(name: str, value: Any, ttl: int = TTL_FEED) -> None:
    # 缓存写失败不影响主流程：Redis 挂了应该退化为「每次都算」，而不是整站 500
    with contextlib.suppress(Exception):
        await get_redis().setex(_key(name), ttl, json.dumps(value, ensure_ascii=False, default=str))


async def cached(
    name: str,
    ttl: int,
    producer: Callable[[], Awaitable[T]],
) -> T:
    """读穿透缓存。producer 只在未命中时执行。"""
    hit = await cache_get(name)
    if hit is not None:
        return hit  # type: ignore[return-value]
    value = await producer()
    await cache_set(name, value, ttl)
    return value


async def invalidate_prefix(*prefixes: str) -> int:
    """按前缀批量失效。

    用 SCAN 而非 KEYS：KEYS 在大 keyspace 上会阻塞 Redis 单线程。
    """
    removed = 0
    try:
        redis = get_redis()
        for prefix in prefixes:
            pattern = f"{_NS}{prefix}*"
            batch: list[str] = []
            async for key in redis.scan_iter(match=pattern, count=200):
                batch.append(key)
                if len(batch) >= 200:
                    removed += await redis.delete(*batch)
                    batch.clear()
            if batch:
                removed += await redis.delete(*batch)
    except Exception as exc:
        logger.warning("缓存失效失败（将等待 TTL 自然过期）：%s", exc)
    return removed


async def invalidate_content() -> None:
    """内容发生变化后统一调用：清掉所有面向读者的缓存。"""
    await invalidate_prefix("feed", "story", "digest", "registry", "company", "topic", "stats")
