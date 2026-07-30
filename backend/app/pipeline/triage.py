"""甄别阶段：让廉价模型逐条判断「这条素材有没有信息增量」。

这一步是整个产品的品味所在。规则层只能挡掉形式上的垃圾，
真正难的判断需要语义理解：

    「OpenAI 发布 GPT-5.5，定价降到 1/3」       → 有价值，值得成稿
    「某 KOL 转述上面这条，加一句『太强了』」    → 无价值，重复信息
    「Claude Code 支持 MCP 了」                → 有价值，工具链变化
    「我用 Cursor 一晚做了个待办 App」          → 视质量而定，可能是独立开发者选题

因此提示词的重心不在「分类」，而在**信息增量**：这条素材相对于
「已经广为人知的事」多告诉了读者什么。没有增量的一律判死，
哪怕它转发量很高——高转发的复述在本站是最典型的噪音。

成本控制有三处：

    1. 用 TRIAGE 角色（后台可单独指给便宜模型），与撰稿模型分开
    2. 批量送审，一次请求判十几条，摊薄 system 提示词的 token
    3. 按 prefilter_score 降序送，额度不够时先审更可能有价值的

没有配置 Agent 时**不放行**。让未经甄别的素材直接进入成稿，等于
把「整合而非搬运」的底线交给运气；此时素材留在 new 停等，
后台配好 Key 之后下一轮自然会被审到。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorContext, build_context
from app.core.database import session_scope
from app.core.text import truncate
from app.llm import (
    ChatMessage,
    JSONParseError,
    LLMError,
    LLMNotConfiguredError,
    RoleUsage,
    get_router,
)
from app.models.base import AgentRole, ItemStage, Topic
from app.models.content import RawItem

logger = logging.getLogger(__name__)

#: 一轮最多送审多少批。采集侧每天封顶 50 条，正常情况下一两批就跑完；
#: 这个上限只用来兜住「历史积压 + 手动触发」把一次运行拖到十几分钟。
_MAX_BATCHES = 10

#: 送给模型的单条素材片段长度。比入库的 excerpt_limit 短得多：
#: 判断有没有信息增量看开头就够，全片段送过去只是在为 token 付费。
_TRIAGE_EXCERPT = 420

#: 同一条素材最多被送审几次仍拿不到结论就判死。
#: 不设上限的话，一条模型总是漏答的素材会在每一轮里反复烧钱。
_MAX_ATTEMPTS = 2

_SYSTEM_PROMPT = """你是一个 AI 领域资讯平台的资深选题编辑。平台只做人工智能一个领域，\
读者是工程师、创业者与独立开发者，他们最缺的是「信息差」——别人还不知道、\
或知道了但没看懂其含义的事。

你的任务：对每条素材判断它是否值得平台花成本写一篇原创解读。

判断标准（按重要性排序）：
1. 信息增量：相对于「已经广为人知的事」，这条多告诉读者什么？没有增量就是噪音，\
哪怕转发量很高。二手转述、复读、单纯的情绪表达一律低分。
2. 可验证性：有具体的模型名、版本号、价格、评测分数、发布时间的，价值更高；\
只有形容词的，价值低。
3. 读者可行动：读完能改变技术选型、成本估算或做法的，价值高。
4. 主题相关：必须与人工智能相关（模型、评测、价格、Agent、开源项目、算力、\
AI 产品与创业、AI 辅助编程实践）。与 AI 无关的一律给 0 分。

评分口径（value 字段，0-100）：
- 85-100：重大发布或首次公开的关键数据（新模型、大幅降价、权威评测结果）
- 65-84：确有增量的更新（功能上线、版本迭代、有数据支撑的实践经验）
- 40-64：有一点信息但可替代（预告、观点、常见教程）
- 0-39：无增量（转述、复读、纯情绪、营销、与 AI 无关）

topic 只能取以下之一：%(topics)s
lang 取素材原文的主要语言（zh / en / other）。

严格只输出 JSON，形如：
{"results":[{"id":123,"value":88,"importance":80,"novelty":90,\
"topic":"model_release","lang":"en","companies":["OpenAI"],\
"entities":["GPT-5.5"],"reason":"首次公布定价与上下文长度","angle":"对比上一代的成本变化"}]}

