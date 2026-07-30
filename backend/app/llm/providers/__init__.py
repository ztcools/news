"""三种网关协议的具体实现。

新增一种协议只需在此注册：路由器按 AgentConfig.kind 查表拿类，
不做任何 if/elif 分支判断。
"""

from __future__ import annotations

import httpx

from app.llm.base import BaseProvider
from app.llm.providers.anthropic import AnthropicProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.openai_compatible import OpenAICompatibleProvider
from app.models.base import ProviderKind

PROVIDER_REGISTRY: dict[str, type[BaseProvider]] = {
    ProviderKind.OPENAI_COMPATIBLE: OpenAICompatibleProvider,
    ProviderKind.ANTHROPIC: AnthropicProvider,
    ProviderKind.GEMINI: GeminiProvider,
}


def build_provider(kind: str, client: httpx.AsyncClient) -> BaseProvider:
    """按协议种类构造 provider。

    未知 kind 回退到 OpenAI 兼容协议：绝大多数第三方中转网关都实现它，
    这个默认值比抛异常更可能让用户的配置直接可用。
    """
    cls = PROVIDER_REGISTRY.get(kind, OpenAICompatibleProvider)
    return cls(client)


__all__ = [
    "PROVIDER_REGISTRY",
    "AnthropicProvider",
    "GeminiProvider",
    "OpenAICompatibleProvider",
    "build_provider",
]
