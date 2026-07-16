"""源类型 → fetcher 类注册表。"""
from __future__ import annotations

import httpx

from app.models.source import Source
from app.sources.anthropic import AnthropicSource
from app.sources.base import BaseSource
from app.sources.github import GitHubReleaseSource
from app.sources.nitter import NitterSource
from app.sources.rss import RSSSource

_REGISTRY: dict[str, type[BaseSource]] = {
    RSSSource.type: RSSSource,
    GitHubReleaseSource.type: GitHubReleaseSource,
    AnthropicSource.type: AnthropicSource,
    NitterSource.type: NitterSource,
}


def get_fetcher(source: Source, client: httpx.AsyncClient) -> BaseSource:
    cls = _REGISTRY.get(source.type)
    if cls is None:
        raise ValueError(f"未注册的数据源类型: {source.type}")
    return cls(source, client)


def supported_types() -> list[str]:
    return sorted(_REGISTRY.keys())
