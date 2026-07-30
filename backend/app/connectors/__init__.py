"""采集层：把各家上游的形状统一成 `FetchedItem`。

    from app.connectors import build_context, get_connector

    ctx = await build_context()
    conn = get_connector(source.connector)
    items = await conn.fetch(source.config, ctx.with_limit(source.max_items_per_fetch))

新增一种源 = 写一个 `BaseConnector` 子类 + 在 `CONNECTORS` 里登记一行，
其余（重试、超时、UA、错误归类、片段截断、指纹）全部由基类与 `types` 提供。

所有连接器共同遵守的两条硬约束：

1. **只留片段，不留全文**。`FetchedItem.excerpt` 在 `to_raw_values()` 里按
   后台配置截断，图片只存 URL，从不下载。RawItem 永不对外展示。
2. **失败要抛错，不要返回空列表**。空列表意味着「上游确实没有新内容」，
   与「抓取失败了」必须可区分，否则后台的源健康度永远是绿的。
"""

from __future__ import annotations

from app.connectors.base import (
    BaseConnector,
    ConnectorContext,
    build_context,
    close_http_client,
    get_http_client,
)
from app.connectors.community import HackerNewsConnector, RedditConnector
from app.connectors.github import GithubReleaseConnector, GithubTrendingConnector
from app.connectors.rss import RssConnector
from app.connectors.types import (
    ConnectorBadConfig,
    ConnectorError,
    ConnectorForbidden,
    ConnectorNotConfigured,
    ConnectorRateLimited,
    ConnectorUnavailable,
    FetchedItem,
)
from app.connectors.web_search import WebSearchConnector
from app.connectors.x import XSearchConnector, XTimelineConnector

#: kind → 单例实例。连接器本身无状态（状态都在 ConnectorContext 里），
#: 因此可以安全共享，不必每次采集都新建。
CONNECTORS: dict[str, BaseConnector] = {
    conn.kind: conn
    for conn in (
        XTimelineConnector(),
        XSearchConnector(),
        RssConnector(),
        GithubReleaseConnector(),
        GithubTrendingConnector(),
        HackerNewsConnector(),
        RedditConnector(),
        WebSearchConnector(),
    )
}


def get_connector(kind: str) -> BaseConnector:
    """按类型取连接器。未知类型抛 `ConnectorNotConfigured`——

    这种情况只会来自「数据库里存了一个已被删掉的 connector 类型」，
    属于要人处理的配置问题，所以是不可重试错误。
    """
    conn = CONNECTORS.get(kind)
    if conn is None:
        raise ConnectorNotConfigured(
            f"未知的采集器类型：{kind}（可用：{', '.join(sorted(CONNECTORS))}）"
        )
    return conn


def describe_connectors() -> list[dict[str, object]]:
    """后台「新增数据源」表单的选项与示例配置，避免前端硬编码。"""
    return [
        {"kind": conn.kind, "label": conn.label, "config_example": conn.config_example}
        for conn in CONNECTORS.values()
    ]


__all__ = [
    "CONNECTORS",
    "BaseConnector",
    "ConnectorBadConfig",
    "ConnectorContext",
    "ConnectorError",
    "ConnectorForbidden",
    "ConnectorNotConfigured",
    "ConnectorRateLimited",
    "ConnectorUnavailable",
    "FetchedItem",
    "build_context",
    "close_http_client",
    "describe_connectors",
    "get_connector",
    "get_http_client",
]
