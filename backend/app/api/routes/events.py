"""事件路由：首页三模块、详情、按标签、按实体。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.events import queries
from app.schemas.event import EventDetailOut, EventSummaryOut
from app.schemas.serialize import to_detail, to_summary

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("/today", response_model=list[EventSummaryOut])
async def today(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    events = await queries.list_today(db, limit=limit)
    return [to_summary(e) for e in events]


@router.get("/trending", response_model=list[EventSummaryOut])
async def trending(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    events = await queries.list_trending(db, limit=limit)
    return [to_summary(e) for e in events]


@router.get("/latest", response_model=list[EventSummaryOut])
async def latest(
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    events = await queries.list_latest(db, limit=limit, offset=offset)
    return [to_summary(e) for e in events]


@router.get("/by-tag/{tag_slug}", response_model=list[EventSummaryOut])
async def by_tag(
    tag_slug: str,
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    events = await queries.list_by_tag(db, tag_slug, limit=limit)
    return [to_summary(e) for e in events]


@router.get("/{slug}", response_model=EventDetailOut)
async def detail(slug: str, db: AsyncSession = Depends(get_db)):
    event = await queries.get_detail(db, slug)
    if event is None:
        raise HTTPException(status_code=404, detail="事件不存在")
    related = await queries.related_events(db, event)
    return to_detail(event, related)
