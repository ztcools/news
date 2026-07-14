import { notFound } from "next/navigation";
import Link from "next/link";
import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { EventDetail, SourceRef } from "@/lib/types";
import { formatDate } from "@/lib/format";
import { EventCard } from "@/components/EventCard";
import { EntityBadge, ScoreBadge, TagPill } from "@/components/ui";

export const revalidate = 300;

async function load(slug: string): Promise<EventDetail | null> {
  try {
    return await api.detail(slug);
  } catch {
    return null;
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const event = await load(slug);
  if (!event) return { title: "事件不存在 · AI Intelligence" };
  return {
    title: `${event.title} · AI Intelligence`,
    description: event.one_liner ?? undefined,
  };
}

const TIER_LABEL: Record<number, string> = {
  1: "官方",
  2: "官方社交",
  3: "社区",
  4: "媒体",
};

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  if (!children) return null;
  return (
    <section className="border-t hairline py-6">
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-brand-700">
        {title}
      </h2>
      <div className="prose-reading text-[15px] leading-relaxed text-ink">
        {children}
      </div>
    </section>
  );
}

function SourceItem({ source }: { source: SourceRef }) {
  return (
    <a
      href={source.url}
      target="_blank"
      rel="noopener noreferrer"
      className="flex items-center gap-3 rounded-lg border hairline bg-white px-3 py-2 transition hover:border-brand-300"
    >
      <span className="inline-flex shrink-0 items-center rounded bg-brand-50 px-1.5 py-0.5 text-[11px] font-medium text-brand-700">
        {TIER_LABEL[source.tier] ?? "来源"}
      </span>
      <span className="min-w-0 flex-1 truncate text-sm text-ink">
        {source.name}
      </span>
      {source.published_at && (
        <span className="shrink-0 text-xs text-ink-faint">
          {formatDate(source.published_at)}
        </span>
      )}
      <span className="shrink-0 text-ink-faint">↗</span>
    </a>
  );
}

export default async function EventDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const event = await load(slug);
  if (!event) notFound();

  return (
    <article className="py-8">
      <div className="grid grid-cols-1 gap-10 lg:grid-cols-3">
        {/* 主内容 */}
        <div className="lg:col-span-2">
          <Link href="/" className="text-sm text-ink-muted hover:text-brand-700">
            ← 返回首页
          </Link>

          <div className="mt-4 flex flex-wrap items-center gap-1.5">
            {event.entities.map((e) => (
              <EntityBadge key={e} name={e} />
            ))}
            {event.published_at && (
              <span className="ml-auto text-sm text-ink-faint">
                {formatDate(event.published_at)}
              </span>
            )}
          </div>

          <h1 className="mt-3 text-2xl font-semibold leading-tight tracking-tight">
            {event.title}
          </h1>

          {event.one_liner && (
            <p className="mt-4 rounded-lg border-l-2 border-brand-400 bg-brand-50/50 px-4 py-3 text-[15px] leading-relaxed text-ink">
              {event.one_liner}
            </p>
          )}

          <Section title="详细总结">{event.summary}</Section>
          <Section title="为什么重要">{event.why_matters}</Section>
          <Section title="影响分析">{event.impact}</Section>
          <Section title="适合哪些人关注">{event.audience}</Section>
          <Section title="未来趋势">{event.future_trend}</Section>
        </div>

        {/* 侧栏 */}
        <aside className="lg:col-span-1">
          <div className="space-y-6 lg:sticky lg:top-20">
            {/* 评分 */}
            <div className="grid grid-cols-2 gap-3">
              <ScoreBadge label="推荐指数" value={event.recommendation_score} />
              <ScoreBadge label="重要程度" value={event.importance} />
            </div>

            {/* 官方来源 */}
            {event.sources.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold">官方来源</h3>
                <div className="space-y-2">
                  {event.sources.map((s, i) => (
                    <SourceItem key={`${s.url}-${i}`} source={s} />
                  ))}
                </div>
              </div>
            )}

            {/* 标签 */}
            {event.tags.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold">标签</h3>
                <div className="flex flex-wrap gap-1.5">
                  {event.tags.map((t) => (
                    <TagPill key={t.slug} tag={t} />
                  ))}
                </div>
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* 相关推荐 */}
      {event.related.length > 0 && (
        <section className="mt-14 border-t hairline pt-8">
          <h2 className="mb-5 text-lg font-semibold tracking-tight">相关推荐</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {event.related.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </section>
      )}
    </article>
  );
}
