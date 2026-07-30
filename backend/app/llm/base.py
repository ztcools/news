"""Provider 抽象与共享的 HTTP 执行逻辑。

三种协议（OpenAI 兼容 / Anthropic / Gemini）的差异其实只有三处：
请求体怎么拼、鉴权头怎么放、响应体怎么取文本。因此把「发请求 + 判错 +
读用量」这些完全一致的部分提到基类，子类只实现那三个纯函数。

不用官方 SDK 的原因见 README：base_url 与 Key 都在运行时从库里读，
而 SDK 的设计前提是进程启动时从环境变量固定。
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.llm.types import (
    ChatMessage,
    LLMAuthError,
    LLMBadRequest,
    LLMError,
    LLMRateLimited,
    LLMResult,
    LLMTimeout,
    LLMUpstreamError,
    Usage,
)

logger = logging.getLogger(__name__)

#: 单条错误消息落库前的截断长度。last_error 是给人看的，
#: 网关的长篇 HTML 错误页存全文毫无价值还占空间。
_ERROR_SNIPPET_LIMIT = 500


@dataclass(slots=True)
class ProviderSpec:
    """调用一次 LLM 所需的全部参数。

    这是 AgentConfig（数据库行，含密文）到 provider（只认明文）之间的
    转换产物。刻意用独立的 dataclass 而不是直接传 ORM 对象：provider
    不该持有 Session 绑定的实体，否则会在异步边界上踩到懒加载。
    """

    kind: str
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.4
    max_tokens: int = 4096
    timeout_seconds: int = 120
    json_mode: bool = True
    enable_web_search: bool = False
    extra: dict[str, Any] = field(default_factory=dict)
    agent_name: str = ""


class BaseProvider(ABC):
    """一种网关协议的实现。

    实例是无状态的（httpx.AsyncClient 由调用方注入并复用），
    因此可以安全地在并发任务间共享。
    """

    kind: str = ""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    # ------------------------------------------------------- 子类实现的三件事
    @abstractmethod
    def endpoint(self, spec: ProviderSpec) -> str:
        """完整的请求 URL。"""

    @abstractmethod
    def headers(self, spec: ProviderSpec) -> dict[str, str]:
        """鉴权与内容协商头。"""

    @abstractmethod
    def build_payload(self, spec: ProviderSpec, messages: list[ChatMessage]) -> dict[str, Any]:
        """请求体。"""

    @abstractmethod
    def parse_response(self, spec: ProviderSpec, data: dict[str, Any]) -> LLMResult:
        """从响应体取出文本、用量与结束原因。"""

    # ------------------------------------------------------------- 公共执行流
    async def chat(self, spec: ProviderSpec, messages: list[ChatMessage]) -> LLMResult:
        url = self.endpoint(spec)
        payload = self.build_payload(spec, messages)
        # extra 里的键最后合并，允许后台针对特定网关透传任意参数
        # （top_p、reasoning_effort、provider 路由偏好……）而无需改代码
        payload.update(spec.extra.get("payload", {}) if isinstance(spec.extra, dict) else {})

        try:
            resp = await self._client.post(
                url,
                headers=self.headers(spec),
                json=payload,
                timeout=spec.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise LLMTimeout(f"网关超时（{spec.timeout_seconds}s）：{url}") from exc
        except httpx.HTTPError as exc:
            # 连不上、DNS 失败、TLS 错误：换个 Agent 有可能成功
            raise LLMUpstreamError(f"网关连接失败：{exc}") from exc

        if resp.status_code >= 400:
            raise self._map_error(resp)

        try:
            data = resp.json()
        except ValueError as exc:
            # 200 但不是 JSON——中转网关被套了 HTML 错误页/风控页时的典型表现
            raise LLMUpstreamError(
                f"网关返回非 JSON 响应：{resp.text[:_ERROR_SNIPPET_LIMIT]}"
            ) from exc

        result = self.parse_response(spec, data)
        result.provider = self.kind
        result.agent_name = spec.agent_name
        if not result.model:
            result.model = spec.model
        return result

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _map_error(resp: httpx.Response) -> LLMError:
        """HTTP 状态码 → 是否值得换 Agent 重试。

        这个映射直接决定路由器的行为，因此宁可保守：不确定的一律当作
        可重试（最坏是多花一次尝试），而 401/400 这类确定无解的立刻放弃。
        """
        detail = BaseProvider._error_detail(resp)
        code = resp.status_code
        retry_after = BaseProvider._retry_after(resp)
        if code in (401, 403):
            return LLMAuthError(f"凭据被拒绝（{code}）：{detail}", status_code=code)
        if code == 429:
            return LLMRateLimited(
                f"网关限流（429）：{detail}", status_code=code, retry_after=retry_after
            )
        if code == 404:
            # 404 通常是 base_url 拼错或模型名不存在，重试没有意义
            return LLMBadRequest(
                f"接口或模型不存在（404）：{detail}。请检查 base_url 与模型名",
                status_code=code,
            )
        if code == 408 or code == 504:
            return LLMTimeout(f"网关超时（{code}）：{detail}", status_code=code)
        if code >= 500:
            return LLMUpstreamError(
                f"网关服务异常（{code}）：{detail}",
                status_code=code,
                retry_after=retry_after,
            )
        if code == 400:
            return LLMBadRequest(f"请求被拒绝（400）：{detail}", status_code=code)
        return LLMUpstreamError(f"网关返回 {code}：{detail}", status_code=code)

    @staticmethod
    def _retry_after(resp: httpx.Response) -> float | None:
        """读 Retry-After 头。

        RFC 允许两种写法：秒数，或 HTTP 日期。实践中 LLM 网关几乎只发秒数，
        因此只解析秒数，解析不出来就返回 None 交给本地退避——为一个罕见格式
        引入日期解析不值得。
        """
        raw = resp.headers.get("retry-after") or resp.headers.get(
            "x-ratelimit-reset-after"
        )
        if not raw:
            return None
        try:
            seconds = float(raw)
        except (TypeError, ValueError):
            return None
        return seconds if seconds > 0 else None

    @staticmethod
    def _error_detail(resp: httpx.Response) -> str:
        """尽力从错误响应里取出人可读的信息。

        三种协议的错误体结构不同（OpenAI: error.message，Anthropic:
        error.message，Gemini: error.message 但外层可能是数组），
        统一在这里兜一遍，取不到就退回原始文本。
        """
        try:
            body = resp.json()
        except ValueError:
            return resp.text[:_ERROR_SNIPPET_LIMIT].strip()

        if isinstance(body, list) and body:
            body = body[0]
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or err.get("code") or err.get("type")
                if msg:
                    return str(msg)[:_ERROR_SNIPPET_LIMIT]
            if isinstance(err, str) and err:
                return err[:_ERROR_SNIPPET_LIMIT]
            for key in ("message", "detail", "msg"):
                if body.get(key):
                    return str(body[key])[:_ERROR_SNIPPET_LIMIT]
        return str(body)[:_ERROR_SNIPPET_LIMIT]

    @staticmethod
    def _int(value: Any) -> int:
        """用量字段的容错读取：中转网关经常返回 null 或字符串数字。"""
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _usage(data: dict[str, Any], input_key: str, output_key: str) -> Usage:
        raw = data.get("usage") or data.get("usageMetadata") or {}
        if not isinstance(raw, dict):
            return Usage()
        return Usage(
            input_tokens=BaseProvider._int(raw.get(input_key)),
            output_tokens=BaseProvider._int(raw.get(output_key)),
        )
