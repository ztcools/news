"""标签路由：分类导航（公司 / 技术 / 主题）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.schemas.event import TagWithCountOut
from app.tags.service import list_tags_with_counts

router = APIRouter(prefix="/api/tags", tags=["tags"])


@router.get("", response_model=list[TagWithCountOut])
async def list_tags(
    kind: str | None = Query(None, description="company | technology | topic"),
    db: AsyncSession = Depends(get_db),
):
    rows = await list_tags_with_counts(db, kind=kind)
    return [
        TagWithCountOut(
            slug=tag.slug, name=tag.name, kind=tag.kind, event_count=count
        )
        for tag, count in rows
    ]
