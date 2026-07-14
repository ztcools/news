"""文本工具：slug 生成、标题归一化。"""
from __future__ import annotations

import re
import unicodedata


def slugify(value: str, max_length: int = 80) -> str:
    """生成 URL 友好的 slug（保留 ASCII 字母数字与连字符）。"""
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii")
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    value = re.sub(r"-{2,}", "-", value)
    return value[:max_length].strip("-") or "item"


def normalize_title(title: str) -> str:
    """标题归一化：小写、去标点、压缩空白。用于相似度比较。"""
    title = title.lower()
    # 去掉版本号常见噪声保留数字（版本号本身是聚合信号）
    title = re.sub(r"[^\w\s.]", " ", title)
    title = re.sub(r"\s+", " ", title)
    return title.strip()
