"use client";

import { createContext, useContext, useState, useCallback, useEffect } from "react";

type Locale = "en" | "zh";

interface LanguageContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
}

const LanguageContext = createContext<LanguageContextValue>({
  locale: "zh",
  setLocale: () => {},
});

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

function setCookie(name: string, value: string) {
  document.cookie = `${name}=${encodeURIComponent(value)};path=/;max-age=31536000;SameSite=Lax`;
}

function getInitialLocale(): Locale {
  const cookie = getCookie("lang");
  if (cookie === "en" || cookie === "zh") return cookie;
  return "zh";
}

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(getInitialLocale);

  // ensure cookie is set on first load
  useEffect(() => {
    if (!getCookie("lang")) {
      setCookie("lang", locale);
    }
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    setCookie("lang", next);
    setLocaleState(next);
  }, []);

  return (
    <LanguageContext.Provider value={{ locale, setLocale }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}
