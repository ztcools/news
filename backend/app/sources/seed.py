"""种子数据源：OpenAI + Google 两家公司官方 AI 动态。"""
from __future__ import annotations

from app.models.source import SourceTier, SourceType

SEED_SOURCES: list[dict] = [
    {
        "slug": "openai-blog",
        "name": "OpenAI News",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "OpenAI",
        "url": "https://openai.com/blog/rss.xml",
    },
    {
        "slug": "google-ai-blog",
        "name": "Google AI Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "Google",
        "url": "https://blog.google/technology/ai/rss/",
    },
]
