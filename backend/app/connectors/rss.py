"""RSS / Atom 连接器——官方博客、Release Notes、科技媒体。

这是覆盖面最广也最稳的一类源：OpenAI、Anthropic、Google DeepMind、Meta AI
都有官方 feed，且「官方博客」天然是 tier=1 的第一信源。
"""

from __future__ import annotations

from typing import Any

from app.connectors.base import BaseConnector, ConnectorContext
from app.connectors.feed import entry_to_item, parse_feed
from app.connectors.types import FetchedItem
from app.models.base import ConnectorKind


class RssConnector(BaseConnector):
    kind = ConnectorKind.RSS
    label = "RSS / Atom 订阅"
    config_example = {"url": "https://openai.com/blog/rss.xml"}

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        url = self.require(config, "url", hint="例如 https://openai.com/blog/rss.xml")
        publisher = str(config.get("publisher") or "").strip() or None

        raw = await self.get_bytes(ctx, url)
        feed_meta, entries = await parse_feed(raw, source_url=url)

        items: list[FetchedItem] = []
        for entry in entries[: ctx.max_items]:
            item = entry_to_item(entry, feed_meta=feed_meta, publisher=publisher)
            if item is not None:
                items.append(item)
        return items
