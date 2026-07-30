"""撰稿阶段：把一个选题的多条素材，写成一篇原创双语解读。

这是全站唯一产出对外内容的地方，因此也是版权立场落地的地方。三道硬约束：

1. **不许翻译，不许摘抄。** 提示词要求的是「基于多个信源重新组织的解读」，
   并明确禁止逐句改写。产出后用 `max_overlap_ratio()` 量化字面重合度，
   超过后台设定的红线就重写一次；重写仍超线，转人工复核，绝不自动发布。
2. **图片只能用素材里出现过的 URL。** 模型很擅长「编一个看起来很合理的
   图片地址」，那会直接变成前台的裂图。因此返回的图片一律与白名单取交集。
3. **信源必须完整署名。** 每条素材都会写进 story_sources，前台文末列出。
   这既是对原作者的尊重，也是「转换性使用」成立的关键要素。

产出结构刻意做成「碎片化字段」而非一大段 HTML：
title / dek / body / why / impact / takeaways / facts 各自独立，
前端能按屏幕尺寸重排，也让「为什么重要」这种最有价值的部分不会被
埋在正文中间。facts 里的模型参数、评测分、价格是结构化的——
事实本身不受版权保护，而它恰恰是本站最有复用价值的资产。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorContext, build_context
from app.core.database import session_scope
from app.core.text import (
    content_hash,
    max_overlap_ratio,
    read_minutes,
    slugify,
    truncate,
    word_count,
)
from app.llm import (
    ChatMessage,
    JSONParseError,
    LLMError,
    LLMNotConfiguredError,
    LLMResult,
    RoleUsage,
    get_router,
)
from app.models.base import AgentRole, ItemStage, SourceTier, StoryStatus, Topic
from app.models.content import (
    Company,
    RawItem,
    Story,
    StorySource,
    Tag,
    story_companies,
    story_tags,
)
from app.pipeline.cluster import Cluster

logger = logging.getLogger(__name__)

#: 送进提示词的单条素材片段长度。比入库的 excerpt_limit 短：
#: 撰稿需要的是事实点，不是全文；片段越长，模型越容易顺着原文句式写，
#: 重合度反而升高。这个上限同时也是成本闸门。
_SOURCE_EXCERPT = 900

#: 重写次数。只给一次：两次都压不下重合度，说明素材本身太单薄
#: （比如只有一条推文），这种选题该由人来决定要不要发。
_MAX_REWRITES = 1

#: 正文最短字数。低于此值基本是「模型偷懒只写了个摘要」，
#: 那种稿子发出去比不发更伤口碑。
_MIN_BODY_WORDS = 180

_SYSTEM_PROMPT = """你是一个中文 AI 资讯平台的主笔。平台的定位是「整合与解读」，\
不是搬运——读者来这里是为了在五分钟内看懂一件事的来龙去脉和它意味着什么。

写作要求：

【立场】你拿到的是若干条来源素材（片段）。你要做的是**基于这些素材重新组织一篇\
原创解读**，而不是翻译、摘抄或逐句改写。允许引用具体的数字、模型名、价格、\
评测分数这类事实（事实不受版权保护），但表述必须是你自己的。\
严禁连续照抄原文超过 20 个字。

【语气】亲切、专业、不端着。像一个懂技术的朋友在给你讲这件事，\
可以有判断和态度，但不夸张、不标题党、不用「震惊」「炸裂」这类词。\
不要出现「小编」「各位读者」这类客套话。

【结构】正文用 Markdown，包含 2-4 个小标题（## 级别）。\
有数据可比时**务必**用表格（价格对比、评测分数、参数规格）——\
表格是本站最受欢迎的部分。可以用列表，但不要通篇都是列表。

【双语】中文是主语言，写得完整流畅；英文是对照版本，可以更简洁，\
但必须是地道英文，不是中文的直译。

【严谨】不确定的事要写明不确定，不要编造数字、日期或引述。\
素材里没有的信息不要凭印象补充。若素材之间互相矛盾，指出矛盾并优先采信\
tier 数字更小的来源（1=官方，4=媒体转载）。

topic 只能取以下之一：%(topics)s

