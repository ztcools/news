# Frontier — AI Information-Edge Intelligence Platform

> Every day, 5 minutes is all it takes to learn what the world's leading AI companies are truly worth knowing about.
>
> **The focus is integration, not curation.**

Frontier automatically aggregates information from multiple sources — X (Twitter), official blogs, GitHub, Hacker News, Reddit — and uses an LLM to judge "does this message actually deliver value to people". It then merges multiple sources covering the same event and reorganizes them into an **original bilingual (Chinese + English) illustrated report**. Junk is blocked before it ever enters the database, and the platform produces at most 50 items a day, fully configured from the admin panel and running unattended.

Author: zt

---

## 1. What Problem Does This Project Solve

Key information from the AI frontier (model releases, benchmark results, price changes) is scattered across fragmented tweets, official blogs, and community discussion, and is heavily mixed with noise. Manual tracking is expensive, while simple aggregation just becomes a valueless information stream. Frontier's approach is:

| Stage | What it does | Key trade-off |
|------|--------|----------|
| Collect | Multiple connectors fetch in parallel | Only stores **summaries** and **image URLs**, never the full text |
| Pre-filter | Rules + fingerprint dedup | Free filtering that costs no tokens, blocks the vast majority of noise |
| Triage | LLM judges the value of each item | Judges "is it worth the reader's time", not "is it relevant" |
| Cluster | Merges multiple sources for the same event | One article per event, no repeated flooding |
| Synthesize | LLM produces original bilingual reports | Passes the originality gate or it isn't published |
| Publish | Daily cap + optional human review | Better to publish nothing than to publish junk |

### Copyright and originality

This is the most critical boundary in the architecture, realized as a division of labor between two tables:

- **`raw_items`** — other people's content. Only stores the title, **summary**, image URL, and source; never stores the full text, **never displays it publicly**, and only serves as the input and provenance basis for writing.
- **`stories`** — our own content. Original bilingual reports that must pass the `overlap_ratio()` originality gate before publication (measuring the share of the report taken up by "the longest contiguous copied fragment"), and preserve a complete provenance chain through `story_sources` so every article's references can be traced at any time.

In other words, "AI-filtered, then integrated, then published" isn't just a product claim — there are table structures and code-level gates backing it up.

---

## 2. Tech Stack

| Layer | Choice | Why |
|----|------|--------|
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2.0 async · Alembic | A proven combination for async I/O-bound collection workloads |
| Frontend | Next.js 15 App Router · React 19 · TypeScript · Tailwind 3.4 | SSR is good for SEO, and the standalone output has a low memory footprint |
| Database | PostgreSQL 16 | JSONB, generated columns, partial indexes, and `pg_trgm` Chinese search in one shot |
| Cache | Redis 7 | Caching / rate limiting / distributed locks |
| LLM | No SDK, bare `httpx` | Key and base_url are read from the database at runtime; an SDK is only a burden |
| Deployment | Docker Compose | Every service has explicit CPU/memory limits, tuned for 2C4G |

### Why the LLM layer uses no official SDK

The requirement was "no Key for now, reserve the interface, configurable from the admin panel". This means the provider, base_url, model, and Key all need to be read from the database **at runtime** and hot-swappable. The design premise of official SDKs is exactly the opposite (fixed from environment variables at process startup), so forcing one in would add a layer of pointless adaptation. Using `httpx` directly to align with the three protocols (OpenAI-compatible / Anthropic / Gemini) is simpler and more controllable, and also supports any third-party relay gateway along the way.

---

## 3. Resource Planning for 2C4G

A 500M connection with 2 cores and 4G of RAM is a hard constraint, so every container has explicit limits, leaving roughly 700MiB of headroom total:

| Service | Memory limit | CPU limit | Notes |
|------|---------|---------|------|
| nginx | 128M | 0.5 | gzip + brotli + 30-day disk cache for the image proxy |
| frontend | 640M | 1.0 | Next.js standalone |
| backend | 896M | 1.5 | uvicorn single worker + uvloop |
| worker | 768M | 1.0 | Collection and report-writing pipeline |
| postgres | 768M | 1.0 | `shared_buffers=256MB`, `max_connections=60` |
| redis | 256M | 0.5 | `maxmemory 192mb`, `allkeys-lru` |

A few specific decisions for a small machine:

