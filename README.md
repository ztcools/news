# Frontier — AI 信息差情报平台

> 每天 5 分钟，掌握全球前沿 AI 公司真正值得知道的事。
>
> **重点是整合，不是搬运。**

Frontier 自动采集 X（Twitter）、官方博客、GitHub、Hacker News、Reddit 等多源信息，
用 LLM 甄别「这条消息是否真的给人带来价值」，再把同一件事的多个来源合并、
重新组织成一篇**原创的中英双语图文报道**。垃圾信息在入库前就被拦掉，
每天最多产出 50 条，全流程由后台配置、无人值守运行。

作者：zt

---

## 一、这个项目解决什么问题

前沿 AI 的关键信息（模型发布、评测成绩、价格变动）分散在推特碎片、
官方博客和民间讨论里，且大量夹杂噪音。人工跟踪成本高，简单聚合又会变成
无价值的信息流。Frontier 的做法是：

| 阶段 | 做什么 | 关键取舍 |
|------|--------|----------|
| 采集 | 多连接器并行抓取 | 只存**摘要**与**图片 URL**，从不落全文 |
| 预筛 | 规则 + 指纹去重 | 不花 token 的免费过滤，挡掉绝大多数噪音 |
| 甄别 | LLM 逐条判定价值 | 判「是否值得读者花时间」，不是判「是否相关」 |
| 聚类 | 同一件事的多源合并 | 一件事一篇稿，不重复刷屏 |
| 成稿 | LLM 生成双语原创稿 | 过原创度闸门，不合格不发 |
| 发布 | 每日限量 + 可人工复核 | 宁缺毋滥 |

### 版权与原创性

这是架构里最核心的一条边界，体现为两张表的分工：

- **`raw_items`** —— 别人的内容。只存标题、**摘要**、图片 URL 与出处，
  永不存全文，**永不对外展示**，仅作为写稿的输入与溯源凭据。
- **`stories`** —— 我们自己的内容。双语原创稿，成稿前必须通过
  `overlap_ratio()` 原创度闸门（度量「最长连续照抄片段」占成稿的比例），
  并通过 `story_sources` 保留完整出处链，可随时追溯每篇稿子引用了什么。

即「AI 过滤整合之后再发」不只是产品说法，而是有表结构和代码闸门在兜底。

---

## 二、技术栈

| 层 | 选型 | 为什么 |
|----|------|--------|
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2.0 async · Alembic | 异步 IO 密集型采集任务的成熟组合 |
| 前端 | Next.js 15 App Router · React 19 · TypeScript · Tailwind 3.4 | SSR 利于 SEO，standalone 产物内存占用低 |
| 数据库 | PostgreSQL 16 | JSONB、生成列、部分索引、`pg_trgm` 中文检索一次到位 |
| 缓存 | Redis 7 | 缓存 / 限流 / 分布式锁 |
| LLM | 无 SDK，裸 `httpx` | Key 与 base_url 运行时从库里读，SDK 反而是负担 |
| 部署 | Docker Compose | 每个服务显式限定 CPU/内存，适配 2C4G |

### 为什么 LLM 层不用任何官方 SDK

需求是「暂时没有 Key，先预留接口，后台可配」。这意味着 provider、base_url、
model、Key 全部要在**运行时**从数据库读取并可热切换。官方 SDK 的设计前提
恰恰相反（进程启动时从环境变量固定），硬套会引入一层无谓的适配。
直接用 `httpx` 对齐三种协议（OpenAI 兼容 / Anthropic / Gemini）更简单可控，
也顺带支持任意第三方中转网关。

---

## 三、2C4G 资源规划

500M 带宽、2 核 4G 是硬约束，因此每个容器都显式限额，总计留出约 700MiB 余量：

| 服务 | 内存上限 | CPU 上限 | 说明 |
|------|---------|---------|------|
| nginx | 128M | 0.5 | gzip + brotli + 图片代理磁盘缓存 30 天 |
| frontend | 640M | 1.0 | Next.js standalone |
| backend | 896M | 1.5 | uvicorn 单 worker + uvloop |
| worker | 768M | 1.0 | 采集与成稿流水线 |
| postgres | 768M | 1.0 | `shared_buffers=256MB`，`max_connections=60` |
| redis | 256M | 0.5 | `maxmemory 192mb`，`allkeys-lru` |

几个针对小机器的具体决定：

