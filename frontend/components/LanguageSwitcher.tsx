"use client";

import { useLanguage } from "@/contexts/LanguageProvider";

export function LanguageSwitcher() {
  const { locale, setLocale } = useLanguage();

  return (
    <button
      onClick={() => setLocale(locale === "zh" ? "en" : "zh")}
      className="inline-flex items-center rounded-md border border-hairline bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-muted transition-all hover:border-brand-300 hover:text-brand-600 hover:shadow-sm"
      title={locale === "zh" ? "Switch to English" : "切换到中文"}
    >
      {locale === "zh" ? "EN" : "中"}
    </button>
  );
}
