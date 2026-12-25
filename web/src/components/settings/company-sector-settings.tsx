"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Briefcase, Check, X } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import {
  MAX_SECONDARY_SECTORS,
  companySectorCopy,
  companySectorLabel,
  companySectorOptions,
} from "@/lib/sectors/company-sectors";

export interface SectorEntry {
  code: string;
  engine_sector: string;
  declared_source?: string;
  custom_name?: string | null;
}

export interface SectorSuggestion extends SectorEntry {
  id: string;
  confidence: number;
  sources: { name: string | null; confidence: number }[];
}

export interface CompanySectorProfile {
  primary: SectorEntry;
  secondary: SectorEntry[];
  suggestions: SectorSuggestion[];
  recommended_modules: string[];
  suggested_kpis: { key: string; label_fr: string; label_en: string }[];
  needs_confirmation: boolean;
  can_edit: boolean;
}

const MODULE_NAMES: Record<string, { fr: string; en: string }> = {
  retail: { fr: "Intelligence d'entreprise", en: "Enterprise Intelligence" },
  crm: { fr: "Relation client (CRM)", en: "CRM" },
  voice: { fr: "Téléphonie & Voix", en: "Voice" },
  accounting: { fr: "Comptabilité", en: "Accounting" },
  marketing: { fr: "Marketing", en: "Marketing" },
  ocr: { fr: "Documents & OCR", en: "Documents & OCR" },
  hr: { fr: "Ressources humaines", en: "Human Resources" },
};

export function moduleDisplayName(key: string, locale = "fr"): string {
  const entry = MODULE_NAMES[key];
  if (!entry) return key;
  return locale.startsWith("en") ? entry.en : entry.fr;
}

export function kpiLabel(kpi: { label_fr: string; label_en: string }, locale: string): string {
  return locale.startsWith("fr") ? kpi.label_fr : kpi.label_en;
}

