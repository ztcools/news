"""文本工具：规范化、去重指纹、相似度、原创度度量。

这个模块承担两件对产品定位至关重要的事：

1. **去重**：同一件事往往同时出现在官博、GitHub Release、X、媒体转载里。
   canonical_url + content_hash 抓完全相同的转载，simhash 抓「改了标题的
   洗稿」。没有这一层，首页会被同一条消息灌满。

2. **原创度**：平台的立场是「整合与解读」而非搬运。overlap_ratio() 用
   最长公共子串占比来量化「成稿与原文的字面重合度」，流水线据此拦下
   实质上是翻译/复制的产出。这是法律风险的技术兜底。
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from rapidfuzz import fuzz

# 各类平台的跟踪参数，规范化时一律剔除
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "gclid", "fbclid", "igshid", "mc_cid", "mc_eid", "ref", "ref_src", "ref_url",
    "source", "spm", "from", "share_token", "s", "t", "cmpid", "smid",
    "__twitter_impression", "guccounter", "guce_referrer", "guce_referrer_sig",
}

_WS_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<\s*/?\s*([a-zA-Z][a-zA-Z0-9]*)[^>]*>")
#: 行内标签删掉即可；块级标签要换成空格，否则相邻两段会被粘成一个词。
#: 不区分的话 "<b>GPT-5</b>." 会变成 "GPT-5 ." —— 这段文本要喂给 LLM 做
#: 甄别与撰稿，标点前的空格会让模型误判句子边界。
_INLINE_TAGS = frozenset({
    "a", "b", "i", "u", "s", "em", "strong", "code", "span", "small", "sub", "sup",
    "mark", "abbr", "cite", "q", "kbd", "samp", "var", "del", "ins", "time", "font",
    "tt", "big", "label",
})
_SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_SLUG_STRIP_RE = re.compile(r"[^a-z0-9一-鿿]+")
_URL_IN_TEXT_RE = re.compile(r"https?://\S+")
_MENTION_RE = re.compile(r"[@＠][\w]+")
_HASHTAG_RE = re.compile(r"[#＃][\w一-鿿]+")
_CJK_RE = re.compile(r"[一-鿿]")
_WORD_RE = re.compile(r"[a-z0-9]+")


# ------------------------------------------------------------------ URL
def canonicalize_url(url: str) -> str:
    """规范化 URL 用于跨源去重。

    统一 scheme/host 大小写、剔除跟踪参数与 fragment、去掉尾部斜杠。
    保留其余查询参数——它们可能是真正的资源标识（如 ?v= 视频 id）。
    """
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()

    scheme = (parts.scheme or "https").lower()
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    # 默认端口无意义
    for suffix in (":80", ":443"):
        if host.endswith(suffix):
            host = host[: -len(suffix)]

    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
         if k.lower() not in _TRACKING_PARAMS]
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, host, path, query, ""))


def url_domain(url: str) -> str:
    try:
        host = urlsplit(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return ""


# ------------------------------------------------------------------ 清洗
def strip_html(raw: str | None) -> str:
    """HTML → 纯文本。先摘掉 script/style，避免把 JS 当正文。"""
    if not raw:
        return ""
    text = _SCRIPT_RE.sub(" ", raw)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.IGNORECASE)
    text = _TAG_RE.sub(
        lambda m: "" if m.group(1).lower() in _INLINE_TAGS else " ", text
    )
    text = html.unescape(text)
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def normalize_text(text: str | None) -> str:
    """用于比较的归一化形式：NFKC、去链接/@/#、小写、压空白。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _URL_IN_TEXT_RE.sub(" ", text)
    text = _MENTION_RE.sub(" ", text)
    text = _HASHTAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip().lower()


def slugify(text: str, *, max_length: int = 80, fallback: str = "item") -> str:
    """生成 URL slug。保留中日韩字符（中文标题也能得到可读 slug）。"""
    if not text:
        return fallback
    base = unicodedata.normalize("NFKC", text).lower()
    base = _SLUG_STRIP_RE.sub("-", base).strip("-")
    base = re.sub(r"-{2,}", "-", base)
    return base[:max_length].strip("-") or fallback


