# 🧠 AI Intelligence — 全球 AI 情报平台

帮助开发者每天 5 分钟了解全球 AI 与软件工程最新动态。自动聚合官方博客、GitHub Release、RSS、社交平台等多源信息，通过 Event Engine 去重合并为单一事件，再由 LLM 生成标题、总结、影响分析、推荐指数等深度解读。

**不是新闻转载，而是筛选 → 聚合 → 分析 → 推荐。**

---

## 🛠 技术栈

| 层 | 技术 |
|----|------|
| **后端** | Python 3 · FastAPI · SQLAlchemy (async) · Alembic · Pydantic |
| **前端** | Next.js 15 · React 19 · TypeScript · TailwindCSS |
| **数据库** | PostgreSQL 16 · Redis 7 |
| **AI** | Anthropic Claude / OpenAI GPT / 智谱 GLM（可切换） |
| **数据源** | RSS · GitHub API · 官方 Blog · 官方 API |
| **部署** | Docker Compose（5 个服务） |
| **调度** | APScheduler 定时抓取 → Event Engine 聚合 → LLM 分析 |

---

## 🚀 本地启动

### 环境要求

Docker + Docker Compose

### 启动

```bash
cp .env.example .env
# 编辑 .env，填入 LLM Provider 的 API Key（或用默认 mock 模式不填 key）

docker compose up -d
# → 前端 http://localhost:3000
# → 后端 http://localhost:8000
```

---

## 📄 License

MIT
