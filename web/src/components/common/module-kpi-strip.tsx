"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { SlidersHorizontal, ArrowUpRight, AlertCircle } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export type KpiModuleName =
  | "dashboard"
  | "global"
  | "live"
  | "retail"
  | "accounting"
  | "hr"
  | "crm"
  | "marketing"
  | "voice"
  | "ocr"
  | "team"
  | "contracts"
  | "connections";

interface KpiItem {
  key: string;
  label_fr: string;
  label_en: string;
  value: number | null;
  unit: "currency" | "count" | "percent" | "duration" | string;
  currency?: string | null;
  status: "computed" | "zero" | "unavailable";
  reason_fr?: string | null;
  reason_en?: string | null;
  comparison_delta?: number | null;
  drilldown_route?: string | null;
  enabled: boolean;
}

interface KpiSnapshot {
  module: string;
  period: string;
  currency: string;
  sector_code: string | null;
  computed_at: string;
  ai_credits_consumed: number;
  kpis: KpiItem[];
}

const PERIOD_OPTIONS = [
  { key: "7d", fr: "7j", en: "7d" },
  { key: "30d", fr: "30j", en: "30d" },
  { key: "90d", fr: "90j", en: "90d" },
  { key: "all", fr: "Tout", en: "All" },
] as const;

function formatValue(item: KpiItem, locale: string): string {
  if (item.value === null || item.status === "unavailable") return "—";
  if (item.unit === "currency") {
    try {
      return new Intl.NumberFormat(locale, {
        style: "currency",
        currency: item.currency || "CAD",
        maximumFractionDigits: 2,
      }).format(item.value);
    } catch {
      return `${item.value.toFixed(2)} ${item.currency || "CAD"}`;
    }
  }
  if (item.unit === "percent") {
    return `${item.value.toLocaleString(locale, { maximumFractionDigits: 1 })} %`;
  }
  if (item.unit === "duration") {
    return `${item.value} s`;
  }
  return item.value.toLocaleString(locale);
}

export function ModuleKpiStrip({ moduleName, className = "" }: { moduleName: KpiModuleName; className?: string }) {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const tx = (french: string, english: string) => globalV3Text(locale, french, english);
  const [period, setPeriod] = useState<"7d" | "30d" | "90d" | "all">("30d");
  const [snapshot, setSnapshot] = useState<KpiSnapshot | null>(null);
  const [error, setError] = useState(false);
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadSnapshot = useCallback(async (selectedPeriod: string) => {
    try {
      setError(false);
      const res = await apiFetch(`/api/v1/kpi-preferences/${moduleName}/snapshot?period=${selectedPeriod}`, {
        cache: "no-store",
      });
      if (!res.ok) {
        setError(true);
        return;
      }
      const data = (await res.json()) as KpiSnapshot;
      setSnapshot(data);
    } catch {
      setError(true);
    }
  }, [moduleName]);

  useEffect(() => {
    void loadSnapshot(period);
  }, [loadSnapshot, period]);

  const toggleKpi = async (key: string) => {
    if (!snapshot) return;
    const disabled = snapshot.kpis.filter((k) => !k.enabled).map((k) => k.key);
    const enabled = snapshot.kpis.filter((k) => k.enabled).map((k) => k.key);
    const isCurrentlyEnabled = enabled.includes(key);
    const nextDisabled = isCurrentlyEnabled ? [...disabled, key] : disabled.filter((k) => k !== key);
    const nextEnabled = isCurrentlyEnabled ? enabled.filter((k) => k !== key) : [...enabled, key];

    setSaving(true);
    try {
      const res = await apiFetch(`/api/v1/kpi-preferences/${moduleName}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled_keys: nextEnabled, disabled_keys: nextDisabled }),
      });
      if (res.ok) {
        await loadSnapshot(period);
      }
    } finally {
      setSaving(false);
    }
  };

  if (error || !snapshot) return null;
  const visible = snapshot.kpis.filter((k) => k.enabled);

  return (
    <section
      data-testid={`kpi-strip-${moduleName}`}
      className={`rounded-2xl border border-slate-200/80 bg-white/90 p-4 dark:border-cyan-400/15 dark:bg-[#0B132B]/80 ${className}`}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-bold uppercase tracking-[0.16em] text-cyan-700 dark:text-cyan-300">
            {tx("Indicateurs KPI réels", "Live KPI Metrics")}
          </span>
          <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
            0 {tx("crédit IA", "AI credit")}
          </span>
        </div>

        <div className="relative flex items-center gap-2">
          <div className="flex rounded-xl border border-slate-200 bg-slate-50 p-0.5 dark:border-white/10 dark:bg-slate-900/70">
            {PERIOD_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                onClick={() => setPeriod(opt.key)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                  period === opt.key
                    ? "bg-[#0076FF] text-white"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                }`}
              >
                {fr ? opt.fr : opt.en}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setCustomizeOpen((prev) => !prev)}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/10 dark:text-slate-200 dark:hover:bg-white/[0.05]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>{tx("KPI", "KPIs")}</span>
          </button>

          {customizeOpen && (
            <div className="absolute right-0 top-9 z-30 w-64 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl dark:border-cyan-400/20 dark:bg-[#081226]">
              <p className="mb-2 text-[11px] font-bold text-slate-700 dark:text-slate-200">
                {tx("Personnaliser les indicateurs", "Customize metrics")}
              </p>
              <div className="space-y-1.5">
                {snapshot.kpis.map((item) => (
                  <label
                    key={item.key}
                    className="flex cursor-pointer items-center justify-between rounded-lg px-2 py-1 text-xs text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-white/[0.05]"
                  >
                    <span className="truncate">{fr ? item.label_fr : item.label_en}</span>
                    <input
                      type="checkbox"
                      checked={item.enabled}
                      disabled={saving}
                      onChange={() => void toggleKpi(item.key)}
                      className="accent-[#0076FF]"
                    />
                  </label>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {visible.map((item) => (
          <div
            key={item.key}
            className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-white/[0.08] dark:bg-slate-950/50"
          >
            <div className="flex items-start justify-between gap-2">
              <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">
                {fr ? item.label_fr : item.label_en}
              </span>
              {item.drilldown_route && (
                <Link
                  href={item.drilldown_route}
                  className="text-cyan-600 hover:text-cyan-500 dark:text-cyan-400"
                  aria-label={fr ? item.label_fr : item.label_en}
                >
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
            <div className="mt-1.5 text-xl font-extrabold text-slate-900 dark:text-white">
              {formatValue(item, locale)}
            </div>
            {item.status === "unavailable" && (
              <p className="mt-1 flex items-center gap-1 text-[10px] text-amber-700 dark:text-amber-300">
                <AlertCircle className="h-3 w-3 shrink-0" />
                <span className="truncate">{fr ? item.reason_fr || "Indisponible" : item.reason_en || "Unavailable"}</span>
              </p>
            )}
            {item.status === "zero" && (
              <p className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">
                {tx("Zéro réel vérifié", "Verified zero")}
              </p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
