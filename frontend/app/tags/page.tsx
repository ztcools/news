"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { TagWithCount } from "@/lib/types";
import { SectionHeading } from "@/components/ui";
import { EmptyState } from "@/components/EmptyState";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

function TagGroup({ tags }: { tags: TagWithCount[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {tags.map((t) => (
        <Link
          key={t.slug}
          href={`/tags/${t.slug}`}
          className="inline-flex items-center gap-1.5 rounded-lg border hairline bg-white px-3 py-1.5 text-sm transition hover:border-brand-300 hover:text-brand-700"
        >
          {t.name}
          <span className="text-xs tabular-nums text-ink-faint">
            {t.event_count}
          </span>
        </Link>
      ))}
    </div>
  );
}

export default function TagsPage() {
  const { locale } = useLanguage();
  const [tags, setTags] = useState<TagWithCount[]>([]);

  useEffect(() => {
    api.tags().then(setTags);
  }, []);

  const kindMeta: { kind: string; titleKey: string; subKey: string }[] = [
    { kind: "company", titleKey: "tags.company", subKey: "tags.company.sub" },
    { kind: "technology", titleKey: "tags.tech", subKey: "tags.tech.sub" },
    { kind: "topic", titleKey: "tags.topic", subKey: "tags.topic.sub" },
  ];

  return (
    <div className="py-8">
      <SectionHeading title={t("tags.title", locale)} subtitle={t("tags.subtitle", locale)} />
      {tags.length === 0 ? (
        <EmptyState message={t("empty.tags", locale)} />
      ) : (
        <div className="space-y-10">
          {kindMeta.map(({ kind, titleKey, subKey }) => {
            const group = tags.filter((t) => t.kind === kind);
            if (group.length === 0) return null;
            return (
              <section key={kind}>
                <h2 className="mb-1 text-base font-semibold">{t(titleKey, locale)}</h2>
                <p className="mb-3 text-sm text-ink-faint">{t(subKey, locale)}</p>
                <TagGroup tags={group} />
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
