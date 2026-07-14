"""简化发布：每一条原始条目直接发布为一个事件（不做聚合去重）。

v1 阶段：每个源（OpenAI / Anthropic / Google）的帖子都是独立一手来源，
不存在跨源重复，因此不需要启发式聚类。直接 1:1 映射即可。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import slugify
from app.events.scoring import compute_heat
from app.models.event import Event, EventStatus
from app.models.raw_item import RawItem
from app.models.source import Source

logger = logging.getLogger(__name__)


async def publish_all(db: AsyncSession) -> dict[str, int]:
    """将所有未发布 RawItem 直接创建为独立事件。返回 {new_events: N}"""
    sources = {s.id: s for s in (await db.scalars(select(Source))).all()}

    raw_items = (
        await db.scalars(
            select(RawItem)
            .where(RawItem.event_id.is_(None))
            .order_by(RawItem.published_at.asc().nullslast(), RawItem.id.asc())
        )
    ).all()

    new_events = 0
    for item in raw_items:
        src = sources.get(item.source_id)
        event = await _create_event(db, item, src)
        item.event = event
        new_events += 1

    if new_events:
        await db.commit()
        logger.info("直接发布完成：新增事件 %d", new_events)
    return {"new_events": new_events}


async def _create_event(
    db: AsyncSession, item: RawItem, source: Source | None
) -> Event:
    now = datetime.now(timezone.utc)
    title = item.title or "无标题"
    entities = [source.entity] if source and source.entity else []

    slug_base = slugify(title)
    slug = slug_base[:190]
    # 防重：如果 slug 已存在稍加后缀
    existing = await db.scalar(select(Event).where(Event.slug == slug))
    if existing is not None:
        slug = f"{slug_base[:180]}-{item.id}"

    event = Event(
        slug=slug,
        title=title,
        primary_url=item.url,
        entities=entities,
        one_liner=item.summary[:280] if item.summary else None,
        summary=item.content[:1200] if item.content else (item.summary or ""),
        recommendation_score=50,
        importance=(80 if source and source.tier == 1 else 50),
        heat_score=compute_heat(
            importance=80 if source and source.tier == 1 else 50,
            source_count=1,
            last_activity_at=item.published_at or now,
        ),
        status=EventStatus.PENDING_ANALYSIS,
        published_at=item.published_at or now,
        first_seen_at=now,
        last_activity_at=item.published_at or now,
        meta={"source_count": 1, "source_slug": source.slug if source else ""},
    )
    db.add(event)
    await db.flush()
    return event