- **图片不落地**，只存 URL，由 nginx 反代 + 磁盘缓存，省磁盘也省带宽。
- **背景视觉用纯 CSS 渐变网格**，不引入任何背景大图——首屏省几百 KB。
- Postgres 关掉 `synchronous_commit`、开 `wal_compression`：
  这是情报站而非账务系统，用一点持久性换 IO。
- 部署脚本会检查 swap，因为 Next.js 构建在 4G 机器上容易 OOM。

---

## 四、目录结构

```
backend/
  app/
    core/          config / database / redis / crypto / security / cache / ratelimit / text
    models/        base(枚举) · config · content · registry · ops · user
    llm/           types · base · json_utils · router + providers/(三种协议)
    connectors/    types · base · feed · x(四后端) · rss · github · community · web_search
    services/      settings(运行时配置：库里改完即生效)
  alembic/         env.py + versions/0001_init_schema.py
  pyproject.toml   ruff 规则（line-length 100，中文注释按码位计宽）
frontend/          Next.js 15 App Router
nginx/             nginx.conf + conf.d/
docker-compose.yml
deploy.sh
```

### 核心模块速览

| 文件 | 职责 |
|------|------|
| `core/config.py` | 只放**基础设施**配置；产品配置全在库里，改完不重启 |
| `core/crypto.py` | 第三方 Key 加密入库（Fernet + HKDF 派生自 SECRET_KEY） |
| `core/security.py` | 双 token JWT + bcrypt（SHA-256 预散列绕开 72 字节截断） |
| `core/text.py` | 去重指纹、原创度闸门、URL 归一 —— 产品定位的技术兜底 |
| `models/config.py` | `Setting` 与 `AgentConfig`：后台可配的一切 |
| `llm/router.py` | 按角色路由 + 故障转移 + 熔断 + 用量记账 + 无 Key 降级 |
| `llm/json_utils.py` | 从模型的脏输出里救回 JSON，省掉一次重试的成本 |
| `services/settings.py` | 运行时配置读写，secret 加密入库、明文不进 Redis |
| `connectors/types.py` | `FetchedItem` 数据契约 + 按 `retryable` 分层的错误模型 |
| `connectors/base.py` | 共享 httpx 连接池、采集上下文快照、HTTP 状态码归类 |
| `connectors/x.py` | X 四后端（官方 / 中转 / RSSHub / Nitter）依次降级 |
| `connectors/feed.py` | RSS/Atom 解析，被 rss、RSSHub、Nitter 三处复用 |

### 配置边界

`.env` 只放基础设施配置（连接串、SECRET_KEY、端口）。
LLM 网关、API Key、各类阈值、每日条数上限、提示词、信息源、公司名单
**全部存在数据库里**，在后台改完即刻生效，不需要重启容器。

---

## 五、数据模型

19 张业务表，四个域：

- **内容**：`companies`(全球前十) · `sources` · `raw_items` · `stories` ·
  `story_sources` · `tags` + 两张多对多关联表
- **模型库**：`model_releases` · `model_prices` · `benchmarks` · `benchmark_scores`
- **运维**：`pipeline_runs` · `audit_logs` · `digests`
- **配置/用户**：`settings` · `agent_configs` · `users` · `bookmarks`

几处刻意的设计：

- **中文检索用 `pg_trgm`，不用 `to_tsvector`**。Postgres 内置分词器不切中文，
  「大模型价格」这类查询在 tsvector 上无效。改为 `search_text` 生成列 +
  trigram GIN 索引。
- **枚举用字符串常量类，不用 PG 原生 ENUM**。原生 ENUM 加值要改 DDL，
  而话题、连接器种类是会持续扩充的。
- **手工维护的索引**（trigram、带 WHERE 的部分索引）无法用 SQLAlchemy
  的 `Index()` 表达，写在迁移脚本里，并在 `alembic/env.py` 的
  `include_object()` 登记，否则每次 autogenerate 都会想把它们删掉。

### 数据层已验证项

在真实 Postgres 16 容器上跑过，而非仅信任模型定义：

- 迁移 `upgrade` / `downgrade` 往返干净（20 张表 ⇄ 仅剩 `alembic_version`）
- autogenerate 零漂移
- 多对多关联、JSONB 往返、生成列 `search_text` 自动填充
- 中文子串检索命中 trigram 索引
- simhash 指纹 BIGINT 往返无损（见下）

---

## 六、LLM 网关层

