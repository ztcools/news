"""ORM 模型集中导出。

Alembic 的 env.py 只 import 本模块，因此**任何新模型都必须在此登记**，
否则 autogenerate 看不到它。
"""

from app.models.base import (
    AgentRole,
    ConnectorKind,
    ItemStage,
    ProviderKind,
    RunKind,
    RunStatus,
    SourceTier,
    StoryStatus,
    TimestampMixin,
    Topic,
    UserRole,
)
from app.models.config import AgentConfig, Setting
from app.models.content import (
    Company,
    RawItem,
    Source,
    Story,
    StorySource,
    Tag,
    story_companies,
    story_tags,
)
from app.models.ops import AuditLog, Digest, PipelineRun
from app.models.registry import Benchmark, BenchmarkScore, ModelPrice, ModelRelease
from app.models.user import Bookmark, User

__all__ = [
    # 枚举 / mixin
    "AgentRole", "ConnectorKind", "ItemStage", "ProviderKind", "RunKind",
    "RunStatus", "SourceTier", "StoryStatus", "TimestampMixin", "Topic", "UserRole",
    # 配置
    "AgentConfig", "Setting",
    # 内容
    "Company", "RawItem", "Source", "Story", "StorySource", "Tag",
    "story_companies", "story_tags",
    # 模型库
    "Benchmark", "BenchmarkScore", "ModelPrice", "ModelRelease",
    # 运维
    "AuditLog", "Digest", "PipelineRun",
    # 用户
    "Bookmark", "User",
]
