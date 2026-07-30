"""从模型输出里把 JSON 抠出来。

为什么需要一整个模块而不是 `json.loads(text)`：即使开了 json_mode，
第三方中转网关也经常做不到严格保证。实测最常见的四种脏输出——

1. 包在 ```json 围栏里
2. 前后带一句「好的，以下是结果：」
3. 尾随逗号（模型仿人类写法的高频错误）
4. 用中文全角引号 “” 当 JSON 引号

这些都属于「内容其实是对的，只是外壳脏」。在这里修掉，可以避免为了
格式问题重复调用一次 LLM——按每天 50 条的量级，这直接是成本差异。

真正结构错误（缺字段、类型不对）不在这里管，交给上层 Pydantic 校验：
那属于业务失败，需要被看见。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# ```json ... ``` 或裸 ``` ... ```
_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
# 尾随逗号：, 后面直接跟 } 或 ]
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
# 全角引号（仅在整体解析失败后才做此替换，以免破坏正文里的引号）
_SMART_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


class JSONParseError(ValueError):
    """模型输出无法解析为 JSON。

    携带 snippet 是为了让后台「运行记录」能显示模型到底返回了什么，
    否则调提示词时完全是盲调。
    """

    def __init__(self, message: str, *, snippet: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.snippet = snippet


def _balanced_slice(text: str, open_ch: str, close_ch: str) -> str | None:
    """截取第一个 open_ch 到与之配对的 close_ch。

    不能用「首个 { 到末个 }」的粗暴切法：模型在 JSON 后面追加解说时，
    解说里的 `}` 会把范围撑坏。这里做真正的括号计数，并跳过字符串
    字面量内部的括号与转义字符。
    """
    start = text.find(open_ch)
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _candidates(text: str) -> list[str]:
    """按「最可能正确」的顺序产出候选片段，逐个尝试解析。"""
    out: list[str] = []
    stripped = text.strip()
    if stripped:
        out.append(stripped)

    # 围栏内的内容优先级很高：模型用围栏就是在明确标注「这段是 JSON」
    for m in _FENCE_RE.finditer(text):
        inner = m.group(1).strip()
        if inner:
            out.append(inner)

    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        sliced = _balanced_slice(text, open_ch, close_ch)
        if sliced:
            out.append(sliced)

    # 去重但保持顺序
    seen: set[str] = set()
    return [c for c in out if not (c in seen or seen.add(c))]


def _try_load(candidate: str) -> Any:
    """三轮尝试：原样 → 去尾随逗号 → 换掉全角引号。

    修复按「破坏性从小到大」排序，能少改就少改。
    """
    for transform in (
        lambda s: s,
        lambda s: _TRAILING_COMMA_RE.sub(r"\1", s),
        lambda s: _TRAILING_COMMA_RE.sub(r"\1", s.translate(_SMART_QUOTES)),
    ):
        try:
            return json.loads(transform(candidate))
        except (json.JSONDecodeError, ValueError):
            continue
    raise json.JSONDecodeError("no candidate parsed", candidate, 0)


def parse_json(text: str) -> Any:
    """把模型输出解析为 JSON 值（对象或数组）。失败抛 JSONParseError。"""
    if not text or not text.strip():
        raise JSONParseError("模型返回了空内容")

    for candidate in _candidates(text):
        try:
            return _try_load(candidate)
        except (json.JSONDecodeError, ValueError):
            continue

    snippet = text.strip()[:400]
    raise JSONParseError("模型输出不是合法 JSON", snippet=snippet)


def parse_json_object(text: str) -> dict[str, Any]:
    """要求顶层是对象。

    容忍模型把单个对象包成 `[{...}]`——这是「返回一个 JSON 对象」这类
    指令下的常见偏差，且意图毫无歧义，没有理由为此重试一次。
    """
    value = parse_json(text)
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    raise JSONParseError(
        f"期望 JSON 对象，实际得到 {type(value).__name__}",
        snippet=str(value)[:400],
    )


def parse_json_array(text: str) -> list[Any]:
    """要求顶层是数组。

    容忍 `{"items": [...]}` 这类包装：模型很爱自作主张加一层外壳，
    只要里面只有一个数组字段，意图就是明确的。
    """
    value = parse_json(text)
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        arrays = [v for v in value.values() if isinstance(v, list)]
        if len(arrays) == 1:
            return arrays[0]
    raise JSONParseError(
        f"期望 JSON 数组，实际得到 {type(value).__name__}",
        snippet=str(value)[:400],
    )
