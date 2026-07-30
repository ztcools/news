"""LLM 层的公共数据结构与异常。

这一层刻意与具体厂商无关：上层流水线只见到 ChatMessage / LLMResult，
三种协议的差异全部收敛在 providers/ 里。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(slots=True)
class ChatMessage:
    role: Role
    content: str

    def as_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(slots=True)
class Usage:
    """token 用量。用于成本可见性与后台展示，不参与业务逻辑。"""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
        )


@dataclass(slots=True)
class LLMResult:
    """一次调用的结果。

    text 始终是原始文本；需要结构化输出时由调用方用 parse_json_object()
    解析，而不是在 provider 里解析——因为「模型没按要求返回 JSON」属于
    业务层要感知的失败，不该被底层吞掉。
    """

    text: str
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    provider: str = ""
    agent_name: str = ""
    finish_reason: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def truncated(self) -> bool:
        """是否因 max_tokens 截断。截断的 JSON 一定解析失败，
        据此可以给出比「JSON 无效」更准确的报错。"""
        return self.finish_reason in ("length", "max_tokens", "MAX_TOKENS")


# --------------------------------------------------------------- 异常
class LLMError(Exception):
    """LLM 调用失败的基类。

    retryable 决定路由器的行为：可重试的（超时、限流、5xx、网络抖动）
    会换下一个 Agent 继续尝试；不可重试的（401、模型名错误、请求体不合法）
    换 Agent 也是同样结果，直接抛出以免浪费时间和配额。
    """

    retryable = True

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        #: 网关通过 Retry-After 告知的等待秒数。有值时优先于本地退避策略——
        #: 网关比我们更清楚它的配额什么时候恢复。
        self.retry_after = retry_after


class LLMAuthError(LLMError):
    """凭据无效。换别的 Agent 可能有效，但同一个 Agent 重试无意义。"""

    retryable = False


class LLMBadRequest(LLMError):
    """请求被网关拒绝（模型名不存在、参数越界、上下文超长）。重试无用。"""

    retryable = False


class LLMRateLimited(LLMError):
    retryable = True


class LLMTimeout(LLMError):
    retryable = True


class LLMUpstreamError(LLMError):
    """网关 5xx 或响应体不符合协议。"""

    retryable = True


class LLMNotConfiguredError(LLMError):
    """该角色下没有任何可用 Agent。

    这不是故障而是**预期状态**：用户明确说了「暂时没有 key」。
    流水线捕获它并降级为「只采集不成稿」，而不是崩掉。
    """

    retryable = False
