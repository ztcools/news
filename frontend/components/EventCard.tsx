"use client";

import { useState } from "react";
import Link from "next/link";
import type { EventSummary } from "@/lib/types";
import { relativeTime } from "@/lib/format";
import { CompanyLogo } from "./ui";
import { useLanguage } from "@/contexts/LanguageProvider";

function FormattedText({ text }: { text: string }) {
  const parts = text.split(/(https?:\/\/[^\s]+)/g);
  return (
    <>
      {parts.map((p, i) =>
        p.match(/^https?:\/\//) ? (
          <a
            key={i}
            href={p}
            target="_blank"
            rel="noopener noreferrer"
            className="text-brand-600 hover:underline break-all"
            onClick={(e) => e.stopPropagation()}
          >
            {p}
          </a>
        ) : (
          <span key={i}>{p}</span>
        )
      )}
    </>
  );
}

export function EventCard({ event }: { event: EventSummary }) {
  const { locale } = useLanguage();
  const isZh = locale === "zh";
  const title = isZh && event.title_cn ? event.title_cn : event.title;
  const content = isZh && event.content_cn ? event.content_cn : event.content;
  const entity = event.entities[0];
  const videos = event.videos || [];
  const images = event.images || [];
  const displayText = (content || title || "").trim();
  const longText = displayText.length > 280;
  const [expanded, setExpanded] = useState(false);

  return (
    <article className="border-b-2 border-hairline px-4 py-4 transition-colors hover:bg-white/50">
      <div className="flex items-center gap-2.5">
        {entity && <CompanyLogo name={entity} size="sm" />}
        <span className="text-[13px] font-semibold text-ink">{entity}</span>
        <span className="text-[12px] text-ink-faint tabular-nums">
          {relativeTime(event.published_at ?? event.last_activity_at)}
        </span>
        <a
          href={event.primary_url || (event as any).url || "#"}
          target="_blank"
          rel="noopener noreferrer"
          className="ml-auto text-[12px] font-medium text-brand-600 hover:text-brand-700"
        >
          {isZh ? "阅读原文" : "Source"} ↗
        </a>
      </div>

      {displayText && (
        <div className="mt-2 text-[14px] leading-relaxed text-ink select-text whitespace-pre-line">
          {longText && !expanded ? (
            <>
              <FormattedText text={displayText.slice(0, 280) + "..."} />
              <button
                onClick={() => setExpanded(true)}
                className="ml-1 text-brand-600 text-[13px] font-medium hover:text-brand-700"
              >
                {isZh ? "展开全文" : "Show more"}
              </button>
            </>
          ) : (
            <>
              <FormattedText text={displayText} />
              {longText && (
                <button
                  onClick={() => setExpanded(false)}
                  className="ml-1 text-brand-600 text-[13px] font-medium hover:text-brand-700"
                >
                  {isZh ? "收起" : "Show less"}
                </button>
              )}
            </>
          )}
        </div>
      )}

      {videos.length > 0 && (
        <div className="mt-2.5">
          <video
            src={`${process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'}${videos[0]}`}
            controls
            preload="metadata"
            className="w-full max-h-80 rounded-xl bg-black"
          />
        </div>
      )}

      {images.length > 0 && (
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {images.slice(0, 4).map((url, i) => (
            <img
              key={i}
              src={url}
              alt=""
              className="max-w-full rounded-xl object-cover max-h-72"
              loading="lazy"
            />
          ))}
        </div>
      )}
    </article>
  );
}
