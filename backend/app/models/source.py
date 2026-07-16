"""Source：数据源定义。模块化设计，新增源只需新增一条记录 + 对应 fetcher。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class SourceType:
    RSS = "rss"
    GITHUB_RELEASE = "github_release"
    GITHUB_REPO = "github_repo"
    ANTHROPIC_RESEARCH = "anthropic_research"
    NITTER = "nitter"
    ANTHROPIC_RESEARCH = "anthropic_research"


class SourceTier:
    """数据源优先级层级（越小越权威，用于同事件选主来源）。"""

    OFFICIAL = 1  # 官方 Blog / News / Docs / GitHub
    OFFICIAL_SOCIAL = 2  # 官方 X / 社交
    COMMUNITY = 3  # GitHub Trending / Product Hunt / HN / Reddit
    MEDIA = 4  # 媒体转载


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 稳定标识（用于种子幂等 upsert）
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=SourceTier.OFFICIAL)

    # 关联的实体（公司 / 产品），用于事件聚合与标签，如 "Anthropic"
    entity: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # 抓取地址（RSS feed url / GitHub owner/repo 等）
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # fetcher 额外配置（如 github owner/repo、过滤关键词等）
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    raw_items: Mapped[list["RawItem"]] = relationship(  # noqa: F821
        back_populates="source", cascade="all, delete-orphan"
    )
