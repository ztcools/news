"""按角色路由的 LLM 网关，带故障转移、熔断与用量记账。

一次 `complete(role, messages)` 的完整生命周期：

    1. 查 agent_configs：role 匹配 + enabled + 通过 is_usable 熔断检查
    2. 按 priority 升序排队
    3. 逐个尝试：
         成功                → 记账（last_ok_at、清零失败计数、累加 token）后返回
         可重试失败（超时/限流/5xx） → 原地退避重试一次，仍失败则换下一个
         不可重试失败（401/400/404）  → 不重试，直接换下一个
       换 Agent 的理由：401 对这个网关是终局，但下一个网关的 Key 可能是好的。
       「不可重试」的语义是「同一个 Agent 重试无意义」，不是「整体放弃」。
       原地重试的理由：多数用户只配一条 Agent，此时「换下一个」无处可换。
    4. 全部失败 → 抛最后一个错误
    5. 一个都没有 → 抛 LLMNotConfiguredError

第 5 条是本模块存在的核心理由。用户明确说了「暂时没有 key」，所以
「没有可用网关」必须是**预期状态**而非故障：流水线捕获它并降级为
「只采集 + 只预筛」，采集与去重照常跑，只是不产出成稿。

用量记账刻意用独立的短会话（`session_scope()`），不复用调用方传进来的
会话：LLM 调用动辄几十秒，若共用会话，记账写入会被卷进调用方的长事务，
在 2C4G 的连接池上白占一条连接几十秒。而记账失败也绝不能影响正文返回。
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

import httpx
from sqlalchemy import func, select, update

from app.core.crypto import decrypt_secret
from app.core.database import session_scope
from app.llm.base import ProviderSpec
from app.llm.json_utils import parse_json_object
from app.llm.providers import build_provider
from app.llm.types import (
    ChatMessage,
    LLMError,
    LLMNotConfiguredError,
    LLMResult,
    LLMUpstreamError,
    Usage,
)
from app.models.config import AgentConfig

logger = logging.getLogger(__name__)

#: 全局 HTTP 连接池上限。2 核机器上并发调 LLM 超过这个数只会互相拖慢，
#: 真正的并发控制在流水线侧（分批处理），这里只是兜底。
_MAX_CONNECTIONS = 16
#: last_error 落库长度上限，与 provider 侧保持一致。
_ERROR_LIMIT = 500

#: 同一个 Agent 上，可重试错误（429/超时/5xx）的额外尝试次数。
#:
#: 为什么必须有：绝大多数用户只会配**一条** Agent。此时「换下一个」无处可换，
#: 一次偶发限流就会让这条稿子直接废掉。同一网关稍等再试的成功率相当高，
#: 而不重试的代价是内容缺失——这是最不该省的一次等待。
_RETRIES_PER_AGENT = 1
#: 一次 complete() 内跨所有 Agent 的总尝试上限。
#: 防止「4 条 Agent 全挂 × 每条重试」把单次调用拖到几分钟，
#: 那会连带拖垮整条流水线的时间预算。
_MAX_TOTAL_ATTEMPTS = 5
#: 本地退避序列（秒）。网关给了 Retry-After 时以网关为准。
_BACKOFF_SECONDS = (2.0, 5.0)
#: 单次等待上限。网关偶尔会返回 Retry-After: 3600，照做等于挂死流水线，
#: 不如直接换下一个 Agent 或本轮放弃。
_MAX_BACKOFF = 20.0


@dataclass(slots=True)
class RoleUsage:
    """一次流水线运行内某角色的累计用量，写进 pipeline_runs.usage。"""

    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def record(self, usage: Usage) -> None:
        self.calls += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens


class LLMRouter:
    """全局单例（见 `get_router()`）。持有共享的 httpx 连接池。"""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ 连接池管理
    async def _http(self) -> httpx.AsyncClient:
        """惰性创建 AsyncClient。

        必须惰性：模块导入时还没有事件循环，而 httpx 的连接池要绑定循环。
        双重检查加锁，避免并发首调创建出两个池。
        """
        if self._client is None or self._client.is_closed:
            async with self._lock:
                if self._client is None or self._client.is_closed:
                    self._client = httpx.AsyncClient(
                        limits=httpx.Limits(
                            max_connections=_MAX_CONNECTIONS,
                            max_keepalive_connections=8,
                            keepalive_expiry=30.0,
                        ),
                        # 单次 timeout 由 spec.timeout_seconds 逐次覆盖，
                        # 这里只是给未指定的场景一个保底值
                        timeout=httpx.Timeout(120.0, connect=15.0),
                        follow_redirects=True,
                        trust_env=False,  # 不让宿主机 http_proxy 意外改变出网路径
                    )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    # ------------------------------------------------------------------ 查询
    async def candidates(self, role: str) -> list[AgentConfig]:
        """取该角色下按优先级排好的可用 Agent。

        用独立会话并 detach 掉实例：返回的对象只用于读参数，
        不该继续绑在会话上（否则在长耗时的 HTTP 调用期间会持有连接）。
        """
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(AgentConfig)
                    .where(AgentConfig.role == role, AgentConfig.enabled.is_(True))
                    .order_by(AgentConfig.priority.asc(), AgentConfig.id.asc())
                )
            ).scalars().all()
            agents = [a for a in rows if a.is_usable]
            for a in agents:
                session.expunge(a)
            return agents

    async def is_available(self, role: str) -> bool:
        """该角色当前是否可用。用于后台状态页与流水线的降级判断。"""
        return bool(await self.candidates(role))

    @staticmethod
    def _spec(agent: AgentConfig) -> ProviderSpec | None:
        """AgentConfig → ProviderSpec。密钥解密失败返回 None（跳过该 Agent）。"""
        api_key = decrypt_secret(agent.api_key_encrypted)
        if api_key is None:
            # 密文损坏或 SECRET_KEY 已轮换。不是所有网关都要 Key
            # （自建 vLLM / Ollama 就不需要），因此仅在**确实存过密文**
            # 却解不开时才判定为坏配置。
            if agent.api_key_encrypted:
                return None
            api_key = ""
        return ProviderSpec(
            kind=agent.kind,
            base_url=agent.base_url,
            api_key=api_key,
            model=agent.model,
            temperature=agent.temperature,
            max_tokens=agent.max_tokens,
            timeout_seconds=agent.timeout_seconds,
            json_mode=agent.json_mode,
            enable_web_search=agent.enable_web_search,
            extra=agent.extra or {},
            agent_name=agent.name,
        )

    # ------------------------------------------------------------------ 调用
    async def complete(
        self,
        role: str,
        messages: list[ChatMessage],
        *,
        json_mode: bool | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        usage_sink: RoleUsage | None = None,
    ) -> LLMResult:
        """按角色调用，返回首个成功的结果。

        json_mode / temperature / max_tokens 传入时覆盖 Agent 的库内配置：
        同一个 writer Agent 既要产出 JSON 稿件结构、也可能被复用于生成
        一句纯文本标题，这类差异属于调用点而非配置。
        """
        agents = await self.candidates(role)
        if not agents:
            raise LLMNotConfiguredError(
                f"角色「{role}」下没有可用的 Agent。"
                "请在后台「Agent 配置」中添加网关地址、API Key 与模型名"
            )

        client = await self._http()
        last_error: LLMError | None = None
        attempts = 0

        for agent in agents:
            spec = self._spec(agent)
            if spec is None:
                await self._record_failure(agent.id, "API Key 解密失败，请在后台重新填写")
                last_error = LLMError("API Key 解密失败")
                continue

            if json_mode is not None:
                spec.json_mode = json_mode
            if temperature is not None:
                spec.temperature = temperature
            if max_tokens is not None:
                spec.max_tokens = max_tokens

            provider = build_provider(spec.kind, client)
            agent_error: LLMError | None = None

            for retry in range(_RETRIES_PER_AGENT + 1):
                if attempts >= _MAX_TOTAL_ATTEMPTS:
                    break
                attempts += 1
                started = time.monotonic()
                try:
                    result = await provider.chat(spec, messages)
                except LLMError as exc:
                    agent_error = exc
                    logger.warning(
                        "Agent[%s/%s] 调用失败（%.1fs，第 %d 次，retryable=%s）：%s",
                        role,
                        agent.name,
                        time.monotonic() - started,
                        retry + 1,
                        exc.retryable,
                        exc.message,
                    )
                    if not exc.retryable or retry >= _RETRIES_PER_AGENT:
                        break
                    delay = self._backoff(exc, retry)
                    if delay is None:
                        break  # 网关要求的等待超出容忍上限，直接换下一个
                    logger.info("Agent[%s/%s] %.1fs 后重试", role, agent.name, delay)
                    await asyncio.sleep(delay)
                    continue

                logger.info(
                    "Agent[%s/%s] 成功（%.1fs，in=%d out=%d）",
                    role,
                    agent.name,
                    time.monotonic() - started,
                    result.usage.input_tokens,
                    result.usage.output_tokens,
                )
                await self._record_success(agent.id, result.usage)
                if usage_sink is not None:
                    usage_sink.record(result.usage)
                return result

            if agent_error is not None:
                # 一个 Agent 只记一次失败，即便内部重试了多次：
                # consecutive_failures 的语义是「连续失败的调用次数」，
                # 若按尝试次数累加，熔断阈值 5 会在 2.5 次调用后就触发，
                # 与后台展示的含义不符。
                await self._record_failure(agent.id, agent_error.message)
                if usage_sink is not None:
                    usage_sink.failures += 1
                last_error = agent_error

            if attempts >= _MAX_TOTAL_ATTEMPTS:
                logger.warning(
                    "角色「%s」已达单次调用尝试上限（%d），放弃剩余 Agent",
                    role,
                    _MAX_TOTAL_ATTEMPTS,
                )
                break

        if last_error is None:
            # 理论不可达（agents 非空且每条分支都会赋值），但不用 assert：
            # assert 在 python -O 下会被剥掉，生产里会退化成 UnboundLocalError。
            raise LLMUpstreamError(f"角色「{role}」调用未产出任何结果")
        raise last_error

    @staticmethod
    def _backoff(exc: LLMError, retry: int) -> float | None:
        """本次重试前该等多久。返回 None 表示不值得等，换下一个 Agent。"""
        if exc.retry_after is not None:
            return exc.retry_after if exc.retry_after <= _MAX_BACKOFF else None
        idx = min(retry, len(_BACKOFF_SECONDS) - 1)
        return _BACKOFF_SECONDS[idx]

    async def complete_json(
        self,
        role: str,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        usage_sink: RoleUsage | None = None,
    ) -> tuple[dict, LLMResult]:
        """调用并要求 JSON 对象输出。

        同时返回解析结果与原始 LLMResult：调用方要记录 token 用量与模型名
        （写进 stories.llm_meta），只给 dict 就丢了这部分留痕。
        """
        result = await self.complete(
            role,
            messages,
            json_mode=True,
            temperature=temperature,
            max_tokens=max_tokens,
            usage_sink=usage_sink,
        )
        if result.truncated:
            # 截断的 JSON 必然解析失败。报「被 max_tokens 截断」比报
            # 「JSON 无效」有用得多——后者会让人去改提示词，而真正该改的
            # 是后台里那个 max_tokens。
            raise LLMError(
                f"输出被 max_tokens({max_tokens or '配置值'}) 截断，"
                f"请在后台调大该 Agent 的 max_tokens"
            )
        return parse_json_object(result.text), result

    # ------------------------------------------------------------ 状态回写
    async def _record_success(self, agent_id: int, usage: Usage) -> None:
        """成功记账：清零熔断计数、清掉旧错误、累加用量。

        计数用 SQL 表达式自增而非「读出来 +1 再写回」：worker 与 API 可能
        同时调同一个 Agent，读改写会丢计数。
        """
        try:
            async with session_scope() as session:
                await session.execute(
                    update(AgentConfig)
                    .where(AgentConfig.id == agent_id)
                    .values(
                        last_ok_at=func.now(),
                        last_error=None,
                        last_error_at=None,
                        consecutive_failures=0,
                        total_calls=AgentConfig.total_calls + 1,
                        total_input_tokens=(
                            AgentConfig.total_input_tokens + usage.input_tokens
                        ),
                        total_output_tokens=(
                            AgentConfig.total_output_tokens + usage.output_tokens
                        ),
                    )
                )
        except Exception:  # noqa: BLE001
            # 记账是可观测性，不是业务。数据库抖动不该让已经拿到的稿件作废。
            logger.exception("写入 Agent 用量失败（不影响调用结果）")

    async def _record_failure(self, agent_id: int, message: str) -> None:
        try:
            async with session_scope() as session:
                await session.execute(
                    update(AgentConfig)
                    .where(AgentConfig.id == agent_id)
                    .values(
                        last_error=message[:_ERROR_LIMIT],
                        last_error_at=func.now(),
                        consecutive_failures=AgentConfig.consecutive_failures + 1,
                        total_calls=AgentConfig.total_calls + 1,
                    )
                )
        except Exception:  # noqa: BLE001
            logger.exception("写入 Agent 错误状态失败")

    # ------------------------------------------------------------------ 探活
    async def probe(self, agent: AgentConfig) -> tuple[bool, str]:
        """后台「测试连接」按钮：用最小请求验证一条配置是否真的能用。

        直接接收 AgentConfig 而不是 id，这样后台可以在**保存之前**先测，
        避免把一条错配置写进库再回来改。
        """
        spec = self._spec(agent)
        if spec is None:
            return False, "API Key 解密失败，请重新填写"
        if not spec.base_url or not spec.model:
            return False, "网关地址与模型名不能为空"

        # 16 token 足够验证鉴权、模型名与连通性，成本可忽略
        spec.max_tokens = 16
        spec.json_mode = False
        spec.timeout_seconds = min(spec.timeout_seconds, 30)

        provider = build_provider(spec.kind, await self._http())
        try:
            result = await provider.chat(spec, [ChatMessage("user", "ping")])
        except LLMError as exc:
            return False, exc.message
        return True, f"连接正常（模型 {result.model}）"


_router: LLMRouter | None = None


def get_router() -> LLMRouter:
    """全局单例。共享连接池，避免每次调用都重建 TLS 连接。"""
    global _router
    if _router is None:
        _router = LLMRouter()
    return _router


async def close_router() -> None:
    """应用关闭钩子调用，优雅释放连接池。"""
    global _router
    if _router is not None:
        await _router.aclose()
        _router = None