reason 用中文，不超过 40 字，写清「凭什么给这个分」。
angle 用中文，写这条素材若要成稿该从什么角度切入；判死的条目 angle 留空字符串。
必须为每一条输入素材输出一个对象，不要遗漏，不要新增不存在的 id。"""


@dataclass(slots=True)
class TriageStats:
    considered: int = 0
    passed: int = 0
    rejected: int = 0
    unresolved: int = 0
    batches: int = 0
    skipped: bool = False
    errors: list[str] = field(default_factory=list)
    usage: RoleUsage = field(default_factory=RoleUsage)

    def as_dict(self) -> dict[str, Any]:
        return {
            "considered": self.considered,
            "passed": self.passed,
            "rejected": self.rejected,
            "unresolved": self.unresolved,
            "batches": self.batches,
            "skipped": self.skipped,
            "llm_calls": self.usage.calls,
            "input_tokens": self.usage.input_tokens,
            "output_tokens": self.usage.output_tokens,
        }


async def triage(*, ctx: ConnectorContext | None = None) -> TriageStats:
    """把 stage=new 的素材送去 LLM 甄别，改写 stage 与 triage 字段。"""
    ctx = ctx or await build_context()
    stats = TriageStats()

    router = get_router()
    if not await router.is_available(AgentRole.TRIAGE):
        # 不是错误，是「还没配」。素材留在 new，配好之后下一轮补审。
        logger.info("甄别：未配置 triage 角色的 Agent，本轮跳过（素材保持 new）")
        stats.skipped = True
        stats.errors.append("未配置 triage 角色的 Agent，素材已留存待审")
        return stats

    batch_size = max(1, ctx.number("triage_batch_size", 12))
    threshold = ctx.number("triage_min_value_score", 60)

    seen: set[int] = set()
    for _ in range(_MAX_BATCHES):
        async with session_scope() as session:
            items = await _pending(session, limit=batch_size, exclude=seen)
        if not items:
            break
        seen.update(i.id for i in items)
        stats.considered += len(items)
        stats.batches += 1

        # LLM 调用刻意放在会话之外：一次要跑十几秒，把事务开着等它
        # 会让连接长期 idle in transaction，2C4G 上这是最容易把库拖垮的写法。
        # 「不会有两个进程同时审同一批」由 runner 的分布式锁保证，
        # 不靠行锁——行锁的代价正是那个长事务。
        try:
            verdicts = await _ask(router, items, stats.usage)
        except LLMNotConfiguredError as exc:
            stats.skipped = True
            stats.errors.append(str(exc))
            break
        except (LLMError, JSONParseError) as exc:
            # 这一批没判成：素材留在 new，累加 attempts，下一轮再来。
            # 不 break——可能只是这一批里某条内容触发了内容策略。
            # JSONParseError 是 ValueError 而非 LLMError，必须显式捕获，
            # 否则「模型返回了一段解释而不是 JSON」会炸穿整轮流水线。
            logger.warning("甄别批次失败：%s", exc)
            stats.errors.append(str(exc))
            async with session_scope() as session:
                await _reload(session, items)
                _bump_attempts(items)
            stats.unresolved += len(items)
            continue

        async with session_scope() as session:
            await _reload(session, items)
            _apply(items, verdicts, threshold=threshold, stats=stats)

    logger.info(
        "甄别完成：送审 %d，通过 %d，判死 %d，未决 %d，调用 %d 次",
        stats.considered, stats.passed, stats.rejected,
        stats.unresolved, stats.usage.calls,
    )
    return stats


# ------------------------------------------------------------------ 取待审
async def _pending(
    session: AsyncSession, *, limit: int, exclude: set[int]
) -> list[RawItem]:
    """按 prefilter_score 降序取一批待审素材。

    `exclude` 是本轮已经送审过的 id。判不出结论的素材会留在 stage=new，
    没有这道排除，下一批会把它们原样再取一遍，一轮之内反复送同样十几条，
    _MAX_BATCHES 全部空转。
    """
    stmt = select(RawItem).where(RawItem.stage == ItemStage.NEW)
    if exclude:
        stmt = stmt.where(RawItem.id.notin_(exclude))
    stmt = stmt.order_by(RawItem.prefilter_score.desc(), RawItem.id.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars().all())


async def _reload(session: AsyncSession, items: list[RawItem]) -> None:
    """把上一段读出的（已脱离会话的）实例换成新会话里的同一批行。

    原地改写传入的列表，让调用方后面的 `_apply` 直接改到受管实例上。
    期间被后台手工删掉或改过 stage 的行会被剔除——重新查一次的意义
    正在于此，写回不该覆盖人的操作。
    """
    ids = [i.id for i in items]
    rows = (
        await session.execute(
            select(RawItem).where(RawItem.id.in_(ids), RawItem.stage == ItemStage.NEW)
        )
    ).scalars().all()
    fresh = {row.id: row for row in rows}
    items[:] = [fresh[i] for i in ids if i in fresh]


# ------------------------------------------------------------------ 问模型
async def _ask(
    router: Any, items: list[RawItem], usage: RoleUsage
) -> dict[int, dict[str, Any]]:
    payload = [
        {
            "id": item.id,
            "title": item.title,
            "excerpt": truncate(item.excerpt or "", _TRIAGE_EXCERPT),
            "author": item.author_handle or item.author or "",
            "publisher": item.publisher or "",
            "url": item.canonical_url,
            "metrics": _compact_metrics(item.metrics),
            "published_at": item.published_at.isoformat() if item.published_at else None,
        }
        for item in items
    ]
    messages = [
        ChatMessage("system", _SYSTEM_PROMPT % {"topics": ", ".join(Topic.ALL)}),
        ChatMessage(
            "user",
            f"请甄别以下 {len(payload)} 条素材：\n"
            f"{json.dumps(payload, ensure_ascii=False)}",
        ),
    ]
    data, result = await router.complete_json(
        AgentRole.TRIAGE,
        messages,
        # 甄别要的是稳定复现的判断，不是创意
        temperature=0.1,
        usage_sink=usage,
    )
    logger.debug("甄别用模型 %s/%s", result.provider, result.model)

    verdicts: dict[int, dict[str, Any]] = {}
    for row in data.get("results") or []:
        if not isinstance(row, dict):
            continue
        try:
            item_id = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        verdicts[item_id] = row
    return verdicts


def _compact_metrics(metrics: dict[str, Any]) -> dict[str, int]:
    """只送互动量里有意义的几项。

    原始 metrics 可能带一堆上游字段（bookmark_count、impression_id…），
    整个塞进提示词等于用 token 买噪音。
    """
    out: dict[str, int] = {}
    for key in ("likes", "reposts", "replies", "views", "score"):
        value = metrics.get(key)
        if isinstance(value, (int, float)) and value > 0:
            out[key] = int(value)
    return out


# ------------------------------------------------------------------ 落库
def _apply(
    items: list[RawItem],
    verdicts: dict[int, dict[str, Any]],
    *,
    threshold: int,
    stats: TriageStats,
) -> None:
    for item in items:
        row = verdicts.get(item.id)
        if row is None:
            # 模型漏答了这一条
            attempts = _bump_attempt(item)
            if attempts >= _MAX_ATTEMPTS:
                item.stage = ItemStage.REJECTED
                item.reject_reason = "AI 甄别连续未给出结论"
                stats.rejected += 1
            else:
                stats.unresolved += 1
            continue

        value = _clamp(row.get("value"))
        verdict = {
            "value": value,
            "importance": _clamp(row.get("importance")),
            "novelty": _clamp(row.get("novelty")),
            "topic": _topic(row.get("topic")),
            "companies": _strings(row.get("companies")),
            "entities": _strings(row.get("entities")),
            "reason": truncate(str(row.get("reason") or ""), 160),
            "angle": truncate(str(row.get("angle") or ""), 240),
            "attempts": int((item.triage or {}).get("attempts", 0)) + 1,
        }
        item.triage = verdict
        if row.get("lang") in {"zh", "en"} and not item.lang:
            # 连接器猜不出语言时用模型的判断补上，撰稿阶段要靠它决定主语言
            item.lang = str(row["lang"])

        if value >= threshold:
            item.stage = ItemStage.TRIAGED
            item.reject_reason = None
            stats.passed += 1
        else:
            item.stage = ItemStage.REJECTED
            # 原因写库是为了让后台能回答「阈值是不是调得太狠」
            item.reject_reason = truncate(
                f"AI 判定信息价值 {value} < {threshold}：{verdict['reason']}", 255
            )
            stats.rejected += 1


def _bump_attempts(items: list[RawItem]) -> None:
    for item in items:
        _bump_attempt(item)


def _bump_attempt(item: RawItem) -> int:
    data = dict(item.triage or {})
    attempts = int(data.get("attempts", 0)) + 1
    data["attempts"] = attempts
    # 整体重新赋值而不是原地改：JSONB 字段原地修改不会被 SQLAlchemy 识别为脏
    item.triage = data
    return attempts


def _clamp(value: Any, *, low: int = 0, high: int = 100) -> int:
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError):
        return 0


def _topic(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if text in Topic.ALL else Topic.PRODUCT


def _strings(value: Any, *, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    out = [str(v).strip() for v in value if str(v).strip()]
    return out[:limit]
