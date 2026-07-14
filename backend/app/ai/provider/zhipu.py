"""智谱 GLM provider（OpenAI 兼容接口，通过 httpx 调用）。"""
from __future__ import annotations

import json
import logging

import httpx

from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.ai.provider.base import LLMProvider
from app.ai.schemas import AnalysisInput, AnalysisResult
from app.core.config import settings

logger = logging.getLogger(__name__)


class ZhipuProvider(LLMProvider):
    name = "zhipu"

    def __init__(self) -> None:
        if not settings.zhipu_api_key:
            raise RuntimeError("未配置 ZHIPU_API_KEY，无法启用 Zhipu provider")
        self._api_key = settings.zhipu_api_key
        self._model = settings.zhipu_model
        self._url = f"{settings.zhipu_api_base}/chat/completions"
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120.0))

    async def analyze(self, payload: AnalysisInput) -> AnalysisResult:
        user_prompt = build_user_prompt(payload)
        resp = await self._client.post(
            self._url,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self._model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": 4096,
                "temperature": 0.3,
            },
        )
        if resp.status_code != 200:
            logger.error("智谱 API 返回 %d: %s", resp.status_code, resp.text[:500])
            raise RuntimeError(f"智谱 API error {resp.status_code}")

        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        result = self._extract_json(text)
        return AnalysisResult.model_validate(result)

    @staticmethod
    def _extract_json(text: str) -> dict:
        text = text.strip()
        if text.startswith("```"):
            text = text.split("```", 2)[1]
            if text.startswith("json"):
                text = text[4:]
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            text = text[start : end + 1]
        return json.loads(text)
