"""端到端管道：抓取 → 聚合 → AI 分析。

被定时 worker 与管理触发接口共用，保证行为一致。
"""
from __future__ import annotations

import logging

from app.ai.analyzer import analyze_pending
from app.core.database import AsyncSessionLocal
from app.events.aggregator import aggregate_pending
from app.ingestion.seeding import seed_sources
from app.ingestion.service import ingest_all

logger = logging.getLogger(__name__)


async def run_pipeline(analyze_limit: int = 30) -> dict:
    """完整跑一轮。每个阶段使用独立会话，阶段间提交隔离。"""
    result: dict = {}

    async with AsyncSessionLocal() as db:
        await seed_sources(db)

    async with AsyncSessionLocal() as db:
        result["ingestion"] = await ingest_all(db)

    async with AsyncSessionLocal() as db:
        result["aggregation"] = await aggregate_pending(db)

    async with AsyncSessionLocal() as db:
        result["analyzed"] = await analyze_pending(db, limit=analyze_limit)

    logger.info("管道完成：%s", result)
    return result
