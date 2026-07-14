"""Mock provider：无需外部 API，基于真实抓取内容做启发式结构化分析。

它不编造事实——所有字段均从已抓取的真实来源文本 / 实体派生，
用于在未接入真实 LLM 前跑通端到端管道。接入 Claude/GPT 后可无缝替换。
"""
from __future__ import annotations

import re

from app.ai.provider.base import LLMProvider
from app.ai.schemas import AnalysisInput, AnalysisResult, TagSuggestion

# 技术 / 主题关键词 → 标签（用于自动打标）
_TECH_KEYWORDS = {
    "llm": ("LLM", "technology"),
    "agent": ("Agent", "technology"),
    "mcp": ("MCP", "technology"),
    "rag": ("RAG", "technology"),
    "open source": ("Open Source", "topic"),
    "open-source": ("Open Source", "topic"),
    "sdk": ("SDK", "technology"),
    "api": ("API", "technology"),
    "release": ("Release", "topic"),
    "model": ("Model", "technology"),
    "coding": ("AI Coding", "topic"),
    "infra": ("AI Infra", "topic"),
}


def _clean_markdown(text: str) -> str:
    """清洗 markdown / changelog 噪声，得到可读纯文本。"""
    if not text:
        return ""
    # 去代码块
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = text.replace("`", "")
    # 链接 [文字](url) → 文字；裸 commit 哈希链接去掉
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    # 去掉 changelog 样板与比较链接行
    text = re.sub(r"(?im)^.*full changelog.*$", " ", text)
    # 去标题井号、列表符号、加粗强调标记
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", " ", text)
    text = re.sub(r"(?m)^\s*[*\-+]\s+", " ", text)
    text = text.replace("**", "").replace("__", "")
    # 版本号裸行（如 "0.116.0 (2026-07-02)"）降噪为空
    text = re.sub(r"(?m)^\s*v?\d+\.\d+\.\d+.*$", " ", text)
    # changeset 样板与提交哈希前缀（GitHub Release 常见）
    text = re.sub(r"(?i)\b(patch|minor|major)\s+changes\b", " ", text)
    text = re.sub(r"\b[0-9a-f]{7,40}:\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _first_sentences(text: str, n: int = 2) -> str:
    text = text.strip()
    if not text:
        return ""
    parts = re.split(r"(?<=[.!?。！？])\s+", text)
    return " ".join(parts[:n]).strip()


class MockProvider(LLMProvider):
    name = "mock"

    async def analyze(self, payload: AnalysisInput) -> AnalysisResult:
        # 取最权威来源（tier 最小）的正文作为主要依据，先清洗 markdown 噪声
        sources = sorted(payload.sources, key=lambda s: s.tier)
        primary_text = _clean_markdown(next((s.text for s in sources if s.text), ""))
        entities = payload.entities or []
        entity_str = "、".join(entities) if entities else "相关团队"

        one_liner = _first_sentences(primary_text, 1) or payload.title
        summary = _first_sentences(primary_text, 4) or payload.title

        # 重要度 / 推荐度：官方来源与多源印证越强越高（基于真实元信息）
        best_tier = min((s.tier for s in sources), default=4)
        source_count = len(sources)
        importance = max(20, 90 - (best_tier - 1) * 20 + min(source_count - 1, 3) * 5)
        importance = min(importance, 100)
        recommendation = min(importance + 5, 100)

        tags = self._extract_tags(payload)

        return AnalysisResult(
            title=payload.title,
            one_liner=one_liner[:280],
            summary=summary[:1200],
            why_matters=(
                f"Update from {entity_str}, from official/primary source (tier {best_tier}), "
                f"corroborated by {source_count} source(s). Developers should assess impact on tech stack."
            ),
            impact=(
                _first_sentences(primary_text, 3)
                or f"{entity_str} update may affect related ecosystem and integration approaches."
            ),
            audience=self._audience_en(payload),
            future_trend=(
                f"Follow {entity_str} subsequent releases and ecosystem response to determine if this becomes a trend."
            ),
            recommendation_score=recommendation,
            importance=importance,
            tags=tags,
            # 中文版本
            title_cn=payload.title,
            one_liner_cn=one_liner[:280],
            summary_cn=summary[:1200],
            why_matters_cn=(
                f"来自 {entity_str} 的动态，属官方/一手来源（可信层级 {best_tier}），"
                f"共 {source_count} 个来源印证。开发者可据此评估其对现有技术选型的影响。"
            ),
            impact_cn=(
                _first_sentences(primary_text, 3)
                or f"{entity_str} 的此次更新可能影响相关生态与集成方式。"
            ),
            audience_cn=self._audience_cn(payload),
            future_trend_cn=(
                f"持续关注 {entity_str} 的后续发布与生态跟进，判断是否形成趋势。"
            ),
        )

    def _extract_tags(self, payload: AnalysisInput) -> list[TagSuggestion]:
        seen: set[str] = set()
        tags: list[TagSuggestion] = []

        for ent in payload.entities:
            key = ent.lower()
            if key not in seen:
                seen.add(key)
                tags.append(TagSuggestion(name=ent, kind="company"))

        haystack = (
            payload.title
            + " "
            + " ".join(s.text[:500] for s in payload.sources)
        ).lower()
        for kw, (name, kind) in _TECH_KEYWORDS.items():
            if kw in haystack and name.lower() not in seen:
                seen.add(name.lower())
                tags.append(TagSuggestion(name=name, kind=kind))

        return tags

    def _audience_en(self, payload: AnalysisInput) -> str:
        text = payload.title.lower()
        roles = ["AI Developer", "Software Engineer"]
        if any(k in text for k in ("sdk", "api", "release", "library")):
            roles.append("Independent Developer")
        if any(k in text for k in ("agent", "mcp", "coding")):
            roles.append("AI Application Developer")
        return ", ".join(dict.fromkeys(roles))

    def _audience_cn(self, payload: AnalysisInput) -> str:
        text = payload.title.lower()
        roles = ["AI 开发者", "软件工程师"]
        if any(k in text for k in ("sdk", "api", "release", "library")):
            roles.append("独立开发者")
        if any(k in text for k in ("agent", "mcp", "coding")):
            roles.append("AI 应用开发者")
        return "、".join(dict.fromkeys(roles))
