"""定时 worker：按配置间隔运行端到端管道。

以独立容器进程运行（见 docker-compose 的 worker 服务）。
"""
from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import settings
from app.workers.pipeline import run_pipeline

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("worker")


async def _job() -> None:
    try:
        await run_pipeline()
    except Exception:
        logger.exception("管道运行出错")


async def main() -> None:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _job,
        trigger=IntervalTrigger(seconds=settings.ingestion_interval_seconds),
        id="pipeline",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("Worker 启动，间隔 %d 秒", settings.ingestion_interval_seconds)

    # 启动即先跑一轮，避免冷启动空数据
    await _job()

    # 阻塞常驻
    stop = asyncio.Event()
    await stop.wait()


if __name__ == "__main__":
    asyncio.run(main())
