"""Ingestion Layer：抓取 → 规范化 → 去重 → 存 RawItem。

逐源独立容错：单个源失败不影响其他源。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.models.raw_item import RawItem
from app.models.source import Source
from app.sources.base import BaseSource, NormalizedItem
from app.sources.registry import get_fetcher

logger = logging.getLogger(__name__)

_USER_AGENT = "AIIntelBot/0.1 (+https://github.com; contact via platform)"
_HTTP_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_MAX_ATTEMPTS = 3


def _is_transient(exc: BaseException) -> bool:
    """判断异常是否为可重试的瞬时网络问题。"""
    if isinstance(exc, httpx.TransportError):  # 连接/超时/读写等传输层错误
        return True
    if isinstance(exc, httpx.HTTPStatusError):  # 仅 5xx 值得重试，4xx 不重试
        return exc.response.status_code >= 500
    return False


async def _fetch_with_retry(fetcher: BaseSource) -> list[NormalizedItem]:
    """带指数退避的抓取，吸收瞬时网络抖动（如偶发 ConnectError）。"""
    async for attempt in AsyncRetrying(
        retry=retry_if_exception(_is_transient),
        stop=stop_after_attempt(_MAX_ATTEMPTS),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    ):
        with attempt:
            return await fetcher.fetch()
    return []  # 理论不可达（reraise=True）


async def ingest_all(db: AsyncSession) -> dict[str, int]:
    """抓取所有启用的源，返回 {source_slug: 新增条目数}。"""
    sources = (
        await db.scalars(select(Source).where(Source.enabled.is_(True)))
    ).all()

    stats: dict[str, int] = {}
    async with httpx.AsyncClient(
        timeout=_HTTP_TIMEOUT,
        headers={"User-Agent": _USER_AGENT},
        follow_redirects=True,
    ) as client:
        for source in sources:
            try:
                count = await _ingest_source(db, source, client)
                stats[source.slug] = count
            except Exception as exc:  # 单源容错
                # 用 type+repr 记录，避免空消息异常（如 ConnectError('')）无从诊断
                logger.warning(
                    "源 %s 抓取失败: %s: %r", source.slug, type(exc).__name__, exc
                )
                stats[source.slug] = -1
    return stats


async def _ingest_source(
    db: AsyncSession, source: Source, client: httpx.AsyncClient
) -> int:
    fetcher = get_fetcher(source, client)
    items = await _fetch_with_retry(fetcher)

    # 已存在的 external_id 集合，避免重复插入
    existing_ids = set(
        (
            await db.scalars(
                select(RawItem.external_id).where(RawItem.source_id == source.id)
            )
        ).all()
    )

    new_count = 0
    now = datetime.now(timezone.utc)
    for item in items:
        if item.external_id in existing_ids:
            continue
        db.add(_to_raw_item(source, item, now))
        existing_ids.add(item.external_id)
        new_count += 1

    source.last_fetched_at = now
    await db.commit()
    logger.info("源 %s 抓取 %d 条，新增 %d 条", source.slug, len(items), new_count)
    return new_count


def _to_raw_item(source: Source, item: NormalizedItem, now: datetime) -> RawItem:
    return RawItem(
        source_id=source.id,
        external_id=item.external_id,
        title=item.title,
        url=item.url,
        canonical_url=item.canonical_url,
        author=item.author,
        summary=item.summary,
        content=item.content,
        content_hash=item.content_hash,
        published_at=item.published_at,
        fetched_at=now,
        images=item.images,
        videos=item.videos,
        raw=item.raw,
    )
