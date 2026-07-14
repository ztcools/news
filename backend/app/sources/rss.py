"""RSS / Atom 数据源 fetcher。"""
from __future__ import annotations

from datetime import datetime, timezone
from time import mktime

import feedparser

from app.models.source import SourceType
from app.sources.base import BaseSource, NormalizedItem
from app.sources.utils import html_to_text

# 单次抓取默认只取最近 N 条，避免摄入整个历史存档（可被 source.config 覆盖）
_DEFAULT_MAX_ITEMS = 40


def _parse_time(entry: dict) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(mktime(value), tz=timezone.utc)
    return None


class RSSSource(BaseSource):
    type = SourceType.RSS

    async def fetch(self) -> list[NormalizedItem]:
        # feedparser 是同步库，但拉取本身用 httpx 异步完成，解析很快
        resp = await self.client.get(self.source.url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)

        max_items = int(self.source.config.get("max_items", _DEFAULT_MAX_ITEMS))

        def _sort_key(entry: dict) -> float:
            t = entry.get("published_parsed") or entry.get("updated_parsed")
            return mktime(t) if t else 0.0

        # 按发布时间取最近的 max_items 条（无时间的排后）
        entries = sorted(parsed.entries, key=_sort_key, reverse=True)[:max_items]

        items: list[NormalizedItem] = []
        for entry in entries:
            link = entry.get("link") or ""
            if not link:
                continue

            external_id = entry.get("id") or entry.get("guid") or link
            title = (entry.get("title") or "").strip()

            # 正文优先取 content，其次 summary
            body_html = ""
            if entry.get("content"):
                body_html = entry["content"][0].get("value", "")
            summary_html = entry.get("summary", "")

            content_text = html_to_text(body_html) or html_to_text(summary_html)
            summary_text = html_to_text(summary_html)[:1000] or content_text[:1000]

            items.append(
                NormalizedItem(
                    external_id=str(external_id),
                    title=title,
                    url=link,
                    summary=summary_text or None,
                    content=content_text or None,
                    author=entry.get("author"),
                    published_at=_parse_time(entry),
                    raw={
                        "feed_title": parsed.feed.get("title"),
                        "tags": [t.get("term") for t in entry.get("tags", [])],
                    },
                )
            )
        return items
