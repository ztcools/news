"""模型库：发布记录 / 价格 / 评测成绩。

这是平台最有复用价值的部分，也是「信息差」最直接的体现——
读者真正想知道的是「哪个模型多少钱、跑分多少、上下文多大」，
而这些散落在各家博客与定价页里，从来没有一处能横向比较。

规格与价格属于事实数据，本身不构成他人著作权客体；我们逐条标注
`source_url` 以便读者回溯核对，也便于人工纠错。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ModelRelease(TimestampMixin, Base):
    """一次模型发布。"""

    __tablename__ = "model_releases"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_model_slug"),
        Index("ix_model_company_date", "company_id", "release_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )

    slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    # 同系列归组，便于「GPT 家族」视图
    family: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 供 API 调用的模型标识，如 claude-opus-4-6、gpt-5-turbo
    api_identifier: Mapped[str | None] = mapped_column(String(160), nullable=True)

    release_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # 输入/输出模态：["text","image","audio"]
    input_modalities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    output_modalities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    knowledge_cutoff: Mapped[str | None] = mapped_column(String(32), nullable=True)

    is_open_weights: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    license: Mapped[str | None] = mapped_column(String(96), nullable=True)
    # 是否支持工具调用 / 推理模式等能力标记
    capabilities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    description_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {"docs": "...", "announcement": "...", "weights": "..."}
    links: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # 首次引入这条记录的文章，便于「模型 → 解读文章」互链
    origin_story_id: Mapped[int | None] = mapped_column(
        ForeignKey("stories.id", ondelete="SET NULL"), nullable=True
    )
    # 数据是否经人工确认（AI 抽取的先标 False，后台可一键确认）
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    prices: Mapped[list["ModelPrice"]] = relationship(
        back_populates="model", cascade="all, delete-orphan"
    )
    benchmarks: Mapped[list["BenchmarkScore"]] = relationship(
        back_populates="model", cascade="all, delete-orphan"
    )


class ModelPrice(TimestampMixin, Base):
    """模型定价。统一折算为「每百万 token 美元」，否则无法横向比较。"""

    __tablename__ = "model_prices"
    __table_args__ = (
        UniqueConstraint(
            "model_release_id", "tier", "effective_date", name="uq_price_model_tier_date"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_release_id: Mapped[int] = mapped_column(
        ForeignKey("model_releases.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # standard | batch | cached | flex 等档位
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    input_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)
    output_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)
    cached_input_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)

    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    model: Mapped["ModelRelease"] = relationship(back_populates="prices")


class Benchmark(TimestampMixin, Base):
    """评测基准的元数据（MMLU、SWE-bench Verified、GPQA Diamond…）。

    单独建表而不是把名字字符串塞进成绩里：同一个基准在各家博客里
    写法五花八门，集中归一才能对齐比较。
    """

    __tablename__ = "benchmarks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    name_zh: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # coding | reasoning | knowledge | math | agent | multimodal | safety
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="general", index=True)
    description_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="%")
    # True 表示分数越高越好（延迟类基准则相反）
    higher_is_better: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # 常见别名，用于把 AI 抽出的写法归一到本记录
    aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # 是否展示在模型对比表的默认列
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    scores: Mapped[list["BenchmarkScore"]] = relationship(
        back_populates="benchmark", cascade="all, delete-orphan"
    )


class BenchmarkScore(TimestampMixin, Base):
    """某模型在某基准上的一次成绩。"""

    __tablename__ = "benchmark_scores"
    __table_args__ = (
        UniqueConstraint(
            "model_release_id", "benchmark_id", "shot_setting", name="uq_score_model_bench_setting"
        ),
        Index("ix_score_bench_value", "benchmark_id", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_release_id: Mapped[int] = mapped_column(
        ForeignKey("model_releases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    benchmark_id: Mapped[int] = mapped_column(
        ForeignKey("benchmarks.id", ondelete="CASCADE"), nullable=False, index=True
    )

    score: Mapped[float] = mapped_column(Float, nullable=False)
    # 0-shot / 5-shot / CoT / pass@1 等测试设定，不同设定不可直接比较
    shot_setting: Mapped[str] = mapped_column(String(32), nullable=False, default="default")
    # 谁报告的：vendor（厂商自评）| third_party（第三方）
    reported_by: Mapped[str] = mapped_column(String(24), nullable=False, default="vendor")
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    model: Mapped["ModelRelease"] = relationship(back_populates="benchmarks")
    benchmark: Mapped["Benchmark"] = relationship(back_populates="scores")
