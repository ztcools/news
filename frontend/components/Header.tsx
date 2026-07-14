"use client";

import Link from "next/link";
import { useLanguage } from "@/contexts/LanguageProvider";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { t } from "@/lib/i18n";

export function Header() {
  const { locale } = useLanguage();

  return (
    <header className="sticky top-0 z-20 border-b hairline bg-white/85 backdrop-blur">
      <div className="mx-auto flex max-w-content items-center gap-6 px-5 py-3.5">
        <Link href="/" className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-brand-600 text-xs font-bold text-white">
            AI
          </span>
          <span className="text-[15px] font-semibold tracking-tight">
            AI Intelligence
          </span>
        </Link>

        <nav className="hidden items-center gap-5 text-sm text-ink-muted sm:flex">
          <Link href="/#today" className="hover:text-ink">
            {t("nav.today", locale)}
          </Link>
          <Link href="/#trending" className="hover:text-ink">
            {t("nav.trending", locale)}
          </Link>
          <Link href="/#latest" className="hover:text-ink">
            {t("nav.latest", locale)}
          </Link>
          <Link href="/tags" className="hover:text-ink">
            {t("nav.tags", locale)}
          </Link>
        </nav>

        <div className="ml-auto flex items-center gap-2">
          <form action="/search" className="w-full max-w-xs" role="search">
            <input
              type="search"
              name="q"
              placeholder={t("search.placeholder", locale)}
              className="w-full rounded-lg border hairline bg-neutral-50 px-3 py-1.5 text-sm outline-none transition focus:border-brand-400 focus:bg-white focus:ring-2 focus:ring-brand-100"
            />
          </form>
          <LanguageSwitcher />
        </div>
      </div>
    </header>
  );
}
