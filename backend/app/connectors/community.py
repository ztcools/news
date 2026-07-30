"""社区源：Hacker News 与 Reddit。

这两个源承担的是官方渠道给不了的东西——**开发者真实的反应**。
一个模型发布后到底好不好用、价格是不是真便宜、有没有踩坑，
官博不会说，HN 和 r/LocalLLaMA 会。这正是「信息差」的一部分。

两者都不需要凭据，是零成本起步方案里最可靠的部分。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.connectors.base import BaseConnector, ConnectorContext
from app.connectors.types import ConnectorUnavailable, FetchedItem
from app.core.text import strip_html, truncate
from app.models.base import ConnectorKind

#: 用 Algolia 检索接口而不是官方 Firebase API：后者要先拉 500 个 id、
#: 再逐个请求详情（500+ 次请求换 30 条数据），前者一次请求就能带上
#: 分数过滤与关键词，对 2C4G 机器差别是量级的。
_HN_SEARCH = "https://hn.algolia.com/api/v1/search"
_HN_SEARCH_RECENT = "https://hn.algolia.com/api/v1/search_by_date"
_HN_ITEM = "https://news.ycombinator.com/item?id="


class HackerNewsConnector(BaseConnector):
    kind = ConnectorKind.HACKERNEWS
    label = "Hacker News"
    config_example = {"query": "LLM OR GPT OR Anthropic", "min_points": 100}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        query = str(config.get("query") or "").strip()
        min_points = int(config.get("min_points") or ctx.number("hn_min_points", 100))
        params: dict[str, Any] = {
            "hitsPerPage": min(ctx.max_items, 50),
            "numericFilters": f"points>={min_points}",
        }
        if query:
            params["query"] = query
            url = _HN_SEARCH_RECENT  # 有关键词时按时间序，才能拿到「新」的讨论
            params["tags"] = "story"
        else:
            url = _HN_SEARCH
            params["tags"] = "front_page"

        payload = await self.get_json(ctx, url, params=params)
        hits = (payload or {}).get("hits")
        if not isinstance(hits, list):
            raise ConnectorUnavailable("Hacker News 返回了非预期结构")

        items: list[FetchedItem] = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            object_id = str(hit.get("objectID") or "")
            title = strip_html(str(hit.get("title") or hit.get("story_title") or ""))
            if not object_id or not title:
                continue
            points = int(hit.get("points") or 0)
            comments = int(hit.get("num_comments") or 0)
            discussion = f"{_HN_ITEM}{object_id}"
            story_url = str(hit.get("url") or "").strip() or discussion
            # Ask HN 这类帖子的正文在 story_text 里，是有价值的一手观点
            body = strip_html(str(hit.get("story_text") or hit.get("comment_text") or ""))
            items.append(
                FetchedItem(
                    external_id=object_id,
                    url=story_url,
                    title=title,
                    excerpt=truncate(body, ctx.excerpt_limit) or None,
                    lang="en",
                    author=str(hit.get("author") or "") or None,
                    publisher="Hacker News",
                    metrics={
                        "points": points,
                        "comments": comments,
                        # 讨论链接单独留着：成稿时「原文 + 社区讨论」是两个不同的引用
                        "discussion_url": discussion,
                    },
                    published_at=_hn_time(hit),
                )
            )
            if len(items) >= ctx.max_items:
                break
        return items


class RedditConnector(BaseConnector):
    kind = ConnectorKind.REDDIT
    label = "Reddit 版块"
    config_example = {"subreddit": "LocalLLaMA", "sort": "top", "min_upvotes": 150}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        subreddit = self.require(config, "subreddit", hint="版块名，不带 r/").strip("/")
        subreddit = subreddit.removeprefix("r/")
        sort = str(config.get("sort") or "top").lower()
        if sort not in {"top", "hot", "new", "rising"}:
            sort = "top"
        floor = int(config.get("min_upvotes") or ctx.number("reddit_min_upvotes", 150))

        params: dict[str, Any] = {"limit": min(ctx.max_items * 2, 100), "raw_json": 1}
        if sort == "top":
            params["t"] = str(config.get("window") or "day")

        payload = await self.get_json(
            ctx,
            f"https://www.reddit.com/r/{subreddit}/{sort}.json",
            params=params,
        )
        children = ((payload or {}).get("data") or {}).get("children")
        if not isinstance(children, list):
            raise ConnectorUnavailable(f"Reddit 返回了非预期结构：r/{subreddit}")

        items: list[FetchedItem] = []
        for child in children:
            post = child.get("data") if isinstance(child, dict) else None
            if not isinstance(post, dict):
                continue
            # 置顶帖基本是版规与月度汇总，不是新闻
            if post.get("stickied") or post.get("over_18"):
                continue
            ups = int(post.get("ups") or post.get("score") or 0)
            if ups < floor:
                continue
            post_id = str(post.get("id") or "")
            title = strip_html(str(post.get("title") or ""))
            if not post_id or not title:
                continue

            permalink = f"https://www.reddit.com{post.get('permalink') or ''}"
            external = str(post.get("url_overridden_by_dest") or "").strip()
            items.append(
                FetchedItem(
                    external_id=post_id,
                    # 自帖用讨论页，链接帖用目标地址——署名要指向真正的内容源
                    url=external or permalink,
                    title=title,
                    excerpt=truncate(
                        strip_html(str(post.get("selftext") or "")), ctx.excerpt_limit
                    ) or None,
                    lang="en",
                    author=str(post.get("author") or "") or None,
                    publisher=f"Reddit · r/{subreddit}",
                    images=_reddit_images(post),
                    metrics={
                        "score": ups,
                        "comments": int(post.get("num_comments") or 0),
                        "upvote_ratio": float(post.get("upvote_ratio") or 0.0),
                        "discussion_url": permalink,
                    },
                    published_at=_epoch(post.get("created_utc")),
                )
            )
            if len(items) >= ctx.max_items:
                break
        return items


def _reddit_images(post: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    preview = (post.get("preview") or {}).get("images") or []
    for image in preview:
        if isinstance(image, dict):
            urls.append(str((image.get("source") or {}).get("url") or ""))
    for media in (post.get("media_metadata") or {}).values():
        if isinstance(media, dict):
            urls.append(str((media.get("s") or {}).get("u") or ""))
    direct = str(post.get("url_overridden_by_dest") or "")
    if direct.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
        urls.append(direct)
    return [u for u in urls if u.startswith("http")]


def _hn_time(hit: dict[str, Any]) -> datetime | None:
    stamp = hit.get("created_at_i")
    if stamp:
        return _epoch(stamp)
    raw = hit.get("created_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def _epoch(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
