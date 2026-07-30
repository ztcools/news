"""Anthropic Messages 协议。

与 OpenAI 协议的三个实质差异，全部在本文件里处理掉：
1. system 不是一条消息，而是顶层 `system` 字段
2. 鉴权用 `x-api-key` + 必填的 `anthropic-version`
3. 响应是 content 分片数组，需要拼接 type=="text" 的片段
"""

from __future__ import annotations

from typing import Any

from app.llm.base import BaseProvider, ProviderSpec
from app.llm.types import ChatMessage, LLMResult, LLMUpstreamError
from app.models.base import ProviderKind

#: Anthropic 要求显式声明 API 版本。可在 Agent 的 extra.anthropic_version 覆盖。
_DEFAULT_VERSION = "2023-06-01"


class AnthropicProvider(BaseProvider):
    kind = ProviderKind.ANTHROPIC

    def endpoint(self, spec: ProviderSpec) -> str:
        base = spec.base_url.rstrip("/")
        if base.endswith("/messages"):
            return base
        return f"{base}/messages"

    def headers(self, spec: ProviderSpec) -> dict[str, str]:
        extra = spec.extra if isinstance(spec.extra, dict) else {}
        h = {
            "x-api-key": spec.api_key,
            "anthropic-version": str(extra.get("anthropic_version") or _DEFAULT_VERSION),
            "Content-Type": "application/json",
        }
        extra_headers = extra.get("headers")
        if isinstance(extra_headers, dict):
            h.update({str(k): str(v) for k, v in extra_headers.items()})
        return h

    def build_payload(self, spec: ProviderSpec, messages: list[ChatMessage]) -> dict[str, Any]:
        # 多条 system 合并成一段：上层可能分别注入「角色设定」与「输出格式约束」，
        # 而协议只接受一个 system 字段。
        system_parts = [m.content for m in messages if m.role == "system"]
        turns = [m.as_dict() for m in messages if m.role != "system"]

        payload: dict[str, Any] = {
            "model": spec.model,
            "messages": turns,
            "max_tokens": spec.max_tokens,
            "temperature": spec.temperature,
            "stream": False,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        if spec.enable_web_search:
            # 官方联网检索工具。开启后模型可自行取证，用于 researcher 角色。
            payload["tools"] = [
                {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}
            ]
        return payload

    def parse_response(self, spec: ProviderSpec, data: dict[str, Any]) -> LLMResult:
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise LLMUpstreamError(f"响应缺少 content：{str(data)[:400]}")

        # 只取 text 块：开了联网检索时，数组里还会混入 server_tool_use
        # 与 web_search_tool_result，拼进正文会污染稿件。
        text = "".join(
            b.get("text", "")
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        )

        return LLMResult(
            text=text.strip(),
            usage=self._usage(data, "input_tokens", "output_tokens"),
            model=str(data.get("model") or spec.model),
            finish_reason=data.get("stop_reason"),
            raw=data,
        )
