"""内容域模型：公司 → 数据源 → 原始素材 → 选题成稿。

数据流：
    Company (关注的 AI 公司)
      └── Source (该公司的官博 / X / GitHub …)
            └── RawItem (抓到的单条原始素材，只做事实留存)
                  └── Story (聚合多条素材后，由 AI 撰写的原创双语解读)
                        └── StorySource (成稿引用了哪些来源，用于署名与溯源)

关键设计取舍：RawItem 与 Story 严格分离。RawItem 是「别人的内容」，
只存必要片段用于分析，永不直接对外展示；Story 是「我们的内容」，
是平台真正发布的东西。这个边界既是产品定位（整合而非搬运），
也是版权上的安全边界。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import (
    ConnectorKind,
    ItemStage,
    SourceTier,
    StoryStatus,
    TimestampMixin,
    Topic,
)

# ---------------------------------------------------------------- 关联表
story_tags = Table(
    "story_tags",
    Base.metadata,
    Column("story_id", ForeignKey("stories.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

story_companies = Table(
    "story_companies",
    Base.metadata,
    Column("story_id", ForeignKey("stories.id", ondelete="CASCADE"), primary_key=True),
    Column("company_id", ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
)


class Company(TimestampMixin, Base):
    """被追踪的 AI 公司/实验室。后台可增删改，`rank` 决定「全球前十」的取值。"""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    name_zh: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # 别名用于素材归属识别：["OpenAI", "ChatGPT", "GPT-4o", "Sam Altman"]
    aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    website: Mapped[str | None] = mapped_column(String(512), nullable=True)
    blog_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    x_handle: Mapped[str | None] = mapped_column(String(64), nullable=True)
    github_org: Mapped[str | None] = mapped_column(String(64), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # 品牌色，前端渲染公司标签/卡片渐变用
    brand_color: Mapped[str | None] = mapped_column(String(16), nullable=True)

    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_zh: Mapped[str | None] = mapped_column(Text, nullable=True)

    # rank 越小越靠前；「热点前十」= enabled 且 rank <= 10
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=999, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    story_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    sources: Mapped[list["Source"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    stories: Mapped[list["Story"]] = relationship(
        secondary=story_companies, back_populates="companies"
    )


class Source(TimestampMixin, Base):
    """一个具体的采集端点。

    `config` 存该 connector 需要的参数，形态由 connector 自行定义，例如：
      x_timeline    {"handle": "OpenAI"}
      rss           {"url": "https://openai.com/blog/rss.xml"}
      github_release{"repo": "openai/openai-python"}
      reddit        {"subreddit": "LocalLLaMA", "min_upvotes": 200}
      web_search    {"query": "AI 独立开发者 vibe coding 本周热点"}
    """

    __tablename__ = "sources"
    __table_args__ = (
        Index("ix_source_enabled_next", "enabled", "next_fetch_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    connector: Mapped[str] = mapped_column(String(32), nullable=False, default=ConnectorKind.RSS)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=SourceTier.OFFICIAL)
    # 权重参与素材初始评分：官方账号的一条推文天然比某个营销号更值得看
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    # ---- 抓取节奏（每个源独立，避免高频源拖慢整体）----
    fetch_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    max_items_per_fetch: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    next_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ---- 健康度 ----
    last_status: Mapped[str | None] = mapped_column(String(16), nullable=True)  # ok | error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    company: Mapped["Company | None"] = relationship(back_populates="sources")
    items: Mapped[list["RawItem"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )


class RawItem(TimestampMixin, Base):
    """抓取到的单条原始素材——**内部分析用，不对外展示**。

    只保留分析所需的最小片段（标题 + 摘要/正文截断 + 图片 URL），
    不做全文转存，也不下载原图。这是刻意的版权立场。
    """

    __tablename__ = "raw_items"
    __table_args__ = (
        # 源内幂等：同一源的同一外部 ID 只存一条，重复抓取自动跳过
        UniqueConstraint("source_id", "external_id", name="uq_rawitem_source_external"),
        Index("ix_rawitem_stage_published", "stage", "published_at"),
        Index("ix_rawitem_hash", "content_hash"),
        Index("ix_rawitem_canonical", "canonical_url"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )

    external_id: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)

    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # 原文片段：入库时即截断（见 pipeline/collect.py 的 EXCERPT_LIMIT）
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    lang: Mapped[str | None] = mapped_column(String(8), nullable=True)

    author: Mapped[str | None] = mapped_column(String(160), nullable=True)
    author_handle: Mapped[str | None] = mapped_column(String(96), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(160), nullable=True)

    # 只存 URL，不转存原图
    images: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # 互动数据：{"likes":..,"reposts":..,"replies":..,"views":..,"score":..}
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # SimHash 存 BigInteger：Postgres 无 uint64，写入前按有符号偏移处理
    simhash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    # 抓取时间由库端默认值补齐：连接器只管产出条目，不必每个都记得填时间
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # ---- 流水线状态 ----
    stage: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ItemStage.NEW, index=True
    )
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # AI 甄别结果：{"value":78,"topic":"model_release","novelty":..,"reason":"..."}
    triage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # 规则前置打分（无需 LLM），用于决定送审顺序
    prefilter_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    story_id: Mapped[int | None] = mapped_column(
        ForeignKey("stories.id", ondelete="SET NULL"), nullable=True, index=True
    )

    source: Mapped["Source"] = relationship(back_populates="items")
    story: Mapped["Story | None"] = relationship(back_populates="items")


class Tag(TimestampMixin, Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(96), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(96), nullable=False)
    name_zh: Mapped[str | None] = mapped_column(String(96), nullable=True)
    # tech | topic | company
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="tech")
    story_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)

    stories: Mapped[list["Story"]] = relationship(secondary=story_tags, back_populates="tags")


class Story(TimestampMixin, Base):
    """平台对外发布的原创双语解读——**这是我们自己的内容**。

    每个字段都由 AI 基于多条来源重新组织产出，而非翻译或摘抄。
    `originality` 相关字段记录质检结果，保证这条立场可被审计。
    """

    __tablename__ = "stories"
    __table_args__ = (
        Index("ix_story_status_published", "status", "published_at"),
        Index("ix_story_status_heat", "status", "heat_score"),
        Index("ix_story_topic", "topic"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=StoryStatus.DRAFT, index=True
    )
    topic: Mapped[str] = mapped_column(String(24), nullable=False, default=Topic.PRODUCT)

    # ---------------- 双语正文（zh 为主语言，en 为对照）----------------
    title_zh: Mapped[str] = mapped_column(Text, nullable=False)
    title_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 一句话总结
    dek_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    dek_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 正文（Markdown，含小标题、列表、表格、图片占位）
    body_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 为什么重要
    why_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    why_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 影响分析
    impact_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    impact_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 要点速览：[{"zh": "...", "en": "..."}]
    takeaways: Mapped[list[dict[str, str]]] = mapped_column(JSONB, nullable=False, default=list)
    # 适合谁看：["后端工程师", "独立开发者"]
    audience: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    # ---------------- 图文展示 ----------------
    # 只存外链 URL + 署名，前端经 /api/media/proxy 加载（防盗链 + 压缩 + 缓存）
    hero_image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    hero_image_credit: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hero_image_source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # [{"url","caption_zh","caption_en","credit","source_url"}]
    images: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)

    # ---------------- 结构化事实（模型/评测/价格）----------------
    # {"models":[...], "benchmarks":[...], "prices":[...]}
    # 事实性数据本身不受版权保护，且是本站最高价值的可比较内容。
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # ---------------- 评分与排序 ----------------
    value_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)   # 信息价值 0-100
    importance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)    # 重要程度 0-100
    novelty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)       # 新颖度 0-100
    heat_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    # ---------------- 原创度质检（版权兜底，可审计）----------------
    # 与来源原文的最大字面重合度 0-1；超阈值不会自动发布
    originality_overlap: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # 质检明细：{"overlap":0.07,"quotes":2,"regenerated":false,"flags":[...]}
    quality: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # ---------------- 元信息 ----------------
    read_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # 撰稿留痕：{"provider":"...","model":"...","input_tokens":..,"output_tokens":..}
    llm_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    # 这两个都是「行诞生即成立」的时间，交给库端默认值，避免流水线漏填
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ---------------- 检索 ----------------
    # 中英混排全文检索：Postgres 内置分词器不支持中文，因此用生成列 +
    # pg_trgm GIN 索引做三元组匹配（对中文有效），迁移里创建索引。
    search_text: Mapped[str | None] = mapped_column(
        Text,
        Computed(
            "coalesce(title_zh,'') || ' ' || coalesce(title_en,'') || ' ' || "
            "coalesce(dek_zh,'') || ' ' || coalesce(dek_en,'')",
            persisted=True,
        ),
        nullable=True,
    )

    items: Mapped[list["RawItem"]] = relationship(back_populates="story")
    sources: Mapped[list["StorySource"]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )
    tags: Mapped[list["Tag"]] = relationship(secondary=story_tags, back_populates="stories")
    companies: Mapped[list["Company"]] = relationship(
        secondary=story_companies, back_populates="stories"
    )


class StorySource(Base):
    """成稿引用的来源清单——署名与溯源。

    每篇文章都在页面底部完整列出信源并可点击跳转。这既是对原作者的
    尊重（也是「合理使用/转换性使用」成立的关键要素之一），
    也是读者判断可信度的依据。
    """

    __tablename__ = "story_sources"
    __table_args__ = (
        UniqueConstraint("story_id", "canonical_url", name="uq_storysource_story_url"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    story_id: Mapped[int] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    raw_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("raw_items.id", ondelete="SET NULL"), nullable=True
    )

    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    publisher: Mapped[str | None] = mapped_column(String(160), nullable=True)
    author: Mapped[str | None] = mapped_column(String(160), nullable=True)
    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=SourceTier.OFFICIAL)
    # primary = 第一信源（优先官方），supporting = 佐证
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="supporting")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    story: Mapped["Story"] = relationship(back_populates="sources")
