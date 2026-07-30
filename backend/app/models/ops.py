"""运维域：流水线运行记录、审计日志、每日简报。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import RunKind, RunStatus, TimestampMixin


class PipelineRun(Base):
    """每次流水线执行的完整留痕。

    后台「运行记录」页据此展示：抓了多少、被规则丢了多少、AI 判定多少条
    有价值、成稿几篇、花了多少 token。没有这张表，自动化就是黑盒，
    调阈值只能靠猜。
    """

    __tablename__ = "pipeline_runs"
    __table_args__ = (Index("ix_run_kind_started", "kind", "started_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default=RunKind.FULL)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=RunStatus.RUNNING, index=True
    )
    # cron | manual | api
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="cron")
    triggered_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    # 各阶段计数：{"fetched":120,"new":45,"prefiltered":30,"rejected":15,
    #             "triaged":18,"clusters":9,"stories":7,"published":6}
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # LLM 消耗：{"calls":16,"input_tokens":..,"output_tokens":..}
    usage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # 分阶段日志行，供后台展开查看
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(Base):
    """后台操作审计。改配置、发文章、删用户都要留痕。"""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_created", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 形如 setting.update / story.publish / agent.create
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 变更明细。写入前必须剔除密钥字段（见 app/api/admin/_audit.py）
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Digest(TimestampMixin, Base):
    """每日简报：把当天的文章串成一段有观点的导读。

    对「每天 5 分钟看完」这个定位来说，这才是首页真正的入口。
    """

    __tablename__ = "digests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)

    title_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    title_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    intro_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    intro_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 有序的文章 id 列表，顺序即编排顺序
    story_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    # [{"zh":"...","en":"..."}] 当天要点
    highlights: Mapped[list[dict[str, str]]] = mapped_column(JSONB, nullable=False, default=list)

    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
