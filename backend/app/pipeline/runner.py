"""编排：把四个阶段串起来，全程留痕，并保证同一时刻只跑一份。

为什么需要一个独立的编排层，而不是让 worker 依次 await 四个函数：

1. **互斥**。定时任务与后台「立即运行」可能同时触发。没有锁，两边会
   抓同一批源、送同一批素材去审——重复消耗的是真金白银的 token。
2. **留痕**。每一轮抓了多少、丢了多少、花了多少 token 必须落库。
   没有这张运行记录，调阈值只能靠猜，「今天怎么一篇都没出」也无从排查。
3. **部分成功**。撰稿失败不该让采集的成果回滚。因此每个阶段独立成功/失败，
   整轮状态取 success / partial / failed 三态，而不是「有异常就全废」。

留痕在 finally 里写，且写库失败只记日志不抛：流水线的产出已经落库了，
不能因为「记录这次运行」失败而让调用方以为整轮失败。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.connectors.base import build_context
from app.core.cache import invalidate_prefix
from app.core.database import session_scope
from app.core.redis import distributed_lock
from app.models.base import RunKind, RunStatus
from app.models.ops import PipelineRun

# 一律从子模块直接导入函数，且改名成动词短语。不写
# `from app.pipeline import collect as collect_stage`：包的 __init__ 若哪天
# 又把同名函数导出到包级别，那种写法拿到的就是函数而不是模块，
# `collect_stage.collect(...)` 会在运行时才炸。
from app.pipeline.cluster import build_clusters
from app.pipeline.collect import collect as collect_items
from app.pipeline.synthesize import synthesize as write_stories
from app.pipeline.triage import triage as triage_items

logger = logging.getLogger(__name__)

#: 锁的 TTL。一整轮（抓取 + 甄别 + 撰稿十来篇）在 2C4G 上跑到二十分钟属正常，
#: 给 40 分钟的余量；进程被 kill 时靠 TTL 自动释放，不会永久卡死。
_LOCK_TTL = 2400

#: 单阶段锁的 TTL。只跑采集或只跑甄别时用，短一些让误锁尽快自愈。
_STAGE_LOCK_TTL = 900


@dataclass(slots=True)
class RunReport:
    """一轮运行的结果。API 直接把它序列化回后台。"""

    run_id: int | None = None
    kind: str = RunKind.FULL
    status: str = RunStatus.SUCCESS
    stats: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    steps: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "kind": self.kind,
            "status": self.status,
            "stats": self.stats,
            "usage": self.usage,
            "steps": self.steps,
            "errors": self.errors[:20],
            "duration_seconds": round(self.duration_seconds, 2),
        }


class _Recorder:
    """按阶段累计计数与耗时，最后一次性写进 pipeline_runs。"""

    def __init__(self, kind: str, trigger: str, user_id: int | None) -> None:
        self.report = RunReport(kind=kind)
        self.trigger = trigger
        self.user_id = user_id
        self._t0 = time.monotonic()

    def step(self, name: str, stats: dict[str, Any], errors: list[str], elapsed: float) -> None:
        self.report.steps.append(
            {
                "name": name,
                "seconds": round(elapsed, 2),
                "stats": stats,
                # 错误只留前几条：一个源批量失败时能刷出几十条同样的信息，
                # 全塞进 JSONB 会把这张表撑大，对排查却没有额外帮助
                "errors": errors[:5],
            }
        )
        self.report.stats[name] = stats
        self.report.errors.extend(f"[{name}] {e}" for e in errors[:5])

    def usage(self, role: str, calls: int, input_tokens: int, output_tokens: int) -> None:
        u = self.report.usage
        u[f"{role}_calls"] = u.get(f"{role}_calls", 0) + calls
        u["input_tokens"] = u.get("input_tokens", 0) + input_tokens
        u["output_tokens"] = u.get("output_tokens", 0) + output_tokens

    async def finish(self, status: str, error: str | None = None) -> RunReport:
        self.report.status = status
        self.report.duration_seconds = time.monotonic() - self._t0
        try:
            async with session_scope() as session:
                run = PipelineRun(
                    kind=self.report.kind,
                    status=status,
                    trigger=self.trigger,
                    triggered_by_id=self.user_id,
                    finished_at=datetime.now(UTC),
                    duration_seconds=round(self.report.duration_seconds, 2),
                    stats=self.report.stats,
                    usage=self.report.usage,
                    steps=self.report.steps,
                    error=error or ("；".join(self.report.errors[:5]) or None),
                )
                session.add(run)
                await session.flush()
                self.report.run_id = run.id
        except Exception:  # noqa: BLE001 - 记录失败不能改变流水线的结论
            logger.exception("写入运行记录失败（流水线产出不受影响）")
        return self.report


# ------------------------------------------------------------------ 单阶段
async def run_collect(*, trigger: str = "cron", user_id: int | None = None,
                      source_ids: list[int] | None = None, force: bool = False) -> RunReport:
    """只跑采集。后台「立即抓取这个源」走这里。"""
    recorder = _Recorder(RunKind.COLLECT, trigger, user_id)
    async with distributed_lock("pipeline:collect", ttl_seconds=_STAGE_LOCK_TTL) as owned:
        if not owned:
            return await _skip(recorder, "已有采集任务在执行")
        ctx = await build_context()
        t0 = time.monotonic()
        stats = await collect_items(source_ids=source_ids, force=force, ctx=ctx)
        recorder.step("collect", stats.as_dict(), stats.errors, time.monotonic() - t0)
    status = RunStatus.PARTIAL if stats.errors else RunStatus.SUCCESS
    return await recorder.finish(status)


async def run_triage(*, trigger: str = "cron", user_id: int | None = None) -> RunReport:
    """只跑甄别。后台调完分数线后想立刻看效果时用。"""
    recorder = _Recorder(RunKind.TRIAGE, trigger, user_id)
    async with distributed_lock("pipeline:triage", ttl_seconds=_STAGE_LOCK_TTL) as owned:
        if not owned:
            return await _skip(recorder, "已有甄别任务在执行")
        ctx = await build_context()
        t0 = time.monotonic()
        stats = await triage_items(ctx=ctx)
        recorder.step("triage", stats.as_dict(), stats.errors, time.monotonic() - t0)
        recorder.usage(
            "triage", stats.usage.calls,
            stats.usage.input_tokens, stats.usage.output_tokens,
        )
    return await recorder.finish(_status_of(stats.skipped, stats.errors))


async def run_synthesize(*, trigger: str = "cron", user_id: int | None = None,
                         limit: int | None = None) -> RunReport:
    """只跑聚类 + 撰稿。这两步不拆开：聚类不落库，拆开就没有中间产物可传。"""
    recorder = _Recorder(RunKind.SYNTHESIZE, trigger, user_id)
    async with distributed_lock("pipeline:synthesize", ttl_seconds=_LOCK_TTL) as owned:
        if not owned:
            return await _skip(recorder, "已有撰稿任务在执行")
        ctx = await build_context()

        t0 = time.monotonic()
        clusters, cluster_stats = await build_clusters(ctx=ctx, limit=limit)
        recorder.step("cluster", cluster_stats.as_dict(), [], time.monotonic() - t0)

        t0 = time.monotonic()
        stats = await write_stories(clusters, ctx=ctx)
        recorder.step("synthesize", stats.as_dict(), stats.errors, time.monotonic() - t0)
        recorder.usage(
            "writer", stats.usage.calls,
            stats.usage.input_tokens, stats.usage.output_tokens,
        )
    if stats.created:
        await _invalidate_public_cache()
    return await recorder.finish(_status_of(stats.skipped, stats.errors))


# ------------------------------------------------------------------ 全流程
async def run_full(*, trigger: str = "cron", user_id: int | None = None) -> RunReport:
    """采集 → 甄别 → 聚类 → 撰稿，一轮走完。

    每个阶段的异常都在这里被吃掉并记进 steps，因为后面的阶段仍可能有事可做：
    采集挂了，库里昨天剩的素材照样能审、能写。真正「什么都没做」才算 failed。
    """
    recorder = _Recorder(RunKind.FULL, trigger, user_id)
    async with distributed_lock("pipeline:full", ttl_seconds=_LOCK_TTL) as owned:
        if not owned:
            return await _skip(recorder, "已有流水线任务在执行")

        ctx = await build_context()
        fatal: list[str] = []
        produced = 0

        t0 = time.monotonic()
        try:
            c_stats = await collect_items(ctx=ctx)
            recorder.step("collect", c_stats.as_dict(), c_stats.errors, time.monotonic() - t0)
        except Exception as exc:  # noqa: BLE001
            logger.exception("采集阶段异常")
            fatal.append(f"collect: {exc!r}")
            recorder.step("collect", {}, [repr(exc)], time.monotonic() - t0)

        t0 = time.monotonic()
        try:
            t_stats = await triage_items(ctx=ctx)
            recorder.step("triage", t_stats.as_dict(), t_stats.errors, time.monotonic() - t0)
            recorder.usage(
                "triage", t_stats.usage.calls,
                t_stats.usage.input_tokens, t_stats.usage.output_tokens,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("甄别阶段异常")
            fatal.append(f"triage: {exc!r}")
            recorder.step("triage", {}, [repr(exc)], time.monotonic() - t0)

        t0 = time.monotonic()
        try:
            clusters, cl_stats = await build_clusters(ctx=ctx)
            recorder.step("cluster", cl_stats.as_dict(), [], time.monotonic() - t0)
        except Exception as exc:  # noqa: BLE001
            logger.exception("聚类阶段异常")
            fatal.append(f"cluster: {exc!r}")
            recorder.step("cluster", {}, [repr(exc)], time.monotonic() - t0)
            clusters = []

        t0 = time.monotonic()
        try:
            s_stats = await write_stories(clusters, ctx=ctx)
            recorder.step("synthesize", s_stats.as_dict(), s_stats.errors, time.monotonic() - t0)
            recorder.usage(
                "writer", s_stats.usage.calls,
                s_stats.usage.input_tokens, s_stats.usage.output_tokens,
            )
            produced = s_stats.created
        except Exception as exc:  # noqa: BLE001
            logger.exception("撰稿阶段异常")
            fatal.append(f"synthesize: {exc!r}")
            recorder.step("synthesize", {}, [repr(exc)], time.monotonic() - t0)

    if produced:
        await _invalidate_public_cache()

    if len(fatal) >= 4:
        status = RunStatus.FAILED
    elif fatal or recorder.report.errors:
        status = RunStatus.PARTIAL
    else:
        status = RunStatus.SUCCESS
    return await recorder.finish(status, error="；".join(fatal[:3]) or None)


# ------------------------------------------------------------------ 小工具
async def _skip(recorder: _Recorder, reason: str) -> RunReport:
    """被锁挡住时的返回。

    记成 skipped 而不是 failed：这是并发保护正常生效，后台不该因此报红。
    """
    logger.info("流水线跳过：%s", reason)
    recorder.report.errors.append(reason)
    return await recorder.finish(RunStatus.SKIPPED)


def _status_of(skipped: bool, errors: list[str]) -> str:
    if skipped:
        return RunStatus.SKIPPED
    return RunStatus.PARTIAL if errors else RunStatus.SUCCESS


async def _invalidate_public_cache() -> None:
    """有新稿发布/入队时清掉前台缓存。

    只在真的产出了成稿时调用：首页缓存 TTL 只有几分钟，
    每轮无条件清一次反而会让空跑的定时任务不断打穿缓存。
    """
    await invalidate_prefix("feed", "story", "digest", "stats")
