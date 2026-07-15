"""RSS / Atom 数据源 fetcher。"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from time import mktime

import feedparser

from app.models.source import SourceType
from app.sources.base import BaseSource, NormalizedItem
from app.sources.utils import html_to_text, scrape_article

logger = logging.getLogger(__name__)

_DEFAULT_MAX_ITEMS = 20
_IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
_MIN_CONTENT_LENGTH = 300


def _parse_time(entry: dict) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(mktime(value), tz=timezone.utc)
    return None


def _extract_images(entry: dict) -> list[str]:
    images: list[str] = []
    for media in entry.get("media_content", []):
        url = media.get("url", "")
        if url and url.startswith("http"):
            images.append(url)
    for field in ("summary", "content"):
        html = entry.get(field, "")
        if isinstance(html, list):
            html = html[0].get("value", "") if html else ""
        for m in _IMG_RE.finditer(str(html)):
            url = m.group(1)
            if url.startswith("http") and url not in images:
                images.append(url)
    return images


class RSSSource(BaseSource):
    type = SourceType.RSS

    async def fetch(self) -> list[NormalizedItem]:
        resp = await self.client.get(self.source.url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)

        max_items = int(self.source.config.get("max_items", _DEFAULT_MAX_ITEMS))

        def _sort_key(entry: dict) -> float:
            t = entry.get("published_parsed") or entry.get("updated_parsed")
            return mktime(t) if t else 0.0

        entries = sorted(parsed.entries, key=_sort_key, reverse=True)[:max_items]

        items: list[NormalizedItem] = []
        for entry in entries:
            link = entry.get("link") or ""
            if not link:
                continue

            external_id = entry.get("id") or entry.get("guid") or link
            title = (entry.get("title") or "").strip()

            body_html = ""
            if entry.get("content"):
                body_html = entry["content"][0].get("value", "")
            summary_html = entry.get("summary", "")

            content_text = html_to_text(body_html) or html_to_text(summary_html)
            summary_text = html_to_text(summary_html)[:1000] or content_text[:1000]

            # RSS 摘要太短 → 抓取原文页面
            if len(content_text or "") < _MIN_CONTENT_LENGTH:
                try:
                    full = await scrape_article(self.client, link)
                    if len(full) > len(content_text or ""):
                        content_text = full
                except Exception:
                    pass

            items.append(
                NormalizedItem(
                    external_id=str(external_id),
                    title=title,
                    url=link,
                    summary=summary_text or None,
                    content=content_text or None,
                    author=entry.get("author"),
                    published_at=_parse_time(entry),
                    images=_extract_images(entry),
                    raw={
                        "feed_title": parsed.feed.get("title"),
                        "tags": [t.get("term") for t in entry.get("tags", [])],
                    },
                )
            )
        return items
