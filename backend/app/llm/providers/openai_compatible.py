"""OpenAI Chat Completions 协议。

覆盖面最广的一种：OpenAI 官方、DeepSeek、Kimi、通义、智谱、OpenRouter、
以及所有 OneAPI/NewAPI 类中转网关都实现它。因此它同时充当未知网关的兜底。
"""

from __future__ import annotations

from typing import Any

from app.llm.base import BaseProvider, ProviderSpec
from app.llm.types import ChatMessage, LLMResult, LLMUpstreamError
from app.models.base import ProviderKind


class OpenAICompatibleProvider(BaseProvider):
    kind = ProviderKind.OPENAI_COMPATIBLE

    def endpoint(self, spec: ProviderSpec) -> str:
        base = spec.base_url.rstrip("/")
        # 后台里用户很容易把 base_url 填成完整的 completions 地址。
        # 与其报错，不如识别出来直接用——配置项的容错就是可用性。
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def headers(self, spec: ProviderSpec) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {spec.api_key}",
            "Content-Type": "application/json",
        }
        extra_headers = spec.extra.get("headers") if isinstance(spec.extra, dict) else None
        if isinstance(extra_headers, dict):
            h.update({str(k): str(v) for k, v in extra_headers.items()})
        return h

    def build_payload(self, spec: ProviderSpec, messages: list[ChatMessage]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": spec.model,
            "messages": [m.as_dict() for m in messages],
            "temperature": spec.temperature,
            "max_tokens": spec.max_tokens,
            "stream": False,
        }
        if spec.json_mode:
            # 不是所有兼容网关都支持 response_format。支持的会严格返回 JSON，
            # 不支持的多数忽略未知字段；万一报 400，路由器会换下一个 Agent，
            # 且 json_utils 本身也能从脏输出里救回来——双保险，故默认开启。
            payload["response_format"] = {"type": "json_object"}
        return payload

    def parse_response(self, spec: ProviderSpec, data: dict[str, Any]) -> LLMResult:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMUpstreamError(f"响应缺少 choices：{str(data)[:400]}")
        first = choices[0] or {}
        message = first.get("message") or {}
        text = message.get("content")

        if text is None:
            # 部分推理模型把正文放在 reasoning_content，content 为空;
            # 另有网关误用 text 字段。都兜一下，避免白花一次调用。
            text = message.get("reasoning_content") or first.get("text") or ""
        if isinstance(text, list):
            # 少数网关返回 content 分片数组（对齐 Anthropic 风格）
            text = "".join(
                part.get("text", "") for part in text if isinstance(part, dict)
            )

        return LLMResult(
            text=str(text).strip(),
            usage=self._usage(data, "prompt_tokens", "completion_tokens"),
            model=str(data.get("model") or spec.model),
            finish_reason=first.get("finish_reason"),
            raw=data,
        )
