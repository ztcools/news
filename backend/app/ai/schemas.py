"""AI 分析层输入/输出契约 — 仅双语翻译。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SourceContext(BaseModel):
    name: str
    tier: int
    url: str
    published_at: str | None = None
    text: str = ""


class AnalysisInput(BaseModel):
    title: str
    entities: list[str] = Field(default_factory=list)
    primary_url: str
    sources: list[SourceContext] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    title: str
    title_cn: str = ""
    content_cn: str = ""
