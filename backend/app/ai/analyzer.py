"""AI Analysis 编排：中英双语翻译。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.factory import get_provider
from app.ai.schemas import AnalysisInput, SourceContext
from app.models.event import Event, EventStatus
from app.models.source import Source

logger = logging.getLogger(__name__)


async def analyze_pending(db: AsyncSession, limit: int = 20) -> int:
    provider = get_provider()

    events = (
        await db.scalars(
            select(Event)
            .where(Event.status == EventStatus.PENDING_ANALYSIS)
            .options(selectinload(Event.raw_items))
            .order_by(Event.last_activity_at.desc())
            .limit(limit)
        )
    ).all()

    if not events:
        return 0

    source_meta = {
        s.id: (s.name, s.tier)
        for s in (await db.scalars(select(Source))).all()
    }

    analyzed = 0
    for event in events:
        try:
            await _analyze_one(db, event, provider, source_meta)
            analyzed += 1
            await db.flush()
        except Exception as exc:
            logger.warning("事件 %s 翻译失败: %s", event.id, exc)
            await db.rollback()
            event.status = EventStatus.PENDING_ANALYSIS

    await db.commit()
    logger.info("翻译完成 %d 个事件", analyzed)
    return analyzed


async def _analyze_one(
    db: AsyncSession,
    event: Event,
    provider,
    source_meta: dict,
) -> None:
    payload = AnalysisInput(
        title=event.title,
        entities=event.entities or [],
        primary_url=event.primary_url,
        sources=[
            SourceContext(
                name=source_meta.get(ri.source_id, ("未知源", 4))[0],
                tier=source_meta.get(ri.source_id, ("未知源", 4))[1],
                url=ri.url,
                published_at=ri.published_at.isoformat() if ri.published_at else None,
                text=((ri.content or ri.summary or "")[:2000]),
            )
            for ri in event.raw_items
        ],
    )

    result = await provider.analyze(payload)

    event.title = result.title or event.title
    event.title_cn = result.title_cn or event.title
    event.content_cn = result.content_cn or event.content
    event.recommendation_score = 50
    event.importance = 50
    event.status = EventStatus.ANALYZED
    event.analysis_provider = provider.name
    event.analyzed_at = datetime.now(timezone.utc)
