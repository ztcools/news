"""种子数据源：OpenAI + Anthropic X 帖子。"""
from __future__ import annotations

from app.models.source import SourceTier, SourceType

SEED_SOURCES: list[dict] = [
    {
        "slug": "openai-x",
        "name": "OpenAI on X",
        "type": SourceType.NITTER,
        "tier": SourceTier.OFFICIAL,
        "entity": "OpenAI",
        "url": "https://nitter.net/OpenAI/rss",
        "config": {"username": "OpenAI"},
    },
    {
        "slug": "anthropic-x",
        "name": "Anthropic on X",
        "type": SourceType.NITTER,
        "tier": SourceTier.OFFICIAL,
        "entity": "Anthropic",
        "url": "https://nitter.net/AnthropicAI/rss",
        "config": {"username": "AnthropicAI"},
    },
]
