type Locale = "en" | "zh";

const UI: Record<string, Record<Locale, string>> = {
  "hero.title": { zh: "每天 5 分钟，看懂全球 AI", en: "5 Minutes a Day to Understand Global AI" },
  "hero.subtitle": {
    zh: "面向开发者的 AI 情报平台——从官方一手来源呈现真正有价值的 AI 动态。",
    en: "An AI intelligence platform for developers — presenting truly valuable AI updates from official primary sources.",
  },
  "section.featured": { zh: "精选", en: "Featured" },
  "section.featured.sub": { zh: "编辑精选的重要 AI 动态", en: "Curated important AI updates" },
  "nav.featured": { zh: "精选", en: "Featured" },
  "nav.openai": { zh: "OpenAI", en: "OpenAI" },
  "nav.google": { zh: "Google", en: "Google" },
  "search.placeholder": { zh: "搜索事件、公司、技术…", en: "Search events, companies, tech…" },
  "search.empty": { zh: "输入关键词开始搜索。", en: "Enter a keyword to start searching." },
  "search.no_results": { zh: "没有找到与「{q}」相关的事件。", en: 'No events found for "{q}".' },
  "search.results": { zh: "找到 {n} 个与「{q}」相关的事件", en: 'Found {n} events related to "{q}"' },
  "empty.default": { zh: "暂无已分析的事件。数据管道正在抓取与分析中，稍后回来看看。", en: "No analyzed events yet. The data pipeline is fetching and analyzing, check back soon." },
  "detail.read_original": { zh: "阅读原文", en: "Read Original" },
  "detail.back": { zh: "返回首页", en: "Back Home" },
  "detail.tags": { zh: "分类标签", en: "Tags" },
  "detail.sources": { zh: "参考来源", en: "Sources" },
  "detail.related": { zh: "相关事件", en: "Related" },
  "detail.score": { zh: "推荐指数", en: "Score" },
  "detail.importance": { zh: "重要程度", en: "Importance" },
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
