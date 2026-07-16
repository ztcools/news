"use client";

import { useEffect, useState, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import type { EventSummary } from "@/lib/types";
import { EventCard } from "@/components/EventCard";
import { EmptyState } from "@/components/EmptyState";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

function FeedContent() {
  const { locale } = useLanguage();
  const searchParams = useSearchParams();
  const tab = searchParams.get("tab") || "";
  const [events, setEvents] = useState<EventSummary[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.latest(60).then((data) => {
      setEvents(data);
      setLoading(false);
    });
  }, []);

  const filtered = tab
    ? events.filter((e) => e.entities[0] === tab)
    : events;

  if (loading) {
    return (
      <div className="py-20 text-center text-sm text-ink-faint">
        {locale === "zh" ? "加载中…" : "Loading…"}
      </div>
    );
  }

  if (filtered.length === 0) {
    return (
      <div className="py-20">
        <EmptyState message={t("empty.default", locale)} />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-xl">
      {filtered.map((event) => (
        <EventCard key={event.slug} event={event} />
      ))}
    </div>
  );
}

export default function HomePage() {
  return (
    <div className="py-2">
      <Suspense fallback={<div className="py-20 text-center text-sm text-ink-faint">Loading…</div>}>
        <FeedContent />
      </Suspense>
    </div>
  );
}
