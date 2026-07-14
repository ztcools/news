"use client";

import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

export function Footer() {
  const { locale } = useLanguage();

  return (
    <footer className="mt-20 border-t hairline">
      <div className="mx-auto max-w-content px-5 py-8 text-sm text-ink-faint">
        <p>{t("footer.line1", locale)}</p>
        <p className="mt-1">{t("footer.line2", locale)}</p>
      </div>
    </footer>
  );
}