用户的原始约束是「暂时没有 Key，先预留接口，后台可配」。这一条决定了
整层的形态：provider、base_url、model、Key 全部**运行期**从库里读，
可热切换，且没有 Key 时平台照常运行。

### 一次调用的生命周期

```
complete(role, messages)
  ├─ 查 agent_configs：role 匹配 + enabled + 未熔断，按 priority 升序
  ├─ 逐个尝试
  │    成功        → 记账（last_ok_at / 清零失败计数 / 累加 token）后返回
  │    可重试失败   → 原地退避重试 1 次，仍失败则换下一个 Agent
  │    不可重试失败 → 不重试，直接换下一个
  ├─ 全部失败      → 抛最后一个错误
  └─ 一个都没有    → 抛 LLMNotConfiguredError（**预期状态**，非故障）
```

最后一条是整层存在的理由：流水线捕获 `LLMNotConfiguredError` 后降级为
「只采集 + 只预筛」——采集、去重、入库照常工作，只是不产出成稿。
后台填入 Key 之后自动恢复，不需要重启。

### 三个值得说明的决定

**为什么 401 也要换下一个 Agent。** `retryable=False` 的语义是
「同一个 Agent 重试无意义」，不是「整体放弃」。401 对这个网关是终局，
但下一个网关的 Key 是独立的，完全可能是好的。

**为什么可重试错误要在同一个 Agent 上先原地重试。** 绝大多数用户只会配
**一条** Agent，此时「换下一个」无处可换，一次偶发 429 就会让这条稿子
直接废掉。同一网关稍等再试的成功率相当高，而不重试的代价是内容缺失。
网关返回 `Retry-After` 时以网关为准（它比我们清楚配额何时恢复），
但超过 20 秒就不等了——照做 `Retry-After: 3600` 等于挂死流水线。
另设跨 Agent 的总尝试上限 5 次，防止「4 条 Agent 全挂 × 每条重试」
把单次调用拖成几分钟，连带拖垮整条流水线的时间预算。

**为什么内部重试只记一次失败。** `consecutive_failures` 的语义是
「连续失败的**调用**次数」，熔断阈值 5 是按这个语义定的。若按尝试次数
累加，2.5 次调用就会触发熔断，与后台展示的含义不符。

### 已验证项（125 项断言，全通过）

用 `httpx.MockTransport` 假冒三种网关 + 真实 Postgres 跑路由与记账：

- **三种协议的请求构造**：OpenAI 的 `response_format`、Anthropic 的
  `system` 抽顶层 + `x-api-key` + `anthropic-version`、Gemini 的
  模型名进 URL + `systemInstruction` + `responseMimeType`
- **响应解析**：Anthropic 的 content 分片只取 `type=="text"`（开了联网
  检索时数组里会混入 `server_tool_use`，拼进正文会污染稿件）；
  OpenAI 的 `content` 为 null 时回退 `reasoning_content`（推理模型）
- **`base_url` 容错**：用户把完整 endpoint 填进去也能识别
- **9 类 HTTP 错误码 → retryable 的映射**，以及 200 但返回 HTML
  （中转网关被套风控页）、200 但结构不符协议、Gemini 安全策略拦截
- **故障转移**：p10 失败 → 重试 → 转 p20 成功，p30 全程未被调用
- **熔断**：连续失败 5 次移出候选；成功一次即解除并清空 `last_error`
- **计数并发安全**：用 SQL 表达式自增而非读改写
- **无 Key 的自建网关**（vLLM / Ollama）不被误判为坏配置
- **密文损坏**（SECRET_KEY 轮换后）的 Agent 被跳过并写入可读错误
- **`json_utils`** 对 11 种脏输出的救回：围栏、前后寒暄、尾随逗号、
  正文内含 `}`、全角引号；且确认修复顺序不会破坏正文里的中文引号
- **截断专门报错**：`finish_reason=length` 时报「被 max_tokens 截断，
  请调大该 Agent 的 max_tokens」，而不是含糊的「JSON 无效」——后者会让
  人去改提示词，而真正该改的是后台里那个数字

---

## 七、连接器层

八个连接器，全部实现同一个 `BaseConnector.fetch(config, ctx)` 契约，
产出统一的 `FetchedItem`。后台「新增数据源」的表单由
`describe_connectors()` 动态生成，前端不硬编码任何一种源的字段。