严格只输出 JSON，字段如下：
{
  "title_zh": "中文标题，20 字内，讲清是什么事，不要标题党",
  "title_en": "English headline",
  "dek_zh": "一句话说清核心信息，40 字内",
  "dek_en": "One-sentence summary",
  "body_zh": "中文正文 Markdown，600-1200 字，含 ## 小标题与表格",
  "body_en": "English body in Markdown, more concise is fine",
  "why_zh": "为什么重要：100 字内，讲清对读者的意义",
  "why_en": "Why it matters",
  "impact_zh": "影响与后续：谁会受影响、接下来该看什么，100 字内",
  "impact_en": "Impact and what to watch",
  "takeaways": [{"zh": "要点一", "en": "Takeaway one"}],
  "audience": ["后端工程师", "独立开发者"],
  "tags": ["GPT-5.5", "推理成本"],
  "topic": "model_release",
  "importance": 85,
  "novelty": 78,
  "facts": {
    "models": [{"name": "", "vendor": "", "context": "", "modalities": "", "note": ""}],
    "benchmarks": [{"model": "", "benchmark": "", "score": "", "note": ""}],
    "prices": [{"model": "", "input": "", "output": "", "unit": "per 1M tokens", "note": ""}]
  },
  "hero_image": "从素材给出的图片 URL 中挑一张最能代表这件事的，没有合适的填空字符串",
  "images": [{"url": "必须来自素材提供的图片 URL", "caption_zh": "图注", "caption_en": "caption"}]
}

