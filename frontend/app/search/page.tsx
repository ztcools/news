"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState, Suspense } from "react";
import { api } from "@/lib/api";
import type { EventSummary } from "@/lib/types";
import { EventCard } from "@/components/EventCard";
import { EmptyState } from "@/components/EmptyState";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

function SearchContent() {
  const { locale } = useLanguage();
  const searchParams = useSearchParams();
  const query = String(searchParams.get("q") ?? "").trim();
  const [events, setEvents] = useState<EventSummary[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!query) {
      setEvents([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    api.search(query).then((data) => {
      if (!cancelled) {
        setEvents(data);
        setLoading(false);
      }
    });
    return () => { cancelled = true; };
  }, [query]);

  return (
    <div className="py-8">
      <form action="/search" role="search" className="mb-8">
        <input
          type="search"
          name="q"
          defaultValue={query}
          autoFocus
          placeholder={t("search.placeholder", locale)}
          className="w-full rounded-xl border hairline bg-white px-4 py-3 text-[15px] outline-none transition focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
        />
      </form>

      {!query ? (
        <EmptyState message={t("search.empty", locale)} />
      ) : loading ? (
        <EmptyState message={locale === "zh" ? "搜索中…" : "Searching…"} />
      ) : events.length === 0 ? (
        <EmptyState message={t("search.no_results", locale, { q: query })} />
      ) : (
        <>
          <p className="mb-5 text-sm text-ink-faint">
            {t("search.results", locale, { n: events.length, q: query })}
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {events.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={<EmptyState message="Searching…" />}>
      <SearchContent />
    </Suspense>
  );
}
