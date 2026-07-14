"""ORM Event → API schema 的转换。"""
from __future__ import annotations

from app.models.event import Event
from app.schemas.event import (
    EventDetailOut,
    EventSummaryOut,
    SourceRefOut,
    TagOut,
)


def to_summary(event: Event) -> EventSummaryOut:
    return EventSummaryOut(
        slug=event.slug,
        title=event.title,
        title_cn=event.title_cn,
        one_liner=event.one_liner,
        one_liner_cn=event.one_liner_cn,
        entities=event.entities or [],
        recommendation_score=event.recommendation_score,
        importance=event.importance,
        heat_score=event.heat_score,
        published_at=event.published_at,
        last_activity_at=event.last_activity_at,
        tags=[TagOut.model_validate(t) for t in event.tags],
    )


def to_detail(event: Event, related: list[Event]) -> EventDetailOut:
    # 来源按可信层级排序（官方在前）
    sources = sorted(
        (
            SourceRefOut(
                name=ri.source.name if ri.source else "未知源",
                tier=ri.source.tier if ri.source else 4,
                url=ri.url,
                published_at=ri.published_at,
            )
            for ri in event.raw_items
        ),
        key=lambda s: s.tier,
    )
    return EventDetailOut(
        slug=event.slug,
        title=event.title,
        title_cn=event.title_cn,
        one_liner=event.one_liner,
        one_liner_cn=event.one_liner_cn,
        summary=event.summary,
        summary_cn=event.summary_cn,
        why_matters=event.why_matters,
        why_matters_cn=event.why_matters_cn,
        impact=event.impact,
        impact_cn=event.impact_cn,
        audience=event.audience,
        audience_cn=event.audience_cn,
        future_trend=event.future_trend,
        future_trend_cn=event.future_trend_cn,
        recommendation_score=event.recommendation_score,
        importance=event.importance,
        heat_score=event.heat_score,
        primary_url=event.primary_url,
        entities=event.entities or [],
        published_at=event.published_at,
        last_activity_at=event.last_activity_at,
        analyzed_at=event.analyzed_at,
        tags=[TagOut.model_validate(t) for t in event.tags],
        sources=sources,
        related=[to_summary(e) for e in related],
    )