- **Images never touch disk**, only URLs are stored; nginx reverse-proxies them with a disk cache, saving both disk and bandwidth.
- **The background visual is a pure CSS gradient grid**, with no large background images — saving a few hundred KB on the initial paint.
- Postgres has `synchronous_commit` turned off and `wal_compression` enabled: this is an intelligence site, not a ledger, so a little durability is traded for I/O.
- The deploy script checks swap, because Next.js builds easily OOM on a 4G machine.

---

## 4. Directory Structure

```
backend/
  app/
    core/          config / database / redis / crypto / security / cache / ratelimit / text
    models/        base(enums) · config · content · registry · ops · user
    llm/           types · base · json_utils · router + providers/(three protocols)
    connectors/    types · base · feed · x(four backends) · rss · github · community · web_search
    pipeline/      prefilter · collect · triage · cluster · synthesize · runner
    services/      settings(runtime config: takes effect immediately after editing in the DB)
  alembic/         env.py + versions/0001_init_schema.py
  pyproject.toml   ruff rules (line-length 100, Chinese comments measured by code point width)
frontend/          Next.js 15 App Router
nginx/             nginx.conf + conf.d/
docker-compose.yml
deploy.sh
```

### Core modules at a glance

| File | Responsibility |
|------|------|
| `core/config.py` | Only holds **infrastructure** config; product config all lives in the DB and takes effect without a restart |
| `core/crypto.py` | Third-party keys encrypted before storage (Fernet + HKDF derived from SECRET_KEY) |
| `core/security.py` | Dual-token JWT + bcrypt (SHA-256 pre-hash to bypass the 72-byte truncation) |
| `core/text.py` | Dedup fingerprints, originality gate, URL normalization — the technical safety net for the product positioning |
| `models/config.py` | `Setting` and `AgentConfig`: everything configurable from the admin panel |
| `llm/router.py` | Role-based routing + failover + circuit breaker + usage accounting + graceful degradation when no Key |
| `llm/json_utils.py` | Rescues JSON from the model's dirty output, saving the cost of one retry |
| `services/settings.py` | Runtime config read/write; secrets encrypted before storage, never in plaintext in Redis |
| `connectors/types.py` | `FetchedItem` data contract + error model layered by `retryable` |
| `connectors/base.py` | Shared httpx connection pool, collection context snapshots, HTTP status categorization |
| `connectors/x.py` | X's four backends (official / relay / RSSHub / Nitter) degrading in sequence |
| `connectors/feed.py` | RSS/Atom parsing, reused by rss, RSSHub, and Nitter |
| `pipeline/prefilter.py` | Pure rules layer: formal junk is dropped before spending a single token |
| `pipeline/cluster.py` | Multi-source merge for the same event — where "integration, not curation" is realized |
| `pipeline/synthesize.py` | Bilingual report writing + originality gate + image whitelist |
| `pipeline/runner.py` | Orchestration, distributed mutual exclusion, three-state tracking (partial success never rolls back) |

### Config boundaries

`.env` only holds infrastructure config (connection strings, SECRET_KEY, ports).
The LLM gateway, API Keys, all thresholds, the daily item cap, prompts, information sources, and the company list **all live in the database**, taking effect immediately after editing in the admin panel — no container restart needed.

---

## 5. Data Model

19 business tables across four domains:

- **Content**: `companies`(global top 10) · `sources` · `raw_items` · `stories` ·
  `story_sources` · `tags` + two many-to-many join tables
- **Model library**: `model_releases` · `model_prices` · `benchmarks` · `benchmark_scores`
- **Ops**: `pipeline_runs` · `audit_logs` · `digests`
- **Config/users**: `settings` · `agent_configs` · `users` · `bookmarks`

A few deliberate design choices:

- **Chinese search uses `pg_trgm`, not `to_tsvector`**. Postgres' built-in tokenizer doesn't segment Chinese, so a Chinese-language query (e.g., one for "large-model pricing") is useless on tsvector. Instead we use a `search_text` generated column + a trigram GIN index.
- **Enums use string constant classes, not native PG ENUMs**. Adding values to a native ENUM requires changing DDL, while topics and connector types are things that keep expanding.
- **Hand-maintained indexes** (trigram, partial indexes with WHERE) can't be expressed with SQLAlchemy's `Index()`, so they're written in migration scripts and registered in `include_object()` in `alembic/env.py` — otherwise every autogenerate would try to delete them.

### Data layer verified items

