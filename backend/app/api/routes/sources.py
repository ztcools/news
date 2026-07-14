"""数据源路由：列出接入的源；管理触发一次管道运行。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, get_db
from app.models.event import Event, EventStatus
from app.models.source import Source
from app.workers.pipeline import run_pipeline

router = APIRouter(prefix="/api/sources", tags=["sources"])


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    type: str
    tier: int
    entity: str | None = None
    enabled: bool
    last_fetched_at: datetime | None = None


@router.get("", response_model=list[SourceOut])
async def list_sources(db: AsyncSession = Depends(get_db)):
    sources = (
        await db.scalars(select(Source).order_by(Source.tier, Source.name))
    ).all()
    return list(sources)


@router.post("/refresh")
async def refresh():
    """手动触发一次完整管道（抓取→聚合→分析）。用于联调与冷启动。"""
    result = await run_pipeline()
    return {"status": "ok", "result": result}


@router.post("/reanalyze")
async def reanalyze():
    """重置所有已分析事件为待分析状态，然后触发完整管道重新分析。
    用于切换 LLM provider 后回填新的分析字段（如双语翻译）。
    """
    async with AsyncSessionLocal() as db:
        stmt = (
            update(Event)
            .where(Event.status == EventStatus.ANALYZED)
            .values(status=EventStatus.PENDING_ANALYSIS)
        )
        result = await db.execute(stmt)
        await db.commit()
        reset_count = result.rowcount

    pipeline_result = await run_pipeline(analyze_limit=30)
    return {
        "status": "ok",
        "reset_count": reset_count,
        "pipeline": pipeline_result,
    }
