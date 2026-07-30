"""采集阶段：把启用的数据源抓一遍，过预筛与去重，入库为 RawItem。

三段式，刻意不把网络与数据库混在一起：

    1. 选源   —— 按 next_fetch_at 挑出到点的源（每个源有独立节奏）
    2. 并发抓 —— 只做网络 IO，受 collect_concurrency 限制
    3. 顺序写 —— 去重查询 + 插入 + 健康度回写

第 3 步不并发是有意的。2C4G 上 postgres 只给了 60 个连接，
API 与 worker 各自 5+10，同时开十几个会话去写几十行数据毫无收益，
反而会把连接池顶满、让在线请求排队。抓取是慢的（秒级），写入是快的
（毫秒级），把慢的部分并发就够了。

去重分四道，从最便宜到最贵：

    批内重复      → 指纹比较，不查库
    源内 external_id → ON CONFLICT DO NOTHING，交给唯一约束
    跨源同一链接  → canonical_url 批量查询
    跨源洗稿改写  → simhash 汉明距离召回 + rapidfuzz 判定

最后一道是唯一需要把候选集读进内存的，因此只取回溯窗口内的行，
且只取 id/simhash/title 三列。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors import get_connector
from app.connectors.base import ConnectorContext, build_context
from app.connectors.types import ConnectorError, ConnectorNotConfigured, FetchedItem
from app.core.database import session_scope
from app.core.text import (
    NEAR_DUPLICATE_SIMILARITY,
    SIMHASH_CANDIDATE_DISTANCE,
    from_signed64,
    hamming_distance,
    similarity,
)
from app.models.content import RawItem, Source
from app.pipeline import prefilter

logger = logging.getLogger(__name__)

#: 抓取失败后的退避倍数上限。一个挂掉的源不该继续按原节奏消耗预算，
#: 但也不能退避到「修好了却半天不抓」，8 倍（默认 1 小时 → 8 小时）是折中。
_MAX_BACKOFF_FACTOR = 8

#: 近重复检测的候选集时间窗相对回溯窗口的倍数。取 2 是因为「同一件事」
#: 常常隔一天才被二手源转述，只看回溯窗口会漏掉。
_DEDUPE_WINDOW_FACTOR = 2

#: 近重复比较时片段取多长。够判断是不是同一篇，又不至于把整篇正文
#: 乘上候选集行数搬进内存（2000 行 × 400 字 ≈ 1MB，在 4G 机器上可接受）。
_DEDUPE_TEXT_CHARS = 400


@dataclass(slots=True)
class CollectStats:
    fetched: int = 0
    inserted: int = 0
    duplicate: int = 0
    rejected: int = 0
    capped: int = 0
    sources_ok: int = 0
    sources_failed: int = 0
    sources_skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, int]:
        return {
            "fetched": self.fetched,
            "inserted": self.inserted,
            "duplicate": self.duplicate,
            "rejected": self.rejected,
            "capped": self.capped,
            "sources_ok": self.sources_ok,
            "sources_failed": self.sources_failed,
            "sources_skipped": self.sources_skipped,
        }


@dataclass(slots=True)
class _Harvest:
    """一个源抓完之后的中间结果。抓取与写库之间只传这个。"""

    source_id: int
    items: list[FetchedItem]
    error: str | None = None
    retryable: bool = True


async def collect(
    *,
    source_ids: list[int] | None = None,
    force: bool = False,
    ctx: ConnectorContext | None = None,
) -> CollectStats:
    """跑一轮采集。

    `source_ids` 用于后台「立即抓取这一个源」；`force` 忽略 next_fetch_at，
    供手动触发使用——否则刚配好一个源要等一个周期才能看到结果，
    没法验证配置是否正确。
    """
    ctx = ctx or await build_context()
    stats = CollectStats()

    async with session_scope() as session:
        sources = await _due_sources(session, source_ids=source_ids, force=force)
        budget = await _remaining_daily_budget(session, ctx)

    if not sources:
        logger.info("采集：没有到点的数据源")
        return stats
    if budget <= 0:
        logger.info("采集：已达当日入库上限，本轮跳过")
        stats.sources_skipped = len(sources)
        return stats

    harvests = await _fetch_all(sources, ctx)

    async with session_scope() as session:
        for source in sources:
            harvest = harvests[source.id]
            merged = await session.merge(source)
            if harvest.error is not None:
                _mark_failure(merged, harvest)
                stats.sources_failed += 1
                stats.errors.append(f"{merged.name}：{harvest.error}")
                continue

            stats.fetched += len(harvest.items)
            result = await _persist(session, merged, harvest.items, ctx, budget=budget)
            budget -= result["inserted"]
            stats.inserted += result["inserted"]
            stats.duplicate += result["duplicate"]
            stats.rejected += result["rejected"]
            stats.capped += result["capped"]
            stats.sources_ok += 1
            _mark_success(merged, result["inserted"])

    logger.info(
        "采集完成：抓取 %d，入库 %d，重复 %d，规则丢弃 %d，源成功 %d/失败 %d",
        stats.fetched, stats.inserted, stats.duplicate, stats.rejected,
        stats.sources_ok, stats.sources_failed,
    )
    return stats


# ------------------------------------------------------------------ 选源
async def _due_sources(
    session: AsyncSession,
    *,
    source_ids: list[int] | None,
    force: bool,
) -> list[Source]:
    stmt = select(Source).where(Source.enabled.is_(True))
    if source_ids:
        stmt = stmt.where(Source.id.in_(source_ids))
    elif not force:
        now = datetime.now(UTC)
        stmt = stmt.where(or_(Source.next_fetch_at.is_(None), Source.next_fetch_at <= now))
    # tier 小的先抓：万一当日额度不够，优先花在官方一手源上
    stmt = stmt.order_by(Source.tier, Source.id)
    return list((await session.execute(stmt)).scalars().all())


async def _remaining_daily_budget(session: AsyncSession, ctx: ConnectorContext) -> int:
    """今天还能入库多少条。

    「每天最多 50 条」按**自然日入库量**计，而不是按每轮抓取量：
    否则一天跑 24 轮就变成 1200 条，与需求完全不符。
    """
    cap = int(ctx.number("collect_daily_item_cap", 50))
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    used = await session.scalar(
        select(func.count(RawItem.id)).where(RawItem.fetched_at >= since)
    )
    return max(0, cap - int(used or 0))


# ------------------------------------------------------------------ 并发抓
async def _fetch_all(
    sources: list[Source], ctx: ConnectorContext
) -> dict[int, _Harvest]:
    semaphore = asyncio.Semaphore(max(1, int(ctx.number("collect_concurrency", 4))))

    async def one(source: Source) -> _Harvest:
        async with semaphore:
            return await _fetch_one(source, ctx)

    results = await asyncio.gather(*(one(s) for s in sources))
    return {h.source_id: h for h in results}


async def _fetch_one(source: Source, ctx: ConnectorContext) -> _Harvest:
    try:
        # 连接器被删掉/改名但库里还留着这条源时，抛的是 ConnectorNotConfigured
        # （不是 KeyError），必须在这里就地接住：它发生在 gather 的协程里，
        # 漏出去会带走同一轮的其他源。
        connector = get_connector(source.connector)
    except ConnectorNotConfigured as exc:
        logger.warning("源 %s 的连接器类型不可用：%s", source.name, exc)
        return _Harvest(source.id, [], error=str(exc), retryable=False)

    scoped = ctx.with_limit(max(1, source.max_items_per_fetch))
    try:
        items = await connector.fetch(dict(source.config or {}), scoped)
    except ConnectorNotConfigured as exc:
        # 「没配凭据」是预期状态，不该把源标成故障刷红后台
        logger.info("源 %s 未就绪：%s", source.name, exc)
        return _Harvest(source.id, [], error=str(exc), retryable=False)
    except ConnectorError as exc:
        logger.warning("源 %s 抓取失败：%s", source.name, exc)
        return _Harvest(source.id, [], error=str(exc), retryable=exc.retryable)
    except Exception as exc:  # noqa: BLE001 - 一个源的意外崩溃不能带走整轮采集
        logger.exception("源 %s 抓取时发生未预期错误", source.name)
        return _Harvest(source.id, [], error=f"未预期错误：{exc!r}"[:500], retryable=True)
    return _Harvest(source.id, items)


# ------------------------------------------------------------------ 顺序写
async def _persist(
    session: AsyncSession,
    source: Source,
    items: list[FetchedItem],
    ctx: ConnectorContext,
    *,
    budget: int,
) -> dict[str, int]:
    counters = {"inserted": 0, "duplicate": 0, "rejected": 0, "capped": 0}
    if not items:
        return counters

    kept, batch_dupes = prefilter.dedupe_within_batch(items)
    counters["duplicate"] += batch_dupes

    # 预筛与指纹各算一次就存下来：evaluate() 里有正则扫描，
    # to_raw_values() 里有 simhash，都不便宜，而下面要用两三次。
    passed: list[tuple[dict, float]] = []
    for item in kept:
        verdict = prefilter.evaluate(item, ctx=ctx, tier=source.tier, weight=source.weight)
        if not verdict.accepted:
            counters["rejected"] += 1
            logger.debug("预筛丢弃 %s：%s", item.url, verdict.reason)
            continue
        passed.append((item.to_raw_values(excerpt_limit=ctx.excerpt_limit), verdict.score))

    if not passed:
        return counters

    known_urls, known_hashes = await _existing_fingerprints(session, [v for v, _ in passed])
    candidates = await _recent_simhashes(session, ctx)

    for values, score in passed:
        if counters["inserted"] >= budget:
            # 额度用完就停，剩下的留给明天——重要的源排在前面，
            # 因此被截掉的一定是相对次要的部分
            counters["capped"] += 1
            continue

        if values["canonical_url"] in known_urls or values["content_hash"] in known_hashes:
            counters["duplicate"] += 1
            continue

        text = _dedupe_text(values["title"], values.get("excerpt"))
        if _is_near_duplicate_of(text, values["simhash"], candidates):
            counters["duplicate"] += 1
            continue

        stmt = (
            pg_insert(RawItem)
            .values(source_id=source.id, prefilter_score=score, **values)
            .on_conflict_do_nothing(constraint="uq_rawitem_source_external")
        )
        result = await session.execute(stmt)
        if result.rowcount:
            counters["inserted"] += 1
            known_urls.add(values["canonical_url"])
            known_hashes.add(values["content_hash"])
            if values["simhash"] is not None:
                candidates.append((values["simhash"], text))
        else:
            # 唯一约束挡住了：这条早就抓过
            counters["duplicate"] += 1

    return counters


async def _existing_fingerprints(
    session: AsyncSession, values: list[dict]
) -> tuple[set[str], set[str]]:
    """一次查询问清「这批链接/内容哈希哪些已经存过」。

    收的是**已经算好的** to_raw_values 结果，不是 FetchedItem：content_hash
    覆盖的是截断后的 excerpt，用不同的 excerpt_limit 重算会得到另一个哈希，
    那样这道查询永远命中不了，等于白查一次库。

    不按回溯窗口过滤：同一篇文章被隔月重新推送时仍然是重复，
    而这两列都有索引，全表点查也很便宜。
    """
    urls = {v["canonical_url"] for v in values if v["canonical_url"]}
    hashes = {v["content_hash"] for v in values}
    if not urls and not hashes:
        return set(), set()

    rows = (
        await session.execute(
            select(RawItem.canonical_url, RawItem.content_hash).where(
                or_(
                    RawItem.canonical_url.in_(urls or {""}),
                    RawItem.content_hash.in_(hashes or {""}),
                )
            )
        )
    ).all()
    return {r[0] for r in rows}, {r[1] for r in rows}


def _dedupe_text(title: str | None, excerpt: str | None) -> str:
    """近重复比较用的文本。两侧**必须**用同一个构造。

    库里的 simhash 是对「标题 + 片段」算的（见 FetchedItem.to_raw_values），
    如果候选集这边只取标题，rapidfuzz 就在拿「标题 + 片段」比「标题」，
    同一条洗稿稿的相似度会从 91 掉到 54，直接掉到阈值以下——
    近重复这一层于是只剩下「标题也几乎一样」才拦得住，
    而那种情况前面两道便宜的指纹本来就拦住了。
    """
    return f"{title or ''} {(excerpt or '')[:_DEDUPE_TEXT_CHARS]}"


async def _recent_simhashes(
    session: AsyncSession, ctx: ConnectorContext
) -> list[tuple[int, str]]:
    """近重复检测的候选集：窗口内的 (simhash, 比较文本)。

    读进内存是可以接受的：一天几十条、窗口两天，量级在百行，
    而 simhash 的比较是位运算。真正贵的 rapidfuzz 只在汉明距离
    先筛过之后才跑。片段在 SQL 里就截断，避免把整篇正文搬进内存。
    """
    hours = int(ctx.number("collect_lookback_hours", 48)) * _DEDUPE_WINDOW_FACTOR
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = (
        await session.execute(
            select(
                RawItem.simhash,
                RawItem.title,
                func.left(func.coalesce(RawItem.excerpt, ""), _DEDUPE_TEXT_CHARS),
            )
            .where(RawItem.fetched_at >= since, RawItem.simhash.isnot(None))
            .order_by(RawItem.id.desc())
            .limit(2000)
        )
    ).all()
    return [(int(r[0]), _dedupe_text(r[1], r[2])) for r in rows]


def _is_near_duplicate_of(
    text: str, fingerprint: int | None, candidates: list[tuple[int, str]]
) -> bool:
    if fingerprint is None:
        return False
    mine = from_signed64(fingerprint)
    for stored, stored_text in candidates:
        if hamming_distance(mine, from_signed64(stored)) > SIMHASH_CANDIDATE_DISTANCE:
            continue
        if similarity(text, stored_text) >= NEAR_DUPLICATE_SIMILARITY:
            return True
    return False


# ------------------------------------------------------------------ 健康度
def _mark_success(source: Source, inserted: int) -> None:
    now = datetime.now(UTC)
    source.last_fetch_at = now
    source.next_fetch_at = now + timedelta(seconds=max(60, source.fetch_interval_seconds))
    source.last_status = "ok"
    source.last_error = None
    source.consecutive_failures = 0
    source.total_items += inserted


def _mark_failure(source: Source, harvest: _Harvest) -> None:
    now = datetime.now(UTC)
    source.last_fetch_at = now
    source.last_status = "error"
    source.last_error = (harvest.error or "")[:2000]
    source.consecutive_failures += 1
    factor = (
        min(2 ** source.consecutive_failures, _MAX_BACKOFF_FACTOR)
        if harvest.retryable
        else _MAX_BACKOFF_FACTOR
    )
    source.next_fetch_at = now + timedelta(
        seconds=max(60, source.fetch_interval_seconds) * factor
    )
