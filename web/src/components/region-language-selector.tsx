"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Globe, Search, Check } from "lucide-react";
import { REGIONS, LOCALES } from "@/lib/i18n/locales";
import { useLocale } from "@/lib/i18n/locale-context";
import { groupedCountryOptions, regionMenuLabel } from "@/lib/i18n/region-menu-copy";
import { internationalSelectorCopy } from "@/lib/i18n/international-selector-copy";
import { billingCountry, countryForLocale } from "@/lib/master-local-prices";
import type { RegionCode } from "@/lib/i18n/types";
import { useOptionalSession } from "@/lib/session-context";

function isoToFlag(code: string): string {
  const cc = (code || "").trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(cc)) return "🌐";
  return String.fromCodePoint(cc.charCodeAt(0) + 127397, cc.charCodeAt(1) + 127397);
}

/**
 * Sélecteur international unifié (249 pays/territoires par continent + 44 langues).
 * Aucun bloc supérieur « Pays / devise » redondant : un seul menu recherchable.
 * Le pays propose la devise de facturation (sans modifier un abonnement existant) ;
 * la langue peut être choisie indépendamment du pays.
 */
export function RegionLanguageSelector({ appearance = "marketing" }: { appearance?: "marketing" | "app" }) {
  const { locale, setLocale, billingCountryCode, setBillingCountry } = useLocale();
  const identity = useOptionalSession()?.identity;
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"countries" | "languages">(appearance === "marketing" ? "countries" : "languages");
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const active = LOCALES.find((entry) => entry.code === locale) ?? LOCALES[0];
  const selectedCountryCode = billingCountry(billingCountryCode || "")?.code ?? countryForLocale(locale)?.code ?? "CA";

  useEffect(() => {
    function onPointerDown(event: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const normQ = query.trim().toLowerCase();
  const countryGroups = useMemo(() => {
    const groups = groupedCountryOptions(locale);
    if (!normQ) return groups;
    return groups
      .map((g) => ({
        ...g,
        options: g.options.filter(
          (o) =>
            o.label.toLowerCase().includes(normQ) ||
            o.code.toLowerCase().includes(normQ) ||
            (o.currency || "").toLowerCase().includes(normQ),
        ),
      }))
      .filter((g) => g.options.length > 0);
  }, [locale, normQ]);

  const byRegion = (region: RegionCode) =>
    LOCALES.filter(
      (entry) =>
        entry.region === region &&
        (!normQ ||
          entry.nativeName.toLowerCase().includes(normQ) ||
          entry.code.toLowerCase().includes(normQ)),
    );

  const labels = internationalSelectorCopy(locale);
  const number = new Intl.NumberFormat(locale);
  const totalCountries = useMemo(
    () => groupedCountryOptions(locale).reduce((sum, group) => sum + group.options.length, 0),
    [locale],
  );
  const languageMatches = REGIONS.some((region) => byRegion(region.code).length > 0);
  const appTrigger = appearance === "app";
  const persistLocale = (code: string) => {
    if (identity?.user.id) {
      void fetch("/api/v1/locale-preferences", {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json", "X-Requested-With": "avenqo-web" },
        body: JSON.stringify({ locale: code }),
      }).catch(() => undefined);
    }
  };

  return (
    <div className={appTrigger ? "relative shrink-0" : "region-language-selector"} ref={rootRef}>
      <button
        type="button"
        data-testid="international-selector-trigger"
        className={
          appTrigger
            ? "inline-flex h-9 items-center gap-1 rounded-xl border border-slate-200/80 bg-slate-100 px-2 text-xs font-semibold text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0076FF] dark:border-white/10 dark:bg-[#111D3D] dark:text-[#F4F7FB]"
            : "region-language-trigger"
        }
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={active.nativeName}
      >
        <Globe size={15} />
        <span>{appearance === "marketing" ? `${isoToFlag(selectedCountryCode)} ${selectedCountryCode}` : active.flag}</span>
        <span className={appTrigger ? "hidden max-w-[4.5rem] truncate sm:inline" : "region-language-code"}>
          {active.code.toUpperCase()}
        </span>
      </button>

      {open && (
        <div
          data-testid="international-selector-panel"
          className={
            appTrigger
              ? "absolute end-0 top-full z-40 mt-1 flex max-h-[26rem] w-[min(22rem,calc(100vw-1rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-800 shadow-2xl dark:border-white/15 dark:bg-[#0B132B] dark:text-[#F4F7FB]"
              : "region-language-panel flex max-h-[28rem] w-[min(24rem,calc(100vw-1.5rem))] flex-col overflow-hidden"
          }
          role="menu"
        >
          {/* Single unified switcher: 249 Countries by continent | 44 Languages */}
          <div className="shrink-0 space-y-2 border-b border-slate-200/80 p-2.5 dark:border-white/10">
            <div className="grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-0.5 text-[11px] font-bold dark:bg-white/5">
              <button
                type="button"
                data-testid="selector-tab-countries"
                onClick={() => { setTab("countries"); setQuery(""); }}
                className={`rounded-lg px-2 py-1.5 transition ${tab === "countries" ? "bg-[#0076FF] text-white" : "text-slate-600 dark:text-slate-300"}`}
              >
                {labels[0]} ({number.format(totalCountries)})
              </button>
              <button
                type="button"
                data-testid="selector-tab-languages"
                onClick={() => { setTab("languages"); setQuery(""); }}
                className={`rounded-lg px-2 py-1.5 transition ${tab === "languages" ? "bg-[#0076FF] text-white" : "text-slate-600 dark:text-slate-300"}`}
              >
                {labels[1]} ({number.format(LOCALES.length)})
              </button>
            </div>
            <label className="relative block">
              <Search size={13} className="pointer-events-none absolute start-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                data-testid="international-selector-search"
                placeholder={
                  tab === "countries" ? labels[2] : labels[3]
                }
                className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pe-2.5 ps-8 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#0076FF] focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white"
              />
            </label>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
            {tab === "countries" ? (
              countryGroups.length === 0 ? (
                <p className="px-3 py-6 text-center text-xs text-slate-400">
                  {labels[4]}
                </p>
              ) : (
                countryGroups.map((group) => (
                  <div key={group.key} className="py-1">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-cyan-300/80">
                      {group.label} ({number.format(group.options.length)})
                    </div>
                    {group.options.map((option) => {
                      const isSelected = option.code === selectedCountryCode;
                      return (
                        <button
                          type="button"
                          key={option.code}
                          role="menuitem"
                          data-active={isSelected}
                          onClick={() => {
                            setBillingCountry?.(option.code);
                            setOpen(false);
                            setQuery("");
                          }}
                          className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-start text-xs hover:bg-slate-100 data-[active=true]:bg-blue-50 data-[active=true]:font-semibold data-[active=true]:text-[#0B3A75] dark:hover:bg-white/10 dark:data-[active=true]:bg-[#172652] dark:data-[active=true]:text-cyan-100"
                        >
                          <span className="flex min-w-0 items-center gap-2">
                            <span className="shrink-0 text-sm">{isoToFlag(option.code)}</span>
                            <span className="truncate">{option.label}</span>
                          </span>
                          <span className="flex shrink-0 items-center gap-1.5 text-[10px] font-semibold text-slate-500 dark:text-slate-300">
                            {option.currency && option.currency !== "XXX" ? option.currency : "—"}
                            {isSelected && <Check size={12} className="text-[#0076FF]" />}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ))
              )
            ) : !languageMatches ? (
              <p className="px-3 py-6 text-center text-xs text-slate-400">{labels[5]}</p>
            ) : (
              REGIONS.map((region) => {
                const entries = byRegion(region.code);
                if (entries.length === 0) return null;
                return (
                  <div className="py-1" key={region.code}>
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-cyan-300/80">
                      {regionMenuLabel(region.code, locale)}
                    </div>
                    {entries.map((entry) => (
                      <button
                        type="button"
                        key={entry.code}
                        className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-start text-xs hover:bg-slate-100 data-[active=true]:bg-blue-50 data-[active=true]:font-semibold data-[active=true]:text-[#0B3A75] dark:hover:bg-white/10 dark:data-[active=true]:bg-[#172652] dark:data-[active=true]:text-cyan-100"
                        data-active={entry.code === locale}
                        role="menuitem"
                        onClick={() => {
                          setLocale(entry.code);
                          setOpen(false);
                          setQuery("");
                          persistLocale(entry.code);
                        }}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <span className="shrink-0">{entry.flag}</span>
                          <span className="truncate">{entry.nativeName}</span>
                        </span>
                        {entry.code === locale && <Check size={12} className="shrink-0 text-[#0076FF]" />}
                      </button>
                    ))}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}

