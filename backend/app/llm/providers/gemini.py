"""Google Gemini generateContent 协议。

与前两者差异最大的一个：
1. 模型名进 URL 路径，不在请求体里
2. 鉴权用 `x-goog-api-key` 头（也支持 ?key= 查询串，但头更不易泄进日志）
3. 角色名叫 `user`/`model`，且内容是 `parts` 数组
4. system 走独立的 `systemInstruction`
5. 生成参数收在 `generationConfig` 里
6. 原生支持 `responseMimeType: application/json`——三者中对 JSON 约束最强
"""

from __future__ import annotations

from typing import Any

from app.llm.base import BaseProvider, ProviderSpec
from app.llm.types import ChatMessage, LLMResult, LLMUpstreamError
from app.models.base import ProviderKind


class GeminiProvider(BaseProvider):
    kind = ProviderKind.GEMINI

    def endpoint(self, spec: ProviderSpec) -> str:
        base = spec.base_url.rstrip("/")
        if ":generateContent" in base:
            return base
        # 兼容两种填法：填到 /v1beta 或填到 /v1beta/models
        if not base.endswith("/models"):
            base = f"{base}/models"
        return f"{base}/{spec.model}:generateContent"

    def headers(self, spec: ProviderSpec) -> dict[str, str]:
        h = {
            "x-goog-api-key": spec.api_key,
            "Content-Type": "application/json",
        }
        extra_headers = spec.extra.get("headers") if isinstance(spec.extra, dict) else None
        if isinstance(extra_headers, dict):
            h.update({str(k): str(v) for k, v in extra_headers.items()})
        return h

    def build_payload(self, spec: ProviderSpec, messages: list[ChatMessage]) -> dict[str, Any]:
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                # 协议里助手角色叫 model
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]

        generation: dict[str, Any] = {
            "temperature": spec.temperature,
            "maxOutputTokens": spec.max_tokens,
        }
        if spec.json_mode:
            generation["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if spec.enable_web_search:
            payload["tools"] = [{"google_search": {}}]
        return payload

    def parse_response(self, spec: ProviderSpec, data: dict[str, Any]) -> LLMResult:
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            # 被安全策略整体拦截时没有 candidates，只有 promptFeedback。
            # 这属于「这条素材触发了内容策略」，要能在后台看到原因。
            feedback = data.get("promptFeedback") or {}
            reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
            if reason:
                raise LLMUpstreamError(f"请求被内容安全策略拦截：{reason}")
            raise LLMUpstreamError(f"响应缺少 candidates：{str(data)[:400]}")

        first = candidates[0] or {}
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))

        return LLMResult(
            text=text.strip(),
            usage=self._usage(data, "promptTokenCount", "candidatesTokenCount"),
            model=str(data.get("modelVersion") or spec.model),
            finish_reason=first.get("finishReason"),
            raw=data,
        )