| 连接器 | 需要凭据 | 承担什么 |
|--------|----------|----------|
| `x_timeline` / `x_search` | **不需要**（见下） | 一手信源：官方账号发声与话题热度 |
| `rss` | 不需要 | 各公司官方博客/新闻页 |
| `github_release` | 可选 Token | 「新版本发布」最硬、最早、最结构化的信号 |
| `github_trending` | 不需要 | 独立开发者正在造什么（vibe coding 类草根热点） |
| `hackernews` | 不需要 | 开发者对发布的真实反应 |
| `reddit` | 不需要 | r/LocalLLaMA 这类垂直社区的实测结论 |
| `web_search` | 需要 researcher 角色 | 中文社区与长文分析，没有统一 RSS 的那部分 |

### 「暂时没有 Key」是怎么落地的

要求里说 Agent 还没有 API Key，先把接口预留好。这里没有写空实现——
X 连接器有**四条腿**，按后台配置的 `x_backend_order` 依次尝试：

```
official (需 Bearer Token)  →  relay (第三方中转)  →  RSSHub  →  Nitter
```

前两条未配置就跳过（不发任何请求），后两条**零凭据**。所以从第一天起
X 这条源就真的能取到数据；将来拿到官方 Key，只是在后台填一个字段，
不需要改一行代码。每条腿失败的原因会拼进最终异常，后台能看到
「official：未配置；rsshub：上游限流（429）；nitter：所有实例均不可用」
这样的完整链路，而不是一句「抓取失败」。

第三方中转 API 的响应形态各家都不一样（扁平数组、`data.tweets` 包裹、
`result.timeline.instructions.entries` 深嵌套），且这类服务生命周期短、
字段常变。因此没有为每家写适配类，而是用别名表 + 有界深度探测：
`_find_tweet_list()` 逐层找数组，并用 `_looks_like_tweets()` 校验
「这个数组里装的确实是推文」——否则会抓到用户列表或光标标记，
解析出一批空条目，比直接失败更难排查。

### 两条贯穿整层的硬约束

1. **只存摘要与图片 URL**。`FetchedItem.to_raw_values()` 按配置截断正文，
   图片只收 URL 不下载（前端经 `/api/media/proxy` 回源）。RawItem 永不
   对外展示，只作为甄别与成稿的输入。
2. **失败必须抛异常，不能返回空列表**。二者混淆的后果是数据源健康度
   永远显示正常——`feed.py` 里那个 Cloudflare 验证页的坑正是这么来的。

### 已验证项（190 项断言，全通过）

四个测试脚本，`httpx.MockTransport` 假冒上游 + 真实 Postgres/Redis：

- **feed（36 项）**：容器时区设为 `Asia/Shanghai` 跑，确认 `pubDate`
  按 UTC 解读不漂移；`<b>GPT-5</b>.` 不会被剥成 `GPT-5 .`；缺 `pubDate`
  的官博条目不被丢弃；HTML 冒充 feed 时抛错而非返回空
- **X（53 项）**：四条腿各自的解析、三种中转形态、三种鉴权方式
  （`bearer` / `x-api-key` / query）、完整降级链（零凭据也拿到数据、
  未配置的腿一次请求都不发、Nitter 死实例被跳过活实例接上）、
  handle→id 缓存命中、镜像链接还原成 `x.com`、5 类 HTTP 错误的归类
  与重试次数、无互动数据的条目不被互动阈值误杀
- **各源（56 项）**：GitHub 草稿版本跳过 / 同日重复抓取得到同一
  `external_id` / 页面改版抛错、HN 关键词走按时间序接口且讨论链接与
  原文链接分开保留、Reddit 置顶与 NSFW 与低赞三重过滤、注册表自描述完整
- **配置与检索（45 项）**：secret 入库是密文、`load_all` 不解密、
  **Redis 缓存里不出现明文**、提交空串视为「未修改」不清掉已有 Key、
  数字项存成文字时回落默认值而不是崩、`researcher` 未配置时
  web_search 静默降级、模型编造的无链接条目被丢弃、同一文章的不同
  URL 形态被去重

---

## 八、踩过并已修掉的坑

记录在此，因为这几个都属于「不实测就一定会在生产炸」的类型：

