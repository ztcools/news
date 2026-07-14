"""搜索路由：Postgres 全文检索。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.events import queries
from app.schemas.event import EventSummaryOut
from app.schemas.serialize import to_summary

router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("", response_model=list[EventSummaryOut])
async def search(
    q: str = Query(..., min_length=1, description="搜索关键词"),
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    events = await queries.search_events(db, q, limit=limit)
    return [to_summary(e) for e in events]
