"use client";

import { useLanguage } from "@/contexts/LanguageProvider";
import { t } from "@/lib/i18n";

export function Footer() {
  const { locale } = useLanguage();

  return (
    <footer className="mt-24 border-t border-hairline bg-white">
      <div className="mx-auto max-w-content px-5 py-8 text-center">
        <p className="text-[13px] text-ink-muted">{t("footer.line1", locale)}</p>
        <p className="mt-1.5 text-[12px] text-ink-faint">{t("footer.line2", locale)}</p>
      </div>
    </footer>
  );
}