facts 里没有对应数据的键给空数组，不要编造。\
takeaways 给 3-5 条。tags 给 2-6 个，用素材里出现的专有名词。\
图片 URL 只能从「可用图片」列表里选，一个字符都不能改，也不要自己造 URL。"""

_REWRITE_HINT = """上一版与来源原文的字面重合度过高（{overlap:.0%}，红线 {limit:.0%}），\
不能发布。请重写：保留事实（数字、名称、日期）但完全换一种叙述方式与句子结构，\
先归纳再表达，不要沿着原文的语序写。同时确保正文仍然完整、有小标题与表格。"""


@dataclass(slots=True)
class SynthesizeStats:
    attempted: int = 0
    created: int = 0
    published: int = 0
    review: int = 0
    failed: int = 0
    rewrites: int = 0
    skipped: bool = False
    errors: list[str] = field(default_factory=list)
    usage: RoleUsage = field(default_factory=RoleUsage)

    def as_dict(self) -> dict[str, Any]:
        return {
            "attempted": self.attempted,
            "created": self.created,
            "published": self.published,
            "review": self.review,
            "failed": self.failed,
            "rewrites": self.rewrites,
            "skipped": self.skipped,
            "llm_calls": self.usage.calls,
            "input_tokens": self.usage.input_tokens,
            "output_tokens": self.usage.output_tokens,
        }


async def synthesize(
    clusters: list[Cluster], *, ctx: ConnectorContext | None = None
) -> SynthesizeStats:
    """把选题逐个写成 Story。一篇失败不影响其余。"""
    ctx = ctx or await build_context()
    stats = SynthesizeStats()
    if not clusters:
        return stats

    router = get_router()
    if not await router.is_available(AgentRole.WRITER):
        logger.info("撰稿：未配置 writer 角色的 Agent，本轮跳过（素材保持 triaged）")
        stats.skipped = True
        stats.errors.append("未配置 writer 角色的 Agent，选题已留存待写")
        return stats

    limit = max(0.02, min(1.0, ctx.real("originality_max_overlap", 0.18)))
    auto_publish = ctx.flag("auto_publish", False)

    for cluster in clusters:
        stats.attempted += 1
        try:
            await _write_one(
                cluster, ctx, stats, router=router, limit=limit, auto_publish=auto_publish
            )
        except LLMNotConfiguredError as exc:
            # 中途 Agent 被禁用/删除。后面的选题也写不了，留着下轮
            stats.skipped = True
            stats.errors.append(str(exc))
            break
        except (LLMError, JSONParseError) as exc:
            stats.failed += 1
            stats.errors.append(f"{truncate(cluster.primary.title, 40)}：{exc}")
            logger.warning("撰稿失败（选题：%s）：%s", cluster.primary.title, exc)
        except Exception as exc:  # noqa: BLE001 - 一篇写崩不能带走整轮
            stats.failed += 1
            stats.errors.append(f"{truncate(cluster.primary.title, 40)}：{exc!r}")
            logger.exception("撰稿时发生未预期错误（选题：%s）", cluster.primary.title)

    logger.info(
        "撰稿完成：选题 %d，成稿 %d（发布 %d / 待审 %d），失败 %d，重写 %d",
        stats.attempted, stats.created, stats.published,
        stats.review, stats.failed, stats.rewrites,
    )
    return stats


# ------------------------------------------------------------------ 单篇
async def _write_one(
    cluster: Cluster,
    ctx: ConnectorContext,
    stats: SynthesizeStats,
    *,
    router: Any,
    limit: float,
    auto_publish: bool,
) -> None:
    payload, allowed_images = _build_payload(cluster)
    corpus = [f"{i.title}\n{i.excerpt or ''}" for i in cluster.items]

    messages = [
        ChatMessage("system", _SYSTEM_PROMPT % {"topics": ", ".join(Topic.ALL)}),
        ChatMessage("user", payload),
    ]
    draft, result = await router.complete_json(
        AgentRole.WRITER, messages, temperature=0.7, usage_sink=stats.usage
    )
    overlap = _overlap_of(draft, corpus)
    rewrites = 0

    while overlap > limit and rewrites < _MAX_REWRITES:
        # 把上一版和红线一起交回去，比单说「重写」有效得多
        messages.append(ChatMessage("assistant", truncate(_body_of(draft), 2000)))
        messages.append(
            ChatMessage("user", _REWRITE_HINT.format(overlap=overlap, limit=limit))
        )
        rewrites += 1
        stats.rewrites += 1
        draft, result = await router.complete_json(
            AgentRole.WRITER, messages, temperature=0.8, usage_sink=stats.usage
        )
        overlap = _overlap_of(draft, corpus)

    flags = _quality_flags(draft, overlap=overlap, limit=limit)
    async with session_scope() as session:
        story = await _persist(
            session,
            cluster,
            draft,
            result,
            allowed_images=allowed_images,
            overlap=overlap,
            flags=flags,
            rewrites=rewrites,
            auto_publish=auto_publish and not flags,
        )
        stats.created += 1
        if story.status == StoryStatus.PUBLISHED:
            stats.published += 1
        else:
            stats.review += 1


def _build_payload(cluster: Cluster) -> tuple[str, set[str]]:
    """组装 user 消息：素材清单 + 可用图片白名单。

    素材按第一信源在前的顺序给出，并标注 tier——提示词里要求「矛盾时
    优先采信 tier 小的」，不给这个字段那条要求就是空话。
    """
    lines: list[str] = []
    images: list[str] = []
    for index, item in enumerate(cluster.items, 1):
        tier = getattr(item, "source_tier", SourceTier.MEDIA)
        triage = item.triage or {}
        day = item.published_at.date().isoformat() if item.published_at else "未知"
        lines.append(
            "\n".join(
                part
                for part in (
                    f"### 素材 {index}（tier={tier}）",
                    f"标题：{item.title}",
                    f"来源：{item.publisher or item.author or item.author_handle or '未知'}",
                    f"链接：{item.canonical_url}",
                    f"时间：{day}",
                    f"片段：{truncate(item.excerpt or '', _SOURCE_EXCERPT)}"
                    if item.excerpt
                    else "",
                    f"甄别角度：{triage.get('angle')}" if triage.get("angle") else "",
                )
                if part
            )
        )
        images.extend(url for url in (item.images or []) if isinstance(url, str))

    unique_images = list(dict.fromkeys(images))[:12]
    header = [f"请就以下 {len(cluster.items)} 条素材写一篇解读。"]
    if cluster.company_names:
        header.append(f"涉及公司：{', '.join(cluster.company_names)}")
    if cluster.entities:
        header.append(f"关键实体：{', '.join(cluster.entities[:10])}")
    header.append(f"建议主题：{cluster.topic}")
    body = "\n\n".join(lines)
    gallery = (
        "\n\n### 可用图片（只能从中挑选，URL 必须原样使用）\n"
        + "\n".join(f"- {url}" for url in unique_images)
        if unique_images
        else "\n\n（本选题没有可用图片，hero_image 与 images 留空）"
    )
    return "\n".join(header) + "\n\n" + body + gallery, set(unique_images)


# ------------------------------------------------------------------ 质检
def _overlap_of(draft: dict[str, Any], corpus: list[str]) -> float:
    """成稿与各来源的最大字面重合度。

    只测正文与 dek：标题短，专有名词一多重合度天然虚高，
    而 `overlap_ratio` 的分母是成稿长度——拿标题去测等于自找误判。
    """
    parts = [
        str(draft.get("body_zh") or ""),
        str(draft.get("body_en") or ""),
        str(draft.get("dek_zh") or ""),
    ]
    return max((max_overlap_ratio(p, corpus) for p in parts if p), default=0.0)


def _body_of(draft: dict[str, Any]) -> str:
    return str(draft.get("body_zh") or draft.get("body_en") or "")


def _quality_flags(draft: dict[str, Any], *, overlap: float, limit: float) -> list[str]:
    """自动发布的否决项。非空即转人工复核。

    这些都是「机器能确定判死」的硬伤，不含风格judgment——风格问题
    交给后台审稿人，机器不该替人做那个决定。
    """
    flags: list[str] = []
    if overlap > limit:
        flags.append(f"字面重合度 {overlap:.0%} 超过红线 {limit:.0%}")
    if not str(draft.get("title_zh") or "").strip():
        flags.append("缺少中文标题")
    body = _body_of(draft)
    if word_count(body) < _MIN_BODY_WORDS:
        flags.append(f"正文过短（{word_count(body)} < {_MIN_BODY_WORDS}）")
    if not str(draft.get("dek_zh") or "").strip():
        flags.append("缺少一句话总结")
    return flags


# ------------------------------------------------------------------ 落库
async def _persist(
    session: AsyncSession,
    cluster: Cluster,
    draft: dict[str, Any],
    result: LLMResult,
    *,
    allowed_images: set[str],
    overlap: float,
    flags: list[str],
    rewrites: int,
    auto_publish: bool,
) -> Story:
    title_zh = truncate(str(draft.get("title_zh") or "").strip(), 200) or truncate(
        cluster.primary.title, 200
    )
    title_en = truncate(str(draft.get("title_en") or "").strip(), 200) or None
    body_zh = str(draft.get("body_zh") or "").strip() or None
    images = _clean_images(draft.get("images"), allowed_images)
    hero = _pick_hero(draft.get("hero_image"), images, allowed_images)
    now = datetime.now(UTC)
    values = [int((i.triage or {}).get("value", 0)) for i in cluster.items]

    facts = _clean_facts(draft.get("facts"))
    # 实体写进 facts：聚类阶段靠它判断「这件事是不是已经写过」，
    # 没有这一步，跨轮次去重就只能靠标题相似度，漏判会很多。
    facts["entities"] = cluster.entities[:12]

    story = Story(
        slug=await _unique_slug(session, title_en or title_zh),
        status=StoryStatus.PUBLISHED if auto_publish else StoryStatus.REVIEW,
        topic=_topic(draft.get("topic"), cluster.topic),
        title_zh=title_zh,
        title_en=title_en,
        dek_zh=truncate(str(draft.get("dek_zh") or "").strip(), 400) or None,
        dek_en=truncate(str(draft.get("dek_en") or "").strip(), 400) or None,
        body_zh=body_zh,
        body_en=str(draft.get("body_en") or "").strip() or None,
        why_zh=truncate(str(draft.get("why_zh") or "").strip(), 800) or None,
        why_en=truncate(str(draft.get("why_en") or "").strip(), 800) or None,
        impact_zh=truncate(str(draft.get("impact_zh") or "").strip(), 800) or None,
        impact_en=truncate(str(draft.get("impact_en") or "").strip(), 800) or None,
        takeaways=_clean_takeaways(draft.get("takeaways")),
        audience=_clean_list(draft.get("audience"), limit=5, max_length=24),
        hero_image_url=hero[0],
        hero_image_credit=hero[1],
        hero_image_source_url=hero[2],
        images=images,
        facts=facts,
        value_score=max(values) if values else 0,
        importance=_clamp(draft.get("importance")),
        novelty=_clamp(draft.get("novelty")),
        originality_overlap=round(overlap, 4),
        quality={
            "overlap": round(overlap, 4),
            "rewrites": rewrites,
            "flags": flags,
            "checked_at": now.isoformat(),
        },
        read_minutes=read_minutes(body_zh or ""),
        source_count=len(cluster.items),
        llm_meta={
            "provider": result.provider,
            "model": result.model,
            "agent": result.agent_name,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
        },
        published_at=now if auto_publish else None,
        last_activity_at=now,
    )
    story.heat_score = _heat(story, cluster)
    session.add(story)
    await session.flush()  # 拿 story.id，下面几张关联表都要用

    await _link_sources(session, story, cluster)
    await _link_companies(session, story, cluster)
    await _link_tags(session, story, draft.get("tags"))

    logger.info(
        "成稿 #%d《%s》：信源 %d，重合度 %.1f%%，%s",
        story.id, title_zh, len(cluster.items), overlap * 100,
        "已发布" if auto_publish else f"待审（{'；'.join(flags) or '按配置需人工发布'}）",
    )
    return story


async def _unique_slug(session: AsyncSession, title: str) -> str:
    """生成唯一 slug。

    尾部挂 6 位内容哈希而不是自增序号：并发写两篇同题稿件时，
    「查一下有没有再加 -2」会在两个事务里同时得到同一个答案。
    """
    base = slugify(title, max_length=180)
    suffix = content_hash(title, datetime.now(UTC).isoformat())[:6]
    slug = f"{base}-{suffix}"[:220]
    exists = await session.scalar(select(Story.id).where(Story.slug == slug))
    return slug if not exists else f"{base}-{content_hash(slug)[:10]}"[:220]


async def _link_sources(session: AsyncSession, story: Story, cluster: Cluster) -> None:
    """写信源清单，并把素材标记为已使用。

    `canonical_url` 在 story 内唯一，同一链接被两个源抓到时只留一条署名。
    """
    seen: set[str] = set()
    for index, item in enumerate(cluster.items):
        if item.canonical_url in seen:
            continue
        seen.add(item.canonical_url)
        session.add(
            StorySource(
                story_id=story.id,
                raw_item_id=item.id,
                title=truncate(item.title, 500),
                url=item.url,
                canonical_url=item.canonical_url,
                publisher=item.publisher,
                author=item.author or item.author_handle,
                tier=getattr(item, "source_tier", SourceTier.MEDIA),
                role="primary" if index == 0 else "supporting",
                published_at=item.published_at,
            )
        )
    story.source_count = len(seen)

    ids = [i.id for i in cluster.items]
    rows = (
        await session.execute(select(RawItem).where(RawItem.id.in_(ids)))
    ).scalars().all()
    for row in rows:
        row.stage = ItemStage.USED
        row.story_id = story.id


async def _link_companies(session: AsyncSession, story: Story, cluster: Cluster) -> None:
    """挂公司标签。

    直接写关联表而不是 `story.companies.append(...)`：那是延迟加载的集合，
    在 async 会话里一旦触发隐式 IO 就是 MissingGreenlet。用 INSERT 表达
    「加一条关联」既没有这个风险，也少一次 SELECT。
    """
    ids = list(dict.fromkeys(cluster.company_ids))
    if not ids:
        return
    await session.execute(
        pg_insert(story_companies)
        .values([{"story_id": story.id, "company_id": cid} for cid in ids])
        .on_conflict_do_nothing()
    )
    await session.execute(
        update(Company)
        .where(Company.id.in_(ids))
        .values(story_count=Company.story_count + 1)
    )


async def _link_tags(session: AsyncSession, story: Story, raw: Any) -> None:
    """标签用「先 upsert 再查」而不是「先查再插」。

    两个容器同时写同一个新标签时，先查后插会撞 slug 唯一约束，
    整个事务回滚——一篇稿子因为撞了个标签而丢掉，太不值得。
    """
    names = _clean_list(raw, limit=6, max_length=40)
    if not names:
        return
    rows = list(
        {
            slugify(n, max_length=96): {
                "slug": slugify(n, max_length=96),
                "name": n,
                "kind": "tech",
            }
            for n in names
        }.values()
    )
    await session.execute(
        pg_insert(Tag).values(rows).on_conflict_do_nothing(index_elements=["slug"])
    )
    slugs = [r["slug"] for r in rows]
    tag_ids = list(
        (await session.execute(select(Tag.id).where(Tag.slug.in_(slugs)))).scalars().all()
    )
    if not tag_ids:
        return
    await session.execute(
        pg_insert(story_tags)
        .values([{"story_id": story.id, "tag_id": tid} for tid in tag_ids])
        .on_conflict_do_nothing()
    )
    await session.execute(
        update(Tag).where(Tag.id.in_(tag_ids)).values(story_count=Tag.story_count + 1)
    )


# ------------------------------------------------------------------ 清洗
def _clean_images(raw: Any, allowed: set[str]) -> list[dict[str, Any]]:
    """图片一律与素材里出现过的 URL 取交集。

    模型编 URL 的概率不低，且编出来的地址往往语法完全正确
    （`https://openai.com/images/gpt5-hero.png` 这种），前台直接裂图。
    白名单是唯一可靠的防线。
    """
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url") or "").strip()
        if url not in allowed or url in seen:
            continue
        seen.add(url)
        out.append(
            {
                "url": url,
                "caption_zh": truncate(str(entry.get("caption_zh") or "").strip(), 200),
                "caption_en": truncate(str(entry.get("caption_en") or "").strip(), 200),
                "credit": truncate(str(entry.get("credit") or "").strip(), 120),
                "source_url": str(entry.get("source_url") or "").strip(),
            }
        )
        if len(out) >= 6:
            break
    return out


def _pick_hero(
    raw: Any, images: list[dict[str, Any]], allowed: set[str]
) -> tuple[str | None, str | None, str | None]:
    """选头图：模型指定的优先，否则退到第一张合法配图。

    宁可没有头图也不用不在白名单里的地址——首屏裂图的观感代价，
    远大于「这篇没有配图」。
    """
    url = str(raw or "").strip()
    if url not in allowed:
        url = images[0]["url"] if images else ""
    if not url:
        return None, None, None
    for entry in images:
        if entry["url"] == url:
            return url, entry.get("credit") or None, entry.get("source_url") or None
    return url, None, None


def _clean_takeaways(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for entry in raw[:6]:
        if isinstance(entry, dict):
            zh = truncate(str(entry.get("zh") or "").strip(), 200)
            en = truncate(str(entry.get("en") or "").strip(), 240)
        else:
            zh, en = truncate(str(entry).strip(), 200), ""
        if zh or en:
            out.append({"zh": zh, "en": en})
    return out


def _clean_list(raw: Any, *, limit: int, max_length: int) -> list[str]:
    if isinstance(raw, str):
        raw = [p.strip() for p in raw.split(",")]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for value in raw:
        text = truncate(str(value).strip(), max_length)
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _clean_facts(raw: Any) -> dict[str, Any]:
    """只保留三类结构化事实，且每条只留字符串字段。

    模型偶尔会把整段说明塞进 facts 里当成一个「模型」，
    不设形状约束的话前端表格会渲染成一堆空格子。
    """
    if not isinstance(raw, dict):
        return {"models": [], "benchmarks": [], "prices": []}
    out: dict[str, Any] = {}
    for key in ("models", "benchmarks", "prices"):
        rows = raw.get(key)
        cleaned: list[dict[str, str]] = []
        if isinstance(rows, list):
            for row in rows[:12]:
                if not isinstance(row, dict):
                    continue
                entry = {
                    str(k)[:32]: truncate(str(v).strip(), 200)
                    for k, v in row.items()
                    if v not in (None, "", [], {})
                }
                if entry:
                    cleaned.append(entry)
        out[key] = cleaned
    return out


def _topic(raw: Any, fallback: str) -> str:
    text = str(raw or "").strip().lower()
    return text if text in Topic.ALL else fallback


def _clamp(value: Any, *, low: int = 0, high: int = 100) -> int:
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError):
        return 0


def _heat(story: Story, cluster: Cluster) -> float:
    """首页排序热度。

    信息价值占大头、重要性次之，再加「多信源交叉验证」与「官方一手」两项加成。
    刻意**不引入时间衰减**：衰减要靠定时任务反复重算全表，2C4G 上不划算，
    而首页查询本来就按 published_at 与 heat_score 双序，新鲜度由前者保证。
    """
    corroboration = min(10.0, 3.0 * (cluster.size - 1))
    official = 5.0 if getattr(cluster.primary, "source_tier", 9) <= SourceTier.PLATFORM else 0.0
    engagement = max(
        (int((i.metrics or {}).get("likes", 0)) for i in cluster.items), default=0
    )
    engagement_points = min(8.0, 2.0 * (engagement**0.28)) if engagement > 0 else 0.0
    return round(
        story.value_score * 0.55
        + story.importance * 0.25
        + story.novelty * 0.10
        + corroboration
        + official
        + engagement_points,
        2,
    )
