"""媒体代理：转发 Twitter 视频到前端，解决 CORS。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
import httpx

router = APIRouter(prefix="/api/media", tags=["media"])

_client = httpx.AsyncClient(timeout=httpx.Timeout(60.0), follow_redirects=True)


@router.get("/video")
async def video_proxy(url: str = Query(...)):
    try:
        resp = await _client.get(url)
        resp.raise_for_status()
    except Exception:
        raise HTTPException(status_code=404, detail="Video not found")

    return StreamingResponse(
        resp.aiter_bytes(),
        media_type=resp.headers.get("content-type", "video/mp4"),
        headers={
            "Cache-Control": "public, max-age=86400",
            "Accept-Ranges": "bytes",
        },
    )
