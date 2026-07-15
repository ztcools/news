"use client";

import Link from "next/link";
import type { EventSummary } from "@/lib/types";
import { relativeTime } from "@/lib/format";
import { CompanyLogo } from "./ui";
import { useLanguage } from "@/contexts/LanguageProvider";

export function EventCard({ event }: { event: EventSummary }) {
  const { locale } = useLanguage();
  const isZh = locale === "zh";
  const title = isZh && event.title_cn ? event.title_cn : event.title;
  const content = isZh && event.content_cn ? event.content_cn : event.content;
  const entity = event.entities[0];
  const cover = event.images[0] ?? null;

  return (
    <article className="card flex flex-col overflow-hidden">
      {/* 头部行：Logo + 名称 + 时间 */}
      <div className="flex items-center gap-2 px-4 pt-3.5 pb-2">
        {entity && <CompanyLogo name={entity} size="sm" />}
        <span className="text-[12px] font-semibold text-ink">{entity}</span>
        <span className="text-[11px] text-ink-faint tabular-nums">
          {relativeTime(event.published_at ?? event.last_activity_at)}
        </span>
      </div>

      {/* 封面图 */}
      {cover && (
        <Link href={`/events/${event.slug}`} className="block px-4">
          <div className="overflow-hidden rounded-xl border border-hairline">
            <img
              src={cover}
              alt=""
              className="w-full object-cover max-h-64 transition duration-500 hover:scale-[1.02]"
              loading="lazy"
            />
          </div>
        </Link>
      )}

      {/* 标题 + 正文 — 统一点击到详情 */}
      <Link href={`/events/${event.slug}`} className="flex flex-col px-4 pt-2.5 pb-3">
        <h3 className="text-[14px] font-bold leading-snug tracking-tight text-ink">
          {title}
        </h3>
        {content && (
          <p className="mt-1.5 text-[13px] leading-relaxed text-ink-muted line-clamp-5">
            {content}
          </p>
        )}
      </Link>
    </article>
  );
}
