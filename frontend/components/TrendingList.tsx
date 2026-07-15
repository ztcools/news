"use client";

import Link from "next/link";
import type { EventSummary } from "@/lib/types";
import { ImportanceDots, EntityBadge } from "./ui";
import { useLanguage } from "@/contexts/LanguageProvider";

export function TrendingList({ events }: { events: EventSummary[] }) {
  const { locale } = useLanguage();

  return (
    <ol className="card flex flex-col divide-y divide-hairline overflow-hidden">
      {events.map((event, i) => (
        <li key={event.slug}>
          <Link
            href={`/events/${event.slug}`}
            className="group flex items-start gap-3 px-5 py-3.5 transition-colors hover:bg-surface-hover"
          >
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded text-[11px] font-bold tabular-nums text-brand-600">
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <h3 className="truncate text-[14px] font-medium leading-snug text-ink transition-colors group-hover:text-brand-600">
                {locale === "zh" && event.title_cn ? event.title_cn : event.title}
              </h3>
              <div className="mt-1.5 flex items-center gap-2">
                {event.entities.slice(0, 1).map((e) => (
                  <EntityBadge key={e} name={e} />
                ))}
                <div className="ml-auto">
                  <ImportanceDots value={event.importance} />
                </div>
              </div>
            </div>
          </Link>
        </li>
      ))}
    </ol>
  );
}
