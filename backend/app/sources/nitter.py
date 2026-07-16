"""Nitter RSS + Twitter syndication API。"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from time import mktime

import feedparser

from app.models.source import SourceType
from app.sources.base import BaseSource, NormalizedItem

logger = logging.getLogger(__name__)

_IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
_STATUS_RE = re.compile(r'/status/(\d+)')
_SYNDICATION_URL = "https://cdn.syndication.twimg.com/tweet-result"
_RT_RE = re.compile(r'^RT by @\w+:\s*')
_REPLY_RE = re.compile(r'^R to @\w+:\s*')

VIDEO_DIR = "backend/static/videos"


def _extract_tweet_id(entry) -> str | None:
    for field in ("id", "guid", "link"):
        val = entry.get(field, "")
        m = _STATUS_RE.search(val)
        if m:
            return m.group(1)
    return None


async def _fetch_syndication(client, tweet_ids: list[str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for tid in tweet_ids:
        try:
            resp = await client.get(f"{_SYNDICATION_URL}?id={tid}&token=0")
            if resp.status_code != 200:
                continue
            result[tid] = resp.json()
        except Exception:
            pass
    return result


class NitterSource(BaseSource):
    type = SourceType.NITTER

    async def fetch(self) -> list[NormalizedItem]:
        username = self.source.config.get("username", "")
        if not username:
            return []

        url = f"https://nitter.net/{username}/rss"
        resp = await self.client.get(url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)

        tweet_ids: list[str] = []
        entries_data: list[dict] = []
        for entry in parsed.entries:
            tid = _extract_tweet_id(entry)
            if tid:
                tweet_ids.append(tid)
            entries_data.append({"entry": entry, "tid": tid})

        synd_data = await _fetch_syndication(self.client, tweet_ids)

        items: list[NormalizedItem] = []
        for ed in entries_data:
            entry = ed["entry"]
            tid = ed["tid"]

            content = _build_content(entry, tid, synd_data)
            if not content:
                continue

            images = _extract_images(entry)
            videos = _download_videos(synd_data.get(tid, {}), tid)
            if videos:
                images = []

            published_at = None
            if entry.get("published_parsed"):
                try:
                    published_at = datetime.fromtimestamp(
                        mktime(entry.published_parsed), tz=timezone.utc
                    )
                except (OverflowError, OSError, ValueError):
                    pass

            items.append(
                NormalizedItem(
                    external_id=tid or entry.get("id") or entry.get("link", ""),
                    title=content.split('\n')[0][:100],
                    url=entry.get("link", ""),
                    content=content,
                    published_at=published_at,
                    images=images,
                    videos=videos,
                    raw={"username": username, "tweet_id": tid},
                )
            )
        return items


def _build_content(entry, tid: str | None, synd_data: dict) -> str:
    if tid and tid in synd_data:
        data = synd_data[tid]
        text = _clean_tweet_text(data)
        if text:
            return text
    return _format_rss_description(entry)


def _clean_tweet_text(data: dict) -> str:
    text = data.get("text", "")
    entities = data.get("entities", {})

    all_tco: set[str] = set()
    for m in entities.get("media", []):
        all_tco.add(m.get("url", ""))
    for u in entities.get("urls", []):
        all_tco.add(u.get("url", ""))

    for tco in all_tco:
        if tco:
            text = text.replace(tco, "")

    text = _RT_RE.sub('', text)
    text = _REPLY_RE.sub('', text)
    text = re.sub(r'\s+', ' ', text).strip()
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    return '\n'.join(lines)


def _format_rss_description(entry) -> str:
    import html as _html
    desc = entry.get("description") or ""
    text = _html.unescape(desc)
    text = text.replace('<![CDATA[', '').replace(']]>', '')
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    text = '\n'.join(lines)
    text = _RT_RE.sub('', text)
    text = _REPLY_RE.sub('', text)
    return text.strip()


def _extract_images(entry) -> list[str]:
    desc_html = entry.get("description") or ""
    images: list[str] = []
    for m in _IMG_RE.finditer(desc_html):
        src = m.group(1)
        if src not in images:
            images.append(src)
    return images


def _download_videos(data: dict, tid: str) -> list[str]:
    if not data:
        return []
    variants = data.get("video", {}).get("variants", [])
    mp4s = [v["src"] for v in variants if v.get("type") == "video/mp4"]
    if not mp4s:
        return []
    best = mp4s[len(mp4s) // 2]
    try:
        os.makedirs(VIDEO_DIR, exist_ok=True)
        filename = f"{tid}.mp4"
        filepath = os.path.join(VIDEO_DIR, filename)
        if not os.path.exists(filepath):
            import urllib.request
            urllib.request.urlretrieve(best, filepath)
        return [f"/static/videos/{filename}"]
    except Exception:
        return []
