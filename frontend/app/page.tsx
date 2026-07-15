"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { EventSummary } from "@/lib/types";
import { EventCard } from "@/components/EventCard";
import { CompanyLogo } from "@/components/ui";
import { EmptyState } from "@/components/EmptyState";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

export default function HomePage() {
  const { locale } = useLanguage();
  const [allEvents, setAllEvents] = useState<EventSummary[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.latest(80).then((data) => {
      setAllEvents(data);
      setLoading(false);
    });
  }, []);

  const featured = allEvents
    .filter((e) => e.importance >= 80)
    .sort((a, b) => b.heat_score - a.heat_score)
    .slice(0, 6);

  const groups: Record<string, typeof allEvents> = {};
  for (const e of allEvents) {
    const entity = e.entities[0] || "Other";
    if (!groups[entity]) groups[entity] = [];
    groups[entity].push(e);
  }

  const displayOrder = ["OpenAI", "Google"];
  const displayGroups = displayOrder
    .filter((name) => groups[name]?.length > 0)
    .map((name) => ({ entity: name, events: groups[name] }));

  if (loading) {
    return (
      <div className="py-16 text-center text-sm text-ink-faint">
        {locale === "zh" ? "加载中…" : "Loading…"}
      </div>
    );
  }

  if (allEvents.length === 0) {
    return (
      <div className="py-16">
        <EmptyState message={t("empty.default", locale)} />
      </div>
    );
  }

  return (
    <div>
      {/* 精选 */}
      {featured.length > 0 && (
        <section id="featured" className="scroll-mt-14 border-b border-hairline bg-white py-8">
          <div className="mb-5 flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-brand-500" />
            <h2 className="text-[15px] font-bold tracking-tight text-ink">
              {t("section.featured", locale)}
            </h2>
            <span className="text-[12px] text-ink-faint">
              {t("section.featured.sub", locale)}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {featured.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </section>
      )}

      {/* 按公司分组 */}
      {displayGroups.map((group) => (
        <section key={group.entity} id={group.entity} className="scroll-mt-14 border-b border-hairline bg-white py-8">
          <div className="mb-5 flex items-center gap-2.5">
            <CompanyLogo name={group.entity} size="sm" />
            <h2 className="text-[15px] font-bold tracking-tight text-ink">{group.entity}</h2>
            <span className="text-[12px] text-ink-faint">
              {group.events.length}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {group.events.map((e) => (
              <EventCard key={e.slug} event={e} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
