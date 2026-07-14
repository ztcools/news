"""Anthropic Claude provider（接口就绪，填入 API key 即可启用）。"""
from __future__ import annotations

import json
import logging

from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.ai.provider.base import LLMProvider
from app.ai.schemas import AnalysisInput, AnalysisResult
from app.core.config import settings

logger = logging.getLogger(__name__)


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self) -> None:
        if not settings.anthropic_api_key:
            raise RuntimeError("未配置 ANTHROPIC_API_KEY，无法启用 Anthropic provider")
        # 延迟导入，避免未使用时的依赖开销
        from anthropic import AsyncAnthropic

        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)
        self._model = settings.anthropic_model

    async def analyze(self, payload: AnalysisInput) -> AnalysisResult:
        user_prompt = build_user_prompt(payload)
        message = await self._client.messages.create(
            model=self._model,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        text = "".join(
            block.text for block in message.content if block.type == "text"
        )
        data = self._extract_json(text)
        return AnalysisResult.model_validate(data)

    @staticmethod
    def _extract_json(text: str) -> dict:
        text = text.strip()
        # 容错：剥离可能的 ```json 包裹
        if text.startswith("```"):
            text = text.split("```", 2)[1]
            if text.startswith("json"):
                text = text[4:]
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            text = text[start : end + 1]
        return json.loads(text)
