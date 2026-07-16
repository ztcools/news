"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import type { EventDetail } from "@/lib/types";
import { formatDate } from "@/lib/format";
import { CompanyLogo } from "@/components/ui";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

export default function EventDetailPage() {
  const { locale } = useLanguage();
  const params = useParams();
  const slug = String(params.slug ?? "");
  const [event, setEvent] = useState<EventDetail | null>(null);

  useEffect(() => {
    if (slug) {
      api.detail(slug).then(setEvent).catch(() => setEvent(null));
    }
  }, [slug]);

  if (!event) {
    return (
      <div className="py-20 text-center text-sm text-ink-faint">
        {locale === "zh" ? "加载中…" : "Loading…"}
      </div>
    );
  }

  const isZh = locale === "zh";
  const title = isZh && event.title_cn ? event.title_cn : event.title;
  const content = isZh && event.content_cn ? event.content_cn : event.content;

  return (
    <>
      <article className="mx-auto max-w-xl py-6 pb-20">
        <Link
          href="/"
          className="inline-flex items-center gap-1 text-[13px] text-ink-muted transition-colors hover:text-brand-600"
        >
          ← {t("detail.back", locale)}
        </Link>

        <div className="mt-4 flex items-center gap-2.5">
          {event.entities.map((e) => (
            <div key={e} className="flex items-center gap-1.5">
              <CompanyLogo name={e} />
              <span className="text-[14px] font-semibold text-ink">{e}</span>
            </div>
          ))}
          {event.published_at && (
            <span className="ml-auto text-[12px] text-ink-faint">
              {formatDate(event.published_at)}
            </span>
          )}
        </div>

        <h1 className="mt-3 text-lg font-bold leading-snug text-ink">{title}</h1>

        {(event.videos || []).length > 0 && (
          <div className="mt-4">
            <video
              src={`${process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'}${(event.videos || [])[0]}`}
              controls
              preload="metadata"
              className="w-full max-h-96 rounded-xl bg-black"
            />
          </div>
        )}

        {event.images.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {event.images.map((url, i) => (
              <img
                key={i}
                src={url}
                alt=""
                className="max-w-full rounded-xl object-cover max-h-96"
                loading="lazy"
              />
            ))}
          </div>
        )}

        {content && (
          <section className="mt-4 text-[15px] leading-relaxed text-ink whitespace-pre-line">
            {content}
          </section>
        )}
      </article>

      <div className="fixed bottom-0 left-0 right-0 z-20 border-t border-hairline bg-white/90 backdrop-blur px-4 py-3">
        <div className="mx-auto max-w-xl">
          <a
            href={event.primary_url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center justify-center gap-2 rounded-lg bg-brand-600 px-4 py-2.5 text-[14px] font-semibold text-white transition-all hover:bg-brand-700 active:scale-[0.98]"
          >
            {t("detail.read_original", locale)} ↗
          </a>
        </div>
      </div>
    </>
  );
}
