"""数据源通用工具：URL 规范化、内容哈希、HTML 清洗、原文抓取。"""
from __future__ import annotations

import hashlib
import logging
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "gclid", "fbclid", "mc_cid", "mc_eid", "ref", "ref_src", "source", "spm",
}

_STRIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "iframe", "form"}


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return url.strip()
    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    query_pairs = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))
    path = parsed.path
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", query, ""))


def html_to_text(html: str | None) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(_STRIP_TAGS):
        tag.decompose()
    text = soup.get_text(separator=" ")
    return re.sub(r"\s+", " ", text).strip()


def content_hash(*parts: str | None) -> str:
    normalized = " ".join((p or "").strip().lower() for p in parts)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


async def scrape_article(client: httpx.AsyncClient, url: str) -> str:
    """抓取文章页面原文，提取正文内容。"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        resp = await client.get(url, follow_redirects=True, headers=headers)
        resp.raise_for_status()
    except Exception as exc:
        logger.debug("scrape_article fetch failed for %s: %s", url, exc)
        return ""

    soup = BeautifulSoup(resp.text, "lxml")

    for tag in soup(_STRIP_TAGS):
        tag.decompose()

    # 按优先级查找正文容器
    selectors = [
        "article", "[role='main']", "main",
        ".prose", ".post-content", ".article-content", ".entry-content",
        ".blog-content", ".content-body", ".post-body",
    ]
    body = None
    for sel in selectors:
        body = soup.select_one(sel)
        if body:
            break

    if body is None:
        body = soup.body or soup

    text = body.get_text(separator="\n")
    # 清理：合并连续空行
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
