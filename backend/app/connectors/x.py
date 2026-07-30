"""X（Twitter）连接器——本站的第一信息源。

X 是唯一一个「同一份数据有四条完全不同的取数路径」的源，所以这里做成了
可插拔后端 + 依次降级，而不是绑死官方 API：

    official  官方 API v2          需 Bearer Token，配额贵但字段最全（含互动数）
    relay     第三方中转 API        需 Key，价格低，字段形态各家不同
    rsshub    RSSHub 实例          无需凭据，自建后最稳
    nitter    Nitter 公共实例      无需凭据，存活率不稳定，兜底用

顺序在后台可配（`x_backend_order`）。**没有任何一个凭据也能跑**——
这正是用户「暂时没有 Key，先把接口预留好」这条约束的落地方式：
不是写个空实现等以后填，而是让零凭据路径真的能取到数据，
等有了 Key 再把 official 排到第一位，代码一行不用改。

四条腿依次尝试，第一条成功即返回；全失败才向上抛错，
错误消息里带上每条腿的失败原因，后台一眼能看出该修哪个。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from dateutil import parser as date_parser

from app.connectors.base import BaseConnector, ConnectorContext
from app.connectors.feed import entry_to_item, parse_feed
from app.connectors.types import (
    ConnectorError,
    ConnectorNotConfigured,
    ConnectorUnavailable,
    FetchedItem,
)
from app.core.cache import TTL_STATIC, cache_get, cache_set
from app.models.base import ConnectorKind

logger = logging.getLogger(__name__)

_API_BASE = "https://api.x.com/2"
#: 官方 API 的 max_results 合法区间是 5-100，越界直接 400
_OFFICIAL_MIN, _OFFICIAL_MAX = 5, 100
#: 账号名 → 数字 ID 的映射基本不变，缓存一天可省掉一半的官方 API 调用
_UID_TTL = TTL_STATIC * 24

#: 第三方中转 API 的字段别名。各家命名五花八门，与其为每家写一个适配类，
#: 不如穷举别名——新增一家厂商通常只需要往这些元组里加一个名字。
_ID_KEYS = ("id", "id_str", "tweet_id", "rest_id", "conversation_id")
_TEXT_KEYS = ("text", "full_text", "content", "body", "tweet_text")
_TIME_KEYS = ("createdAt", "created_at", "created", "date", "time", "published_at")
_URL_KEYS = ("url", "tweet_url", "twitterUrl", "permalink", "link")
_LIKE_KEYS = ("likeCount", "favorite_count", "favoriteCount", "likes", "like_count")
_REPOST_KEYS = ("retweetCount", "retweet_count", "reposts", "repost_count", "retweets")
_REPLY_KEYS = ("replyCount", "reply_count", "replies")
_VIEW_KEYS = ("viewCount", "view_count", "views", "impression_count")
#: 中转 API 常把推文数组藏在这些键下面
_LIST_KEYS = (
    "tweets", "data", "results", "items", "timeline", "list", "statuses", "entries",
)
#: 探测数组时允许下钻的层数。真实的中转响应能套到
#: `result.timeline.instructions.entries` 这么深，给少了就找不到。
_PROBE_DEPTH = 5


class _XBase(BaseConnector):
    """X 系连接器的公共部分：后端链、降级、互动量过滤。"""

    async def _run_backends(
        self,
        ctx: ConnectorContext,
        *,
        target: str,
        mode: str,
    ) -> list[FetchedItem]:
        order = ctx.items("x_backend_order") or ["official", "relay", "rsshub", "nitter"]
        problems: list[str] = []

        for name in order:
            backend = _BACKENDS.get(name)
            if backend is None:
                problems.append(f"{name}：未知后端")
                continue
            if not backend.ready(ctx):
                problems.append(f"{name}：未配置")
                continue
            try:
                items = await backend.run(self, ctx, target=target, mode=mode)
            except ConnectorError as exc:
                # 一条腿失败不是终态：记下原因，换下一条。X 的公共实例
                # 挂掉是常态，正因如此才有这条链。
                logger.info("X 后端 %s 失败（%s），尝试下一个：%s", name, target, exc.message)
                problems.append(f"{name}：{exc.message}")
                continue
            if not items:
                problems.append(f"{name}：无内容")
                continue
            for item in items:
                item.via = name
            return self._filter(items, ctx)

        raise ConnectorNotConfigured(
            f"X 取数失败（{mode}: {target}），所有后端均不可用 —— " + "；".join(problems[:4])
        )

    @staticmethod
    def _filter(items: list[FetchedItem], ctx: ConnectorContext) -> list[FetchedItem]:
        """按互动量过滤。

        没有互动数的条目一律放行：RSSHub / Nitter 拿不到点赞数，
        若把「未知」当作「零」，无凭据路径就会把所有内容过滤光。
        """
        floor = ctx.number("x_min_engagement", 20)
        if floor <= 0:
            return items
        kept = []
        for item in items:
            known = any(k in item.metrics for k in ("likes", "reposts", "replies"))
            if not known or item.engagement >= floor:
                kept.append(item)
        return kept


class XTimelineConnector(_XBase):
    kind = ConnectorKind.X_TIMELINE
    label = "X 账号时间线"
    config_example = {"handle": "OpenAI"}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        handle = self.require(config, "handle", hint="账号名，不带 @").lstrip("@")
        return await self._run_backends(ctx, target=handle, mode="timeline")


class XSearchConnector(_XBase):
    kind = ConnectorKind.X_SEARCH
    label = "X 关键词搜索"
    config_example = {"query": "GPT-5 OR Claude OR Gemini -is:retweet lang:en"}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        query = self.require(config, "query", hint="X 搜索语法，例如 \"GPT-5 -is:retweet\"")
        return await self._run_backends(ctx, target=query, mode="search")


# ==================================================================== 后端
class _Backend:
    name = ""

    def ready(self, ctx: ConnectorContext) -> bool:
        raise NotImplementedError

    async def run(
        self, conn: BaseConnector, ctx: ConnectorContext, *, target: str, mode: str
    ) -> list[FetchedItem]:
        raise NotImplementedError


class _OfficialBackend(_Backend):
    """官方 API v2。字段最全——只有这条腿能拿到准确的互动数与媒体 URL。"""

    name = "official"

    def ready(self, ctx: ConnectorContext) -> bool:
        return bool(ctx.secret("x_bearer_token"))

    async def run(self, conn, ctx, *, target: str, mode: str) -> list[FetchedItem]:
        headers = {"Authorization": f"Bearer {ctx.secret('x_bearer_token')}"}
        limit = max(_OFFICIAL_MIN, min(ctx.max_items, _OFFICIAL_MAX))
        fields = {
            "tweet.fields": "created_at,public_metrics,lang,entities,referenced_tweets",
            "expansions": "attachments.media_keys,author_id",
            "media.fields": "url,preview_image_url,type",
            "user.fields": "name,username",
            "max_results": limit,
        }

        if mode == "search":
            # 转推没有信息增量，默认排除；配置里已经写了就不重复追加
            query = target if "is:retweet" in target else f"{target} -is:retweet"
            payload = await conn.get_json(
                ctx,
                f"{_API_BASE}/tweets/search/recent",
                headers=headers,
                params={**fields, "query": query},
            )
        else:
            user_id = await self._resolve_user_id(conn, ctx, target, headers)
            payload = await conn.get_json(
                ctx,
                f"{_API_BASE}/users/{user_id}/tweets",
                headers=headers,
                params={**fields, "exclude": "replies,retweets"},
            )

        return _parse_official(payload, default_handle=target if mode == "timeline" else None)

    @staticmethod
    async def _resolve_user_id(
        conn, ctx: ConnectorContext, handle: str, headers: dict[str, str]
    ) -> str:
        """账号名 → 数字 ID，带缓存。

        官方 API 的 /users/by/username 也占配额，而这个映射几乎永不变化，
        缓存一天可以把时间线采集的调用数直接砍半。
        """
        key = f"x:uid:{handle.lower()}"
        cached = await cache_get(key)
        if isinstance(cached, str) and cached:
            return cached
        payload = await conn.get_json(
            ctx, f"{_API_BASE}/users/by/username/{quote(handle)}", headers=headers
        )
        user_id = str(((payload or {}).get("data") or {}).get("id") or "")
        if not user_id:
            raise ConnectorUnavailable(f"官方 API 未返回账号 {handle} 的 ID")
        await cache_set(key, user_id, _UID_TTL)
        return user_id


class _RelayBackend(_Backend):
    """第三方中转 API。

    不为每家厂商写适配类，而是用别名表容忍字段差异（见 `_ID_KEYS` 等）：
    这类服务生命周期短、接口经常变，穷举别名的维护成本远低于维护 N 个类。
    """

    name = "relay"

    def ready(self, ctx: ConnectorContext) -> bool:
        return bool(ctx.text("x_relay_base_url"))

    async def run(self, conn, ctx, *, target: str, mode: str) -> list[FetchedItem]:
        base = ctx.text("x_relay_base_url").rstrip("/")
        template = ctx.text(
            "x_relay_timeline_path" if mode == "timeline" else "x_relay_search_path"
        )
        if not template:
            raise ConnectorNotConfigured("中转 API 未配置对应路径")
        path = template.replace("{handle}", quote(target)).replace("{query}", quote(target))
        if not path.startswith("/"):
            path = "/" + path

        key = ctx.secret("x_relay_api_key")
        style = ctx.text("x_relay_auth_style", "x-api-key").lower()
        headers: dict[str, str] = {}
        url = f"{base}{path}"
        if key:
            if style == "bearer":
                headers["Authorization"] = f"Bearer {key}"
            elif style == "query":
                url += ("&" if "?" in url else "?") + f"apiKey={quote(key)}"
            else:
                headers["X-API-Key"] = key

        payload = await conn.get_json(ctx, url, headers=headers)
        rows = _find_tweet_list(payload)
        if not rows:
            raise ConnectorUnavailable("中转 API 返回结构中未找到推文数组")
        items = [
            item
            for row in rows[: ctx.max_items]
            if (item := _parse_relay(row, default_handle=target if mode == "timeline" else None))
        ]
        return items


class _RsshubBackend(_Backend):
    """RSSHub：把 X 包装成 RSS。自建实例是长期最稳的无凭据方案。"""

    name = "rsshub"

    def ready(self, ctx: ConnectorContext) -> bool:
        return bool(ctx.text("x_rsshub_base_url"))

    async def run(self, conn, ctx, *, target: str, mode: str) -> list[FetchedItem]:
        base = ctx.text("x_rsshub_base_url").rstrip("/")
        if mode == "search":
            path = f"/twitter/keyword/{quote(target, safe='')}"
        else:
            template = ctx.text("x_rsshub_route_template", "/twitter/user/{handle}")
            path = template.replace("{handle}", quote(target))
        return await _fetch_feed_backend(
            conn, ctx, f"{base}{path}", handle=target if mode == "timeline" else None
        )


class _NitterBackend(_Backend):
    """Nitter 公共实例。存活率不稳定，因此逐个尝试整份列表。"""

    name = "nitter"

    def ready(self, ctx: ConnectorContext) -> bool:
        return bool(ctx.items("x_nitter_instances"))

    async def run(self, conn, ctx, *, target: str, mode: str) -> list[FetchedItem]:
        problems: list[str] = []
        for instance in ctx.items("x_nitter_instances"):
            base = instance.rstrip("/")
            if mode == "search":
                url = f"{base}/search/rss?f=tweets&q={quote(target, safe='')}"
            else:
                url = f"{base}/{quote(target)}/rss"
            try:
                items = await _fetch_feed_backend(
                    conn, ctx, url, handle=target if mode == "timeline" else None
                )
            except ConnectorError as exc:
                problems.append(f"{base}：{exc.message}")
                continue
            if items:
                return items
            problems.append(f"{base}：无内容")
        raise ConnectorUnavailable("所有 Nitter 实例均不可用 —— " + "；".join(problems[:3]))


_BACKENDS: dict[str, _Backend] = {
    b.name: b for b in (_OfficialBackend(), _RelayBackend(), _RsshubBackend(), _NitterBackend())
}


# ==================================================================== 解析
async def _fetch_feed_backend(
    conn: BaseConnector, ctx: ConnectorContext, url: str, *, handle: str | None
) -> list[FetchedItem]:
    """RSSHub / Nitter 共用：取 RSS 再转条目。"""
    raw = await conn.get_bytes(ctx, url)
    feed_meta, entries = await parse_feed(raw, source_url=url)
    items: list[FetchedItem] = []
    for entry in entries[: ctx.max_items]:
        item = entry_to_item(
            entry, feed_meta=feed_meta, publisher="X", default_handle=handle
        )
        if item is None:
            continue
        # 这两条腿的链接指向镜像站，要还原成 x.com 才能对外署名与跳转
        item.url = _to_canonical_x_url(item.url)
        items.append(item)
    return items


def _parse_official(payload: Any, *, default_handle: str | None) -> list[FetchedItem]:
    data = (payload or {}).get("data") or []
    if not isinstance(data, list):
        return []
    includes = (payload or {}).get("includes") or {}
    media_by_key = {
        str(m.get("media_key")): m
        for m in includes.get("media") or []
        if isinstance(m, dict) and m.get("media_key")
    }
    users_by_id = {
        str(u.get("id")): u
        for u in includes.get("users") or []
        if isinstance(u, dict) and u.get("id")
    }

    items: list[FetchedItem] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        tweet_id = str(row.get("id") or "")
        if not tweet_id:
            continue
        user = users_by_id.get(str(row.get("author_id") or ""), {})
        handle = str(user.get("username") or default_handle or "")
        metrics = row.get("public_metrics") or {}
        images = [
            url
            for key in (row.get("attachments") or {}).get("media_keys") or []
            if (media := media_by_key.get(str(key)))
            and (url := str(media.get("url") or media.get("preview_image_url") or ""))
        ]
        text = str(row.get("text") or "")
        items.append(
            FetchedItem(
                external_id=tweet_id,
                url=f"https://x.com/{handle or 'i'}/status/{tweet_id}",
                title=_tweet_title(text),
                excerpt=text,
                lang=str(row.get("lang") or "") or None,
                author=str(user.get("name") or "") or None,
                author_handle=handle or None,
                publisher="X",
                images=images,
                metrics={
                    "likes": int(metrics.get("like_count") or 0),
                    "reposts": int(metrics.get("retweet_count") or 0),
                    "replies": int(metrics.get("reply_count") or 0),
                    "quotes": int(metrics.get("quote_count") or 0),
                    "views": int(metrics.get("impression_count") or 0),
                },
                published_at=_parse_time(row.get("created_at")),
            )
        )
    return items


def _parse_relay(row: Any, *, default_handle: str | None) -> FetchedItem | None:
    if not isinstance(row, dict):
        return None
    # 有些中转把推文再包一层
    inner = row.get("tweet") if isinstance(row.get("tweet"), dict) else row
    tweet_id = _pick(inner, _ID_KEYS)
    text = _pick(inner, _TEXT_KEYS)
    if not tweet_id or not text:
        return None

    author = inner.get("author") or inner.get("user") or {}
    if not isinstance(author, dict):
        author = {}
    handle = str(
        author.get("userName") or author.get("screen_name") or author.get("username")
        or inner.get("screen_name") or default_handle or ""
    ).lstrip("@")

    url = _pick(inner, _URL_KEYS) or f"https://x.com/{handle or 'i'}/status/{tweet_id}"
    metrics = {
        "likes": _pick_int(inner, _LIKE_KEYS),
        "reposts": _pick_int(inner, _REPOST_KEYS),
        "replies": _pick_int(inner, _REPLY_KEYS),
        "views": _pick_int(inner, _VIEW_KEYS),
    }
    return FetchedItem(
        external_id=str(tweet_id),
        url=_to_canonical_x_url(str(url)),
        title=_tweet_title(str(text)),
        excerpt=str(text),
        lang=str(inner.get("lang") or "") or None,
        author=str(author.get("name") or "") or None,
        author_handle=handle or None,
        publisher="X",
        images=_relay_images(inner),
        metrics=metrics,
        published_at=_parse_time(_pick(inner, _TIME_KEYS)),
    )


def _relay_images(row: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for key in ("media", "photos", "images", "extendedEntities", "entities"):
        block = row.get(key)
        if isinstance(block, dict):
            block = block.get("media") or block.get("photos") or []
        if not isinstance(block, list):
            continue
        for media in block:
            if isinstance(media, str):
                urls.append(media)
            elif isinstance(media, dict):
                urls.append(
                    str(
                        media.get("media_url_https")
                        or media.get("url")
                        or media.get("media_url")
                        or ""
                    )
                )
    return [u for u in urls if u.startswith("http")]


def _find_tweet_list(payload: Any, depth: int = 0) -> list[Any]:
    """在未知形状的响应里找出推文数组。

    中转厂商的包装层级各不相同（`{data:{tweets:[...]}}`、`{results:[...]}`、
    直接一个数组……）。宁可花几十行做一次广度有限的探测，也不要为每家
    厂商写一个响应模型——那才是真正的维护负担。
    """
    if depth > _PROBE_DEPTH or payload is None:
        return []
    if isinstance(payload, list):
        return payload if _looks_like_tweets(payload) else []
    if not isinstance(payload, dict):
        return []
    for key in _LIST_KEYS:
        value = payload.get(key)
        if isinstance(value, list) and _looks_like_tweets(value):
            return value
        if isinstance(value, dict):
            nested = _find_tweet_list(value, depth + 1)
            if nested:
                return nested
    for value in payload.values():
        if isinstance(value, dict | list):
            nested = _find_tweet_list(value, depth + 1)
            if nested:
                return nested
    return []


def _looks_like_tweets(rows: list[Any]) -> bool:
    """这个数组里装的是推文吗？

    不做这层校验，盲目探测会抓到别的数组（用户列表、媒体列表、光标标记），
    然后解析出一批空条目——比直接失败更难排查。判据是「至少有一个元素
    同时具备 ID 与正文」，这是推文的最小特征。
    """
    for row in rows:
        if not isinstance(row, dict):
            continue
        inner = row.get("tweet") if isinstance(row.get("tweet"), dict) else row
        if _pick(inner, _ID_KEYS) and _pick(inner, _TEXT_KEYS):
            return True
    return False


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", []):
            return value
    return None


def _pick_int(row: dict[str, Any], keys: tuple[str, ...]) -> int:
    value = _pick(row, keys)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _tweet_title(text: str) -> str:
    """推文没有标题，取首句当标题。

    截到 160 字符：既够聚类时判断「是不是同一件事」，又不会让后台列表
    被一条长推文撑满。完整文本仍在 excerpt 里。
    """
    first = text.strip().split("\n", 1)[0].strip()
    return (first or text.strip())[:160]


def _to_canonical_x_url(url: str) -> str:
    """镜像站链接 → x.com 正式链接。

    署名必须指向真实出处：Nitter/RSSHub 的地址随实例存亡而失效，
    存进 story_sources 后读者点开就是 404。
    """
    if not url:
        return url
    for marker in ("/status/", "/statuses/"):
        if marker in url:
            tail = url.split(marker, 1)[1].split("#", 1)[0].split("?", 1)[0]
            head = url.split(marker, 1)[0]
            handle = head.rstrip("/").rsplit("/", 1)[-1]
            if tail.isdigit() and handle:
                return f"https://x.com/{handle}/status/{tail}"
    return url


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, int | float):
        # 中转 API 常给毫秒级时间戳
        seconds = value / 1000 if value > 1e11 else value
        try:
            return datetime.fromtimestamp(seconds, tz=UTC)
        except (ValueError, OSError, OverflowError):
            return None
    try:
        return date_parser.parse(str(value))
    except (ValueError, OverflowError, TypeError):
        return None