Run against a real Postgres 16 container, rather than merely trusting the model definitions:

- Migration `upgrade` / `downgrade` round-trips cleanly (20 tables ⇄ only `alembic_version` remains)
- autogenerate with zero drift
- Many-to-many joins, JSONB round-trip, `search_text` generated column auto-fills
- Chinese substring search hits the trigram index
- simhash fingerprint BIGINT round-trip is lossless (see below)

---

## 6. LLM Gateway Layer

The user's original constraint was "no Key for now, reserve the interface, configurable from the admin panel". This single requirement defines the whole layer: provider, base_url, model, and Key are all read from the database **at runtime**, are hot-swappable, and the platform keeps running even with no Key configured.

### Lifecycle of a single call

```
complete(role, messages)
  ├─ Look up agent_configs: role matches + enabled + not tripped, ascending by priority
  ├─ Try each in turn
  │    success         → record usage (last_ok_at / reset failure count / accumulate tokens) and return
  │    retryable fail  → backoff retry once in place, then move to the next Agent if still failing
  │    non-retryable fail → no retry, move directly to the next
  ├─ all failed        → throw the last error
  └─ none at all       → throw LLMNotConfiguredError (**expected state**, not a failure)
```

The last line is the reason the whole layer exists: after the pipeline catches `LLMNotConfiguredError`, it degrades to "collect only + pre-filter only" — collection, dedup, and storage keep working as usual, it just doesn't produce reports. As soon as a Key is filled in from the admin panel, it recovers automatically with no restart.

### Three decisions worth explaining

**Why 401 also moves to the next Agent.** The semantics of `retryable=False` is "retrying the same Agent is pointless", not "give up entirely". A 401 is terminal for this gateway, but the next gateway's Key is independent — it could easily be good.

**Why retryable errors retry in place on the same Agent first.** The vast majority of users only configure **one** Agent, in which case "move to the next" has nowhere to go, and a single sporadic 429 would kill the article outright. Retrying on the same gateway after a short wait has a fairly high success rate, whereas not retrying costs you the content. When the gateway returns `Retry-After`, the gateway's word wins (it knows better than we do when the quota recovers) — but if it exceeds 20 seconds we stop waiting; blindly obeying `Retry-After: 3600` is tantamount to hanging the pipeline. There's also a cross-Agent total attempt cap of 5, so "all 4 Agents down × retry each" can't drag a single call into minutes and blow the whole pipeline's time budget.

**Why an internal retry only records one failure.** The semantics of `consecutive_failures` is "the number of **calls** that failed consecutively", and the circuit-breaker threshold of 5 is defined against that. If we accumulated by attempt count, 2.5 calls would trip the breaker — inconsistent with what the admin panel displays.

### Verified items (125 assertions, all passing)

Used `httpx.MockTransport` to impersonate the three gateways, plus a real Postgres, to run routing and accounting:

- **Request construction for the three protocols**: OpenAI's `response_format`, Anthropic's `system` hoisted to the top level + `x-api-key` + `anthropic-version`, Gemini's model name in the URL + `systemInstruction` + `responseMimeType`
- **Response parsing**: for Anthropic, only take the `type=="text"` content fragments (when web search is enabled, `server_tool_use` objects mix into the array, and splicing them into the article would pollute it); for OpenAI, fall back to `reasoning_content` when `content` is null (reasoning models)
- **`base_url` tolerance**: recognizes even when the user fills in the complete endpoint
- **Mapping of 9 HTTP error codes → retryable**, plus 200-but-HTML (the relay gateway wrapped by a risk-control page), 200-but-structure-doesn't-match-protocol, and Gemini safety-policy interception
- **Failover**: p10 fails → retries → falls to p20 successfully, p30 never called
- **Circuit breaker**: 5 consecutive failures removes from candidates; one success clears it and resets `last_error`
- **Concurrency-safe counting**: incremented via a SQL expression rather than read-modify-write
- **Self-hosted gateways without a Key** (vLLM / Ollama) aren't misjudged as bad config
- **Corrupted ciphertext** (after SECRET_KEY rotation) Agents are skipped and a readable error is written
- **`json_utils`** rescues 11 kinds of dirty output: fences, chatty pre/postamble, trailing commas, `}` inside the body, full-width quotes; and confirmed the fix order doesn't break Chinese quotes in the body
- **Truncation reports a specific error**: when `finish_reason=length`, it says "truncated by max_tokens, please increase that Agent's max_tokens" rather than a vague "invalid JSON" — the latter would send someone off to edit the prompt when the real fix is a number in the admin panel

