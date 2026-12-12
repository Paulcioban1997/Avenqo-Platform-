"use client";

import { useState } from "react";
import {
  loadStatisticsPreferences,
  saveStatisticsPreferences,
  type StatisticsPreferences,
} from "./platform-stats-settings";
import type { StatisticsViewKey } from "./platform-types";

type Translate = (french: string, english: string) => string;

export function StatisticsPreferencesCard({ t }: { t: Translate }) {
  const [preferences, setPreferences] = useState<StatisticsPreferences>(() => loadStatisticsPreferences());
  const update = (next: Partial<StatisticsPreferences>) => {
    const merged = { ...preferences, ...next };
    setPreferences(merged);
    saveStatisticsPreferences(merged);
  };
  const control = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-white/[0.04]";
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6" aria-labelledby="stats-preferences-title">
      <h2 id="stats-preferences-title" className="font-semibold">{t("Statistiques — préférences", "Statistics — preferences")}</h2>
      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
        {t("Enregistrées dans ce navigateur seulement. Elles ne modifient aucune donnée, aucun prix ni aucune classification.", "Stored in this browser only. They change no data, price or classification.")}
      </p>
      <div className="mt-4 flex flex-wrap gap-4">
        <label className="text-sm font-medium">{t("Vue par défaut", "Default view")}
          <select value={preferences.view} onChange={(event) => update({ view: event.target.value as StatisticsViewKey })} className={`ml-2 ${control}`}>
            <option value="commercial">{t("Commercial — réel", "Commercial — real")}</option>
            <option value="test">{t("Test et démo — hors revenu", "Test and demo — not revenue")}</option>
            <option value="consolidated">{t("Consolidé", "Consolidated")}</option>
          </select>
        </label>
        <label className="text-sm font-medium">{t("Fenêtre par défaut", "Default window")}
          <select value={preferences.months} onChange={(event) => update({ months: Number(event.target.value) as StatisticsPreferences["months"] })} className={`ml-2 ${control}`}>
            <option value={3}>3 {t("mois", "months")}</option>
            <option value={6}>6 {t("mois", "months")}</option>
            <option value={12}>12 {t("mois", "months")}</option>
          </select>
        </label>
      </div>
    </section>
  );
}
