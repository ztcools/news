"""RawItem：从数据源抓取的单条原始条目（去重后的最小事实单元）。

多条 RawItem（官方 Blog + GitHub Release + Docs ...）可归属同一个 Event。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class RawItem(TimestampMixin, Base):
    __tablename__ = "raw_items"
    __table_args__ = (
        # 源内去重：同一源的同一 external_id 只存一条
        UniqueConstraint("source_id", "external_id", name="uq_raw_source_external"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # 源内唯一标识（RSS guid / GitHub release id 等），用于幂等去重
    external_id: Mapped[str] = mapped_column(String(512), nullable=False)

    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # 规范化后的 URL（去 utm、去 fragment 等），用于跨源去重
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)

    author: Mapped[str | None] = mapped_column(String(256), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 从 RSS 提取的图片 URL 列表
    images: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # 视频 URL 列表
    videos: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    # 正文内容哈希，用于跨源识别完全相同的转载
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # 原始 payload 存档，便于后续重跑解析
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # 归属事件（聚合后回填）
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.id", ondelete="SET NULL"), nullable=True, index=True
    )

    source: Mapped["Source"] = relationship(back_populates="raw_items")  # noqa: F821
    event: Mapped["Event | None"] = relationship(back_populates="raw_items")  # noqa: F821
