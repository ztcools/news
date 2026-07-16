"""Anthropic Research HTML 抓取器 — 解析研究页面获取文章列表和正文。"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from app.models.source import SourceType
from app.sources.base import BaseSource, NormalizedItem
from app.sources.utils import html_to_text

logger = logging.getLogger(__name__)

_ANTHROPIC_BASE = "https://www.anthropic.com"
_RESEARCH_URL = f"{_ANTHROPIC_BASE}/research"
_MAX_ITEMS = 20
# 不需要翻译的标签
_STRIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "iframe", "form", "svg"}


class AnthropicSource(BaseSource):
    type = SourceType.ANTHROPIC_RESEARCH

    async def fetch(self) -> list[NormalizedItem]:
        # 1. 抓取研究页面获取文章链接列表
        resp = await self.client.get(_RESEARCH_URL)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        links: list[str] = []
        for a in soup.select(f'a[href^="/research/"]'):
            href = a.get("href", "")
            if href and href != "/research" and href not in links:
                links.append(href)

        links = links[:_MAX_ITEMS]

        # 2. 逐篇抓取正文
        items: list[NormalizedItem] = []
        for i, path in enumerate(links):
            try:
                item = await self._scrape_article(path, i)
                if item:
                    items.append(item)
            except Exception:
                logger.debug("anthropic 文章抓取失败: %s", path)

        return items

    async def _scrape_article(self, path: str, idx: int) -> NormalizedItem | None:
        url = f"{_ANTHROPIC_BASE}{path}"
        resp = await self.client.get(url)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        # 提取标题
        title_el = soup.select_one("h1")
        title = title_el.get_text(strip=True) if title_el else path.strip("/")

        # 提取正文
        article_el = soup.select_one("article")
        if article_el:
            for tag in article_el(_STRIP_TAGS):
                tag.decompose()
            content = article_el.get_text(separator="\n")
            content = re.sub(r"\n{3,}", "\n\n", content).strip()
        else:
            content = html_to_text(resp.text)

        # 提取时间
        time_el = soup.select_one("time")
        published_at = None
        if time_el and time_el.get("datetime"):
            try:
                published_at = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        # 提取图片
        images: list[str] = []
        if article_el:
            for img in article_el.select("img"):
                src = img.get("src", "")
                if src.startswith("http") and src not in images:
                    images.append(src)

        return NormalizedItem(
            external_id=path,
            title=title,
            url=url,
            content=content,
            author="Anthropic",
            published_at=published_at,
            images=images,
            raw={"source": "anthropic-research"},
        )