---

## 7. Connector Layer

Eight connectors, all implementing the same `BaseConnector.fetch(config, ctx)` contract and producing a unified `FetchedItem`. The "add data source" form in the admin panel is generated dynamically by `describe_connectors()`; the frontend doesn't hardcode the fields of any single source.

| Connector | Requires credentials | What it does |
|--------|----------|----------|
| `x_timeline` / `x_search` | **No** (see below) | Primary sources: official account announcements and topic heat |
| `rss` | No | Each company's official blog/news page |
| `github_release` | Optional Token | The hardest, earliest, and most structured signal of "new version released" |
| `github_trending` | No | What independent developers are building (grassroots vibe-coding hotspots) |
| `hackernews` | No | Developers' real reactions to releases |
| `reddit` | No | Hands-on verdicts from vertical communities like r/LocalLLaMA |
| `web_search` | Requires the researcher role | Chinese communities and long-form analysis — the part with no unified RSS |

### How "no Key for now" was actually delivered

The requirement said the Agent has no API Key yet, just reserve the interface. There's no empty implementation here — the X connector has **four legs**, tried in sequence per the `x_backend_order` configured in the admin panel:

```
official (requires Bearer Token)  →  relay (third-party relay)  →  RSSHub  →  Nitter
```

The first two are skipped when not configured (no requests are sent), and the last two need **zero credentials**. So from day one the X source genuinely returns data; getting the official Key later is just filling in a field in the admin panel — no code changes needed. The reason each leg failed is stitched into the final exception, so the admin panel sees a complete chain like "official: not configured; rsshub: upstream rate-limited (429); nitter: all instances unavailable" instead of a single "fetch failed".

Third-party relay API response shapes differ across providers (flat arrays, `data.tweets` wrappers, deeply nested `result.timeline.instructions.entries`), and such services are short-lived with fields that change often. So instead of writing an adapter class per provider, we use an alias table + bounded-depth probing: `_find_tweet_list()` looks for arrays layer by layer, and `_looks_like_tweets()` verifies "what's in this array really is tweets" — otherwise it would grab user lists or cursor markers and parse a pile of empty entries, which is harder to debug than a direct failure.

### Two hard constraints running through the whole layer

1. **Only store summaries and image URLs**. `FetchedItem.to_raw_values()` truncates the body per config; images only keep their URL without downloading (the frontend fetches via `/api/media/proxy`). A RawItem is never shown publicly — it only serves as input to triage and report writing.
2. **Failures must throw exceptions, never return an empty list**. Confusing the two means the source health indicator shows healthy forever — that Cloudflare verification page trap in `feed.py` is exactly how it happened.

### Verified items (190 assertions, all passing)

Four test scripts, with `httpx.MockTransport` impersonating upstreams plus a real Postgres/Redis:

- **feed (36 items)**: run with the container timezone set to `Asia/Shanghai`, confirming `pubDate` is interpreted as UTC without drift; `<b>GPT-5</b>.` isn't stripped into `GPT-5 .`; official blog entries missing `pubDate` aren't dropped; HTML impersonating a feed throws an error rather than returning empty
- **X (53 items)**: parsing per each of the four legs, the three relay shapes, the three auth methods (`bearer` / `x-api-key` / query), the complete degradation chain (data even with zero credentials, unconfigured legs send not a single request, dead Nitter instances skipped and live ones take over), handle→id cache hits, mirror links restored to `x.com`, classification and retry counts for the 5 HTTP error types, and entries with no engagement data not being killed by the engagement threshold
- **Per-source (56 items)**: GitHub draft versions skipped / same-day duplicate fetches yield the same `external_id` / page redesigns throw errors, HN keywords hit the time-ordered API and discussion links are kept separate from the original article links, Reddit triple filter for pinned / NSFW / low-upvote, registry self-description is complete
- **Config and retrieval (45 items)**: secrets stored as ciphertext, `load_all` doesn't decrypt, **no plaintext in the Redis cache**, submitting an empty string counts as "unchanged" and doesn't clear existing Keys, numeric items stored as text fall back to defaults instead of crashing, web_search degrades silently when `researcher` isn't configured, model-fabricated entries without links are dropped, different URL forms of the same article are deduplicated

