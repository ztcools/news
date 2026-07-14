"""Event Engine：将未归属的 RawItem 启发式聚合为 Event。

聚合信号（按可信度从强到弱）：
1. 规范化 URL 完全相同 → 同一篇内容的转载/引用。
2. 正文哈希相同 → 完全相同内容。
3. 共享实体（同公司/产品）+ 标题高度相似 + 落在时间窗内 → 同一事件的不同来源。

源类型感知：
- GitHub Release 天然每个版本就是一个独立事件（版本号即区分键），
  因此 release 条目**只**参与精确信号（1、2）聚合，绝不因标题相似（3）被并合；
  由 release 单独构成的簇也不作为软聚合目标。
- 软信号（3）主要服务「同一次发布，被 Blog / Docs / 新闻多处描述」的跨源印证。

选主策略：事件的标题与官方链接取自参与来源里 tier 最小（最权威）、
发布时间最早的那条 RawItem。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.text import normalize_title, slugify
from app.events.scoring import compute_heat
from app.models.event import Event, EventStatus
from app.models.raw_item import RawItem
from app.models.source import Source, SourceType

logger = logging.getLogger(__name__)

# 这些源类型的条目各自独立成事件，不参与标题相似度软聚合
_HARD_KEYED_TYPES = {SourceType.GITHUB_RELEASE}


@dataclass
class _Cluster:
    """内存中的聚合簇，映射到一个 Event。"""

    event: Event
    canonical_urls: set[str] = field(default_factory=set)
    content_hashes: set[str] = field(default_factory=set)
    norm_titles: list[str] = field(default_factory=list)
    entities: set[str] = field(default_factory=set)
    # (tier, published_at, raw_item) 用于选主
    members: list[tuple[int, datetime, RawItem]] = field(default_factory=list)
    # 是否可作为标题相似度软聚合的目标（纯 release 簇为 False）
    soft_matchable: bool = True


async def aggregate_pending(db: AsyncSession) -> dict[str, int]:
    """聚合所有未归属 RawItem。返回统计。"""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=settings.event_aggregation_window_hours)
    threshold = settings.event_title_similarity_threshold

    # 源信息缓存（id -> (tier, entity, type)）
    sources = (await db.scalars(select(Source))).all()
    source_meta = {s.id: (s.tier, s.entity, s.type) for s in sources}

    # 载入窗口内已有事件及其 raw_items，构建内存簇
    recent_events = (
        await db.scalars(
            select(Event)
            .where(Event.last_activity_at >= window_start)
            .options(selectinload(Event.raw_items))
        )
    ).all()

    clusters: list[_Cluster] = [
        _build_cluster(ev, source_meta) for ev in recent_events
    ]

    # 未归属条目，按发布时间升序处理（先到先建簇）
    pending = (
        await db.scalars(
            select(RawItem)
            .where(RawItem.event_id.is_(None))
            .order_by(RawItem.published_at.asc().nullslast(), RawItem.id.asc())
        )
    ).all()

    new_events = 0
    attached = 0
    for item in pending:
        tier, entity, stype = source_meta.get(item.source_id, (99, None, ""))
        match = _find_match(item, stype, entity, clusters, threshold)
        if match is not None:
            _add_member(match, item, tier, entity, stype)
            item.event = match.event
            attached += 1
        else:
            cluster = _create_cluster(db, item, tier, entity, stype, now)
            clusters.append(cluster)
            item.event = cluster.event
            new_events += 1

    # 刷新受影响事件的聚合字段
    for cluster in clusters:
        if cluster.members:
            _recompute_event(cluster, now)

    await db.commit()
    logger.info("聚合完成：新增事件 %d，归并 %d 条", new_events, attached)
    return {"new_events": new_events, "attached": attached}


def _build_cluster(event: Event, source_meta: dict) -> _Cluster:
    cluster = _Cluster(event=event, entities=set(event.entities or []))
    soft = False
    for ri in event.raw_items:
        cluster.canonical_urls.add(ri.canonical_url)
        cluster.content_hashes.add(ri.content_hash)
        cluster.norm_titles.append(normalize_title(ri.title))
        tier, _, stype = source_meta.get(ri.source_id, (99, None, ""))
        if stype not in _HARD_KEYED_TYPES:
            soft = True
        pub = ri.published_at or ri.fetched_at
        cluster.members.append((tier, pub, ri))
    # 至少含一个非 hard-keyed 成员时，才允许被软聚合并入
    cluster.soft_matchable = soft
    return cluster


def _find_match(
    item: RawItem,
    item_type: str,
    entity: str | None,
    clusters: list[_Cluster],
    threshold: int,
) -> _Cluster | None:
    # 1) 精确信号：对所有簇生效（含 release，允许被别的源精确引用而并入）
    for cluster in clusters:
        if item.canonical_url in cluster.canonical_urls:
            return cluster
        if item.content_hash in cluster.content_hashes:
            return cluster

    # hard-keyed 条目（如 GitHub Release）不参与标题相似度软聚合
    if item_type in _HARD_KEYED_TYPES or not entity:
        return None

    # 2) 实体 + 标题相似度（仅在可软聚合的簇中）
    norm = normalize_title(item.title)
    best: tuple[float, _Cluster] | None = None
    for cluster in clusters:
        if not cluster.soft_matchable or entity not in cluster.entities:
            continue
        score = max(
            (fuzz.token_set_ratio(norm, t) for t in cluster.norm_titles),
            default=0.0,
        )
        if score >= threshold and (best is None or score > best[0]):
            best = (score, cluster)

    return best[1] if best else None


def _create_cluster(
    db: AsyncSession,
    item: RawItem,
    tier: int,
    entity: str | None,
    item_type: str,
    now: datetime,
) -> _Cluster:
    pub = item.published_at or item.fetched_at
    event = Event(
        slug=_make_slug(item.title, item.id),
        title=item.title,
        primary_url=item.url,
        entities=[entity] if entity else [],
        status=EventStatus.PENDING_ANALYSIS,
        # 显式初始化，避免 flush 前默认值未生效导致 None 参与计算
        importance=0,
        recommendation_score=0,
        heat_score=0.0,
        meta={},
        first_seen_at=pub,
        last_activity_at=pub,
        published_at=item.published_at,
    )
    db.add(event)
    cluster = _Cluster(event=event, soft_matchable=item_type not in _HARD_KEYED_TYPES)
    _add_member(cluster, item, tier, entity, item_type)
    return cluster


def _add_member(
    cluster: _Cluster,
    item: RawItem,
    tier: int,
    entity: str | None,
    item_type: str,
) -> None:
    cluster.canonical_urls.add(item.canonical_url)
    cluster.content_hashes.add(item.content_hash)
    cluster.norm_titles.append(normalize_title(item.title))
    if entity:
        cluster.entities.add(entity)
    # 一旦并入非 hard-keyed 成员，簇即可作为后续软聚合目标
    if item_type not in _HARD_KEYED_TYPES:
        cluster.soft_matchable = True
    pub = item.published_at or item.fetched_at
    cluster.members.append((tier, pub, item))


def _recompute_event(cluster: _Cluster, now: datetime) -> None:
    event = cluster.event
    # 选主：tier 最小，其次发布最早
    primary_tier, _, primary = min(cluster.members, key=lambda m: (m[0], m[1]))

    event.title = primary.title
    event.primary_url = primary.url
    event.entities = sorted(cluster.entities)

    pubs = [m[1] for m in cluster.members]
    event.first_seen_at = min(pubs)
    event.last_activity_at = max(pubs)
    published = [m[2].published_at for m in cluster.members if m[2].published_at]
    event.published_at = min(published) if published else None

    source_count = len({m[2].source_id for m in cluster.members})
    event.meta = {**(event.meta or {}), "source_count": source_count}
    event.heat_score = compute_heat(
        importance=event.importance,
        source_count=source_count,
        last_activity_at=event.last_activity_at,
        now=now,
    )


def _make_slug(title: str, seed: int) -> str:
    base = slugify(title)
    return f"{base}-{seed}" if base else f"event-{seed}"
