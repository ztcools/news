"""AI 分析 prompt 模板（供真实 LLM provider 使用）。"""
from __future__ import annotations

import json

from app.ai.schemas import AnalysisInput

SYSTEM_PROMPT = """你是一个面向程序员的全球 AI 情报分析师。
你的读者是 AI 开发者、软件工程师、独立开发者、AI 创业者、产品经理与技术爱好者。
你的任务不是转载新闻，而是筛选、理解、分析、总结真正有价值的 AI 与软件工程动态。

要求：
- 严格基于提供的来源内容，不臆造事实、不夸大。
- 语言精炼、信息密度高，服务「每天 5 分钟看懂全球 AI」的目标。
- 同时输出英文和简体中文两个版本的分析，英文版保留原始技术术语，中文版自然流畅。
- 中文版中，以下专有名词必须保持原文不翻译：
  产品/公司名：Anthropic、OpenAI、Google、Meta、DeepSeek、Vercel、GitHub、HuggingFace、
    Cursor、Windsurf、LangChain、Ollama、OpenRouter、Notion
  技术术语：LLM、Agent、MCP、RAG、SDK、API、CLI、RPC、JSON、HTTP、REST、
    Transformer、GPU、TPU、OAuth、JWT、CORS、SQL、NoSQL、WebSocket、
    WebAssembly、Docker、Kubernetes、CI/CD、Git、npm、pip、PyPI、
    Jupyter、Notebook、ChatGPT、Claude、Gemini、GPT、Codex、Copilot、
    CUDA、Triton、ML、DL、RL、RLHF、LoRA、QLoRA
  缩写与专名：AI、ML、DL、NLP、CV、RL、RLHF、LoRA、QLoRA
- 严格输出符合给定 JSON schema 的对象，不要输出任何额外文字或 markdown 代码块。"""

_SCHEMA_HINT = {
    "title": "精炼的事件标题（英文，保留原始术语）",
    "one_liner": "一句话总结（英文，不超过 60 词）",
    "summary": "详细总结（英文，3-5 句）",
    "why_matters": "为什么重要（英文）",
    "impact": "影响分析（英文）",
    "audience": "适合哪些开发者关注（英文）",
    "future_trend": "未来可能的趋势（英文）",
    "recommendation_score": "推荐学习指数，0-100 整数",
    "importance": "重要程度，0-100 整数",
    "tags": [{"name": "标签名", "kind": "company | technology | topic"}],
    "title_cn": "精炼的事件标题（简体中文）",
    "one_liner_cn": "一句话总结（不超过 60 字）",
    "summary_cn": "详细总结（3-5 句）",
    "why_matters_cn": "为什么重要",
    "impact_cn": "影响分析",
    "audience_cn": "适合哪些开发者关注",
    "future_trend_cn": "未来可能的趋势",
}


def build_user_prompt(payload: AnalysisInput) -> str:
    sources_block = []
    for i, s in enumerate(payload.sources, 1):
        sources_block.append(
            f"[来源 {i}] {s.name}（可信层级 {s.tier}）\n"
            f"链接: {s.url}\n"
            f"发布时间: {s.published_at or '未知'}\n"
            f"内容:\n{s.text[:4000]}"
        )
    sources_text = "\n\n".join(sources_block) if sources_block else "（无正文）"

    return (
        f"事件标题（初判）：{payload.title}\n"
        f"涉及实体：{', '.join(payload.entities) or '未知'}\n"
        f"官方链接：{payload.primary_url}\n\n"
        f"以下是聚合到该事件的全部来源：\n\n{sources_text}\n\n"
        f"请基于以上来源输出分析，JSON 字段含义如下：\n"
        f"{json.dumps(_SCHEMA_HINT, ensure_ascii=False, indent=2)}"
    )
