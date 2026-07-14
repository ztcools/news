"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { EventSummary } from "@/lib/types";
import { EventCard } from "@/components/EventCard";
import { EmptyState } from "@/components/EmptyState";
import { useLanguage } from "@/contexts/LanguageProvider";

export default function TagPage() {
  const { locale } = useLanguage();
  const params = useParams();
  const slug = String(params.slug ?? "");
  const [events, setEvents] = useState<EventSummary[]>([]);

  useEffect(() => {
    if (slug) api.byTag(slug).then(setEvents);
  }, [slug]);

  return (
    <div className="py-8">
      <Link href="/tags" className="text-sm text-ink-muted hover:text-brand-700">
        ← {locale === "zh" ? "全部分类" : "All Tags"}
      </Link>
      <h1 className="mb-6 mt-3 text-xl font-semibold tracking-tight">
        {locale === "zh" ? "标签：" : "Tag: "}
        <span className="text-brand-700">{slug}</span>
      </h1>

      {events.length === 0 ? (
        <EmptyState message={locale === "zh" ? "该标签下暂无事件。" : "No events under this tag."} />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((e) => (
            <EventCard key={e.slug} event={e} />
          ))}
        </div>
      )}
    </div>
  );
}
