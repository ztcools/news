"use client";

import Link from "next/link";
import type { EventDetail, SourceRef } from "@/lib/types";
import { formatDate } from "@/lib/format";
import { EventCard } from "@/components/EventCard";
import { EntityBadge, ScoreBadge, TagPill } from "@/components/ui";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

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

function SourceItem({ source, locale }: { source: SourceRef; locale: "en" | "zh" }) {
  const tierLabels: Record<number, Record<"en" | "zh", string>> = {
    1: { zh: "官方", en: "Official" },
    2: { zh: "官方社交", en: "Official Social" },
    3: { zh: "社区", en: "Community" },
    4: { zh: "媒体", en: "Media" },
  };

  return (
    <a
      href={source.url}
      target="_blank"
      rel="noopener noreferrer"
      className="flex items-center gap-3 rounded-lg border hairline bg-white px-3 py-2 transition hover:border-brand-300"
    >
      <span className="inline-flex shrink-0 items-center rounded bg-brand-50 px-1.5 py-0.5 text-[11px] font-medium text-brand-700">
        {(tierLabels[source.tier] ?? tierLabels[4])[locale]}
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

export function EventDetailContent({ event }: { event: EventDetail }) {
  const { locale } = useLanguage();

  const title = locale === "zh" && event.title_cn ? event.title_cn : event.title;
  const oneLiner = locale === "zh" && event.one_liner_cn ? event.one_liner_cn : event.one_liner;
  const summary = locale === "zh" && event.summary_cn ? event.summary_cn : event.summary;
  const whyMatters = locale === "zh" && event.why_matters_cn ? event.why_matters_cn : event.why_matters;
  const impact = locale === "zh" && event.impact_cn ? event.impact_cn : event.impact;
  const audience = locale === "zh" && event.audience_cn ? event.audience_cn : event.audience;
  const futureTrend = locale === "zh" && event.future_trend_cn ? event.future_trend_cn : event.future_trend;

  return (
    <article className="py-8">
      <div className="grid grid-cols-1 gap-10 lg:grid-cols-3">
        {/* 主内容 */}
        <div className="lg:col-span-2">
          <Link href="/" className="text-sm text-ink-muted hover:text-brand-700">
            ← {locale === "zh" ? "返回首页" : "Back Home"}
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
            {title}
          </h1>

          {oneLiner && (
            <p className="mt-4 rounded-lg border-l-2 border-brand-400 bg-brand-50/50 px-4 py-3 text-[15px] leading-relaxed text-ink">
              {oneLiner}
            </p>
          )}

          <Section title={t("detail.summary", locale)}>{summary}</Section>
          <Section title={t("detail.why_matters", locale)}>{whyMatters}</Section>
          <Section title={t("detail.impact", locale)}>{impact}</Section>
          <Section title={t("detail.audience", locale)}>{audience}</Section>
          <Section title={t("detail.future", locale)}>{futureTrend}</Section>
        </div>

        {/* 侧栏 */}
        <aside className="lg:col-span-1">
          <div className="space-y-6 lg:sticky lg:top-20">
            {/* 评分 */}
            <div className="grid grid-cols-2 gap-3">
              <ScoreBadge
                label={locale === "zh" ? "推荐指数" : "Recommend"}
                value={event.recommendation_score}
              />
              <ScoreBadge
                label={locale === "zh" ? "重要程度" : "Importance"}
                value={event.importance}
              />
            </div>

            {/* 官方来源 */}
            {event.sources.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold">
                  {t("detail.sources", locale)}
                </h3>
                <div className="space-y-2">
                  {event.sources.map((s, i) => (
                    <SourceItem key={`${s.url}-${i}`} source={s} locale={locale} />
                  ))}
                </div>
              </div>
            )}

            {/* 标签 */}
            {event.tags.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold">
                  {locale === "zh" ? "标签" : "Tags"}
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {event.tags.map((tag) => (
                    <TagPill key={tag.slug} tag={tag} />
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
          <h2 className="mb-5 text-lg font-semibold tracking-tight">
            {t("detail.related", locale)}
          </h2>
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
