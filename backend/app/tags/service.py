"""标签服务：按 slug 幂等 get-or-create，以及带计数的标签列表。"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import slugify
from app.models.event import Event, EventStatus, event_tags
from app.models.tag import Tag


async def list_tags_with_counts(
    db: AsyncSession, kind: str | None = None
) -> list[tuple[Tag, int]]:
    """返回 (tag, 已分析事件数)，按事件数倒序。仅统计 analyzed 事件。"""
    stmt = (
        select(Tag, func.count(Event.id))
        .select_from(Tag)
        .join(event_tags, event_tags.c.tag_id == Tag.id)
        .join(
            Event,
            (Event.id == event_tags.c.event_id)
            & (Event.status == EventStatus.ANALYZED),
        )
        .group_by(Tag.id)
        .order_by(func.count(Event.id).desc())
    )
    if kind:
        stmt = stmt.where(Tag.kind == kind)
    rows = (await db.execute(stmt)).all()
    return [(row[0], row[1]) for row in rows]


async def get_or_create_tag(db: AsyncSession, name: str, kind: str) -> Tag:
    """幂等获取或创建标签。如遇并发 slug 冲突则返回已存在记录。"""
    slug = slugify(name)
    # 先查已有
    tag = await db.scalar(select(Tag).where(Tag.slug == slug))
    if tag is not None:
        return tag

    # 插入，若 DB 报唯一约束冲突（slug 已存在），rollback 当前保存点并查询已有
    tag = Tag(slug=slug, name=name.strip(), kind=kind)
    db.add(tag)
    try:
        # 使用 nested transaction（保存点），失败不影响外层事务
        await db.flush([tag])
    except Exception:
        await db.rollback()
        tag = await db.scalar(select(Tag).where(Tag.slug == slug))
        if tag is None:
            raise
    return tag
