import { api } from "@/lib/api";
import { EventCard, FeaturedCard } from "@/components/EventCard";
import { TrendingList } from "@/components/TrendingList";
import { SectionHeading } from "@/components/ui";
import { EmptyState } from "@/components/EmptyState";

// 首页数据驱动，始终实时 SSR（避免构建期空快照被缓存）
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const [today, trending, latest] = await Promise.all([
    api.today(9),
    api.trending(10),
    api.latest(24),
  ]);

  const empty = today.length === 0 && trending.length === 0 && latest.length === 0;

  return (
    <div className="py-8">
      {/* Hero */}
      <section className="mb-12 max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          每天 5 分钟，看懂全球 AI
        </h1>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-muted">
          面向开发者的 AI 情报平台。我们不转载新闻，而是从官方一手来源筛选、聚合、理解、分析
          真正有价值的 AI 与软件工程动态——帮助你始终保持技术前沿。
        </p>
      </section>

      {empty && (
        <EmptyState message="暂无已分析的事件。数据管道正在抓取与分析中，稍后回来看看，或调用后端 /api/sources/refresh 手动触发一轮。" />
      )}

      <div className="grid grid-cols-1 gap-12 lg:grid-cols-3">
        {/* 左侧：Today + Latest */}
        <div className="lg:col-span-2">
          {/* Today */}
          <section className="mb-12">
            <SectionHeading
              id="today"
              title="今日精选"
              subtitle="今天 AI 世界真正发生了什么"
            />
            {today.length === 0 ? (
              <EmptyState message="今日暂无精选事件。" />
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {today.map((e) => (
                  <FeaturedCard key={e.slug} event={e} />
                ))}
              </div>
            )}
          </section>

          {/* Latest */}
          <section>
            <SectionHeading
              id="latest"
              title="最新动态"
              subtitle="按时间排序的全部事件"
            />
            {latest.length === 0 ? (
              <EmptyState message="暂无最新动态。" />
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {latest.map((e) => (
                  <EventCard key={e.slug} event={e} />
                ))}
              </div>
            )}
          </section>
        </div>

        {/* 右侧：Trending */}
        <aside className="lg:col-span-1">
          <div className="lg:sticky lg:top-20">
            <SectionHeading
              id="trending"
              title="热门事件"
              subtitle="近 7 天最受关注"
            />
            {trending.length === 0 ? (
              <EmptyState message="暂无热门事件。" />
            ) : (
              <TrendingList events={trending} />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
