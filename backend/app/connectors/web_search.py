"""联网检索连接器：借 LLM 网关自带的检索工具做主题巡检。

存在的理由是覆盖前面几类源都覆盖不到的东西：中文技术社区、公众号式的
长文分析、独立开发者在小众平台上的实战贴。这些没有统一的 RSS，也不在
X 上——但让一个带联网能力的模型「去搜这周的 AI 独立开发热点」就能拿到。

**这条源天生是可降级的**：`researcher` 角色没配 Agent 时抛
`ConnectorNotConfigured`，采集轮照常跑完其他源。用户「暂时没有 Key」的
阶段，这个连接器就是静默跳过的状态，配好 Key 当天自动生效。

注意它只用于**发现线索**：产出的仍是 RawItem（标题 + 摘要 + 原始链接），
和别的源一视同仁地进后续甄别与成稿，绝不把模型的检索结果直接当文章。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from dateutil import parser as date_parser

from app.connectors.base import BaseConnector, ConnectorContext
from app.connectors.types import (
    ConnectorNotConfigured,
    ConnectorUnavailable,
    FetchedItem,
)
from app.core.text import canonicalize_url
from app.llm import (
    ChatMessage,
    JSONParseError,
    LLMError,
    LLMNotConfiguredError,
    get_router,
)
from app.models.base import AgentRole, ConnectorKind

logger = logging.getLogger(__name__)

_SYSTEM = (
    "你是一名 AI 领域的情报研究员。使用联网检索能力查找**真实存在**的最新信息，"
    "然后按要求输出 JSON。\n"
    "硬性要求：\n"
    "1. url 必须是你在检索结果中真实看到的可访问地址，禁止拼凑或猜测；\n"
    "2. 不确定的条目直接不要输出，宁少勿假；\n"
    "3. summary 用你自己的话概括要点，不要照抄原文段落；\n"
    "4. 只保留与人工智能直接相关的内容。"
)

_TEMPLATE = """检索主题：{query}

时间范围：最近 {hours} 小时内发布的内容。
最多返回 {limit} 条，按重要性从高到低排序。

只输出 JSON，格式如下（不要输出任何其他文字）：
{{
  "items": [
    {{
      "title": "标题（保留原语言）",
      "url": "https://原始出处的完整地址",
      "summary": "80-200 字的要点概括，用你自己的话",
      "publisher": "来源站点或作者名",
      "published_at": "2026-07-30T08:00:00Z",
      "lang": "zh 或 en"
    }}
  ]
}}"""


class WebSearchConnector(BaseConnector):
    kind = ConnectorKind.WEB_SEARCH
    label = "联网检索（需配置 researcher 角色）"
    config_example = {
        "query": "AI 独立开发者 vibe coding 本周热点",
        "hours": 48,
        "role": AgentRole.RESEARCHER,
    }

    async def fetch(self, config: dict[str, Any], ctx: ConnectorContext) -> list[FetchedItem]:
        query = self.require(config, "query", hint="检索主题，例如「AI 独立开发者本周热点」")
        role = str(config.get("role") or AgentRole.RESEARCHER)
        hours = int(config.get("hours") or ctx.number("collect_lookback_hours", 48))
        limit = min(int(config.get("limit") or ctx.max_items), 20)

        router = get_router()
        if not await router.is_available(role):
            raise ConnectorNotConfigured(
                f"联网检索需要在后台为「{role}」角色配置一个支持联网的 Agent"
            )

        messages = [
            ChatMessage(role="system", content=_SYSTEM),
            ChatMessage(
                role="user",
                content=_TEMPLATE.format(query=query, hours=hours, limit=limit),
            ),
        ]
        try:
            payload, result = await router.complete_json(role, messages)
        except LLMNotConfiguredError as exc:
            # is_available 到真正调用之间有窗口（比如管理员刚把 Agent 停用）
            raise ConnectorNotConfigured(str(exc)) from exc
        except LLMError as exc:
            raise ConnectorUnavailable(f"联网检索调用失败：{exc.message}") from exc
        except JSONParseError as exc:
            # 带上模型实际输出的片段，后台排障时能看出是提示词问题还是模型能力问题
            raise ConnectorUnavailable(
                f"联网检索返回的不是合法 JSON：{exc.snippet}"
            ) from exc

        rows = payload.get("items")
        if not isinstance(rows, list):
            raise ConnectorUnavailable("联网检索未返回 items 数组")

        items: list[FetchedItem] = []
        seen: set[str] = set()
        for row in rows[:limit]:
            item = self._to_item(row, via=result.model or role)
            if item is None:
                continue
            # 模型有时会把同一篇文章用不同 URL 形式重复列出
            key = item.canonical_url
            if key in seen:
                continue
            seen.add(key)
            items.append(item)

        if not items and rows:
            logger.info("联网检索返回 %d 条但全部无效（缺 URL 或非 http）", len(rows))
        return items

    @staticmethod
    def _to_item(row: Any, *, via: str) -> FetchedItem | None:
        if not isinstance(row, dict):
            return None
        url = str(row.get("url") or "").strip()
        title = str(row.get("title") or "").strip()
        # 没有可验证的原始链接就等于无法溯源，宁可丢弃：这类条目正是
        # 模型「编一个看起来合理的地址」的高发区。
        if not title or not url.startswith("http"):
            return None
        return FetchedItem(
            # 用规范化 URL 当 external_id：同一篇文章被不同轮次的检索反复
            # 找到时，靠它命中源内唯一约束而不重复入库。
            external_id=canonicalize_url(url)[:512],
            url=url,
            title=title,
            excerpt=str(row.get("summary") or "").strip() or None,
            lang=str(row.get("lang") or "").strip()[:8] or None,
            publisher=str(row.get("publisher") or "").strip() or None,
            published_at=_parse_time(row.get("published_at")),
            via=f"llm:{via}",
        )


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return date_parser.parse(str(value))
    except (ValueError, OverflowError, TypeError):
        # 模型给的时间经常是「昨天」「2 days ago」这类自然语言，解析不了就留空，
        # 由 collect 阶段回落到抓取时间
        return None
