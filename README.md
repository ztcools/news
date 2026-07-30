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
  alembic/         env.py + versions/0001_init_schema.py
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

## 六、踩过并已修掉的坑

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

---

## 七、运行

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

## 八、开发约定

- 源码内不出现任何硬编码凭据，全部走环境变量或加密入库
- 提交遵循 Conventional Commits，每完成一步即提交
- 模型有变更时必须跑一次 autogenerate 确认零漂移
- 手工 DDL 索引必须在 `alembic/env.py` 的 `include_object()` 登记
- 不写 mock / 占位文件；接口预留通过「可配置 + 可降级」实现，而非空实现
