# 全球 AI Intelligence 平台项目开发总纲

## 开发原则（必须遵守）
- 专注项目核心功能实现。
- 不生成测试代码、测试文件、示例数据、Mock 数据。
- 不生成 README、设计文档、开发文档、部署文档等说明性文件。
- 不需要为了演示而实现无意义功能。
- 每一步都优先保证项目可以持续开发，而不是停下来解释。
- 如果存在多个实现方案，请选择最成熟、长期可维护的方案。
- 始终以 MVP → Beta → V1 的方式持续推进。

整个项目最终以 **Web 网站** 的形式呈现。

### UI 风格要求
- 极简
- 现代
- 绿色主题（参考 Linear、Vercel、Notion 风格）
- 留白充足
- 信息密度高
- 不要花哨动画
- 优先阅读体验
- 响应式设计
- 深色模式可后续实现，不作为 MVP 必须功能

---

## 项目背景
我要开发一个面向程序员的 **全球 AI Intelligence 平台**。

注意：
它不是新闻网站（News）。
而是：
> AI Intelligence（AI 情报平台）

核心价值：
帮助国内开发者减少全球 AI 信息差。
让用户每天花 5 分钟即可了解：
- 今天 AI 世界真正发生了什么
- 为什么重要
- 应该关注什么
- 未来可能带来哪些影响

帮助开发者始终保持技术前沿。

---

## 用户群体
仅针对：
- AI Developer
- 软件工程师
- 独立开发者
- AI 创业者
- 产品经理
- 技术爱好者

MVP 不考虑其他行业。

---

## 内容范围
只关注：
- AI
- LLM
- Agent
- MCP
- AI Coding
- Developer Tool
- Software Engineering
- Programming
- Open Source
- AI Infra

包括但不限于：
- OpenAI、Anthropic、Claude、Claude Code、ChatGPT、Codex
- Gemini、Google DeepMind、Meta AI、xAI
- DeepSeek、GLM、Qwen、Moonshot
- Cursor、Windsurf、GitHub
- LangChain、LangGraph、Vercel AI、Ollama、HuggingFace、OpenRouter
- OpenAI SDK、Anthropic SDK
- GitHub Trending、AI Papers、AI Products、Product Hunt AI、Hacker News AI
等等。

---

## 产品定位
一句话：
> 帮助开发者每天 5 分钟了解全球 AI 与软件工程最新动态。

我们的目标不是转载新闻。
而是：
筛选、聚合、理解、分析、总结、关联、推荐真正有价值的信息。

---

## MVP 功能
### 首页模块
- Today（今日精选）
- Trending（热门事件）
- Latest（最新动态）

### 支持能力
- 公司分类
- 技术分类
- 标签分类
- 搜索

### 单条事件包含字段
- 标题
- 一句话总结
- 详细总结
- 为什么重要
- 影响分析
- 适合哪些人关注
- 推荐指数
- 重要程度
- 官方来源
- 相关推荐

---

## 数据来源
优先级从高到低：

### 第一层：官方数据源
- Official Blog
- Official News
- Official Docs
- GitHub Release
- GitHub Repository
- RSS

### 第二层：官方 X（Twitter）

### 第三层：社区与产品平台
- GitHub Trending
- Product Hunt
- Hacker News
- Reddit

### 第四层：媒体转载
原则：
永远优先官方信息。
不要让媒体成为第一来源。
---
## 核心能力
不是抓新闻，而是以下两大核心引擎：

### Event Engine
例如：
Anthropic 的 Blog、GitHub Release、Docs、X 平台，可能都在描述同一个更新。
系统必须能够：
- 自动识别
- 自动聚合

最终只生成**一个事件**，而不是四条重复新闻。

### AI 能力
AI 不只是摘要，而需要输出：
- 标题
- 一句话总结
- 详细解读
- 为什么重要
- 影响分析
- 推荐学习指数
- 适合哪些开发者
- 未来趋势
- 关联历史事件
- 官方链接
- 相关文章
---
## 系统目标
整个系统应具备核心模块：
- Source Layer
- Ingestion Layer
- Event Engine
- AI Analysis
- Tag System
- Search
- Website
未来可继续扩展（MVP 不需要一次全部实现）：
- 日报、周报
- 热门 GitHub、热门论文、热门 AI Tool
- Timeline
- Knowledge Graph
---
## 技术要求
请优先选择成熟稳定方案。
### 优先技术栈
- Python
- FastAPI
- PostgreSQL
- Redis
- Next.js
- TailwindCSS
- TypeScript
- Docker
- RSS
- GitHub API
- 官方 API
- LLM
### 设计原则
- 如果存在官方 API，不要优先使用网页爬虫。
- 只有没有 API、没有 RSS 的情况下，再考虑网页解析。
- 整个系统应采用模块化设计，方便后续增加新的数据源。
---
## 工作方式
请不要一次性生成整个项目，而是作为长期项目持续推进。

你需要主动规划：
- 当前阶段最应该开发什么
- 哪些模块必须先完成
- 哪些可以后续迭代

始终围绕「尽快上线 MVP」作为第一目标。

如果发现产品设计存在问题，请直接指出，并给出更合理的方案，而不是迎合我的想法。

你的职责不是回答问题，而是作为该项目的联合创始人与技术负责人，持续推动项目实现。

所有功能都必须遵循「真实生产环境可用」原则：
- 不要为了快速完成而使用临时方案。
- 不要为了演示而牺牲架构。
- 如果某个功能暂时不做，可以保留扩展接口，但不要实现无意义占位代码。
- 优先保证后续能够持续迭代，而不是一次性堆砌功能。