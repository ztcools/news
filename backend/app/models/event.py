"""Event：聚合 + AI 分析后的核心事件实体。

这是平台对外呈现的基本单位——多条来源被聚合、去重、理解后，
只生成一个事件，带完整的 AI 多字段分析。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class EventStatus:
    PENDING_ANALYSIS = "pending_analysis"  # 已聚合，待 AI 分析
    ANALYZED = "analyzed"  # 已完成 AI 分析，可对外展示


# Event ↔ Tag 多对多关联表
event_tags = Table(
    "event_tags",
    Base.metadata,
    Column("event_id", ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Event(TimestampMixin, Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)

    # ---- 基础字段（聚合阶段生成，AI 分析阶段可覆盖优化）----
    title: Mapped[str] = mapped_column(Text, nullable=False)
    primary_url: Mapped[str] = mapped_column(Text, nullable=False)  # 官方来源

    # 参与聚类的实体（公司 / 产品），如 ["Anthropic", "Claude"]
    entities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    # ---- AI 分析字段（英文/原文）----
    one_liner: Mapped[str | None] = mapped_column(Text, nullable=True)  # 一句话总结
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)  # 详细总结
    why_matters: Mapped[str | None] = mapped_column(Text, nullable=True)  # 为什么重要
    impact: Mapped[str | None] = mapped_column(Text, nullable=True)  # 影响分析
    audience: Mapped[str | None] = mapped_column(Text, nullable=True)  # 适合哪些人关注
    future_trend: Mapped[str | None] = mapped_column(Text, nullable=True)  # 未来趋势

    # ---- AI 分析字段（中文翻译）----
    title_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    one_liner_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    why_matters_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    impact_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    audience_cn: Mapped[str | None] = mapped_column(Text, nullable=True)
    future_trend_cn: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 推荐指数 / 重要程度（0-100，便于排序）
    recommendation_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    importance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # ---- 排序 / 状态 ----
    # 综合热度分（trending 用），由重要度 + 来源数 + 新鲜度计算
    heat_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=EventStatus.PENDING_ANALYSIS, index=True
    )

    analysis_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ---- 时间 ----
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    # 分析所需的额外元数据（原始来源数、AI 原始返回等）
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # ---- Postgres 全文检索（生成列 + GIN 索引在迁移中创建）----
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(title,'') || ' ' || "
            "coalesce(one_liner,'') || ' ' || coalesce(summary,''))",
            persisted=True,
        ),
        nullable=True,
    )

    raw_items: Mapped[list["RawItem"]] = relationship(  # noqa: F821
        back_populates="event"
    )
    tags: Mapped[list["Tag"]] = relationship(  # noqa: F821
        secondary=event_tags, back_populates="events"
    )
