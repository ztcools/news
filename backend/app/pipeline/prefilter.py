"""规则预筛：在花掉任何 token 之前，把明显没价值的素材挡掉。

这一层的存在理由是成本。一轮采集能抓回上百条，其中相当一部分是
「感谢关注」「我们在招人」「转发抽奖」这类噪音——把它们送去让 LLM
逐条打分，等于为已知答案付费。实测这一层能挡掉六到七成，
剩下的才值得进甄别。

**这一层刻意不判断「是不是 AI 相关」。** 那需要理解语义，是甄别阶段
的工作；在这里用关键词硬筛会误杀——一条讲某个 AI 项目登上 Trending 的
素材，标题里可能一个 AI 关键词都没有。这里只做两件不需要理解语义的事：

1. 形式上的垃圾（太短、纯链接、明显的营销话术、被拉黑的域名）
2. 时间上的过期（超出回溯窗口）

另外产出 `prefilter_score`，用于决定送审顺序。这个分数不做取舍，
只做排序：当天素材超过甄别预算时，先送分高的。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.connectors.base import ConnectorContext
from app.connectors.types import FetchedItem
from app.core.text import (
    NEAR_DUPLICATE_SIMILARITY,
    SIMHASH_CANDIDATE_DISTANCE,
    hamming_distance,
    normalize_text,
    simhash,
    similarity,
    url_domain,
    word_count,
)
from app.models.base import SourceTier

#: 明显的非新闻话术。刻意只收「几乎不可能出现在真新闻里」的表达——
#: 宁可放过一条噪音，也不误杀一条真消息（误杀是静默的，噪音会被下一层拦住）。
_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(giveaway|airdrop|nft mint|whitelist spot)\b",
        r"\b(follow (me|us) (and|to)|retweet to win|like and rt)\b",
        r"\b(we'?re hiring|join our team|apply now)\b",
        r"\b(happy (new year|holidays)|thank you all)\b",
        r"(转发抽奖|点赞抽奖|扫码进群|加微信|限时优惠|诚招代理)",
    )
)

#: 只有链接和 @ 提及的条目，normalize_text 之后基本不剩东西
_MIN_MEANINGFUL_WORDS = 3


@dataclass(frozen=True, slots=True)
class Verdict:
    """预筛结论。`reason` 会原样写进 `raw_items.reject_reason`，
    后台据此判断阈值是不是调得太紧。"""

    accepted: bool
    score: float = 0.0
    reason: str = ""


def evaluate(
    item: FetchedItem,
    *,
    ctx: ConnectorContext,
    tier: int = SourceTier.OFFICIAL,
    weight: float = 1.0,
) -> Verdict:
    """单条素材的规则判定 + 排序打分。不访问数据库，可单独测试。"""
    title = (item.title or "").strip()
    min_title = int(ctx.number("collect_min_title_length", 8))

    if not title:
        return Verdict(False, reason="无标题")
    if len(title) < min_title and not item.excerpt:
        # 标题短且没有正文 = 没有可供甄别的信息量。
        # 有正文的短标题要放过：X 上「GPT-5 is live.」配一段正文是常见形态。
        return Verdict(False, reason=f"标题过短（<{min_title}）且无正文")

    if not ctx.is_fresh(item.published_at):
        return Verdict(False, reason="超出回溯窗口")

    blocked = {d.lower().lstrip(".") for d in ctx.items("collect_blocked_domains")}
    domain = url_domain(item.url)
    if domain and any(domain == b or domain.endswith(f".{b}") for b in blocked):
        return Verdict(False, reason=f"域名在黑名单中：{domain}")

    body = f"{title}\n{item.excerpt or ''}"
    for pattern in _NOISE_PATTERNS:
        if pattern.search(body):
            return Verdict(False, reason="命中营销/寒暄话术")

    if word_count(normalize_text(body)) < _MIN_MEANINGFUL_WORDS:
        # 去掉链接与 @ 之后没剩下实词：典型的「转发 + 一个链接」
        return Verdict(False, reason="除链接与提及外无实际内容")

    return Verdict(True, score=score(item, tier=tier, weight=weight))


def score(
    item: FetchedItem,
    *,
    tier: int = SourceTier.OFFICIAL,
    weight: float = 1.0,
) -> float:
    """0-100 的排序分。

    权重分配的依据是「哪种信号更能预示这条素材值得读」：
    来源层级最重（官方一手 > 社区转述），互动量次之（真实反响），
    信息密度再次之（有正文、有配图、有数字的条目更可能是实质发布）。
    """
    # 来源层级：官方 40 → 平台 30 → 社区 20 → 媒体 10
    tier_points = {
        SourceTier.OFFICIAL: 40.0,
        SourceTier.PLATFORM: 30.0,
        SourceTier.COMMUNITY: 20.0,
        SourceTier.MEDIA: 10.0,
    }.get(tier, 15.0)

    # 互动量取对数：4200 赞比 420 赞更值得看，但不是十倍值得
    engagement = float(item.engagement)
    engagement_points = min(25.0, 6.0 * (engagement**0.34)) if engagement > 0 else 0.0

    density = 0.0
    excerpt_words = word_count(item.excerpt or "")
    if excerpt_words >= 30:
        density += 12.0
    elif excerpt_words >= 10:
        density += 6.0
    if item.images:
        # 有配图不只是好看：模型发布、评测截图、价格表基本都带图
        density += 6.0
    if re.search(r"\d", item.title or ""):
        # 版本号、价格、跑分——数字是「有实质内容」最便宜的判据
        density += 5.0

    return round(min(100.0, tier_points + engagement_points + density) * max(weight, 0.1), 2)


def dedupe_within_batch(items: list[FetchedItem]) -> tuple[list[FetchedItem], int]:
    """去掉同一轮里的重复条目，返回 (保留的, 丢掉的条数)。

    必要性在于交叉抓取：同一条推文会同时出现在官方时间线与话题搜索里，
    同一篇官博会同时出现在 RSS 与 X 上。这里先把批内重复压掉，
    再去查库，能省掉一批无谓的查询。

    两级判据与 `is_near_duplicate` 一致（simhash 召回 + rapidfuzz 判定），
    但复用已算好的指纹，避免对每一对条目重复计算。
    """
    kept: list[FetchedItem] = []
    seen_urls: set[str] = set()
    fingerprints: list[tuple[int, str]] = []
    dropped = 0

    for item in items:
        url = item.canonical_url
        if url and url in seen_urls:
            dropped += 1
            continue
        text = f"{item.title} {item.excerpt or ''}"
        fp = simhash(text)
        if any(
            hamming_distance(fp, other_fp) <= SIMHASH_CANDIDATE_DISTANCE
            and similarity(text, other_text) >= NEAR_DUPLICATE_SIMILARITY
            for other_fp, other_text in fingerprints
        ):
            dropped += 1
            continue
        if url:
            seen_urls.add(url)
        fingerprints.append((fp, text))
        kept.append(item)

    return kept, dropped