def word_count(text: str) -> int:
    """中英混排的词数估算：CJK 按字计，拉丁按词计。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    latin = len(_WORD_RE.findall(text.lower()))
    return cjk + latin


def read_minutes(text: str) -> int:
    """阅读时长。中文 ~400 字/分，英文 ~220 词/分，取折中 300。"""
    return max(1, round(word_count(text) / 300))


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if not text or len(text) <= limit:
        return text or ""
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


# ------------------------------------------------------------------ 指纹
def content_hash(*parts: str | None) -> str:
    """内容哈希：完全相同的转载会得到同一个值。"""
    joined = "\n".join(normalize_text(p) for p in parts if p)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


#: 字符 n-gram 长度。在中英文各 6 组「洗稿改写」与 5 组「无关消息」上实测：
#: n=2 间隔 2，n=3 间隔 12，n=4 间隔 5，n=5 间隔 0（完全无法区分），n=6 间隔 3。
#: n=3 的可分性最好，故取 3。
_SHINGLE_SIZE = 3


def _shingles(text: str, size: int = _SHINGLE_SIZE) -> list[str]:
    """字符 n-gram 特征。

    刻意不用「分词后的 word shingle」，那样有两个致命问题：

    1. **中文失效**：中文不带空格，``split()`` 会把整个小句当成一个 token，
       一条中文标题只能产出 1-2 个特征，指纹几乎是随机值。而我们的
       RawItem 里中文占比不低，等于对中文完全不去重。
    2. **短文本漂移**：标题和推文只有十几个词，4-word shingle 只剩 9 个
       特征，改动一个词会同时污染其中 4 个。实测「改词洗稿」的汉明距离
       (28) 反而大于两条完全无关的消息 (23)——判据方向是反的。

    字符 n-gram 对中英文同时有效，且特征数≈文本长度，短文本也有足够
    的投票基数，是 CJK 近重复检测的常规做法。
    """
    t = normalize_text(text)
    if not t:
        return []
    if len(t) <= size:
        return [t]
    return [t[i : i + size] for i in range(len(t) - size + 1)]


def simhash(text: str, *, bits: int = 64) -> int:
    """SimHash 指纹。改几个词的「洗稿」仍会得到邻近指纹，
    配合 hamming_distance 可在 O(1) 比较里识别近重复。"""
    shingles = _shingles(text)
    if not shingles:
        return 0
    # 同一特征重复出现即自然获得更高权重，故按出现次数累加
    weights: dict[str, int] = {}
    for sh in shingles:
        weights[sh] = weights.get(sh, 0) + 1
    vector = [0] * bits
    for sh, weight in weights.items():
        h = int.from_bytes(hashlib.blake2b(sh.encode("utf-8"), digest_size=8).digest(), "big")
        for i in range(bits):
            vector[i] += weight if (h >> i) & 1 else -weight
    fingerprint = 0
    for i, v in enumerate(vector):
        if v > 0:
            fingerprint |= 1 << i
    return fingerprint


_UINT64_MASK = (1 << 64) - 1


def to_signed64(value: int) -> int:
    """无符号 64 位指纹 -> Postgres BIGINT 可存的有符号值。

    simhash() 产出的是无符号 64 位整数（最大 2^64-1），而 BIGINT 是**有符号**
    的（上限 2^63-1）。实测约 25% 的指纹会超界，直接入库会报
    ``bigint out of range``——即每四条 RawItem 就有一条写不进去。
    因此入库前必须过这一层。
    """
    value &= _UINT64_MASK
    return value - (1 << 64) if value >= (1 << 63) else value


def from_signed64(value: int) -> int:
    """BIGINT 读回的有符号值 -> 无符号 64 位指纹。"""
    return value & _UINT64_MASK


def hamming_distance(a: int, b: int) -> int:
    """两个指纹的位差。

    先掩到 64 位，因此有符号（从库里读出的）与无符号（刚算出来的）表示
    可以混用——二者补码的低 64 位相同，掩码后 XOR 结果一致。
    """
    return bin((a ^ b) & _UINT64_MASK).count("1")


#: simhash 候选阈值（64 位）。实测近重复落在 8-19，无关消息落在 31-39，
#: 取 24 位于间隔中部。注意这比「长文档 simhash 取 3-6」的经典值宽得多，
#: 因为这里的输入是标题/推文级短文本 + 字符 3-gram，本就该更宽松；
#: 精度由第二阶段的 similarity 兜住。
SIMHASH_CANDIDATE_DISTANCE = 24

#: 第二阶段判定阈值。实测近重复 84-94，无关消息 15-41，取 70。
NEAR_DUPLICATE_SIMILARITY = 70.0


def is_near_duplicate(
    a: str,
    b: str,
    *,
    max_distance: int = SIMHASH_CANDIDATE_DISTANCE,
    min_similarity: float = NEAR_DUPLICATE_SIMILARITY,
) -> bool:
    """两阶段近重复判定。

    单靠 simhash 不够：它是为「海量文档 O(1) 比较」设计的，短文本上精度
    有限。单靠 rapidfuzz 也不行：它是 O(n·m)，逐条比对整库不可行。

    因此 simhash 只负责**廉价召回**（入库时把指纹存进 raw_items.simhash，
    用汉明距离快速筛出候选），最终判定交给 similarity()。两级阈值在实测
    数据上都留有宽裕间隔。
    """
    if not a or not b:
        return False
    if hamming_distance(simhash(a), simhash(b)) > max_distance:
        return False
    return similarity(a, b) >= min_similarity


def similarity(a: str, b: str) -> float:
    """0-100 的相似度，用于标题聚类。token_set_ratio 对词序不敏感，
    适合「OpenAI 发布 GPT-5」与「GPT-5 released by OpenAI」这类同义表述。"""
    if not a or not b:
        return 0.0
    return float(fuzz.token_set_ratio(normalize_text(a), normalize_text(b)))


# ------------------------------------------------------------------ 原创度
def longest_common_substring_length(a: str, b: str) -> int:
    """最长公共子串长度（滚动数组，O(len(a)*len(b)) 时间 / O(len(b)) 空间）。

    上游已把输入截断到几千字，代价可控。
    """
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


#: 短于此长度的连续重合一律不计入照抄。
#: 「SWE-bench Verified」「GPT-5.5」「$3 per million input tokens」这类专有名词
#: 与指标短语是绕不开的——报道同一件事必须能原样写出名字。真正的照搬信号是
#: 成句成段，而不是一个 benchmark 名。
_MIN_COPIED_RUN = 40


def overlap_ratio(
    draft: str,
    source: str,
    *,
    sample_limit: int = 4000,
    min_run: int = _MIN_COPIED_RUN,
) -> float:
    """成稿与原文的字面重合度（0-1）。

    定义为「最长连续照抄片段」占成稿长度的比例。之所以用最长子串而不是
    整体相似度：讨论同一件事必然共享专有名词与数字，整体相似度会虚高；
    真正的侵权信号是**成段照搬**，正是最长公共子串在捕捉的东西。

    两点保护，缺了任何一点这个指标在短文本上都会误判：

    1. 最长重合短于 ``min_run`` 时直接返回 0——那是名词而非照抄。
    2. 分母是成稿长度，因此同一个专有名词在越短的文本里占比越高。
       没有第 1 条，dek、takeaway 这类短字段会仅因为出现了 benchmark
       名字就被判为侵权，越短越容易被拦——与实际风险恰好相反。
    """
    d = normalize_text(draft)[:sample_limit]
    s = normalize_text(source)[:sample_limit]
    if not d or not s:
        return 0.0
    run = longest_common_substring_length(d, s)
    if run < min_run:
        return 0.0
    return run / len(d)


def max_overlap_ratio(draft: str, sources: list[str]) -> float:
    """对多个来源取最大重合度——只要跟任一来源重合过高就算不合格。"""
    return max((overlap_ratio(draft, s) for s in sources if s), default=0.0)
