"use client";

import React from "react";
import { Compass } from "lucide-react";
import { companySectorCopy, companySectorLabel } from "@/lib/sectors/company-sectors";
import { kpiLabel, moduleDisplayName } from "@/components/settings/company-sector-settings";

export interface SectorGuidance {
  primary: string;
  guidance?: {
    recommended_modules: string[];
    suggested_kpis: { key: string; label_fr: string; label_en: string }[];
  };
}

/** Shown when the company has no data source: what Avenqo will measure for its declared sector, never values. */
export function SectorEmptyGuidance({ profile, locale }: { profile: SectorGuidance | null; locale: string }) {
  if (!profile?.guidance) return null;
  const copy = companySectorCopy(locale);
  const { recommended_modules: modules, suggested_kpis: kpis } = profile.guidance;
  return (
    <section
      data-testid="sector-empty-guidance"
      className="rounded-2xl border border-blue-200/70 dark:border-blue-900/40 bg-blue-50/60 dark:bg-[#0B1536] p-5 space-y-3"
    >
      <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
        <Compass className="w-4 h-4 text-[#0076FF]" />
        <span>{companySectorLabel(profile.primary, locale)}</span>
      </div>
      <p className="text-sm text-slate-600 dark:text-slate-300">{copy.emptyState}</p>
      {kpis.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">{copy.suggestedKpis}</h3>
          <ul className="flex flex-wrap gap-1.5">
            {kpis.map((kpi) => (
              <li key={kpi.key} className="px-2 py-0.5 rounded-md text-xs bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-white/10">
                {kpiLabel(kpi, locale)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {modules.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">{copy.recommendedModules}</h3>
          <p className="text-xs text-slate-600 dark:text-slate-300">{modules.map((key) => moduleDisplayName(key, locale)).join(" · ")}</p>
        </div>
      )}
    </section>
  );
}
