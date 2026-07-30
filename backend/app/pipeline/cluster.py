"""聚类阶段：把讲同一件事的多条素材并成一个选题。

这一步没有 LLM 参与，是刻意的：判断「这两条是不是同一件事」在有了
甄别阶段抽出的实体（模型名、公司名）之后，靠字面相似度就足够准，
而这类判断要做 O(n²) 次——每次都问模型是纯粹的浪费。

聚类的产出不只是「省几篇稿子」，它直接决定成稿质量：

    单条素材 → 只能写成「某账号说了什么」
    多条素材 → 能写成「官方怎么说、评测怎么跑、社区怎么反应」

后者才是本站承诺的「整合」。所以第一信源的选择很重要：
tier 小的（官方博客、官方 X）排在前面，媒体转载永远不做第一信源。

还有一件容易漏的事：**跨轮次去重**。同一件事今天被官方发布、明天
被媒体跟进，如果不检查「是不是已经写过」，第二天会再写一篇几乎一样的稿。
因此每个候选选题都要先和窗口内已有的 Story 比一次。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorContext, build_context
from app.core.database import session_scope
from app.core.text import (
    SIMHASH_CANDIDATE_DISTANCE,
    from_signed64,
    hamming_distance,
    normalize_text,
    similarity,
)
from app.models.base import ItemStage, SourceTier, StoryStatus, Topic
from app.models.content import Company, RawItem, Source, Story

logger = logging.getLogger(__name__)

#: 「实体相同但标题写法差很远」时的相似度折扣。
#: 官方写 "Introducing GPT-5.5"、媒体写 "OpenAI 发布 GPT-5.5，价格腰斩"，
#: 标题相似度只有四五十，但共享一个独有实体基本就能确认是同一件事。
_ENTITY_MATCH_DISCOUNT = 0.62

#: 参与匹配的实体最短长度。"AI"、"v2" 这类短串在 AI 领域到处都是，
#: 拿它当「独有实体」会把无关的两条并到一起。
_MIN_ENTITY_LENGTH = 3

#: 一个选题最多带几条素材。再多对成稿没有增量，只是把提示词撑大。
_MAX_CLUSTER_ITEMS = 6

#: 判定「这件事已经写过」的窗口天数。超过这个时间的同名事件
#: 通常是真的有新进展（如二次降价），应当允许再写一篇。
_COVERED_WINDOW_DAYS = 7


@dataclass(slots=True)
class Cluster:
    """一个候选选题。`items` 首项即第一信源。"""

    items: list[RawItem] = field(default_factory=list)
    topic: str = Topic.PRODUCT
    entities: list[str] = field(default_factory=list)
    company_ids: list[int] = field(default_factory=list)
    company_names: list[str] = field(default_factory=list)
    score: float = 0.0

    @property
    def primary(self) -> RawItem:
        return self.items[0]

    @property
    def size(self) -> int:
        return len(self.items)


@dataclass(slots=True)
class ClusterStats:
    items: int = 0
    clusters: int = 0
    already_covered: int = 0
    capped: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "items": self.items,
            "clusters": self.clusters,
            "already_covered": self.already_covered,
            "capped": self.capped,
        }


async def build_clusters(
    *, ctx: ConnectorContext | None = None, limit: int | None = None
) -> tuple[list[Cluster], ClusterStats]:
    """取出通过甄别的素材，聚成选题并按价值排序。

    返回的 RawItem 已脱离会话（`expire_on_commit=False`，字段值仍可读）。
    写回 stage/story_id 由 synthesize 阶段在自己的事务里做——聚类只做判断，
    不改状态，这样后台可以「预览今天会写哪几篇」而不产生副作用。
    """
    ctx = ctx or await build_context()
    stats = ClusterStats()
    threshold = float(ctx.number("cluster_similarity_threshold", 72))

    async with session_scope() as session:
        items = await _triaged_items(session, ctx)
        stats.items = len(items)
        if not items:
            return [], stats

        clusters = _agglomerate(items, threshold=threshold)
        await _attach_companies(session, clusters)
        recent_stories = await _recent_story_titles(session)
        used_today = await _stories_today(session)

    fresh: list[Cluster] = []
    for cluster in clusters:
        if _already_covered(cluster, recent_stories, threshold=threshold):
            stats.already_covered += 1
            continue
        fresh.append(cluster)

    fresh.sort(key=lambda c: c.score, reverse=True)

    cap = limit if limit is not None else max(0, ctx.number("daily_story_cap", 12) - used_today)
    if len(fresh) > cap:
        stats.capped = len(fresh) - cap
        fresh = fresh[:cap]

    stats.clusters = len(fresh)
    logger.info(
        "聚类完成：素材 %d → 选题 %d（已写过 %d，超出当日上限 %d）",
        stats.items, stats.clusters, stats.already_covered, stats.capped,
    )
    return fresh, stats


# ------------------------------------------------------------------ 取素材
async def _triaged_items(session: AsyncSession, ctx: ConnectorContext) -> list[RawItem]:
    """取通过甄别、尚未归入选题的素材，附带来源 tier。

    按「发布时间升序」取：先出现的那条更可能是原始出处，
    而聚类是贪心的——第一条会成为簇的代表，顺序直接影响第一信源的选择。
    """
    hours = ctx.number("collect_lookback_hours", 48)
    since = datetime.now(UTC) - timedelta(hours=hours)
    stmt = (
        select(RawItem, Source.tier)
        .join(Source, Source.id == RawItem.source_id)
        .where(
            RawItem.stage == ItemStage.TRIAGED,
            RawItem.story_id.is_(None),
            func.coalesce(RawItem.published_at, RawItem.fetched_at) >= since,
        )
        .order_by(func.coalesce(RawItem.published_at, RawItem.fetched_at).asc())
        .limit(400)
    )
    rows = (await session.execute(stmt)).all()
    items: list[RawItem] = []
    for item, tier in rows:
        # tier 挂在实例上传给下游：synthesize 要用它排信源优先级，
        # 而那时已经不在这个会话里，再去 lazy load 会炸。
        item.source_tier = tier  # type: ignore[attr-defined]
        items.append(item)
    return items


# ------------------------------------------------------------------ 聚类
def _agglomerate(items: list[RawItem], *, threshold: float) -> list[Cluster]:
    """贪心单遍聚类。

    没上层次聚类/DBSCAN：一轮几十条素材，O(n²) 的字面比较是毫秒级，
    引入依赖与调参成本换不来可解释性。而可解释性在这里是刚需——
    后台要能回答「为什么这两条被并成了一篇」。
    """
    clusters: list[Cluster] = []
    for item in items:
        text = _match_text(item)
        entities = _entities_of(item)
        target = None
        for cluster in clusters:
            if cluster.size >= _MAX_CLUSTER_ITEMS:
                continue
            if _matches(item, text, entities, cluster, threshold=threshold):
                target = cluster
                break
        if target is None:
            clusters.append(
                Cluster(items=[item], topic=_topic_of(item), entities=entities)
            )
            continue
        _absorb(target, item, entities)

    for cluster in clusters:
        _order_items(cluster)
        cluster.score = _score(cluster)
    return clusters


def _matches(
    item: RawItem,
    text: str,
    entities: list[str],
    cluster: Cluster,
    *,
    threshold: float,
) -> bool:
    shared = set(entities) & set(cluster.entities)
    for other in cluster.items:
        sim = similarity(text, _match_text(other))
        if sim >= threshold:
            return True
        # 共享独有实体时放宽：同一件事的官方通稿与社区讨论用词差异很大
        if shared and sim >= threshold * _ENTITY_MATCH_DISCOUNT:
            return True
        # 指纹极近但字面相似度没到线：多半是同一条被截断/加了前缀的转发
        if (
            item.simhash is not None
            and other.simhash is not None
            and hamming_distance(from_signed64(item.simhash), from_signed64(other.simhash))
            <= SIMHASH_CANDIDATE_DISTANCE // 2
        ):
            return True
    return False


def _absorb(cluster: Cluster, item: RawItem, entities: list[str]) -> None:
    cluster.items.append(item)
    for entity in entities:
        if entity not in cluster.entities:
            cluster.entities.append(entity)
    # 主题取「更具体」的那个：model_release / pricing / benchmark 这类
    # 明确主题比 product 有信息量，被并进来时应当接管簇的主题。
    incoming = _topic_of(item)
    if cluster.topic == Topic.PRODUCT and incoming != Topic.PRODUCT:
        cluster.topic = incoming


def _order_items(cluster: Cluster) -> None:
    """排出第一信源：tier 小优先，其次 AI 判定价值高的，最后发布早的。

    这个顺序决定成稿引用谁作 primary 信源。媒体转载排在最后不是偏见，
    而是准确性——转载常常丢失或曲解原文里的数字。
    """
    cluster.items.sort(
        key=lambda i: (
            getattr(i, "source_tier", SourceTier.MEDIA),
            -int((i.triage or {}).get("value", 0)),
            i.published_at or i.fetched_at,
        )
    )


def _score(cluster: Cluster) -> float:
    """选题排序分。

    以簇内最高价值为主体，多信源加成为辅：三个独立来源都在说的事，
    比一条孤立高分推文更值得写——前者的可信度是交叉验证过的。
    """
    values = [int((i.triage or {}).get("value", 0)) for i in cluster.items]
    best = max(values) if values else 0
    corroboration = min(12.0, 4.0 * (cluster.size - 1))
    official = 6.0 if getattr(cluster.primary, "source_tier", 9) <= SourceTier.PLATFORM else 0.0
    return round(best + corroboration + official, 2)


# ------------------------------------------------------------------ 公司归属
async def _attach_companies(session: AsyncSession, clusters: list[Cluster]) -> None:
    """按别名把选题挂到公司上。

    别名匹配放在库外做（公司表只有十来行，一次读完）：这是子串匹配，
    交给 SQL 会变成十几个 ILIKE 的笛卡尔积。

    匹配用归一化后的文本，并对纯 ASCII 别名要求词边界——否则 "Meta"
    会在 "metadata" 里命中，"AI21" 之类短别名更是到处误触。
    """
    rows = (
        await session.execute(
            select(Company.id, Company.name, Company.aliases).where(Company.enabled.is_(True))
        )
    ).all()
    if not rows:
        return

    table: list[tuple[int, str, list[str]]] = [
        (cid, name, [a.lower() for a in ([name] + list(aliases or [])) if a])
        for cid, name, aliases in rows
    ]

    for cluster in clusters:
        haystack = " ".join(
            normalize_text(f"{i.title} {i.excerpt or ''}") for i in cluster.items
        )
        haystack += " " + " ".join(e.lower() for e in cluster.entities)
        for cid, name, aliases in table:
            if any(_contains_alias(haystack, alias) for alias in aliases):
                cluster.company_ids.append(cid)
                cluster.company_names.append(name)


def _contains_alias(haystack: str, alias: str) -> bool:
    index = haystack.find(alias)
    if index < 0:
        return False
    if not alias.isascii():
        # 中文别名不存在词边界问题
        return True
    before = haystack[index - 1] if index else " "
    after = haystack[index + len(alias) : index + len(alias) + 1] or " "
    return not (before.isalnum() or after.isalnum())


# ------------------------------------------------------------------ 跨轮去重
async def _recent_story_titles(session: AsyncSession) -> list[tuple[str, str]]:
    """窗口内已有成稿的 (标题, 实体串)，用于判断「这件事已经写过」。

    包含 draft 与 review：待审稿件也算写过了，否则人还没来点发布，
    第二轮就又生成一篇同题的，审稿队列会被重复稿灌满。
    """
    since = datetime.now(UTC) - timedelta(days=_COVERED_WINDOW_DAYS)
    rows = (
        await session.execute(
            select(Story.title_zh, Story.title_en, Story.facts)
            .where(
                Story.status.in_(
                    (StoryStatus.DRAFT, StoryStatus.REVIEW, StoryStatus.PUBLISHED)
                ),
                Story.first_seen_at >= since,
            )
            .order_by(Story.id.desc())
            .limit(300)
        )
    ).all()
    out: list[tuple[str, str]] = []
    for title_zh, title_en, facts in rows:
        entities = " ".join(str(e) for e in (facts or {}).get("entities", []) if e)
        out.append((f"{title_zh or ''} {title_en or ''}", entities.lower()))
    return out


def _already_covered(
    cluster: Cluster, stories: list[tuple[str, str]], *, threshold: float
) -> bool:
    text = " ".join(_match_text(i) for i in cluster.items[:2])
    entities = {e.lower() for e in cluster.entities}
    for title, story_entities in stories:
        sim = similarity(text, title)
        if sim >= threshold:
            return True
        if entities and any(e in story_entities for e in entities) and sim >= threshold * 0.7:
            return True
    return False


async def _stories_today(session: AsyncSession) -> int:
    """今天已经产出多少篇。与采集的日上限同理，按自然日计而非按轮计。"""
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    count = await session.scalar(
        select(func.count(Story.id)).where(Story.first_seen_at >= since)
    )
    return int(count or 0)


# ------------------------------------------------------------------ 小工具
def _match_text(item: RawItem) -> str:
    """参与相似度比较的文本。

    只用标题 + 实体，不带正文片段：正文长度差异悬殊（官方博客几百字、
    推文十几字），token_set_ratio 在长度悬殊时会被长文本稀释，
    同一件事反而算不出高相似度。
    """
    entities = " ".join(_entities_of(item))
    return f"{item.title} {entities}".strip()


def _entities_of(item: RawItem) -> list[str]:
    triage = item.triage or {}
    raw = list(triage.get("entities") or []) + list(triage.get("companies") or [])
    seen: set[str] = set()
    out: list[str] = []
    for value in raw:
        text = str(value).strip()
        if len(text) < _MIN_ENTITY_LENGTH:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _topic_of(item: RawItem) -> str:
    topic = str((item.triage or {}).get("topic") or "").strip()
    return topic if topic in Topic.ALL else Topic.PRODUCT
