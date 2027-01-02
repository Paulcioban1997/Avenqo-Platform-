"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type { LocaleCode } from "./types";
import { DEFAULT_LOCALE, LOCALES, resolveLocaleCode } from "./locales";
import { getTranslations } from "./dictionary";
import { billingCountry, countryForLocale } from "../master-local-prices";
import {
  LOCALE_STORAGE_KEY,
  hasExplicitLocaleThisSession,
  markExplicitLocaleThisSession,
  persistBrowserLocale,
  readStoredLocale,
} from "./locale-persistence";

type LocaleContextValue = {
  locale: LocaleCode;
  regionReady: boolean;
  billingCountryCode: string;
  setBillingCountry: (country: string, options?: { syncUrl?: boolean }) => void;
  setLocale: (locale: LocaleCode, options?: { explicit?: boolean }) => void;
  applyCompanyLocale: (preferred: string | null | undefined) => void;
  t: ReturnType<typeof getTranslations>;
};

const LocaleContext = createContext<LocaleContextValue | null>(null);

export function regionQueryUrl(href: string, values: { lang?: LocaleCode; country?: string }) {
  const url = new URL(href);
  if (values.lang) {
    url.searchParams.set("lang", values.lang);
    url.searchParams.delete("locale");
  }
  if (values.country) {
    url.searchParams.set("country", values.country);
    const country = billingCountry(values.country);
    // Never retain a currency query belonging to the previous country.
    if (country?.currency && country.currency !== "XXX") url.searchParams.set("currency", country.currency);
    else url.searchParams.delete("currency");
  }
  return url;
}

function syncExplicitRegionQuery(values: { lang?: LocaleCode; country?: string }) {
  try {
    const url = new URL(window.location.href);
    // Update existing localized deep links and public pricing without polluting
    // unrelated authenticated routes with a new query parameter.
    if (url.pathname !== "/pricing" && !["lang", "locale", "country"].some(key => url.searchParams.has(key))) return;
    window.history.replaceState(window.history.state, "", regionQueryUrl(url.href, values));
  } catch { /* browser unavailable */ }
}

function readStoredBillingCountry() {
  try { return window.localStorage.getItem("avenqo_billing_country") || ""; }
  catch { return ""; }
}

function applyDocumentAttributes(locale: LocaleCode) {
  const definition = LOCALES.find((entry) => entry.code === locale);
  if (!definition) return;
  document.documentElement.lang = locale;
  document.documentElement.dir = definition.direction;
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${LOCALE_STORAGE_KEY}=${encodeURIComponent(locale)}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
}

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<LocaleCode>(DEFAULT_LOCALE);
  const [billingCountryCode, setBillingCountryCode] = useState("CA");
  // Do not expose actionable prices until URL/storage region resolution completes.
  const [regionReady, setRegionReady] = useState(false);
  const setBillingCountry = useCallback((value: string, options?: { syncUrl?: boolean }) => {
    const country = billingCountry(value);
    if (!country) return;
    setBillingCountryCode(country.code);
    if (options?.syncUrl !== false) syncExplicitRegionQuery({ country: country.code });
    try { window.localStorage.setItem("avenqo_billing_country", country.code); } catch { /* browser unavailable */ }
  }, []);

  const commitLocale = useCallback((next: LocaleCode) => {
    const resolved = resolveLocaleCode(next);
    setLocaleState(resolved);
    persistBrowserLocale(resolved);
    applyDocumentAttributes(resolved);
    return resolved;
  }, []);

  useEffect(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const queryParam = params.get("lang") || params.get("locale");
      const country = billingCountry(params.get("country") || "")
        ?? (queryParam ? countryForLocale(queryParam) : undefined)
        ?? billingCountry(readStoredBillingCountry())
        ?? countryForLocale(readStoredLocale() || DEFAULT_LOCALE);
      if (country) setBillingCountry(country.code, { syncUrl: false });
      if (queryParam) {
        markExplicitLocaleThisSession();
        commitLocale(resolveLocaleCode(queryParam));
        setRegionReady(true);
        return;
      }
    } catch {
      // Ignored in environments where window/URLSearchParams is restricted
    }

    const stored = readStoredLocale();
    if (stored) {
      commitLocale(resolveLocaleCode(stored));
    } else {
      applyDocumentAttributes(DEFAULT_LOCALE);
    }
    setRegionReady(true);
  }, [commitLocale, setBillingCountry]);

  useEffect(() => {
    function onCompanyPreferred(event: Event) {
      const preferred = (event as CustomEvent<string>).detail;
      if (hasExplicitLocaleThisSession() || !preferred?.trim()) return;
      commitLocale(resolveLocaleCode(preferred));
    }
    function onEmployeeLocale(event: Event) {
      const preferred = (event as CustomEvent<string>).detail;
      if (hasExplicitLocaleThisSession() || !preferred?.trim()) return;
      commitLocale(resolveLocaleCode(preferred));
    }
    window.addEventListener("avenqo:company-preferred-language", onCompanyPreferred);
    window.addEventListener("avenqo:employee-locale", onEmployeeLocale);
    return () => {
      window.removeEventListener("avenqo:company-preferred-language", onCompanyPreferred);
      window.removeEventListener("avenqo:employee-locale", onEmployeeLocale);
    };
  }, [commitLocale]);

  const setLocale = useCallback((next: LocaleCode, options?: { explicit?: boolean }) => {
    const isExplicit = options?.explicit !== false;
    if (isExplicit) markExplicitLocaleThisSession();
    const resolved = commitLocale(next);
    if (isExplicit && typeof window !== "undefined") {
      syncExplicitRegionQuery({ lang: resolved });
      void fetch("/api/v1/account/locale", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ locale: resolved }),
      }).catch(() => {
        /* Anonymous or offline — local browser preference remains active */
      });
    }
  }, [commitLocale]);

  const applyCompanyLocale = useCallback((preferred: string | null | undefined) => {
    if (hasExplicitLocaleThisSession() || !preferred?.trim()) return;
    commitLocale(resolveLocaleCode(preferred));
  }, [commitLocale]);

  const value = useMemo<LocaleContextValue>(
    () => ({ locale, regionReady, billingCountryCode, setBillingCountry, setLocale, applyCompanyLocale, t: getTranslations(locale) }),
    [locale, regionReady, billingCountryCode, setBillingCountry, setLocale, applyCompanyLocale],
  );

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

function useLocaleContext(): LocaleContextValue {
  const context = useContext(LocaleContext);
  if (!context) {
    throw new Error("useLocale/useTranslations must be used within a LocaleProvider");
  }
  return context;
}

/** Locale active + setter pour la changer instantanément (persistée en localStorage). */
export function useLocale() {
  const { locale, regionReady, billingCountryCode, setBillingCountry, setLocale, applyCompanyLocale } = useLocaleContext();
  return { locale, regionReady, billingCountryCode, setBillingCountry, setLocale, applyCompanyLocale };
}

/** Objet de traductions complet pour la locale active. */
export function useTranslations(): ReturnType<typeof getTranslations> {
  return useLocaleContext().t;
}

