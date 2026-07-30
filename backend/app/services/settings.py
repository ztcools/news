"""运行期配置服务：`settings` 表的读写、缓存与默认值登记。

与 `app/core/config.py` 的分工是一条硬边界：

    core/config.py   连接串、SECRET_KEY、端口 —— 改了必须重启
    services/settings.py  阈值、上限、开关、提示词、采集凭据 —— 后台改完即刻生效

用户的要求是「只靠后台管理网站」，所以凡是运营会调的东西都必须落在这里，
而不是 .env。DEFAULTS 既是默认值，也是后台设置页的**渲染依据**——
分组、中文标签、说明、控件类型全从这张表来，前端不硬编码任何文案。

三个实现要点：

1. **secret 类型的值加密入库**。X Bearer Token、GitHub Token 与 LLM 的 Key
   同等敏感，走 `core/crypto.py` 的 Fernet，接口只回传掩码。
2. **缓存的是原始存储值（密文仍是密文）**。解密后的明文永不进 Redis——
   否则等于把凭据从「加密的数据库」搬到了「不加密的缓存」。
3. **读失败一律回落到 DEFAULTS**。配置服务不可以成为新的单点：
   Redis 挂了走库，库也读不到就用默认值，站点照常跑。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache_get, cache_set, invalidate_prefix
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.database import session_scope
from app.models.config import Setting

logger = logging.getLogger(__name__)

_CACHE_KEY = "settings:all"
_CACHE_TTL = 600


@dataclass(frozen=True, slots=True)
class SettingSpec:
    """一项配置的完整定义。后台设置页按 group 分区、按 value_type 选控件。"""

    key: str
    default: Any
    group: str
    label: str
    description: str = ""
    #: number | boolean | string | text | json | array | secret
    value_type: str = "string"
    is_system: bool = True


# --------------------------------------------------------------------- 采集
_COLLECT: tuple[SettingSpec, ...] = (
    SettingSpec(
        "collect_daily_item_cap", 50, "collect", "每日采集上限（条）",
        "全站每天最多留存的原始素材条数，超出即停止抓取。这是成本与噪音的总闸门。",
        "number",
    ),
    SettingSpec(
        "collect_lookback_hours", 48, "collect", "只收录多久以内的内容（小时）",
        "早于此时间的条目直接丢弃，避免 RSS 全量历史把库灌满。",
        "number",
    ),
    SettingSpec(
        "collect_http_timeout", 20, "collect", "单次抓取超时（秒）",
        "含连接与读取。公共镜像站偶发缓慢，太短会导致大面积失败。",
        "number",
    ),
    SettingSpec(
        "collect_concurrency", 4, "collect", "并发抓取数",
        "2C4G 机器上不建议超过 6：连接器多为 IO 等待，但解析 HTML/RSS 是 CPU 活。",
        "number",
    ),
    SettingSpec(
        "collect_user_agent",
        "FrontierBot/1.0 (+https://github.com/zt; AI news aggregator)",
        "collect", "抓取 User-Agent",
        "带联系方式的 UA 是爬虫礼节，也降低被 WAF 拦截的概率。",
        "string",
    ),
    SettingSpec(
        "collect_excerpt_limit", 1200, "collect", "原文片段留存长度（字符）",
        "只为 AI 分析留存必要片段，永不落全文、永不对外展示。调大会增加版权风险。",
        "number",
    ),
    SettingSpec(
        "collect_min_title_length", 8, "collect", "标题最短长度",
        "短于此长度的条目通常是导航页或空推，规则层直接丢弃，不消耗 LLM 额度。",
        "number",
    ),
    SettingSpec(
        "collect_blocked_domains",
        ["t.co", "bit.ly", "lnkd.in", "buff.ly"],
        "collect", "域名黑名单",
        "短链跳转站与内容农场。命中即丢弃。",
        "array",
    ),
)

# --------------------------------------------------------------------- X（推特）
_X: tuple[SettingSpec, ...] = (
    SettingSpec(
        "x_backend_order",
        ["official", "relay", "rsshub", "nitter"],
        "x", "X 取数后端优先级",
        "按顺序尝试，第一个成功即返回。official 需要官方 Bearer Token；"
        "relay 是第三方中转 API；rsshub / nitter 无需凭据，可零成本起步。",
        "array",
    ),
    SettingSpec(
        "x_bearer_token", "", "x", "X 官方 API Bearer Token",
        "developer.x.com 申请。留空则自动跳过 official 后端。",
        "secret",
    ),
    SettingSpec(
        "x_relay_base_url", "", "x", "第三方中转 API 地址",
        "形如 https://api.twitterapi.io。留空则跳过 relay 后端。",
        "string",
    ),
    SettingSpec(
        "x_relay_api_key", "", "x", "第三方中转 API Key", "", "secret",
    ),
    SettingSpec(
        "x_relay_auth_style", "x-api-key", "x", "中转 API 鉴权方式",
        "x-api-key（放请求头 X-API-Key）| bearer（Authorization: Bearer）| query（拼在 URL 上）。",
        "string",
    ),
    SettingSpec(
        "x_relay_timeline_path",
        "/twitter/user/last_tweets?userName={handle}",
        "x", "中转 API 时间线路径",
        "不同厂商路径不同，按其文档填写。{handle} 会被替换为账号名。",
        "string",
    ),
    SettingSpec(
        "x_relay_search_path",
        "/twitter/tweet/advanced_search?query={query}",
        "x", "中转 API 搜索路径",
        "{query} 会被 URL 编码后替换。",
        "string",
    ),
    SettingSpec(
        "x_rsshub_base_url", "https://rsshub.app", "x", "RSSHub 实例地址",
        "公共实例限流较严，长期使用建议自建后改成自己的地址。",
        "string",
    ),
    SettingSpec(
        "x_rsshub_route_template", "/twitter/user/{handle}", "x", "RSSHub 路由模板",
        "自建实例若改过路由前缀，在此调整。{handle} 会被替换为账号名。",
        "string",
    ),
    SettingSpec(
        "x_nitter_instances",
        ["https://nitter.privacydev.net", "https://nitter.poast.org"],
        "x", "Nitter 实例列表",
        "公共 Nitter 实例存活率不稳定，会依次尝试。全部失败时该源本轮跳过。",
        "array",
    ),
)

# --------------------------------------------------------------------- 社区源
_COMMUNITY: tuple[SettingSpec, ...] = (
    SettingSpec(
        "github_token", "", "community", "GitHub Token（可选）",
        "匿名调用限 60 次/小时，配置后升至 5000 次/小时。只需 public_repo 读权限。",
        "secret",
    ),
    SettingSpec(
        "hn_min_points", 100, "community", "Hacker News 最低分数",
        "低于此分数的帖子不入库。AI 相关话题在 HN 上过百分基本等于有讨论价值。",
        "number",
    ),
    SettingSpec(
        "reddit_min_upvotes", 150, "community", "Reddit 最低赞数",
        "r/LocalLLaMA 这类高活跃版块的日常帖普遍几十赞，150 是「值得一看」的分界。",
        "number",
    ),
    SettingSpec(
        "x_min_engagement", 20, "x", "X 最低互动量",
        "点赞 + 转推之和低于此值的推文视为无声量。官方账号不受此限制。",
        "number",
    ),
)

# --------------------------------------------------------------------- 甄别与成稿
_PIPELINE: tuple[SettingSpec, ...] = (
    SettingSpec(
        "triage_min_value_score", 60, "pipeline", "AI 甄别通过分数线",
        "0-100。低于此分的素材判为「没有信息增量」，不进入成稿。调低会增加产量与噪音。",
        "number",
    ),
    SettingSpec(
        "triage_batch_size", 12, "pipeline", "甄别批量条数",
        "一次请求送多少条给 LLM 打分。太大容易触发输出截断。",
        "number",
    ),
    SettingSpec(
        "daily_story_cap", 12, "pipeline", "每日成稿上限（篇）",
        "宁缺毋滥：每天十来篇高质量解读比五十篇流水账更符合「5 分钟看完」的定位。",
        "number",
    ),
    SettingSpec(
        "cluster_similarity_threshold", 72, "pipeline", "聚类相似度阈值",
        "0-100。同一件事的多条素材会被归并为一个选题，阈值越低归并越激进。",
        "number",
    ),
    SettingSpec(
        "originality_max_overlap", 0.18, "pipeline", "原创度红线（字面重合度）",
        "成稿与任一来源的最长连续重合占比超过此值，不会自动发布，转人工复核。",
        "number",
    ),
    SettingSpec(
        "auto_publish", False, "pipeline", "质检通过后自动发布",
        "关闭时所有成稿进入后台审稿队列，人工点发布。首次上线建议先关。",
        "boolean",
    ),
)

# --------------------------------------------------------------------- 站点
_SITE: tuple[SettingSpec, ...] = (
    SettingSpec(
        "site_tagline_zh", "追踪全球前沿 AI 的信息差", "site", "站点标语（中文）", "", "string",
    ),
    SettingSpec(
        "site_tagline_en", "Tracking the AI frontier, before it trends", "site",
        "站点标语（英文）", "", "string",
    ),
    SettingSpec(
        "allow_registration", True, "site", "开放注册",
        "关闭后仅管理员可在后台创建账号。",
        "boolean",
    ),
    SettingSpec(
        "feed_page_size", 20, "site", "首页每页条数", "", "number",
    ),
)

DEFAULTS: tuple[SettingSpec, ...] = _COLLECT + _X + _COMMUNITY + _PIPELINE + _SITE

SPECS: dict[str, SettingSpec] = {spec.key: spec for spec in DEFAULTS}

#: secret 类型的键集合。写入前加密，读取时按需解密，接口只回传掩码。
SECRET_KEYS: frozenset[str] = frozenset(
    spec.key for spec in DEFAULTS if spec.value_type == "secret"
)


# ------------------------------------------------------------------ 默认值登记
async def ensure_defaults(session: AsyncSession) -> int:
    """把 DEFAULTS 里尚未入库的键补齐（幂等，启动时调用）。

    用 ON CONFLICT DO NOTHING 而不是「先查后插」：多容器同时启动时，
    先查后插会撞主键冲突让整个启动流程失败。
    """
    rows = [
        {
            "key": spec.key,
            # secret 的默认值一律是空字符串，不需要加密
            "value": spec.default,
            "group": spec.group,
            "label": spec.label,
            "description": spec.description or None,
            "value_type": spec.value_type,
            "is_system": spec.is_system,
        }
        for spec in DEFAULTS
    ]
    stmt = pg_insert(Setting).values(rows).on_conflict_do_nothing(index_elements=["key"])
    result = await session.execute(stmt)
    inserted = result.rowcount or 0
    if inserted:
        await invalidate_prefix(_CACHE_KEY)
        logger.info("补齐 %d 项默认配置", inserted)
    return inserted


# ------------------------------------------------------------------ 读
async def load_all(*, use_cache: bool = True) -> dict[str, Any]:
    """全量读取「键 → 原始存储值」。secret 保持密文形态。

    整表一次读完再缓存，而不是每个键一次查询：这张表只有几十行，
    一次 SELECT 比 N 次 Redis GET 都便宜，且能保证同一次流水线里配置一致。
    """
    if use_cache:
        hit = await cache_get(_CACHE_KEY)
        if isinstance(hit, dict):
            return hit

    values: dict[str, Any] = {spec.key: spec.default for spec in DEFAULTS}
    try:
        async with session_scope() as session:
            rows = (await session.execute(select(Setting.key, Setting.value))).all()
        for key, value in rows:
            values[key] = value
    except Exception as exc:
        # 库读不到就用默认值继续跑。配置服务不能成为新的单点故障。
        logger.warning("读取配置失败，本次使用默认值：%s", exc)
        return values

    await cache_set(_CACHE_KEY, values, _CACHE_TTL)
    return values


async def get_setting(key: str, default: Any = None) -> Any:
    """读单项。secret 类型返回**解密后的明文**，仅供服务端调用。"""
    values = await load_all()
    raw = values.get(key)
    if raw is None or raw == "":
        spec = SPECS.get(key)
        fallback = default if default is not None else (spec.default if spec else None)
        return "" if key in SECRET_KEYS and fallback is None else fallback
    if key in SECRET_KEYS:
        return decrypt_secret(str(raw)) or ""
    return raw


async def get_int(key: str, default: int = 0) -> int:
    value = await get_setting(key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        # 后台把数字项填成了空串/文字：用默认值而不是让流水线崩掉
        logger.warning("配置 %s 不是合法整数（%r），改用默认值 %s", key, value, default)
        return default


async def get_float(key: str, default: float = 0.0) -> float:
    value = await get_setting(key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        logger.warning("配置 %s 不是合法数字（%r），改用默认值 %s", key, value, default)
        return default


async def get_bool(key: str, default: bool = False) -> bool:
    value = await get_setting(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value) if value is not None else default


async def get_str(key: str, default: str = "") -> str:
    value = await get_setting(key, default)
    return str(value).strip() if value is not None else default


async def get_list(key: str, default: list[Any] | None = None) -> list[Any]:
    """数组项。容忍后台把数组填成了逗号分隔的字符串。"""
    value = await get_setting(key, default)
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return list(default or [])


async def get_str_list(key: str, default: list[str] | None = None) -> list[str]:
    return [str(v).strip() for v in await get_list(key, default) if str(v).strip()]


# ------------------------------------------------------------------ 写
async def set_setting(session: AsyncSession, key: str, value: Any) -> Any:
    """写单项。secret 自动加密；空串表示「保持原值不变」。

    返回实际入库的值，便于审计日志记录（secret 会是密文，不会泄漏明文）。
    """
    spec = SPECS.get(key)
    stored = value

    if key in SECRET_KEYS:
        text = "" if value is None else str(value)
        if not text.strip():
            # 前端展示的是掩码，提交空串意味着「没改」，不能把已有 Key 清掉
            return None
        stored = encrypt_secret(text.strip())
    elif spec is not None:
        stored = _coerce(spec, value)

    existing = await session.get(Setting, key)
    if existing is None:
        session.add(
            Setting(
                key=key,
                value=stored,
                group=spec.group if spec else "general",
                label=spec.label if spec else key,
                description=spec.description if spec else None,
                value_type=spec.value_type if spec else "string",
                is_system=spec.is_system if spec else False,
            )
        )
    else:
        existing.value = stored

    return stored


async def set_many(session: AsyncSession, payload: dict[str, Any]) -> list[str]:
    """批量写。返回实际写入的键列表（供审计日志；被跳过的空 secret 不在其中）。"""
    changed = [k for k, v in payload.items() if await set_setting(session, k, v) is not None]
    await session.flush()
    return changed


async def clear_setting(session: AsyncSession, key: str) -> None:
    """把某项重置为默认值。secret 则彻底清空。"""
    existing = await session.get(Setting, key)
    if existing is None:
        return
    spec = SPECS.get(key)
    if spec is None:
        await session.delete(existing)
    else:
        existing.value = spec.default
    await session.flush()


async def invalidate() -> None:
    """配置写入提交后调用，让所有容器在下一次读取时拿到新值。"""
    await invalidate_prefix(_CACHE_KEY)


def _coerce(spec: SettingSpec, value: Any) -> Any:
    """按声明的类型收敛前端传来的值。

    前端表单里一切都是字符串，而这些值会被流水线直接当数字/布尔用。
    在写入口做一次转换，读取侧就不必到处 try/except。
    """
    if spec.value_type == "number":
        if isinstance(value, bool):
            return int(value)
        try:
            number = float(value)
        except (TypeError, ValueError):
            return spec.default
        return int(number) if isinstance(spec.default, int) else number
    if spec.value_type == "boolean":
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if spec.value_type == "array":
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return [p.strip() for p in value.split(",") if p.strip()]
        return spec.default
    if spec.value_type in {"string", "text"}:
        return "" if value is None else str(value)
    return value
