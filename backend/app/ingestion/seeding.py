"""种子源幂等 upsert：启动时确保 SEED_SOURCES 已入库。"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.source import Source
from app.sources.seed import SEED_SOURCES

logger = logging.getLogger(__name__)


async def seed_sources(db: AsyncSession) -> int:
    """按 slug 幂等写入种子源。返回新增数量。不覆盖用户对已有源的启停设置。"""
    created = 0
    for spec in SEED_SOURCES:
        existing = await db.scalar(
            select(Source).where(Source.slug == spec["slug"])
        )
        if existing is not None:
            continue
        source = Source(
            slug=spec["slug"],
            name=spec["name"],
            type=spec["type"],
            tier=spec["tier"],
            entity=spec.get("entity"),
            url=spec["url"],
            config=spec.get("config", {}),
            enabled=True,
        )
        db.add(source)
        created += 1
    if created:
        await db.commit()
        logger.info("种子源写入完成，新增 %d 个", created)
    return created
