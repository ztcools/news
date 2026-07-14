"use client";

import Link from "next/link";
import type { EventSummary } from "@/lib/types";
import { ImportanceDots } from "./ui";
import { useLanguage } from "@/contexts/LanguageProvider";

export function TrendingList({ events }: { events: EventSummary[] }) {
  const { locale } = useLanguage();

  return (
    <ol className="divide-y hairline overflow-hidden rounded-xl border hairline bg-white">
      {events.map((event, i) => (
        <li key={event.slug}>
          <Link
            href={`/events/${event.slug}`}
            className="group flex items-start gap-3 px-4 py-3 transition hover:bg-neutral-50"
          >
            <span className="mt-0.5 w-5 shrink-0 text-sm font-semibold tabular-nums text-brand-600">
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <h3 className="truncate text-sm font-medium text-ink group-hover:text-brand-700">
                {locale === "zh" && event.title_cn ? event.title_cn : event.title}
              </h3>
              <div className="mt-1 flex items-center gap-2 text-xs text-ink-faint">
                {event.entities[0] && <span>{event.entities[0]}</span>}
                <ImportanceDots value={event.importance} />
              </div>
            </div>
          </Link>
        </li>
      ))}
    </ol>
  );
}
