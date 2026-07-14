"""种子数据源：平台初始接入的真实源清单。

遵循 PRD 数据源优先级：官方 Blog / GitHub Release 为主（tier 1），
社区平台为辅（tier 3）。启动迁移后由 worker/seed 命令幂等 upsert。
"""
from __future__ import annotations

from app.models.source import SourceTier, SourceType

# 每条：slug 稳定唯一；entity 用于事件聚合与自动打标。
SEED_SOURCES: list[dict] = [
    # ---- 第一层：官方 Blog（RSS）----
    # 注：Anthropic 无稳定公开 RSS，其动态经由下方 GitHub Release 覆盖。
    {
        "slug": "openai-blog",
        "name": "OpenAI Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "OpenAI",
        "url": "https://openai.com/blog/rss.xml",
    },
    {
        "slug": "google-deepmind-blog",
        "name": "Google DeepMind Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "Google DeepMind",
        "url": "https://deepmind.google/blog/rss.xml",
    },
    {
        "slug": "ollama-blog",
        "name": "Ollama Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "Ollama",
        "url": "https://ollama.com/blog/rss.xml",
    },
    {
        "slug": "github-blog",
        "name": "The GitHub Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "GitHub",
        "url": "https://github.blog/feed/",
    },
    {
        "slug": "vercel-blog",
        "name": "Vercel Blog",
        "type": SourceType.RSS,
        "tier": SourceTier.OFFICIAL,
        "entity": "Vercel",
        "url": "https://vercel.com/atom",
    },
    # ---- 第一层：GitHub Release（官方 API）----
    {
        "slug": "gh-anthropic-sdk-python",
        "name": "anthropic-sdk-python Releases",
        "type": SourceType.GITHUB_RELEASE,
        "tier": SourceTier.OFFICIAL,
        "entity": "Anthropic",
        "url": "https://github.com/anthropics/anthropic-sdk-python",
        "config": {"owner": "anthropics", "repo": "anthropic-sdk-python"},
    },
    {
        "slug": "gh-openai-python",
        "name": "openai-python Releases",
        "type": SourceType.GITHUB_RELEASE,
        "tier": SourceTier.OFFICIAL,
        "entity": "OpenAI",
        "url": "https://github.com/openai/openai-python",
        "config": {"owner": "openai", "repo": "openai-python"},
    },
    {
        "slug": "gh-langchain",
        "name": "LangChain Releases",
        "type": SourceType.GITHUB_RELEASE,
        "tier": SourceTier.OFFICIAL,
        "entity": "LangChain",
        "url": "https://github.com/langchain-ai/langchain",
        "config": {"owner": "langchain-ai", "repo": "langchain"},
    },
    {
        "slug": "gh-ollama",
        "name": "Ollama Releases",
        "type": SourceType.GITHUB_RELEASE,
        "tier": SourceTier.OFFICIAL,
        "entity": "Ollama",
        "url": "https://github.com/ollama/ollama",
        "config": {"owner": "ollama", "repo": "ollama"},
    },
    {
        "slug": "gh-vercel-ai",
        "name": "Vercel AI SDK Releases",
        "type": SourceType.GITHUB_RELEASE,
        "tier": SourceTier.OFFICIAL,
        "entity": "Vercel",
        "url": "https://github.com/vercel/ai",
        "config": {"owner": "vercel", "repo": "ai"},
    },
    # ---- 第三层：社区平台（RSS）----
    {
        "slug": "hn-ai",
        "name": "Hacker News · AI",
        "type": SourceType.RSS,
        "tier": SourceTier.COMMUNITY,
        "entity": None,
        "url": "https://hnrss.org/newest?q=AI+OR+LLM+OR+GPT+OR+Claude&points=50",
    },
    {
        "slug": "simon-willison",
        "name": "Simon Willison's Weblog",
        "type": SourceType.RSS,
        "tier": SourceTier.COMMUNITY,
        "entity": None,
        "url": "https://simonwillison.net/atom/everything/",
    },
]