---

## 8. Content Pipeline

Five stages, handing off through the `raw_items.stage` field in the database rather than passing objects around in memory — a failure in any stage doesn't lose the work done before it: once collection finishes it's persisted, and triage can be caught up tomorrow.

```
collect       fetch → rules pre-filter → four-way dedup  → raw_items(stage=new)
triage        LLM judges information increment per item   → triaged / rejected
cluster       multi-source merge for the same event (not persisted) → candidate topics
synthesize    original bilingual report + originality gate → stories(review / published)
runner        orchestration, mutual exclusion, tracking
```

### Why triage and cluster are separate

`prefilter` is pure rules and doesn't touch the database or judge "is this AI-related" — formal junk (no title, out of window, blacklisted domains, raffle talk, links-and-@s only) is blocked with regex alone, and the semantic judgment is left to `triage`. Conversely, `cluster` uses **no LLM at all**: "are these two the same event" is already accurate enough using literal similarity once the entities (model names, company names) extracted by triage are in hand, and this judgment runs O(n²) times — asking the model every time would be pure waste.

Cluster's output directly determines report quality, and this is where "integration, not curation" is realized:

| Input | What can be written |
|------|-------------|
| A single item | Can only write "some account said something" |
| Multiple items | How the official source put it, how the benchmark ran, how the community reacted |

Therefore the primary source is chosen in ascending `tier` order, and **media reposts are never the primary source**; when the same event is followed up the next day, it's first compared against Stories already in the 7-day window (by title, and by `facts.entities`) to avoid writing an almost-identical article a second day in a row.

### Four-way dedup, from cheap to expensive

| Layer | Criterion | Cost |
|----|------|------|
| Within-batch duplicate | Fingerprint comparison | No DB query |
| Within-source duplicate | `ON CONFLICT DO NOTHING` | Deferred to the unique constraint |
| Cross-source same link | `canonical_url` / `content_hash` batch query | One query |
| Cross-source paraphrased | simhash Hamming-distance recall → rapidfuzz verdict | Candidate set read into memory |

The last layer **must construct the text identically on both sides** (title + first 400 characters of the excerpt). The simhash at ingestion time is computed over "title + excerpt", and if the candidate-set side takes only the title, rapidfuzz ends up comparing "title + excerpt" against "title" — the similarity of the same paraphrased piece drops from 91 to 54, falling below the threshold. This bug was caught once during verification.

### Originality gate

For the draft and each source, "the share of the report taken up by the longest contiguous copied fragment" is measured (`overlap_ratio`, `_MIN_COPIED_RUN=40`) and the maximum is taken. If it exceeds `originality_max_overlap` (default 0.18), the previous version and the red line are sent back to the model to rewrite; if it still exceeds after rewriting, a flag is set to route it to human review — **`auto_publish` cannot override the flag**.

The threshold goes through `ctx.real()` rather than `ctx.number()`. 0.18 through `int(float(...))` would become 0, silently turning off the copyright red line — the most dangerous kind of failure.

Images are only taken from the URL whitelist provided by the source materials; anything the model produces that isn't on the whitelist is discarded outright: models fabricate URLs with non-trivial probability, and a wrong image link is an externally visible incident.

### What happens when there's no API Key

Both `triage` and `synthesize` **refuse to pass**: they record `skipped` and the material stays at its current stage, then the next round naturally catches it up once a Key is configured in the admin panel. Letting untriaged material go straight to a finished report would hand the "integration, not curation" bottom line over to luck. `collect` and `cluster` don't need a Key and keep working, so the admin panel can see from the start "what was gathered today and which articles will be written".

### Three deliberate trade-offs

1. **Concurrent fetch, serial writes**. Of the 60 connections, API and worker each take 5+10; opening a dozen concurrent sessions to write a few dozen rows of data buys nothing and just saturates the pool. Fetching is second-scale, writing is millisecond-scale — concurrency for the slow part is enough.
2. **LLM calls happen outside the transaction**. A single triage run takes a dozen seconds, and holding a transaction open while waiting would leave the connection `idle in transaction` for a long time. "No two processes review the same batch" is guaranteed by the runner's distributed lock, not row locks — the cost of a row lock is precisely that long transaction.
3. **Join tables are upserted directly**. `story.companies.append(...)` is a lazy-loading collection; in an async session the implicit I/O it triggers raises `MissingGreenlet`. The fix is direct `pg_insert(...).on_conflict_do_nothing()` against `story_companies` / `story_tags`.

