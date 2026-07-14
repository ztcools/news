"""种子数据源：v1 只关注 OpenAI / Anthropic / Google 三大公司的 AI 官方动态。"""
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
    # Anthropic 无公开 RSS feed（Next.js SSR 渲染，需 HTML parser），暂禁用
    # 手动启用后需写入有效的 RSS URL
    {
        "slug": "anthropic-blog",
        "name": "Anthropic Newsroom",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "Anthropic",
        "url": "",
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
