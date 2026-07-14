import Link from "next/link";
import type { Tag } from "@/lib/types";

export function TagPill({ tag }: { tag: Tag }) {
  return (
    <Link
      href={`/tags/${tag.slug}`}
      className="inline-flex items-center rounded-full border hairline bg-white px-2.5 py-0.5 text-xs text-ink-muted transition hover:border-brand-300 hover:text-brand-700"
    >
      {tag.name}
    </Link>
  );
}

export function EntityBadge({ name }: { name: string }) {
  return (
    <span className="inline-flex items-center rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">
      {name}
    </span>
  );
}

/** 重要程度小圆点条（0-100 → 5 级） */
export function ImportanceDots({ value }: { value: number }) {
  const level = Math.max(1, Math.min(5, Math.round(value / 20)));
  return (
    <span className="inline-flex items-center gap-0.5" title={`重要程度 ${value}/100`}>
      {Array.from({ length: 5 }).map((_, i) => (
        <span
          key={i}
          className={`h-1.5 w-1.5 rounded-full ${
            i < level ? "bg-brand-500" : "bg-neutral-200"
          }`}
        />
      ))}
    </span>
  );
}

export function ScoreBadge({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col items-center rounded-lg border hairline px-3 py-2">
      <span className="text-lg font-semibold text-brand-700">{value}</span>
      <span className="text-[11px] text-ink-faint">{label}</span>
    </div>
  );
}

export function SectionHeading({
  id,
  title,
  subtitle,
}: {
  id?: string;
  title: string;
  subtitle?: string;
}) {
  return (
    <div id={id} className="mb-5 scroll-mt-20">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      {subtitle && <p className="mt-0.5 text-sm text-ink-faint">{subtitle}</p>}
    </div>
  );
}