export function CompanySectorSettings() {
  const { locale } = useLocale();
  const copy = companySectorCopy(locale);
  const [profile, setProfile] = useState<CompanySectorProfile | null>(null);
  const [primary, setPrimary] = useState("");
  const [secondary, setSecondary] = useState<string[]>([]);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");

  const apply = useCallback((next: CompanySectorProfile) => {
    setProfile(next);
    setPrimary(next.needs_confirmation ? "" : next.primary.code);
    setSecondary(next.needs_confirmation ? [] : next.secondary.map((item) => item.code));
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch("/api/v1/company/sector-profile")
      .then((response) => (response.ok ? response.json() : null))
      .then((body: CompanySectorProfile | null) => {
        if (active && body) apply(body);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [apply]);

  const send = async (path: string, init: RequestInit) => {
    setStatus("saving");
    try {
      const response = await apiFetch(path, init);
      if (!response.ok) throw new Error(String(response.status));
      apply(await response.json());
      setStatus("saved");
    } catch {
      setStatus("error");
    }
  };

  if (!profile) return null;
  const options = companySectorOptions(locale);
  const canEdit = profile.can_edit;

  const toggleSecondary = (code: string) => {
    setStatus("idle");
    setSecondary((current) =>
      current.includes(code)
        ? current.filter((item) => item !== code)
        : current.length >= MAX_SECONDARY_SECTORS ? current : [...current, code],
    );
  };

  return (
    <section
      aria-labelledby="company-sector-title"
      className="bg-white dark:bg-[#0B132B]/80 rounded-2xl p-6 border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-5"
    >
      <div className="flex items-center gap-2">
        <Briefcase className="w-4 h-4 text-[#0076FF]" />
        <h2 id="company-sector-title" className="text-base font-bold text-slate-900 dark:text-white">{copy.title}</h2>
      </div>
      {!canEdit && <p className="text-xs text-slate-500 dark:text-slate-400">{copy.adminOnly}</p>}

      <label className="block space-y-1.5">
        <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">{copy.primary}</span>
        <select
          value={primary}
          disabled={!canEdit}
          onChange={(event) => {
            setStatus("idle");
            setPrimary(event.target.value);
            setSecondary((current) => current.filter((code) => code !== event.target.value));
          }}
          className="w-full max-w-md px-3 py-2 rounded-xl text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-white/10 text-slate-900 dark:text-white"
        >
          <option value="">{locale.startsWith("fr") ? "Choisir le secteur" : "Choose the sector"}</option>
          {options.map((option) => (
            <option key={option.code} value={option.code}>{option.label}</option>
          ))}
        </select>
      </label>

      <fieldset className="space-y-2">
        <legend className="text-xs font-semibold text-slate-600 dark:text-slate-300">
          {copy.secondary} · {secondary.length}/{MAX_SECONDARY_SECTORS}
        </legend>
        <div className="flex flex-wrap gap-1.5">
          {options.filter((option) => option.code !== primary).map((option) => {
            const selected = secondary.includes(option.code);
            return (
              <button
                key={option.code}
                type="button"
                aria-pressed={selected}
                disabled={!canEdit || (!selected && secondary.length >= MAX_SECONDARY_SECTORS)}
                onClick={() => toggleSecondary(option.code)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition disabled:opacity-50 ${
                  selected
                    ? "bg-[#0076FF] text-white border-[#0076FF]"
                    : "bg-slate-50 dark:bg-slate-900 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-white/10"
                }`}
              >
                {option.icon} {option.label}
              </button>
            );
          })}
        </div>
      </fieldset>

      {canEdit && (
        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={status === "saving" || !primary}
            onClick={() => void send("/api/v1/company/sector-profile", {
              method: "PUT",
              body: JSON.stringify({ primary_code: primary, secondary_codes: secondary }),
            })}
            className="px-4 py-2 text-xs font-semibold rounded-xl bg-[#0076FF] text-white disabled:opacity-60"
          >
            {copy.save}
          </button>
          {status === "saved" && <span role="status" className="text-xs text-emerald-600">{copy.saved}</span>}
        </div>
      )}

      {profile.suggestions.length > 0 && (
        <div className="space-y-2 border-t border-slate-100 dark:border-white/[0.06] pt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">{copy.detected}</h3>
          <ul className="space-y-2">
            {profile.suggestions.map((suggestion) => (
              <li key={suggestion.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="text-slate-800 dark:text-slate-200">
                  {companySectorLabel(suggestion.code, locale)}
                  <span className="ml-2 text-xs text-slate-500">
                    {copy.confidence} {Math.round(suggestion.confidence * 100)}%
                    {suggestion.sources[0]?.name ? ` · ${suggestion.sources.map((source) => source.name).join(", ")}` : ""}
                  </span>
                </span>
                {canEdit && (
                  <span className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void send(`/api/v1/company/sector-profile/suggestions/${suggestion.id}/accept`, { method: "POST" })}
                      className="inline-flex items-center gap-1 px-3 py-1 text-xs rounded-lg bg-emerald-600 text-white"
                    >
                      <Check className="w-3.5 h-3.5" />{copy.accept}
                    </button>
                    <button
                      type="button"
                      onClick={() => void send(`/api/v1/company/sector-profile/suggestions/${suggestion.id}/dismiss`, { method: "POST" })}
                      className="inline-flex items-center gap-1 px-3 py-1 text-xs rounded-lg border border-slate-200 dark:border-white/10 text-slate-600 dark:text-slate-300"
                    >
                      <X className="w-3.5 h-3.5" />{copy.dismiss}
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 border-t border-slate-100 dark:border-white/[0.06] pt-4">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">{copy.recommendedModules}</h3>
          <div className="flex flex-wrap gap-1.5">
            {profile.recommended_modules.map((key) => (
              <span key={key} className="px-2 py-0.5 rounded-md text-xs bg-blue-50 text-blue-700 dark:bg-blue-950/50 dark:text-blue-300">
                {moduleDisplayName(key, locale)}
              </span>
            ))}
          </div>
        </div>
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">{copy.suggestedKpis}</h3>
          <ul className="text-xs text-slate-600 dark:text-slate-300 space-y-0.5">
            {profile.suggested_kpis.map((kpi) => <li key={kpi.key}>{kpiLabel(kpi, locale)}</li>)}
          </ul>
        </div>
      </div>
    </section>
  );
}
