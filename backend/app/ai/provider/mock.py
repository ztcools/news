"""Mock provider — 原文直传不做翻译。"""
from __future__ import annotations

from app.ai.provider.base import LLMProvider
from app.ai.schemas import AnalysisInput, AnalysisResult


class MockProvider(LLMProvider):
    name = "mock"

    async def analyze(self, payload: AnalysisInput) -> AnalysisResult:
        source_text = " ".join(s.text for s in payload.sources)
        return AnalysisResult(
            title=payload.title,
            title_cn=payload.title,
            content_cn=source_text,
        )
