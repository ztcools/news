"""Tag：分类标签（公司 / 技术 / 主题）。"""
from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class TagKind:
    COMPANY = "company"  # 公司分类：Anthropic / OpenAI ...
    TECHNOLOGY = "technology"  # 技术分类：LLM / Agent / MCP ...
    TOPIC = "topic"  # 主题分类：Open Source / AI Infra ...


class Tag(TimestampMixin, Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default=TagKind.TOPIC)

    events: Mapped[list["Event"]] = relationship(  # noqa: F821
        secondary="event_tags", back_populates="tags"
    )
