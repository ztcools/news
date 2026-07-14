"""根据配置选择 LLM provider。"""
from __future__ import annotations

import logging

from app.ai.provider.base import LLMProvider
from app.ai.provider.mock import MockProvider
from app.core.config import settings

logger = logging.getLogger(__name__)


def get_provider() -> LLMProvider:
    provider = settings.llm_provider.lower()

    if provider == "anthropic":
        try:
            from app.ai.provider.anthropic import AnthropicProvider

            return AnthropicProvider()
        except Exception as exc:  # 缺 key / SDK 问题时安全回退
            logger.warning("Anthropic provider 初始化失败，回退 mock：%s", exc)
            return MockProvider()

    if provider == "openai":
        logger.warning("OpenAI provider 尚未实现，回退 mock")
        return MockProvider()

    if provider == "zhipu":
        try:
            from app.ai.provider.zhipu import ZhipuProvider

            return ZhipuProvider()
        except Exception as exc:
            logger.warning("Zhipu provider 初始化失败，回退 mock：%s", exc)
            return MockProvider()

    return MockProvider()
