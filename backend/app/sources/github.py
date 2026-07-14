"""GitHub 数据源 fetcher：优先使用官方 REST API（非爬虫）。

- GITHUB_RELEASE：抓取仓库的 Release（版本发布，最具事件性）。
- GITHUB_REPO：抓取仓库最新提交/元信息（预留，可后续扩展）。

config 结构：{"owner": "anthropics", "repo": "claude-code"}
"""
from __future__ import annotations

from datetime import datetime

from dateutil import parser as dtparser

from app.core.config import settings
from app.models.source import SourceType
from app.sources.base import BaseSource, NormalizedItem

_API_BASE = "https://api.github.com"


def _headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return dtparser.isoparse(value)
    except (ValueError, TypeError):
        return None


class GitHubReleaseSource(BaseSource):
    type = SourceType.GITHUB_RELEASE

    async def fetch(self) -> list[NormalizedItem]:
        owner = self.source.config.get("owner")
        repo = self.source.config.get("repo")
        if not owner or not repo:
            return []

        url = f"{_API_BASE}/repos/{owner}/{repo}/releases"
        resp = await self.client.get(
            url, headers=_headers(), params={"per_page": 20}
        )
        resp.raise_for_status()
        releases = resp.json()

        items: list[NormalizedItem] = []
        for rel in releases:
            if rel.get("draft"):
                continue
            tag = rel.get("tag_name") or ""
            name = rel.get("name") or tag
            body = rel.get("body") or ""
            title = f"{repo} {name}".strip()

            items.append(
                NormalizedItem(
                    external_id=str(rel.get("id")),
                    title=title,
                    url=rel.get("html_url") or "",
                    summary=(body[:500] or None),
                    content=body or None,
                    author=(rel.get("author") or {}).get("login"),
                    published_at=_parse_dt(rel.get("published_at") or rel.get("created_at")),
                    raw={
                        "tag_name": tag,
                        "prerelease": rel.get("prerelease"),
                        "owner": owner,
                        "repo": repo,
                    },
                )
            )
        return items
