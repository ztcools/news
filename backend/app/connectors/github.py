"""GitHub 连接器：Release 与 Trending。

Release 是「新模型/新版本发布」最硬的一手信源——比任何媒体报道都早，
而且是结构化的（版本号、时间、变更说明），不存在转述失真。

Trending 没有官方 API，只能解析页面。这是刻意接受的取舍：
它是发现「独立开发者正在造什么」（用户要的 vibe coding / 草根热点）
唯一有效的入口，而 GitHub 的 trending 页面结构十年没变过。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from app.connectors.base import BaseConnector, ConnectorContext
from app.connectors.feed import extract_images
from app.connectors.types import ConnectorBadConfig, ConnectorUnavailable, FetchedItem
from app.core.text import strip_html
from app.models.base import ConnectorKind

_API = "https://api.github.com"
_TRENDING = "https://github.com/trending"


def _api_headers(ctx: ConnectorContext) -> dict[str, str]:
    """匿名 60 次/小时，带 Token 5000 次/小时。

    Token 是可选的：不配也能跑，只是一轮采集里 GitHub 源不宜太多。
    """
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = ctx.secret("github_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


class GithubReleaseConnector(BaseConnector):
    kind = ConnectorKind.GITHUB_RELEASE
    label = "GitHub Release"
    config_example = {"repo": "vllm-project/vllm"}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        repo = self.require(config, "repo", hint="形如 owner/name").strip("/")
        if repo.count("/") != 1 or not all(repo.split("/")):
            raise ConnectorBadConfig(f"repo 应形如 owner/name，当前为 {repo!r}")

        payload = await self.get_json(
            ctx,
            f"{_API}/repos/{repo}/releases",
            headers=_api_headers(ctx),
            params={"per_page": min(ctx.max_items, 30)},
        )
        if not isinstance(payload, list):
            raise ConnectorUnavailable(f"GitHub 返回了非预期结构：{repo}")

        name = repo.split("/")[1]
        items: list[FetchedItem] = []
        for row in payload:
            if not isinstance(row, dict) or row.get("draft"):
                continue
            body = str(row.get("body") or "")
            tag = str(row.get("tag_name") or "")
            title = str(row.get("name") or "").strip() or tag
            items.append(
                FetchedItem(
                    external_id=str(row.get("id") or tag),
                    url=str(row.get("html_url") or f"https://github.com/{repo}/releases"),
                    title=f"{name} {title}".strip(),
                    excerpt=strip_html(body) or None,
                    lang="en",
                    author=str((row.get("author") or {}).get("login") or "") or None,
                    publisher=f"GitHub · {repo}",
                    images=extract_images(body),
                    metrics={
                        "prerelease": bool(row.get("prerelease")),
                        "reactions": int((row.get("reactions") or {}).get("total_count") or 0),
                    },
                    published_at=_time(row.get("published_at") or row.get("created_at")),
                )
            )
            if len(items) >= ctx.max_items:
                break
        return items


class GithubTrendingConnector(BaseConnector):
    kind = ConnectorKind.GITHUB_TRENDING
    label = "GitHub Trending"
    config_example = {"since": "daily", "language": "python", "keywords": ["llm", "agent", "ai"]}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        since = str(config.get("since") or "daily").lower()
        if since not in {"daily", "weekly", "monthly"}:
            since = "daily"
        params: dict[str, Any] = {"since": since}
        language = str(config.get("language") or "").strip()
        if language:
            params["l"] = language
        # trending 噪音大（每天都有大量与 AI 无关的项目），关键词是必要的收窄手段
        keywords = [str(k).lower() for k in (config.get("keywords") or []) if str(k).strip()]

        html = await self.get_text(ctx, _TRENDING, params=params)
        rows = BeautifulSoup(html, "lxml").select("article.Box-row")
        if not rows:
            # 页面改版会走到这里。抛错而不是返回空，否则后台看到的是「今天没热榜」
            raise ConnectorUnavailable("GitHub Trending 页面结构未匹配，可能已改版")

        # 同一天多次抓取必须得到同一批 external_id，否则每小时都会重复入库一遍
        day = datetime.now(UTC)
        items: list[FetchedItem] = []
        for row in rows:
            anchor = row.select_one("h2 a")
            if anchor is None:
                continue
            repo = " ".join(anchor.get_text().split()).replace(" / ", "/")
            desc_el = row.select_one("p")
            desc = " ".join(desc_el.get_text().split()) if desc_el else ""
            haystack = f"{repo} {desc}".lower()
            if keywords and not any(k in haystack for k in keywords):
                continue

            stars_el = row.select_one("span.d-inline-block.float-sm-right")
            gained = "".join(ch for ch in (stars_el.get_text() if stars_el else "") if ch.isdigit())
            lang_el = row.select_one('span[itemprop="programmingLanguage"]')
            items.append(
                FetchedItem(
                    external_id=f"{repo}@{since}-{day:%Y-%m-%d}",
                    url=f"https://github.com/{repo}",
                    title=f"{repo} 登上 GitHub Trending",
                    excerpt=desc or None,
                    lang="en",
                    publisher="GitHub Trending",
                    metrics={
                        "stars_gained": int(gained or 0),
                        "language": lang_el.get_text(strip=True) if lang_el else None,
                    },
                    # trending 是「当天的状态」，没有真正的发布时间，用抓取当天
                    published_at=day,
                )
            )
            if len(items) >= ctx.max_items:
                break
        return items


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return date_parser.parse(str(value))
    except (ValueError, OverflowError, TypeError):
        return None
