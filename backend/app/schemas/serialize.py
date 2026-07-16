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
        entities=event.entities or [],
        content=event.content,
        content_cn=event.content_cn,
        images=event.images or [],
        videos=event.videos or [],
        recommendation_score=event.recommendation_score,
        importance=event.importance,
        heat_score=event.heat_score,
        published_at=event.published_at,
        last_activity_at=event.last_activity_at,
        tags=[TagOut.model_validate(t) for t in event.tags],
    )


def to_detail(event: Event, related: list[Event]) -> EventDetailOut:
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
        content=event.content,
        content_cn=event.content_cn,
        images=event.images or [],
        videos=event.videos or [],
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
