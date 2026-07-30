"""连接器基类：共享的 HTTP 客户端、配置快照与错误映射。

每个连接器只需实现 `fetch()`，把上游的形状翻译成 `FetchedItem`。
凡是「所有源都要做一遍」的事——超时、UA、重定向、429 识别、
JSON/文本解码、错误归类——都在这里做完，连接器里不再出现 try/except httpx。
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.connectors.types import (
    ConnectorBadConfig,
    ConnectorError,
    ConnectorForbidden,
    ConnectorRateLimited,
    ConnectorUnavailable,
    FetchedItem,
)
from app.core.crypto import decrypt_secret
from app.services import settings as settings_service

logger = logging.getLogger(__name__)

#: 全站抓取并发上限。连接器多是 IO 等待，但解析 HTML/RSS 是实打实的 CPU，
#: 2 核机器上放开并发只会让解析互相抢核，反而拖长总时长。
_MAX_CONNECTIONS = 12
#: 单个请求的重试次数。只对超时/5xx/429 生效，且刻意很少——
#: 采集是周期任务，这轮拿不到下轮还有机会，没必要在这里死磕。
_RETRIES = 1
_RETRY_BACKOFF = 1.5
_ERROR_SNIPPET = 300


# ------------------------------------------------------------------ 共享客户端
_client: httpx.AsyncClient | None = None
_client_lock = asyncio.Lock()


async def get_http_client() -> httpx.AsyncClient:
    """进程级共享客户端。

    `trust_env=False`：宿主机上的 http_proxy 不应该悄悄改变采集出口——
    要走代理就在后台显式配置，避免「本地能抓线上抓不到」这类幽灵问题。
    """
    global _client
    if _client is None:
        async with _client_lock:
            if _client is None:
                _client = httpx.AsyncClient(
                    http2=True,
                    follow_redirects=True,
                    trust_env=False,
                    limits=httpx.Limits(
                        max_connections=_MAX_CONNECTIONS,
                        max_keepalive_connections=_MAX_CONNECTIONS // 2,
                    ),
                    timeout=httpx.Timeout(20.0, connect=10.0),
                )
    return _client


async def close_http_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


# ------------------------------------------------------------------ 上下文
@dataclass(slots=True)
class ConnectorContext:
    """一轮采集共享的配置快照。

    刻意做成快照而不是「每次 await get_setting()」：一轮采集要跑几十个源，
    配置读一次就够，而且能保证同一轮里所有连接器看到的阈值是一致的
    （否则运营在采集途中改了上限，会得到一半新一半旧的诡异结果）。
    """

    client: httpx.AsyncClient
    #: settings 表原始值快照，secret 仍是密文
    values: dict[str, Any] = field(default_factory=dict)
    max_items: int = 30
    timeout: float = 20.0
    excerpt_limit: int = 1200
    #: 早于此时间的条目直接丢弃；None 表示不限
    cutoff: datetime | None = None
    user_agent: str = "FrontierBot/1.0"

    # -------- 取值助手：连接器读配置只走这几个方法，不直接碰 values --------
    def raw(self, key: str, default: Any = None) -> Any:
        value = self.values.get(key)
        if value is None or value == "":
            spec = settings_service.SPECS.get(key)
            return default if default is not None else (spec.default if spec else None)
        return value

    def text(self, key: str, default: str = "") -> str:
        value = self.raw(key, default)
        return str(value).strip() if value is not None else default

    def number(self, key: str, default: int = 0) -> int:
        try:
            return int(float(self.raw(key, default)))
        except (TypeError, ValueError):
            return default

    def real(self, key: str, default: float = 0.0) -> float:
        """小数配置项。

        必须与 `number()` 分开：originality_max_overlap 这类阈值本身就是
        0-1 的小数，走 `number()` 会被 int() 截成 0，等于把原创度红线
        彻底关掉——而且是静默关掉，最危险的那种失效方式。
        """
        try:
            return float(self.raw(key, default))
        except (TypeError, ValueError):
            return default

    def flag(self, key: str, default: bool = False) -> bool:
        value = self.raw(key, default)
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    def items(self, key: str) -> list[str]:
        value = self.raw(key, [])
        if isinstance(value, str):
            return [p.strip() for p in value.split(",") if p.strip()]
        return [str(v).strip() for v in (value or []) if str(v).strip()]

    def secret(self, key: str) -> str:
        """解密后的凭据。只在发起请求的那一刻取，不驻留在快照里。"""
        raw = self.values.get(key)
        return (decrypt_secret(str(raw)) if raw else "") or ""

    def with_limit(self, max_items: int) -> ConnectorContext:
        """派生出「同配置、不同条数上限」的上下文。

        每个 Source 有自己的 `max_items_per_fetch`，但没必要为此重读一遍配置；
        共享同一个 `values` 字典即可（只读，不会被写坏）。
        """
        return replace(self, max_items=max(1, max_items))

    def is_fresh(self, moment: datetime | None) -> bool:
        """时间窗过滤。没有时间的条目一律放行——RSS 里缺 pubDate 很常见，
        因为解析不到时间就丢弃会误杀大量官方博客。"""
        if self.cutoff is None or moment is None:
            return True
        return moment >= self.cutoff


async def build_context(*, max_items: int | None = None) -> ConnectorContext:
    """从数据库读一次配置，组装本轮采集的上下文。"""
    values = await settings_service.load_all()
    ctx = ConnectorContext(
        client=await get_http_client(),
        values=values,
    )
    # 条数上限以 Source 自己的 max_items_per_fetch 为准，这里只给一个兜底值
    ctx.max_items = max_items or 30
    ctx.timeout = float(ctx.number("collect_http_timeout", 20))
    ctx.excerpt_limit = ctx.number("collect_excerpt_limit", 1200)
    ctx.user_agent = ctx.text("collect_user_agent", "FrontierBot/1.0")
    hours = ctx.number("collect_lookback_hours", 48)
    ctx.cutoff = datetime.now(UTC) - timedelta(hours=hours) if hours > 0 else None
    return ctx


# ------------------------------------------------------------------ 基类
class BaseConnector(ABC):
    """所有采集器的基类。

    实现约定：
      - `fetch()` 返回的条目**不必**去重、不必截断、不必排序，上层负责；
      - 拿不到数据要抛 `ConnectorError` 的子类，不要静默返回空列表——
        空列表的语义是「上游确实没有新内容」，与「抓失败了」必须可区分，
        否则源健康度就永远是绿的。
    """

    #: 对应 ConnectorKind 里的取值
    kind: str = ""
    #: 后台「新增数据源」表单的中文说明与示例配置
    label: str = ""
    config_example: dict[str, Any] = {}

    @abstractmethod
    async def fetch(
        self, config: dict[str, Any], ctx: ConnectorContext
    ) -> list[FetchedItem]:  # pragma: no cover - 抽象方法
        ...

    # ---------------------------------------------------------- 配置读取
    @staticmethod
    def require(config: dict[str, Any], key: str, *, hint: str = "") -> str:
        value = str(config.get(key) or "").strip()
        if not value:
            raise ConnectorBadConfig(f"数据源配置缺少 {key}{'：' + hint if hint else ''}")
        return value

    # ---------------------------------------------------------- HTTP
    async def request(
        self,
        ctx: ConnectorContext,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        accept: str = "application/json",
    ) -> httpx.Response:
        """带重试与错误归类的 GET。

        重试只处理「等一下可能就好了」的错误；404/401 之类立刻放弃，
        因为那说明配置或凭据错了，重试纯属浪费上游配额。
        """
        merged = {
            "User-Agent": ctx.user_agent,
            "Accept": accept,
            "Accept-Language": "en,zh-CN;q=0.8",
            **(headers or {}),
        }
        last: ConnectorError | None = None
        for attempt in range(_RETRIES + 1):
            try:
                resp = await ctx.client.get(
                    url, headers=merged, params=params, timeout=ctx.timeout
                )
            except httpx.TimeoutException:
                last = ConnectorUnavailable(f"请求超时（{ctx.timeout}s）：{url}")
            except httpx.HTTPError as exc:
                last = ConnectorUnavailable(f"请求失败：{exc}")
            else:
                if resp.status_code < 400:
                    return resp
                error = self._map_status(resp, url)
                if not error.retryable or attempt >= _RETRIES:
                    raise error
                last = error

            if attempt < _RETRIES:
                delay = (last.retry_after if last and last.retry_after else _RETRY_BACKOFF)
                await asyncio.sleep(min(delay, 10.0))

        raise last or ConnectorUnavailable(f"请求失败：{url}")

    async def get_json(
        self,
        ctx: ConnectorContext,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        resp = await self.request(ctx, url, headers=headers, params=params)
        try:
            return resp.json()
        except ValueError as exc:
            # 200 但不是 JSON：公共镜像站被套 Cloudflare 验证页时的典型表现
            raise ConnectorUnavailable(
                f"上游返回非 JSON 响应：{resp.text[:_ERROR_SNIPPET]}"
            ) from exc

    async def get_bytes(
        self,
        ctx: ConnectorContext,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        accept: str = "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
    ) -> bytes:
        resp = await self.request(ctx, url, headers=headers, params=params, accept=accept)
        return resp.content

    async def get_text(
        self,
        ctx: ConnectorContext,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        accept: str = "text/html,application/xhtml+xml",
    ) -> str:
        resp = await self.request(ctx, url, headers=headers, params=params, accept=accept)
        return resp.text

    # ---------------------------------------------------------- 错误映射
    @staticmethod
    def _map_status(resp: httpx.Response, url: str) -> ConnectorError:
        code = resp.status_code
        snippet = resp.text[:_ERROR_SNIPPET].replace("\n", " ").strip()
        if code == 429:
            return ConnectorRateLimited(
                f"上游限流（429）：{url}", retry_after=_retry_after(resp)
            )
        if code in (401, 403):
            return ConnectorForbidden(
                f"上游拒绝访问（{code}）：{url} —— 检查凭据或换一个实例。{snippet}"
            )
        if code == 404:
            return ConnectorBadConfig(f"上游资源不存在（404）：{url} —— 检查配置里的地址/账号名")
        if code >= 500:
            return ConnectorUnavailable(
                f"上游服务异常（{code}）：{url}", retry_after=_retry_after(resp)
            )
        return ConnectorUnavailable(f"上游返回 {code}：{url} {snippet}")


def _retry_after(resp: httpx.Response) -> float | None:
    """只认秒数形式的 Retry-After。

    HTTP-date 形式故意不支持：解析它要处理时钟偏移，而这里的退避上限
    只有 10 秒，精确到秒毫无意义。
    """
    raw = resp.headers.get("retry-after") or resp.headers.get("x-ratelimit-reset-after")
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        return None
