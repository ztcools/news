"""FastAPI 应用入口。"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import events, media, search, sources, tags
from app.core.config import settings

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

app = FastAPI(
    title="全球 AI Intelligence 平台 API",
    version="0.1.0",
    description="帮助开发者每天 5 分钟了解全球 AI 与软件工程最新动态。",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(events.router)
app.include_router(tags.router)
app.include_router(search.router)
app.include_router(sources.router)
app.include_router(media.router)

app.mount("/static", StaticFiles(directory="/app/static"), name="static")


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}
