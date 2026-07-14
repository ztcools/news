"""AI Analysis 编排：对待分析事件生成多字段分析并落库。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.factory import get_provider
from app.ai.provider.base import LLMProvider
from app.ai.schemas import AnalysisInput, SourceContext
from app.events.scoring import compute_heat
from app.models.event import Event, EventStatus
from app.models.source import Source
from app.tags.service import get_or_create_tag

logger = logging.getLogger(__name__)


async def analyze_pending(db: AsyncSession, limit: int = 20) -> int:
    """分析处于 pending_analysis 的事件，返回成功分析数量。"""
    provider = get_provider()

    events = (
        await db.scalars(
            select(Event)
            .where(Event.status == EventStatus.PENDING_ANALYSIS)
            .options(selectinload(Event.raw_items), selectinload(Event.tags))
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
            logger.warning("事件 %s 分析失败: %s", event.id, exc)
            await db.rollback()  # 回滚当前失败的 write，但不中断批次
            # 重置失败事件状态以便下次重试
            event.status = EventStatus.PENDING_ANALYSIS

    await db.commit()
    logger.info("AI 分析完成 %d 个事件", analyzed)
    return analyzed


async def _analyze_one(
    db: AsyncSession,
    event: Event,
    provider: LLMProvider,
    source_meta: dict[int, tuple[str, int]],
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
                text=(ri.content or ri.summary or ""),
            )
            for ri in event.raw_items
        ],
    )

    result = await provider.analyze(payload)

    event.title = result.title or event.title
    event.one_liner = result.one_liner
    event.summary = result.summary
    event.why_matters = result.why_matters
    event.impact = result.impact
    event.audience = result.audience
    event.future_trend = result.future_trend
    # 中文翻译
    event.title_cn = result.title_cn or result.title
    event.one_liner_cn = result.one_liner_cn or result.one_liner
    event.summary_cn = result.summary_cn or result.summary
    event.why_matters_cn = result.why_matters_cn or result.why_matters
    event.impact_cn = result.impact_cn or result.impact
    event.audience_cn = result.audience_cn or result.audience
    event.future_trend_cn = result.future_trend_cn or result.future_trend
    event.recommendation_score = result.recommendation_score
    event.importance = result.importance
    event.status = EventStatus.ANALYZED
    event.analysis_provider = provider.name
    event.analyzed_at = datetime.now(timezone.utc)

    # 标签
    existing_slugs = {t.slug for t in event.tags}
    for suggestion in result.tags:
        tag = await get_or_create_tag(db, suggestion.name, suggestion.kind)
        if tag.slug not in existing_slugs:
            event.tags.append(tag)
            existing_slugs.add(tag.slug)

    # 重算热度（此时已有真实 importance）
    event.heat_score = compute_heat(
        importance=event.importance,
        source_count=int(event.meta.get("source_count", len(event.raw_items)))
        if event.meta
        else len(event.raw_items),
        last_activity_at=event.last_activity_at,
    )
