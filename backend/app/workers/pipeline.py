"""端到端管道：抓取 → 直接发布 → AI 分析（中英双语）。

v1 简化：不再做启发式聚合，每条一手来源帖子直接发布为独立事件。
"""

from __future__ import annotations

import logging

from app.ai.analyzer import analyze_pending
from app.core.database import AsyncSessionLocal
from app.events.publisher import publish_all
from app.ingestion.seeding import seed_sources
from app.ingestion.service import ingest_all

logger = logging.getLogger(__name__)


async def run_pipeline(analyze_limit: int = 20) -> dict:
    """完整跑一轮：种子 → 抓取 → 直接发布 → AI 分析。"""
    result: dict = {}

    async with AsyncSessionLocal() as db:
        await seed_sources(db)

    async with AsyncSessionLocal() as db:
        result["ingestion"] = await ingest_all(db)

    async with AsyncSessionLocal() as db:
        result["published"] = await publish_all(db)

    async with AsyncSessionLocal() as db:
        result["analyzed"] = await analyze_pending(db, limit=analyze_limit)

    logger.info("管道完成：%s", result)
    return result