1. **Alembic 迁移静默回滚**。在 `context.configure()` 之前执行
   `SELECT pg_advisory_lock(...)` 会触发 SQLAlchemy autobegin，
   Alembic 随后检测到已有外部事务便不再自行提交，结果日志显示
   "Running upgrade → 0001" 但库里一张表都没有。
   改用事务级 `pg_advisory_xact_lock` 并在 `run_sync` 后显式 `commit()`。

2. **simhash 溢出 BIGINT**。指纹是无符号 64 位（上限 2^64-1），
   而 BIGINT 是有符号的（上限 2^63-1）——实测约 **25%** 的指纹会
   `bigint out of range`，即每四条 RawItem 就有一条写不进去。
   增加 `to_signed64()` / `from_signed64()` 在库边界转换，
   并让 `hamming_distance()` 掩到 64 位，使两种表示可以混用。

3. **simhash 对中文完全失效**。原实现用 `split()` 切 word shingle，
   中文没有空格，一整句被当成一个 token，一条中文标题只产出 1-2 个特征，
   指纹近乎随机。且英文短标题只有 9 个特征，改一个词会污染其中 4 个——
   实测「改词洗稿」的汉明距离 (28) 反而**大于**两条无关消息 (23)，
   判据方向是反的。改用字符 n-gram（中英文通用），并在中英各 6 组
   洗稿样本 + 5 组无关样本上标定 n=3 可分性最好（间隔 12 位）。
   最终做成两阶段：simhash 负责廉价召回，rapidfuzz 负责精确判定。

4. **原创度闸门在短文本上误判**。分母是成稿长度，导致同一个专有名词在
   越短的文本里占比越高——`dek`、`takeaway` 这类短字段会仅因为出现了
   「SWE-bench Verified」就被判成侵权，越短越容易被拦，与实际风险恰好相反。
   增加最小连续片段长度门槛（< 40 字符不计入）：那是名词，不是照抄。

5. **NOT NULL 时间字段没有默认值**。`fetched_at`、`first_seen_at`、
   `started_at` 等属于「行诞生即成立」的时间，却要求调用方每次显式填写。
   统一加上 `server_default=now()`，消除一整类连接器漏填导致的插入失败。

6. **抓取失败被伪装成「今天没有新内容」**。Cloudflare 验证页能被
   feedparser 当作松散 XML 解析成功，`bozo` 为假、`entries` 为空，
   于是硬失败与「上游确实没更新」完全无法区分——数据源健康度会永远
   显示正常，没人知道这个源已经死了几周。改为用 `parsed["version"]`
   判定「这到底是不是一份 feed」：认出来了才有值（`rss20` / `atom10`），
   拿到验证页则是空字符串。

7. **`strip_html` 在标点前插空格**。原实现把所有标签一律换成空格，
   `<b>GPT-5</b>.` 变成 `GPT-5 .`。这段文本是 LLM 甄别与撰稿的输入，
   标点前的空格会让模型误判句子边界。改为区分行内标签（删掉）与
   块级标签（换空格）——不区分的话相邻两段又会被粘成一个词。

8. **盲目探测 JSON 结构会抓到错误的数组**。第三方中转的响应嵌套深度
   不一，探测深度设成 3 时 `result.timeline.instructions.entries`
   找不到；放宽深度后又会命中用户列表、媒体列表、光标标记，解析出
   一批空条目。补上 `_looks_like_tweets()`：数组元素必须同时具备
   id 与文本字段才算推文数组。

---

## 九、运行

### 本地开发

```bash
cp .env.example .env      # 至少填 SECRET_KEY（≥32 字符）与数据库口令
docker compose up -d
```

### 服务器部署

```bash
bash deploy.sh            # 校验 .env、检查 swap、等待健康检查、打印后台地址
```

部署完成后进入后台「Agent 配置」填入 LLM 网关与 API Key。
**在填入 Key 之前平台不会崩**——LLM 层探测不到可用网关时自动降级为
「只采集 + 只预筛」模式，采集与去重照常工作，只是不产出成稿。

---

## 十、开发约定

- 源码内不出现任何硬编码凭据，全部走环境变量或加密入库
- 提交遵循 Conventional Commits，每完成一步即提交
- 模型有变更时必须跑一次 autogenerate 确认零漂移
- 手工 DDL 索引必须在 `alembic/env.py` 的 `include_object()` 登记
- 不写 mock / 占位文件；接口预留通过「可配置 + 可降级」实现，而非空实现
- 提交前 `ruff check app` 必须为 All checks passed（配置见 `backend/pyproject.toml`）
