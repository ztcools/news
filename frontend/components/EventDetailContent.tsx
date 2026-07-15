"use client";

import Link from "next/link";
import type { EventDetail } from "@/lib/types";
import { formatDate } from "@/lib/format";
import { CompanyLogo } from "@/components/ui";
import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

export function EventDetailContent({ event }: { event: EventDetail }) {
  const { locale } = useLanguage();
  const isZh = locale === "zh";
  const title = isZh && event.title_cn ? event.title_cn : event.title;
  const content = isZh && event.content_cn ? event.content_cn : event.content;

  return (
    <article className="py-6">
      <div className="mx-auto max-w-2xl">
        <Link
          href="/"
          className="inline-flex items-center gap-1 text-[13px] text-ink-muted transition-colors hover:text-brand-600"
        >
          ← {t("detail.back", locale)}
        </Link>

        {/* 头部：Logo + 名称 + 时间 */}
        <div className="mt-5 flex items-center gap-2">
          {event.entities.map((e) => (
            <div key={e} className="flex items-center gap-1.5">
              <CompanyLogo name={e} size="sm" />
              <span className="text-[13px] font-semibold text-ink">{e}</span>
            </div>
          ))}
          {event.published_at && (
            <span className="ml-auto text-[12px] text-ink-faint">
              {formatDate(event.published_at)}
            </span>
          )}
        </div>

        {/* 标题 */}
        <h1 className="mt-3 text-xl font-bold leading-snug tracking-tight text-ink">
          {title}
        </h1>

        {/* 正文内容 — 直接展示原文 */}
        {content && (
          <section className="mt-5">
            <div className="prose-reading text-[15px] leading-relaxed text-ink">
              {content}
            </div>
          </section>
        )}

        {/* 图片 */}
        {event.images.length > 0 && (
          <div className="mt-5 flex flex-wrap gap-3">
            {event.images.map((url, i) => (
              <img
                key={i}
                src={url}
                alt=""
                className="max-w-full rounded-xl object-cover"
                style={{ maxHeight: 480 }}
                loading="lazy"
              />
            ))}
          </div>
        )}

        {/* 原文链接 */}
        <div className="mt-8 border-t border-hairline pt-5">
          <a
            href={event.primary_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-white px-4 py-2 text-[13px] font-medium text-brand-600 transition-all hover:border-brand-300 hover:bg-brand-50"
          >
            {t("detail.read_original", locale)} ↗
          </a>
        </div>
      </div>
    </article>
  );
}
