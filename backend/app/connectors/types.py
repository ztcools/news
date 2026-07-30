"""采集层的数据契约与错误模型。

连接器只产出 `FetchedItem`——一个「事实条目」：标题、片段、图片 URL、
互动数、时间、出处。它刻意**不含** RawItem 的流水线字段（stage、triage、
score），因为「抓到了什么」和「怎么处理它」是两件事，混在一起会让
每个连接器都要关心流水线状态机。

版权边界在这一层就已经落地：`excerpt` 在 `to_raw_values()` 里按后台配置的
长度截断，图片只留 URL 不下载。连接器写得再多，进库的也只有片段。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.text import (
    canonicalize_url,
    content_hash,
    simhash,
    strip_html,
    to_signed64,
    truncate,
    url_domain,
)


# ------------------------------------------------------------------ 错误模型
class ConnectorError(Exception):
    """采集失败的基类。

    `retryable` 决定 collect 阶段如何对待这个源：可重试的错误只记一次失败、
    下一轮照常再来；不可重试的（配置写错、缺凭据）会被计入 `consecutive_failures`
    并在后台标红——那是需要人去改的东西，重试一万次也没用。
    """

    retryable = True

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class ConnectorNotConfigured(ConnectorError):
    """源配置缺字段，或所需凭据/后端一个都不可用。"""

    retryable = False


class ConnectorBadConfig(ConnectorError):
    """配置本身有误（URL 非法、repo 格式不对）。"""

    retryable = False


class ConnectorRateLimited(ConnectorError):
    retryable = True


class ConnectorUnavailable(ConnectorError):
    """上游挂了、超时、返回了非预期结构。"""

    retryable = True


class ConnectorForbidden(ConnectorUnavailable):
    """401/403：上游明确拒绝。形态上是「不可用」，但重试没有意义——
    要么缺凭据，要么被 WAF 拉黑，两种都得人去处理。"""

    retryable = False


# ------------------------------------------------------------------ 条目
def _clamp(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] or None


@dataclass(slots=True)
class FetchedItem:
    """一条抓取结果。字段全部是「事实」，不含判断。"""

    #: 源内唯一 ID（推文 id、RSS guid、release id…）。用于源内幂等。
    external_id: str
    url: str
    title: str = ""
    #: 原文片段。可以传入完整正文，入库前会被截断。
    excerpt: str | None = None
    lang: str | None = None

    author: str | None = None
    author_handle: str | None = None
    publisher: str | None = None

    #: 仅 URL，不下载原图
    images: list[str] = field(default_factory=list)
    #: {"likes":..,"reposts":..,"replies":..,"views":..,"score":..,"comments":..}
    metrics: dict[str, Any] = field(default_factory=dict)

    published_at: datetime | None = None
    #: 该条目实际由哪个后端取到（x 源可能来自 official / rsshub / nitter），
    #: 后台排障时能一眼看出「这批数据是从哪条腿进来的」。
    via: str | None = None

    def __post_init__(self) -> None:
        # 连接器解析上游 HTML/XML 时很难保证字段干净，统一在这里收口，
        # 免得每个连接器都写一遍 strip。
        self.external_id = str(self.external_id or "").strip()[:512]
        self.url = (self.url or "").strip()
        self.title = strip_html(self.title).strip() if "<" in self.title else self.title.strip()
        # 这几列在库里有长度上限，上游偶尔会给出超长的作者名/语言标记。
        # 在入口截断而不是等 asyncpg 抛 StringDataRightTruncation：
        # 一条脏数据不该让整批入库回滚。
        self.author = _clamp(self.author, 160)
        self.author_handle = _clamp(self.author_handle, 96)
        self.publisher = _clamp(self.publisher, 160)
        self.lang = _clamp(self.lang, 8)
        if self.published_at is not None and self.published_at.tzinfo is None:
            # 上游给的裸时间一律按 UTC 解读：RSS/API 的无时区时间几乎都是 UTC，
            # 而带 tzinfo 才能和数据库的 timestamptz 正确比较。
            self.published_at = self.published_at.replace(tzinfo=UTC)
        # 去重但保序，图集里重复的封面图很常见
        self.images = list(dict.fromkeys(u for u in self.images if u and u.startswith("http")))

    @property
    def canonical_url(self) -> str:
        return canonicalize_url(self.url)

    @property
    def domain(self) -> str:
        return url_domain(self.url)

    @property
    def engagement(self) -> int:
        """互动总量。不同平台字段名不同，统一折算成一个可比较的数。"""
        m = self.metrics
        return sum(
            int(m.get(k) or 0)
            for k in ("likes", "reposts", "replies", "comments", "score", "points")
        )

    def to_raw_values(self, *, excerpt_limit: int) -> dict[str, Any]:
        """转成 RawItem 的构造参数（不含 source_id 与流水线字段）。

        指纹在这里算而不是在库里算：simhash 需要 Python 侧的分词逻辑，
        且 `to_signed64` 这道转换漏了就会有约四分之一的条目因
        `bigint out of range` 写不进去（见 core/text.py）。
        """
        excerpt = truncate(self.excerpt or "", excerpt_limit) or None
        return {
            "external_id": self.external_id,
            "url": self.url,
            "canonical_url": self.canonical_url,
            "title": self.title,
            "excerpt": excerpt,
            "lang": self.lang,
            "author": self.author,
            "author_handle": self.author_handle,
            "publisher": self.publisher,
            "images": self.images,
            "metrics": self.metrics,
            # 哈希基于「标题 + 片段」：只比标题会把同一账号的系列推文误判为重复，
            # 只比正文会漏掉纯标题变更的转载。
            "content_hash": content_hash(self.title, excerpt),
            "simhash": to_signed64(simhash(f"{self.title} {excerpt or ''}")),
            "published_at": self.published_at,
        }
