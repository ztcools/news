"""LLM 网关层。

上层（流水线、后台 API）只需要认识这里导出的东西：

    from app.llm import ChatMessage, LLMNotConfiguredError, get_router

    router = get_router()
    if not await router.is_available(AgentRole.WRITER):
        ...            # 降级：只采集不成稿
    data, result = await router.complete_json(AgentRole.WRITER, messages)

三种网关协议、鉴权差异、故障转移、熔断、用量记账全部封在内部。
"""

from __future__ import annotations

from app.llm.base import BaseProvider, ProviderSpec
from app.llm.json_utils import (
    JSONParseError,
    parse_json,
    parse_json_array,
    parse_json_object,
)
from app.llm.router import LLMRouter, RoleUsage, close_router, get_router
from app.llm.types import (
    ChatMessage,
    LLMAuthError,
    LLMBadRequest,
    LLMError,
    LLMNotConfiguredError,
    LLMRateLimited,
    LLMResult,
    LLMTimeout,
    LLMUpstreamError,
    Usage,
)

__all__ = [
    "BaseProvider",
    "ChatMessage",
    "JSONParseError",
    "LLMAuthError",
    "LLMBadRequest",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMRateLimited",
    "LLMResult",
    "LLMRouter",
    "LLMTimeout",
    "LLMUpstreamError",
    "ProviderSpec",
    "RoleUsage",
    "Usage",
    "close_router",
    "get_router",
    "parse_json",
    "parse_json_array",
    "parse_json_object",
]
