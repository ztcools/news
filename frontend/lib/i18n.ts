type Locale = "en" | "zh";

const UI: Record<string, Record<Locale, string>> = {
  "hero.title": { zh: "每天 5 分钟，看懂全球 AI", en: "5 Minutes a Day to Understand Global AI" },
  "hero.subtitle": {
    zh: "面向开发者的 AI 情报平台。我们不转载新闻，而是从官方一手来源筛选、聚合、理解、分析真正有价值的 AI 与软件工程动态——帮助你始终保持技术前沿。",
    en: "An AI intelligence platform for developers. We don't repost news — we filter, aggregate, understand, and analyze truly valuable AI and software engineering developments from official primary sources, helping you stay at the cutting edge.",
  },
  "section.today": { zh: "今日精选", en: "Today" },
  "section.today.sub": { zh: "今天 AI 世界真正发生了什么", en: "What really happened in AI today" },
  "section.trending": { zh: "热门事件", en: "Trending" },
  "section.trending.sub": { zh: "综合热度最高的 AI 事件", en: "Hottest AI events by composite score" },
  "section.latest": { zh: "最新动态", en: "Latest" },
  "section.latest.sub": { zh: "按时间排序的全部事件", en: "All events sorted by time" },
  "nav.today": { zh: "今日", en: "Today" },
  "nav.trending": { zh: "热门", en: "Trending" },
  "nav.latest": { zh: "最新", en: "Latest" },
  "nav.tags": { zh: "分类", en: "Tags" },
  "search.placeholder": { zh: "搜索事件、公司、技术…", en: "Search events, companies, tech…" },
  "tags.title": { zh: "分类浏览", en: "Browse by Category" },
  "tags.subtitle": { zh: "按公司、技术与主题探索事件", en: "Explore events by company, technology & topic" },
  "tags.company": { zh: "公司", en: "Companies" },
  "tags.company.sub": { zh: "按厂商与团队浏览", en: "Browse by vendor & team" },
  "tags.tech": { zh: "技术", en: "Technology" },
  "tags.tech.sub": { zh: "LLM / Agent / MCP 等方向", en: "LLM / Agent / MCP directions" },
  "tags.topic": { zh: "主题", en: "Topics" },
  "tags.topic.sub": { zh: "开源 / Infra / 工具等主题", en: "Open Source / Infra / Tooling" },
  "search.empty": { zh: "输入关键词开始搜索。", en: "Enter a keyword to start searching." },
  "search.no_results": { zh: "没有找到与「{q}」相关的事件。", en: 'No events found for "{q}".' },
  "search.results": { zh: "找到 {n} 个与「{q}」相关的事件", en: 'Found {n} events related to "{q}"' },
  "empty.default": { zh: "暂无已分析的事件。数据管道正在抓取与分析中，稍后回来看看。", en: "No analyzed events yet. The data pipeline is fetching and analyzing, check back soon." },
  "empty.today": { zh: "今日暂无精选事件。", en: "No featured events today." },
  "empty.latest": { zh: "暂无最新动态。", en: "No latest events." },
  "empty.tags": { zh: "暂无标签。", en: "No tags yet." },
  "detail.sources": { zh: "来源", en: "Sources" },
  "detail.summary": { zh: "事件总结", en: "Summary" },
  "detail.why_matters": { zh: "为什么重要", en: "Why It Matters" },
  "detail.impact": { zh: "影响", en: "Impact" },
  "detail.audience": { zh: "适合人群", en: "Audience" },
  "detail.future": { zh: "未来趋势", en: "Future Trend" },
  "detail.related": { zh: "相关事件", en: "Related" },
  "detail.tier_official": { zh: "官方", en: "Official" },
  "detail.tier_social": { zh: "官方社交", en: "Official Social" },
  "detail.tier_community": { zh: "社区", en: "Community" },
  "detail.tier_media": { zh: "媒体", en: "Media" },
  "footer.line1": {
    zh: "AI Intelligence · 帮助开发者每天 5 分钟了解全球 AI 与软件工程动态",
    en: "AI Intelligence · Helping developers understand global AI & software engineering in 5 minutes a day",
  },
  "footer.line2": {
    zh: "信息优先来自官方一手来源，经聚合、理解与分析后呈现。",
    en: "Information prioritized from official primary sources, aggregated, understood & analyzed.",
  },
};

export function t(key: string, locale: Locale, replacements?: Record<string, string | number>): string {
  const entry = UI[key];
  let text = entry ? entry[locale] ?? entry.zh : key;
  if (replacements) {
    for (const [k, v] of Object.entries(replacements)) {
      text = text.replace(`{${k}}`, String(v));
    }
  }
  return text;
}
