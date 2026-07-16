"use client";

import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Suspense } from "react";
import { useLanguage } from "@/contexts/LanguageProvider";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";

function NavLinks() {
  const { locale } = useLanguage();
  const searchParams = useSearchParams();
  const tab = searchParams.get("tab") || "";

  const links = [
    { href: "/", label: locale === "zh" ? "全部" : "All", key: "" },
    { href: "/?tab=OpenAI", label: "OpenAI", key: "OpenAI" },
    { href: "/?tab=Anthropic", label: "Anthropic", key: "Anthropic" },
  ];

  return (
    <nav className="flex items-center gap-0.5">
      {links.map((l) => {
        const active = tab === l.key;
        return (
          <Link
            key={l.key}
            href={l.href}
            className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-all ${
              active
                ? "bg-brand-50 text-brand-700"
                : "text-ink-muted hover:bg-surface-hover hover:text-ink"
            }`}
          >
            {l.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function Header() {
  return (
    <header className="sticky top-0 z-30 border-b border-hairline bg-white/85 backdrop-blur-md shadow-nav">
      <div className="mx-auto flex max-w-content items-center gap-4 px-4 py-2.5">
        <Link href="/" className="flex items-center gap-2 shrink-0">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-600 text-[10px] font-extrabold text-white">
            AI
          </span>
          <span className="hidden sm:inline text-[15px] font-bold tracking-tight text-ink">
            AI Feed
          </span>
        </Link>

        <Suspense fallback={null}>
          <NavLinks />
        </Suspense>

        <div className="ml-auto">
          <LanguageSwitcher />
        </div>
      </div>
    </header>
  );
}
