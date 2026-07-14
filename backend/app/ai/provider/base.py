"""LLMProvider 抽象：AI 分析引擎的可替换后端。

切换供应商只需实现本接口并在 factory 注册；上层 analyzer 不感知具体实现。
"""
from __future__ import annotations

import abc

from app.ai.schemas import AnalysisInput, AnalysisResult


class LLMProvider(abc.ABC):
    """将聚合后的事件上下文转化为结构化多字段分析。"""

    #: 标识（写入 Event.analysis_provider，便于溯源）
    name: str = "base"

    @abc.abstractmethod
    async def analyze(self, payload: AnalysisInput) -> AnalysisResult:
        raise NotImplementedError
