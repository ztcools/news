"""模型公共 mixin 与枚举常量。

枚举一律用 `str` 常量类而非 PostgreSQL 原生 ENUM：
原生枚举增删值需要 ALTER TYPE，在滚动发布时是个痛点，
而这些取值本来就会随产品迭代增加。约束交给应用层与 CHECK。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class UserRole:
    ADMIN = "admin"      # 后台全权限
    EDITOR = "editor"    # 可审稿、发布，不可改系统配置与用户
    READER = "reader"    # 注册读者：收藏、订阅
    ALL = (ADMIN, EDITOR, READER)
    STAFF = (ADMIN, EDITOR)


class AgentRole:
    """LLM 在流水线中承担的角色。按角色路由，便于「廉价模型跑量、
    强模型撰稿」的成本结构。"""

    TRIAGE = "triage"          # 价值甄别：跑量大，用便宜模型
    WRITER = "writer"          # 撰稿合成：质量优先，用强模型
    TRANSLATOR = "translator"  # 双语校订（可选，默认由 writer 一次产出双语）
    RESEARCHER = "researcher"  # 联网检索补全事实（价格/评测数据）
    ALL = (TRIAGE, WRITER, TRANSLATOR, RESEARCHER)


class ProviderKind:
    OPENAI_COMPATIBLE = "openai_compatible"  # OpenAI / DeepSeek / 通义 / OneAPI / OpenRouter…
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    ALL = (OPENAI_COMPATIBLE, ANTHROPIC, GEMINI)


class ItemStage:
    """RawItem 在流水线中的生命周期。每条原始素材都能追溯到它止步于哪一步。"""

    NEW = "new"                  # 刚入库
    REJECTED = "rejected"        # 被规则或 AI 判定无价值（保留原因便于调参）
    TRIAGED = "triaged"          # 通过甄别，等待聚类
    CLUSTERED = "clustered"      # 已归入某个选题
    USED = "used"                # 已被成稿引用
    ALL = (NEW, REJECTED, TRIAGED, CLUSTERED, USED)


class StoryStatus:
    DRAFT = "draft"          # AI 刚产出，未过质检
    REVIEW = "review"        # 待人工复核（后台审稿队列）
    PUBLISHED = "published"  # 已对外发布
    ARCHIVED = "archived"    # 下线
    ALL = (DRAFT, REVIEW, PUBLISHED, ARCHIVED)


class Topic:
    """选题分类。与首页筛选器、标签体系共用一套取值。"""

    MODEL_RELEASE = "model_release"  # 新模型发布
    BENCHMARK = "benchmark"          # 评测与榜单
    PRICING = "pricing"              # 价格与额度变动
    PRODUCT = "product"              # 产品与功能更新
    RESEARCH = "research"            # 论文与技术研究
    INFRA = "infra"                  # 算力、芯片、部署
    AGENT = "agent"                  # Agent / MCP / 工具链
    INDIE = "indie"                  # 独立开发者、Vibe Coding、实战玩法
    OPENSOURCE = "opensource"        # 开源项目
    FUNDING = "funding"              # 融资与商业动向
    POLICY = "policy"                # 政策与合规
    ALL = (
        MODEL_RELEASE, BENCHMARK, PRICING, PRODUCT, RESEARCH,
        INFRA, AGENT, INDIE, OPENSOURCE, FUNDING, POLICY,
    )


class ConnectorKind:
    """数据源采集器类型。新增一种源 = 新增一个 Connector 实现 + 一条 sources 记录。"""

    X_TIMELINE = "x_timeline"      # X 账号时间线
    X_SEARCH = "x_search"          # X 关键词/话题搜索
    RSS = "rss"                    # 官方博客 / 媒体 RSS、Atom
    GITHUB_RELEASE = "github_release"
    GITHUB_TRENDING = "github_trending"
    HACKERNEWS = "hackernews"
    REDDIT = "reddit"
    WEB_SEARCH = "web_search"      # 借 LLM 联网能力做主题巡检
    ALL = (
        X_TIMELINE, X_SEARCH, RSS, GITHUB_RELEASE,
        GITHUB_TRENDING, HACKERNEWS, REDDIT, WEB_SEARCH,
    )


class SourceTier:
    """来源可信度分层。撰稿时优先采信 tier 小的来源，媒体转载永远不做第一信源。"""

    OFFICIAL = 1     # 官方博客 / 官方 X / Release Notes
    PLATFORM = 2     # GitHub、HuggingFace、Product Hunt 等平台一手数据
    COMMUNITY = 3    # HN、Reddit、开发者个人 X
    MEDIA = 4        # 科技媒体转载
    ALL = (OFFICIAL, PLATFORM, COMMUNITY, MEDIA)


class RunKind:
    COLLECT = "collect"
    TRIAGE = "triage"
    SYNTHESIZE = "synthesize"
    FULL = "full"
    ALL = (COLLECT, TRIAGE, SYNTHESIZE, FULL)


class RunStatus:
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"  # 有阶段失败但整体产出可用
    FAILED = "failed"
    SKIPPED = "skipped"  # 被锁或无事可做
    ALL = (RUNNING, SUCCESS, PARTIAL, FAILED, SKIPPED)
