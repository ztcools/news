"""Source Layer 抽象：所有数据源 fetcher 的统一契约。

新增一种数据源 = 新增一个继承 BaseSource 的类并在 registry 注册。
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

from app.models.source import Source
from app.sources.utils import canonicalize_url, content_hash


@dataclass(slots=True)
class NormalizedItem:
    """fetcher 输出的规范化条目（尚未落库）。"""

    external_id: str
    title: str
    url: str
    summary: str | None = None
    content: str | None = None
    author: str | None = None
    published_at: datetime | None = None
    images: list[str] = field(default_factory=list)
    videos: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def canonical_url(self) -> str:
        return canonicalize_url(self.url)

    @property
    def content_hash(self) -> str:
        return content_hash(self.title, self.summary, self.content)


class BaseSource(abc.ABC):
    """数据源 fetcher 抽象基类。

    子类实现 fetch()，从远端拉取并产出 NormalizedItem 列表。
    网络客户端由调用方注入，便于统一超时 / 复用连接池。
    """

    #: 对应 SourceType 常量，registry 依此路由
    type: str = ""

    def __init__(self, source: Source, client: httpx.AsyncClient) -> None:
        self.source = source
        self.client = client

    @abc.abstractmethod
    async def fetch(self) -> list[NormalizedItem]:
        """拉取并返回规范化条目。异常应向上抛出，由 ingestion 层统一处理。"""
        raise NotImplementedError
