"""AI 分析 prompt — 仅做双语翻译。"""
from __future__ import annotations

import json

from app.ai.schemas import AnalysisInput

SYSTEM_PROMPT = """你是 AI 技术内容翻译专家，将英文 AI 动态翻译为简体中文。

要求：
- 精炼英文标题 + 自然流畅的简体中文标题
- 正文完整翻译为中文，保持技术术语原文不翻译
- 中文版中以下专有名词必须保持原文：
  OpenAI、Anthropic、Google、Meta、DeepSeek、Vercel、GitHub、HuggingFace、
  Cursor、Windsurf、LangChain、Ollama、OpenRouter、Notion、
  LLM、Agent、MCP、RAG、SDK、API、CLI、RPC、JSON、HTTP、REST、
  GPU、TPU、Docker、Kubernetes、Git、npm、ChatGPT、Claude、Gemini、GPT、Copilot、
  AI、ML、DL、NLP、CV、RLHF、LoRA、QLoRA
- 严格输出 JSON"""

_SCHEMA_HINT = {
    "title": "精炼的事件标题（英文）",
    "title_cn": "精炼的事件标题（简体中文）",
    "content_cn": "正文简体中文翻译",
}


def build_user_prompt(payload: AnalysisInput) -> str:
    sources_text = ""
    for i, s in enumerate(payload.sources, 1):
        sources_text += f"\n[来源 {i}] {s.name}\n内容:\n{s.text[:1500]}\n"

    return (
        f"实体：{', '.join(payload.entities) or '未知'}\n"
        f"链接：{payload.primary_url}\n"
        f"标题：{payload.title}\n"
        f"正文：{sources_text}\n"
        f"请输出 JSON：\n{json.dumps(_SCHEMA_HINT, ensure_ascii=False, indent=2)}"
    )
