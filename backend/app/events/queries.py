"""事件查询：首页三模块、详情、相关推荐、按标签、全文搜索。

只对外暴露已完成 AI 分析（status=analyzed）的事件。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.event import Event, EventStatus, event_tags
from app.models.raw_item import RawItem
from app.models.tag import Tag

_ANALYZED = Event.status == EventStatus.ANALYZED


def _base_query():
    return (
        select(Event)
        .where(_ANALYZED)
        .options(selectinload(Event.tags))
    )


async def list_today(db: AsyncSession, limit: int = 20) -> list[Event]:
    """今日精选：近 36 小时内活跃、按重要度与热度排序。"""
    since = datetime.now(timezone.utc) - timedelta(hours=36)
    stmt = (
        _base_query()
        .where(Event.last_activity_at >= since)
        .order_by(Event.importance.desc(), Event.heat_score.desc())
        .limit(limit)
    )
    return list((await db.scalars(stmt)).all())


async def list_trending(db: AsyncSession, limit: int = 20) -> list[Event]:
    """热门事件：近 7 天内按综合热度排序。"""
    since = datetime.now(timezone.utc) - timedelta(days=7)
    stmt = (
        _base_query()
        .where(Event.last_activity_at >= since)
        .order_by(Event.heat_score.desc())
        .limit(limit)
    )
    return list((await db.scalars(stmt)).all())


async def list_latest(db: AsyncSession, limit: int = 30, offset: int = 0) -> list[Event]:
    """最新动态：按发布/活跃时间倒序。"""
    stmt = (
        _base_query()
        .order_by(
            func.coalesce(Event.published_at, Event.last_activity_at).desc()
        )
        .limit(limit)
        .offset(offset)
    )
    return list((await db.scalars(stmt)).all())


async def get_detail(db: AsyncSession, slug: str) -> Event | None:
    stmt = (
        select(Event)
        .where(Event.slug == slug)
        .options(
            selectinload(Event.tags),
            selectinload(Event.raw_items).selectinload(RawItem.source),
        )
    )
    return await db.scalar(stmt)


async def related_events(db: AsyncSession, event: Event, limit: int = 6) -> list[Event]:
    """相关推荐：共享标签或实体的其他事件，按热度排序。"""
    tag_ids = [t.id for t in event.tags]
    conditions = []
    if tag_ids:
        conditions.append(
            Event.id.in_(
                select(event_tags.c.event_id).where(event_tags.c.tag_id.in_(tag_ids))
            )
        )
    for entity in event.entities or []:
        # JSONB 包含：entities @> '["<entity>"]'
        conditions.append(Event.entities.contains([entity]))

    if not conditions:
        return []

    stmt = (
        _base_query()
        .where(or_(*conditions), Event.id != event.id)
        .order_by(Event.heat_score.desc())
        .limit(limit)
    )
    return list((await db.scalars(stmt)).all())


async def list_by_tag(db: AsyncSession, tag_slug: str, limit: int = 30) -> list[Event]:
    stmt = (
        _base_query()
        .join(event_tags, event_tags.c.event_id == Event.id)
        .join(Tag, Tag.id == event_tags.c.tag_id)
        .where(Tag.slug == tag_slug)
        .order_by(Event.heat_score.desc())
        .limit(limit)
    )
    return list((await db.scalars(stmt)).all())


async def search_events(db: AsyncSession, query: str, limit: int = 30) -> list[Event]:
    """Postgres 全文检索（websearch 语法）。"""
    q = query.strip()
    if not q:
        return []
    ts_query = func.websearch_to_tsquery("english", q)
    stmt = (
        _base_query()
        .where(Event.search_vector.op("@@")(ts_query))
        .order_by(func.ts_rank(Event.search_vector, ts_query).desc())
        .limit(limit)
    )
    return list((await db.scalars(stmt)).all())
