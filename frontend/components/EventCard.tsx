"use client";

import Link from "next/link";
import type { EventSummary } from "@/lib/types";
import { relativeTime } from "@/lib/format";
import { EntityBadge, ImportanceDots, TagPill } from "./ui";
import { useLanguage } from "@/contexts/LanguageProvider";

/** 标准事件卡片，用于 Latest 网格与列表。 */
export function EventCard({ event }: { event: EventSummary }) {
  const { locale } = useLanguage();

  return (
    <Link
      href={`/events/${event.slug}`}
      className="group flex h-full flex-col rounded-xl border hairline bg-white p-4 transition hover:border-brand-300 hover:shadow-sm"
    >
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        {event.entities.slice(0, 2).map((e) => (
          <EntityBadge key={e} name={e} />
        ))}
        <span className="ml-auto text-xs text-ink-faint">
          {relativeTime(event.published_at ?? event.last_activity_at)}
        </span>
      </div>

      <h3 className="text-[15px] font-semibold leading-snug tracking-tight text-ink group-hover:text-brand-700">
        {locale === "zh" && event.title_cn ? event.title_cn : event.title}
      </h3>

      {event.one_liner && (
        <p className="mt-1.5 line-clamp-2 text-sm leading-relaxed text-ink-muted">
          {locale === "zh" && event.one_liner_cn ? event.one_liner_cn : event.one_liner}
        </p>
      )}

      <div className="mt-auto flex items-center gap-2 pt-3">
        <ImportanceDots value={event.importance} />
        <div className="ml-auto flex flex-wrap gap-1">
          {event.tags.slice(0, 2).map((t) => (
            <TagPill key={t.slug} tag={t} />
          ))}
        </div>
      </div>
    </Link>
  );
}

/** 今日精选大卡片，信息更完整。 */
export function FeaturedCard({ event }: { event: EventSummary }) {
  const { locale } = useLanguage();

  return (
    <Link
      href={`/events/${event.slug}`}
      className="group flex flex-col rounded-xl border hairline bg-white p-5 transition hover:border-brand-300 hover:shadow-sm"
    >
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        {event.entities.slice(0, 3).map((e) => (
          <EntityBadge key={e} name={e} />
        ))}
        <span className="ml-auto flex items-center gap-2 text-xs text-ink-faint">
          <ImportanceDots value={event.importance} />
          {relativeTime(event.published_at ?? event.last_activity_at)}
        </span>
      </div>

      <h3 className="text-lg font-semibold leading-snug tracking-tight text-ink group-hover:text-brand-700">
        {locale === "zh" && event.title_cn ? event.title_cn : event.title}
      </h3>

      {event.one_liner && (
        <p className="mt-2 line-clamp-3 text-[15px] leading-relaxed text-ink-muted">
          {locale === "zh" && event.one_liner_cn ? event.one_liner_cn : event.one_liner}
        </p>
      )}

      <div className="mt-3 flex flex-wrap gap-1">
        {event.tags.slice(0, 4).map((t) => (
          <TagPill key={t.slug} tag={t} />
        ))}
      </div>
    </Link>
  );
}
