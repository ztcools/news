"""API 响应 schema。"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    kind: str


class SourceRefOut(BaseModel):
    """事件下的一条来源引用。"""

    name: str
    tier: int
    url: str
    published_at: datetime | None = None


class EventSummaryOut(BaseModel):
    """列表页用的精简事件。"""

    model_config = ConfigDict(from_attributes=True)

    slug: str
    title: str
    one_liner: str | None = None
    entities: list[str] = []
    recommendation_score: int
    importance: int
    heat_score: float
    published_at: datetime | None = None
    last_activity_at: datetime
    tags: list[TagOut] = []


class EventDetailOut(BaseModel):
    """详情页用的完整事件。"""

    model_config = ConfigDict(from_attributes=True)

    slug: str
    title: str
    one_liner: str | None = None
    summary: str | None = None
    why_matters: str | None = None
    impact: str | None = None
    audience: str | None = None
    future_trend: str | None = None
    recommendation_score: int
    importance: int
    heat_score: float
    primary_url: str
    entities: list[str] = []
    published_at: datetime | None = None
    last_activity_at: datetime
    analyzed_at: datetime | None = None
    tags: list[TagOut] = []
    sources: list[SourceRefOut] = []
    related: list[EventSummaryOut] = []


class TagWithCountOut(BaseModel):
    slug: str
    name: str
    kind: str
    event_count: int