### Verified items (170 assertions, all passing)

Real Postgres + `httpx.MockTransport` impersonating upstreams + a stub router impersonating the LLM, with Redis deliberately pointed at an unusable port to test degradation:

- **Prefilter (19 items)**: each of the six kill rules hits on its own, short titles with a body are let through, subdomains also hit the blacklist, the scoring order of hierarchy > engagement > density, engagement boost has an upper cap, both dedup paths of within-batch same link and within-batch paraphrase
- **Collect (22 items)**: five fetched, three stored (1 discarded by rules + 1 cross-source duplicate), `utm_*` parameters stripped from `canonical_url`, paraphrased rewrites caught by near-duplicate detection, no source selected before `next_fetch_at`, `force` refetch fully deduplicated, whole round skipped when the daily quota is exhausted / truncated when only 2 remain, 404 sources marked red with ≥2× backoff, unknown connectors fall straight to 8× with a readable error, lower `tier` sources come first
- **Triage (24 items)**: stage transitions on both sides of the threshold, kill reasons state the threshold, `lang` filled in by the model, model missed answers accumulate `attempts` and are killed after two rounds, `JSONParseError` doesn't blow up the round and material stays in `new`, `skipped` with material untouched when no Agent exists, 5 items split into 3 review batches at `batch_size=2`
- **Cluster (20 items)**: cross-source merge for the same event, media is never the primary source, entity merge dedup, companies attached by alias and `metadata` doesn't hit `Meta`, **cluster doesn't change stage**, topics already written are excluded, the daily cap deducts articles already published today
- **Synthesize (59 items)**: hallucinated image URLs removed, hero image taken from the whitelist, facts land in three categories, `facts.entities` supports cross-round dedup, primary/secondary source roles and original links tracked, materials turn to `used` and point back to the story, tag and company counts, verbatim copying triggers a rewrite and the rewrite request carries the previous version and the red line, still over the line after rewrite → not published, published once rewrite meets the bar, body too short / missing Chinese title / missing one-line summary all route to human review, decimal thresholds never integerized, slug conflicts don't collide, one failed draft never leaves a half-written article and the material stays `triaged`
- **Orchestration (26 items)**: `run_full` four-stage tracking and token totals, `pipeline_runs` persisted, when triggered concurrently one side records `skipped` rather than failed and two articles are never written, per-stage entry points each have three-state statuses, cache invalidation with Redis down only logs and doesn't throw

---

## 9. Pitfalls Encountered and Fixed

Recorded here because all of these are the type that "will definitely blow up in production unless actually tested":

1. **Alembic migration silently rolled back**. Running `SELECT pg_advisory_lock(...)` before `context.configure()` triggers SQLAlchemy's autobegin; Alembic then detects an existing external transaction and no longer commits on its own — the log shows "Running upgrade → 0001" but not a single table exists in the database. Switched to the transaction-level `pg_advisory_xact_lock` and an explicit `commit()` after `run_sync`.

2. **simhash overflowed BIGINT**. The fingerprint is unsigned 64-bit (max 2^64-1), while BIGINT is signed (max 2^63-1) — in practice about **25%** of fingerprints hit `bigint out of range`, meaning one in every four RawItems fails to be written. Added `to_signed64()` / `from_signed64()` to convert at the database boundary, and masked `hamming_distance()` to 64 bits so the two representations can be mixed freely.

3. **simhash was completely useless for Chinese**. The original implementation used `split()` to make word shingles; Chinese has no spaces, so a whole sentence becomes a single token and a Chinese title yields only 1-2 features, making the fingerprint nearly random. English short titles had only 9 features, and changing one word polluted 4 of them — in practice the Hamming distance of a "reworded paraphrase" (28) was actually **greater** than two unrelated messages (23): the criterion pointed the wrong way. Switched to character n-grams (works for both Chinese and English), and calibrated n=3 for the best separability across 6 Chinese and 6 English paraphrase samples plus 5 unrelated samples (spacing of 12 bits). The final design is two-stage: simhash does cheap recall, rapidfuzz does the precise verdict.

