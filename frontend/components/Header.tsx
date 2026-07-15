"use client";

import Link from "next/link";
import { useLanguage } from "@/contexts/LanguageProvider";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { t } from "@/lib/i18n";

export function Header() {
  const { locale } = useLanguage();

  return (
    <header className="sticky top-0 z-30 border-b border-hairline bg-white/80 backdrop-blur-lg shadow-nav">
      <div className="mx-auto flex max-w-content items-center gap-5 px-5 py-2.5">
        <Link href="/" className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-600 text-[10px] font-extrabold text-white shadow-sm shadow-brand-600/20">
            AI
          </span>
          <span className="text-[15px] font-bold tracking-tight text-ink">
            AI Intelligence
          </span>
        </Link>

        <nav className="hidden items-center gap-0.5 sm:flex">
          <Link
            href="/#featured"
            className="rounded-md px-3 py-1.5 text-[13px] font-medium text-ink-muted transition-all hover:bg-surface-hover hover:text-ink"
          >
            {t("nav.featured", locale)}
          </Link>
          <Link
            href="/#OpenAI"
            className="rounded-md px-3 py-1.5 text-[13px] font-medium text-ink-muted transition-all hover:bg-surface-hover hover:text-ink"
          >
            OpenAI
          </Link>
          <Link
            href="/#Google"
            className="rounded-md px-3 py-1.5 text-[13px] font-medium text-ink-muted transition-all hover:bg-surface-hover hover:text-ink"
          >
            Google
          </Link>
        </nav>

        <div className="ml-auto flex items-center gap-2.5">
          <form action="/search" className="hidden w-48 sm:block" role="search">
            <input
              type="search"
              name="q"
              placeholder={t("search.placeholder", locale)}
              className="search-input w-full"
            />
          </form>
          <LanguageSwitcher />
        </div>
      </div>
    </header>
  );
}
