"use client";

import Link from "next/link";
import { useLanguage } from "@/contexts/LanguageProvider";

export default function NotFound() {
  const { locale } = useLanguage();

  return (
    <div className="flex flex-col items-center justify-center py-32 text-center">
      <p className="text-5xl font-semibold text-brand-600">404</p>
      <p className="mt-4 text-ink-muted">
        {locale === "zh" ? "没有找到这个页面或事件。" : "Page or event not found."}
      </p>
      <Link
        href="/"
        className="mt-6 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-brand-700"
      >
        {locale === "zh" ? "返回首页" : "Back Home"}
      </Link>
    </div>
  );
}