4. **The originality gate misjudged short texts**. The denominator is the length of the draft, so the same proper noun occupies a larger share in shorter texts — short fields like `dek` and `takeaway` would be flagged as infringement merely for containing "SWE-bench Verified", with shorter texts more likely to be blocked, exactly opposite to actual risk. Added a minimum contiguous-fragment length threshold (fragments < 40 characters don't count): that's a noun, not copying.

5. **NOT NULL time fields had no default**. `fetched_at`, `first_seen_at`, `started_at` and the like are "valid the moment the row is born" timestamps, yet required the caller to fill them explicitly every time. Unified them with `server_default=now()`, eliminating a whole class of insert failures caused by connectors forgetting to fill them.

6. **Fetch failures were disguised as "no new content today"**. A Cloudflare verification page could be parsed by feedparser as loose XML with `bozo` false and `entries` empty, so a hard failure was indistinguishable from "upstream genuinely hasn't updated" — the source health indicator would show healthy forever, and nobody knew the source had been dead for weeks. Fixed by judging "is this actually a feed" via `parsed["version"]`: a recognized feed has a value (`rss20` / `atom10`), while a verification page yields an empty string.

7. **`strip_html` inserted spaces before punctuation**. The original implementation replaced every tag with a space, so `<b>GPT-5</b>.` became `GPT-5 .`. This text is the input to LLM triage and report writing, and a space before punctuation makes the model misjudge sentence boundaries. Fixed by distinguishing inline tags (deleted) from block-level tags (replaced with a space) — without the distinction, two adjacent paragraphs would be glued into one word.

8. **Blind JSON structure probing grabbed the wrong arrays**. Third-party relay responses nest at varying depths; with probe depth 3, `result.timeline.instructions.entries` wasn't found, but relaxing the depth hit user lists, media lists, and cursor markers, parsing out a pile of empty entries. Added `_looks_like_tweets()`: an array element must have both an id and a text field to count as a tweet array.

9. **A same-named function shadowed a submodule, killing all four entry points**. `from app.pipeline.collect import collect` in the package's `__init__.py` rewrites the **module attribute** `app.pipeline.collect` into a function; from then on, `from app.pipeline import collect as collect_stage` in the runner gets the function, and `collect_stage.collect(...)` raises `AttributeError` — and only at runtime, invisible to lint and type checks, so none of the four pipeline entry points could run. Fixed on both ends: the runner always uses the full path `from app.pipeline.collect import collect`, and `__init__.py` no longer exports those three functions that collide with submodules.

10. **The exception type thrown inside `gather` was guessed wrong**. When a connector is renamed but the database still has the old source, `get_connector()` throws `ConnectorNotConfigured` rather than `KeyError` — and this line sits inside an `asyncio.gather` coroutine, so one piece of dirty data would take down the fetch results of all sources in the same round. Fixed by catching the actual type and falling back to 8× backoff.

11. **Near-duplicate detection compared two different texts**. At ingestion time simhash computed over "title + excerpt", while the candidate-set query took only the title, so rapidfuzz compared "title + excerpt" against "title". In practice the similarity of the same paraphrased piece dropped from 91.5 to 54.1 and the Hamming distance rose from 9 to 26, both landing outside the thresholds — this layer degenerated into "only catches when the titles are almost identical", and that case was already caught by the two cheaper fingerprints upstream. Extracted `_dedupe_text()` so both sides share the same construction, with the excerpt truncated in SQL.

---

## 10. Running

### Local development

```bash
cp .env.example .env      # fill in at minimum SECRET_KEY (≥32 characters) and the database password
docker compose up -d
```

### Server deployment

```bash
bash deploy.sh            # validates .env, checks swap, waits for health checks, prints the admin URL
```

After deployment, enter "Agent config" in the admin panel to fill in the LLM gateway and API Key.
**The platform won't crash before a Key is filled in** — when the LLM layer detects no usable gateway, it automatically degrades to "collect only + pre-filter only" mode: collection and dedup keep working as usual, it just doesn't produce reports.

---

## 11. Development Conventions

- No hardcoded credentials anywhere in the source code; everything goes through environment variables or is encrypted before storage
- Commits follow Conventional Commits, committing at each completed step
- Whenever the models change, run autogenerate once to confirm zero drift
- Hand-written DDL indexes must be registered in `include_object()` in `alembic/env.py`
- No mock / placeholder files; interface reservations are delivered through "configurable + degradable" rather than empty implementations
- Before committing, `ruff check app` must show All checks passed (config in `backend/pyproject.toml`)
