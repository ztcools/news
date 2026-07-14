"""AI 分析层的输入 / 输出契约（与具体 LLM 供应商解耦）。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SourceContext(BaseModel):
    name: str
    tier: int
    url: str
    published_at: str | None = None
    text: str = ""


class AnalysisInput(BaseModel):
    """交给 provider 的结构化事件上下文。"""

    title: str
    entities: list[str] = Field(default_factory=list)
    primary_url: str
    sources: list[SourceContext] = Field(default_factory=list)


class TagSuggestion(BaseModel):
    name: str
    # company | technology | topic
    kind: str = "topic"


class AnalysisResult(BaseModel):
    """provider 产出的多字段分析（对应 Event 的展示字段）。"""

    title: str
    one_liner: str
    summary: str
    why_matters: str
    impact: str
    audience: str
    future_trend: str
    recommendation_score: int = Field(ge=0, le=100)
    importance: int = Field(ge=0, le=100)
    tags: list[TagSuggestion] = Field(default_factory=list)

    # 中文翻译字段
    title_cn: str = ""
    one_liner_cn: str = ""
    summary_cn: str = ""
    why_matters_cn: str = ""
    impact_cn: str = ""
    audience_cn: str = ""
    future_trend_cn: str = ""
