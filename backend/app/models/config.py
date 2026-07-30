"""可在后台修改的运行期配置。

两张表：
- settings      键值型全局配置（阈值、上限、开关、提示词覆盖）
- agent_configs LLM 网关凭据与模型选择（按角色路由 + 优先级故障转移）

之所以把 LLM 配置放数据库而不是 .env：用户明确要求「只靠后台管理网站」。
改一次模型或换一个网关不该需要 SSH 上服务器改文件重启容器。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import ProviderKind, TimestampMixin


class Setting(TimestampMixin, Base):
    """全局键值配置。

    value 用 JSONB 而不是 text：阈值是数字、开关是布尔、提示词是字符串、
    关键词表是数组——统一成 JSON 才不用在每个读取点做类型转换。
    默认值集中定义在 app/services/settings.py 的 DEFAULTS 里。
    """

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    # 分组 + 中文说明：后台设置页直接按这两个字段渲染，不用前端硬编码文案
    group: Mapped[str] = mapped_column(String(32), nullable=False, default="general", index=True)
    label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # number | boolean | string | text | json | array
    value_type: Mapped[str] = mapped_column(String(16), nullable=False, default="string")
    # 系统内置项不允许在后台删除
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AgentConfig(TimestampMixin, Base):
    """一个「Agent」= 一组「网关 + 凭据 + 模型 + 参数」，绑定到某个流水线角色。

    路由规则（见 app/llm/router.py）：
        按 role 过滤 → enabled=True → priority 升序 → 逐个尝试，
        全部失败则该阶段降级跳过，并把错误写回 last_error 供后台展示。

    同一 role 配多条即自动获得故障转移；比如 writer 角色可以
    priority=10 走 Claude、priority=20 兜底 DeepSeek。
    """

    __tablename__ = "agent_configs"
    __table_args__ = (
        Index("ix_agent_role_priority", "role", "priority"),
        UniqueConstraint("name", name="uq_agent_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, index=True)

    # ---- 网关 ----
    kind: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ProviderKind.OPENAI_COMPATIBLE
    )
    # 例：https://api.openai.com/v1、https://openrouter.ai/api/v1、
    #     https://api.deepseek.com/v1、自建 OneAPI/NewAPI 地址
    base_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    # Fernet 密文（app/core/crypto.py），接口只回传掩码形式
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")

    # ---- 推理参数 ----
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.4)
    max_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=4096)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    # 该角色是否要求 JSON 输出（撰稿/甄别都要，联网检索不强制）
    json_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # 是否启用网关侧联网检索工具（researcher 角色用）
    enable_web_search: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 额外透传给网关的字段（如 top_p、reasoning_effort、extra_headers）
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # ---- 调度 ----
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    # ---- 可观测：后台「Agent 配置」页直接展示这几列 ----
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # ---- 用量累计（成本可见性）----
    total_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    @property
    def is_usable(self) -> bool:
        """连续失败 5 次即视为熔断，路由时跳过（后台可手动重置）。"""
        return (
            self.enabled
            and bool(self.base_url)
            and bool(self.model)
            and self.consecutive_failures < 5
        )
