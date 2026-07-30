"""RSS / Atom 解析。

单独成模块是因为它被三个地方复用：`rss` 连接器本身，以及 X 的
RSSHub、Nitter 两个后端——那两个后端本质上就是「把推特包装成 RSS」。
把解析集中在这里，X 连接器就只需要关心「去哪个地址取」。

用 feedparser 而不是自己 lxml：真实世界的 feed 有大量畸形 XML
（未转义 &、错误的 CDATA、混用命名空间），feedparser 的容错是十几年
踩坑积累出来的，自己写一定不如它。代价是它是同步且偏 CPU 的，
所以调用点一律 `asyncio.to_thread`。
"""

from __future__ import annotations

import asyncio
import calendar
import re
from datetime import UTC, datetime
from typing import Any

import feedparser

from app.connectors.types import ConnectorUnavailable, FetchedItem
from app.core.text import strip_html

_IMG_SRC_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.IGNORECASE)
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
#: Nitter/RSSHub 的推文标题就是正文首句，常见 "R to @foo: ..." 前缀
_RT_PREFIX_RE = re.compile(r"^(RT|R to)\s+@\w+:\s*", re.IGNORECASE)


async def parse_feed(
    raw: bytes | str, *, source_url: str = ""
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """在线程里解析 feed，返回 (feed 元信息, 条目原始字典列表)。"""
    parsed = await asyncio.to_thread(feedparser.parse, raw)
    entries = list(parsed.get("entries") or [])
    if not entries:
        # `version` 是「这到底是不是一份 feed」最可靠的判据：认出来了才有值
        # （rss20 / atom10 …），拿到一个 Cloudflare 验证页则是空字符串。
        # 不能只看 bozo——非 feed 的 HTML 往往能被当作松散 XML 解析成功，
        # bozo 为假、entries 为空，于是「抓失败」被误报成「今天没有新内容」。
        if not parsed.get("version"):
            reason = parsed.get("bozo_exception") or "响应不是 RSS/Atom"
            raise ConnectorUnavailable(f"feed 解析失败：{source_url or ''} {reason}".strip())
        return dict(parsed.get("feed") or {}), []
    return dict(parsed.get("feed") or {}), entries


def entry_to_item(
    entry: dict[str, Any],
    *,
    feed_meta: dict[str, Any] | None = None,
    publisher: str | None = None,
    default_handle: str | None = None,
) -> FetchedItem | None:
    """一条 feed entry → FetchedItem。拿不到链接的条目返回 None。"""
    link = _entry_link(entry)
    if not link:
        # 没有链接就无法署名与溯源，这条素材对我们没有价值
        return None

    body_html = _entry_content(entry)
    body = strip_html(body_html)
    title = strip_html(entry.get("title") or "").strip()
    if not title:
        # Atom 允许无标题（Nitter 的部分实例就是这样），用正文首句顶上
        title = body.split("\n", 1)[0][:200]
    title = _RT_PREFIX_RE.sub("", title).strip()

    meta = feed_meta or {}
    author = (
        entry.get("author")
        or (entry.get("author_detail") or {}).get("name")
        or (meta.get("author_detail") or {}).get("name")
        or meta.get("author")
    )

    return FetchedItem(
        external_id=str(entry.get("id") or entry.get("guid") or link),
        url=link,
        title=title,
        excerpt=body or None,
        lang=_entry_lang(entry, meta),
        author=author,
        author_handle=_entry_handle(entry, default_handle),
        publisher=publisher or strip_html(meta.get("title") or "") or None,
        images=extract_images(body_html, entry),
        published_at=_entry_time(entry),
    )


def extract_images(html: str, entry: dict[str, Any] | None = None) -> list[str]:
    """按可靠性从高到低收集图片 URL。

    只收 URL，绝不下载——前端经 /api/media/proxy 回源，既省本站磁盘，
    也避免「转存他人图片」这个比引用文字更明确的版权问题。
    """
    urls: list[str] = []
    if entry:
        for media in entry.get("media_content") or []:
            if isinstance(media, dict) and str(media.get("medium", "image")) == "image":
                urls.append(str(media.get("url") or ""))
        for thumb in entry.get("media_thumbnail") or []:
            if isinstance(thumb, dict):
                urls.append(str(thumb.get("url") or ""))
        for enc in entry.get("enclosures") or []:
            if isinstance(enc, dict) and str(enc.get("type", "")).startswith("image/"):
                urls.append(str(enc.get("href") or ""))
    if html:
        urls.extend(_IMG_SRC_RE.findall(html))
        urls.extend(_MD_IMG_RE.findall(html))
    return [u for u in urls if u.startswith("http")]


# ------------------------------------------------------------------ 内部
def _entry_link(entry: dict[str, Any]) -> str:
    link = entry.get("link")
    if isinstance(link, str) and link.strip():
        return link.strip()
    for candidate in entry.get("links") or []:
        if isinstance(candidate, dict) and candidate.get("rel") in (None, "alternate"):
            href = str(candidate.get("href") or "").strip()
            if href:
                return href
    return ""


def _entry_content(entry: dict[str, Any]) -> str:
    """取最完整的正文。

    优先 content 而非 summary：官方博客的 summary 往往只有一句话，
    而 AI 甄别需要足够上下文才能判断「这条到底有没有信息增量」。
    """
    blocks = entry.get("content")
    if isinstance(blocks, list) and blocks:
        best = max(
            (b for b in blocks if isinstance(b, dict)),
            key=lambda b: len(str(b.get("value") or "")),
            default=None,
        )
        if best and best.get("value"):
            return str(best["value"])
    for key in ("summary_detail", "description_detail"):
        detail = entry.get(key)
        if isinstance(detail, dict) and detail.get("value"):
            return str(detail["value"])
    return str(entry.get("summary") or entry.get("description") or "")


def _entry_time(entry: dict[str, Any]) -> datetime | None:
    """feed 时间 → 带时区的 datetime。

    feedparser 已经把各种日期格式规整成了 UTC 的 struct_time，
    所以用 `calendar.timegm` 而不是 `time.mktime`——后者按**本地时区**
    解读，容器时区一变时间就整体漂移几小时。
    """
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            try:
                return datetime.fromtimestamp(calendar.timegm(value), tz=UTC)
            except (ValueError, OverflowError, TypeError):
                continue
    return None


def _entry_lang(entry: dict[str, Any], meta: dict[str, Any]) -> str | None:
    lang = entry.get("language") or meta.get("language")
    if not lang:
        return None
    return str(lang).split("-", 1)[0].lower()[:8]


def _entry_handle(entry: dict[str, Any], default: str | None) -> str | None:
    """从作者字段里抠出 @handle（Nitter 的 author 形如 "@openai"）。"""
    author = str(entry.get("author") or "")
    if author.startswith("@"):
        return author[1:].strip() or default
    return default
