"""数据源通用工具：URL 规范化、内容哈希、HTML 清洗。"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

# 常见追踪参数，规范化时剔除
_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "source",
    "spm",
}


def canonicalize_url(url: str) -> str:
    """规范化 URL：统一小写 host、剔除追踪参数与 fragment、去尾部斜杠。

    用于跨源识别同一篇内容。
    """
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return url.strip()

    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    # 去掉 www. 前缀，统一主机
    if netloc.startswith("www."):
        netloc = netloc[4:]

    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))

    path = parsed.path
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    return urlunparse((scheme, netloc, path, "", query, ""))


def html_to_text(html: str | None) -> str:
    """将 HTML 转为纯文本（保留段落间空白），供摘要与哈希使用。"""
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator=" ")
    return re.sub(r"\s+", " ", text).strip()


def content_hash(*parts: str | None) -> str:
    """基于规范化后的文本生成稳定哈希，用于识别完全相同的转载。"""
    normalized = " ".join((p or "").strip().lower() for p in parts)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
