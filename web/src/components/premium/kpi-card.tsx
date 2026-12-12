"use client";

import React, { useState } from "react";
import { HelpCircle, TrendingDown, TrendingUp } from "lucide-react";
import { formatDynamicKpiScalar, type DynamicKpiItem } from "@/components/common/kpi-library-drawer";
import { Sparkline } from "./charts";
import { premiumCopy } from "./premium-copy";

/** KPI card for the premium dashboard. Same visibility rules as DynamicKpiTile: never renders a non-calculable value. */
export function PremiumKpiCard({
  item,
  locale,
  periodLabel,
  icon,
  accent,
  sparkline,
  sparklineAria,
  onClick,
  actionLabel,
}: {
  item: DynamicKpiItem;
  locale: string;
  periodLabel?: string;
  icon: React.ReactNode;
  accent: string;
  sparkline?: number[];
  sparklineAria?: string;
  onClick?: () => void;
  actionLabel?: string;
}) {
  const isFr = locale.toLowerCase().startsWith("fr");
  const copy = premiumCopy(locale);
  const [tipOpen, setTipOpen] = useState(false);
  if (!item.calculable || !item.visible || item.value === null || item.value === undefined) return null;

  const label = isFr ? item.label_fr : (copy.kpiLabels[item.key] ?? item.label_en);
  const formula = isFr ? item.formula_fr : item.formula_en;
  const provenance = isFr ? item.provenance_fr : item.provenance_en;
  const badge = isFr ? item.badge_fr : item.badge_en;
  const subValue = isFr ? item.sub_value_fr : item.sub_value_en;
  const delta = item.change_percent !== null && item.change_percent !== undefined && Number.isFinite(Number(item.change_percent)) ? Number(item.change_percent) : null;
  const deltaColor = delta === null ? "var(--pw-muted)" : delta > 0 ? "var(--pw-positive)" : delta < 0 ? "var(--pw-negative)" : "var(--pw-muted)";
  const hasSpark = Boolean(sparkline && sparkline.length >= 2);

  return (
    <div
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      aria-label={onClick && actionLabel ? `${label} — ${actionLabel}` : undefined}
      onClick={onClick}
      onKeyDown={onClick ? (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onClick();
        }
      } : undefined}
      className={`pw-card pw-fade-in group flex min-h-[5.6rem] flex-col justify-between gap-1 overflow-hidden p-3 pb-2.5 ${onClick ? "cursor-pointer focus-visible:outline-2 focus-visible:outline-(--pw-accent)" : ""}`}
      style={{ ["--pw-kpi" as string]: accent, borderColor: `color-mix(in srgb, ${accent} 42%, var(--pw-border-soft))` }}
    >
      <span aria-hidden="true" className="pointer-events-none absolute inset-0 opacity-70" style={{ background: `radial-gradient(120% 90% at 0% 0%, color-mix(in srgb, ${accent} 20%, transparent), transparent 60%)` }} />
      <div className="relative flex items-center justify-between gap-1.5">
        <div className="flex min-w-0 items-center gap-2">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-lg" style={{ background: `color-mix(in srgb, ${accent} 24%, transparent)`, color: accent }}>
            {icon}
          </span>
          <span className="min-w-0 text-[11.5px] font-semibold leading-tight text-(--pw-text) [overflow-wrap:anywhere]">{label}</span>
        </div>
        {(formula || provenance) && (
          <button
            type="button"
            aria-label={copy.kpiFormulaAria(label)}
            aria-expanded={tipOpen}
            onClick={() => setTipOpen((value) => !value)}
            onMouseEnter={() => setTipOpen(true)}
            onMouseLeave={() => setTipOpen(false)}
            onFocus={() => setTipOpen(true)}
            onBlur={() => setTipOpen(false)}
            className="shrink-0 rounded p-0.5 text-(--pw-muted) hover:text-(--pw-accent) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
          >
            <HelpCircle size={12} />
          </button>
        )}
      </div>

      <div className="relative flex items-end justify-between gap-2">
        <div className="min-w-0">
          <div className="whitespace-nowrap text-[1.3rem] font-extrabold leading-none tabular-nums tracking-tight text-(--pw-text)">
            {formatDynamicKpiScalar(item, locale, isFr)}
          </div>
          <div className={`mt-1.5 flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[10px] text-(--pw-muted) ${hasSpark ? "max-w-[58%]" : ""}`}>
            {delta !== null && (
              <span className="inline-flex items-center gap-0.5 font-bold tabular-nums" style={{ color: deltaColor }}>
                {delta > 0 ? <TrendingUp size={11} aria-hidden="true" /> : delta < 0 ? <TrendingDown size={11} aria-hidden="true" /> : null}
                {delta > 0 ? "+" : ""}{delta.toFixed(1)}%
              </span>
            )}
            <span className="min-w-0 truncate">{subValue || periodLabel || (isFr ? item.provenance_fr : item.provenance_en) || ""}</span>
            {badge && <span className="rounded px-1 font-bold" style={{ background: `color-mix(in srgb, ${accent} 20%, transparent)`, color: accent }}>{badge}</span>}
          </div>
        </div>
      </div>
      {hasSpark && (
        <div className="pointer-events-none absolute bottom-2 end-2 h-8 w-[42%] max-w-28" role="img" aria-label={sparklineAria}>
          <Sparkline values={sparkline as number[]} color={accent} className="size-full" />
        </div>
      )}

      {tipOpen && (formula || provenance) && (
        <div role="tooltip" className="pointer-events-none absolute inset-x-2 top-9 z-30 space-y-1 rounded-lg border border-(--pw-border) bg-(--pw-card-solid) p-2.5 text-[10.5px] text-(--pw-text) shadow-xl">
          <div className="font-bold text-(--pw-accent)">{label}</div>
          {formula && <div><span className="font-semibold text-(--pw-muted)">{copy.kpiFormula}: </span>{formula}</div>}
          {provenance && <div><span className="font-semibold text-(--pw-muted)">{copy.kpiProvenance}: </span>{provenance}</div>}
          {periodLabel && <div><span className="font-semibold text-(--pw-muted)">{copy.kpiPeriod}: </span>{periodLabel}</div>}
        </div>
      )}
    </div>
  );
}
