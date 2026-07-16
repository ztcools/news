import Link from "next/link";
import type { Tag } from "@/lib/types";

export function TagPill({ tag }: { tag: Tag }) {
  return (
    <Link
      href={`/search?q=${encodeURIComponent(tag.name)}`}
      className="tag-pill tag-pill-outline"
    >
      {tag.name}
    </Link>
  );
}

export function EntityBadge({ name }: { name: string }) {
  return (
    <span className="entity-badge">
      {name}
    </span>
  );
}

export function ImportanceDots({ value }: { value: number }) {
  const level = Math.max(1, Math.min(5, Math.round(value / 20)));
  return (
    <span className="inline-flex items-center gap-1" title={`重要程度 ${value}/100`}>
      {Array.from({ length: 5 }).map((_, i) => (
        <span
          key={i}
          className={`h-1.5 w-1.5 rounded-full transition-all duration-300 ${
            i < level ? "bg-brand-500 shadow-sm shadow-brand-500/30" : "bg-neutral-200"
          }`}
        />
      ))}
    </span>
  );
}

export function ScoreBadge({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col items-center rounded-lg border border-hairline bg-white px-3 py-2 transition hover:border-brand-200">
      <span className="text-lg font-bold text-brand-600">{value}</span>
      <span className="text-[10px] font-medium text-ink-faint uppercase tracking-wider">{label}</span>
    </div>
  );
}

export function SectionHeading({
  title,
  subtitle,
}: {
  title: string;
  subtitle?: string;
}) {
  return (
    <div className="mb-6">
      <h2 className="text-lg font-bold tracking-tight text-ink">{title}</h2>
      {subtitle && (
        <p className="mt-1 text-[13px] text-ink-faint">{subtitle}</p>
      )}
    </div>
  );
}

const LOGOS: Record<string, { bg: string; text: string; icon: string }> = {
  OpenAI: { bg: "bg-neutral-900", text: "text-white", icon: "O" },
  Anthropic: { bg: "bg-[#F3F0E9]", text: "text-[#D7926A]", icon: "A" },
  Claude: { bg: "bg-[#F3F0E9]", text: "text-[#D7926A]", icon: "C" },
};

export function CompanyLogo({ name, size }: { name: string; size?: "sm" | "md" }) {
  const s = size === "sm" ? "h-5 w-5 text-[10px]" : "h-8 w-8 text-sm";
  const logo = LOGOS[name] ?? { bg: "bg-neutral-200", text: "text-neutral-600", icon: name[0] ?? "?" };
  return (
    <span className={`inline-flex items-center justify-center rounded-lg font-extrabold ${s} ${logo.bg} ${logo.text}`}>
      {logo.icon}
    </span>
  );
}

export function TierBadge({ tier }: { tier: number }) {
  const label = tier === 1 ? "Official" : tier === 2 ? "Social" : tier === 3 ? "Community" : "Media";
  return (
    <span className="inline-flex items-center rounded-md bg-brand-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-brand-700">
      {label}
    </span>
  );
}
