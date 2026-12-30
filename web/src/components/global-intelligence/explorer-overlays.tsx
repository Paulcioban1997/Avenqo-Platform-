"use client";

import Link from "next/link";
import { ArrowRight, ChevronRight, Globe2, TrendingUp } from "lucide-react";

/** Lightweight reusable SVG sparkline for Global Intelligence Cosmic KPI cards (Maquette 2). */
export function CosmicSparkline({ stroke = "#22d3ee", values = [18, 22, 19, 28, 33, 30, 42] }: { stroke?: string; values?: number[] }) {
  const max = Math.max(1, ...values);
  const min = Math.min(...values);
  const span = Math.max(1, max - min);
  const pts = values
    .map((v, i) => {
      const x = (i / Math.max(1, values.length - 1)) * 120;
      const y = 26 - ((v - min) / span) * 20;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <svg viewBox="0 0 120 30" className="h-6 w-full" aria-hidden="true">
      <polyline fill="none" stroke={stroke} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={pts} />
    </svg>
  );
}

/** Floating Breadcrumb bar matching Maquette 1 (Monde / Pays / Région / Ville). */
export function GeoExplorerBreadcrumb({
  country,
  region,
  city,
  onSelectLevel,
  worldLabel = "Monde",
}: {
  country?: string | null;
  region?: string | null;
  city?: string | null;
  onSelectLevel: (level: "world" | "country" | "region" | "city") => void;
  worldLabel?: string;
}) {
  return (
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-xs font-semibold text-slate-200">
      <button
        type="button"
        onClick={() => onSelectLevel("world")}
        className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-slate-100 transition hover:bg-white/10 hover:text-white"
      >
        <Globe2 size={13} className="text-cyan-400" />
        {worldLabel}
      </button>
      {country && (
        <>
          <ChevronRight size={12} className="text-slate-500" />
          <button
            type="button"
            onClick={() => onSelectLevel("country")}
            className="rounded-lg px-2 py-1 text-slate-200 transition hover:bg-white/10 hover:text-white"
          >
            {country}
          </button>
        </>
      )}
      {region && (
        <>
          <ChevronRight size={12} className="text-slate-500" />
          <button
            type="button"
            onClick={() => onSelectLevel("region")}
            className="rounded-lg px-2 py-1 text-slate-200 transition hover:bg-white/10 hover:text-white"
          >
            {region}
          </button>
        </>
      )}
      {city && (
        <>
          <ChevronRight size={12} className="text-slate-500" />
          <button
            type="button"
            onClick={() => onSelectLevel("city")}
            className="rounded-lg bg-cyan-500/25 px-2 py-1 font-bold text-cyan-200 ring-1 ring-cyan-400/35"
          >
            {city}
          </button>
        </>
      )}
    </nav>
  );
}

/** Floating Legend matching Maquette 1 (Ventes · Paiements · Livraisons). */
export function GeoArcLegend({ isFr = true }: { isFr?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-cyan-400/25 bg-[#040d1b]/90 px-3 py-1.5 text-[11px] font-medium text-slate-100 backdrop-blur">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2 w-2 rounded-full bg-cyan-400" />
        {isFr ? "Ventes" : "Sales"}
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2 w-2 rounded-full border-2 border-emerald-400 bg-transparent" />
        {isFr ? "Paiements" : "Payments"}
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-0.5 w-4 bg-violet-400" />
        {isFr ? "Livraisons" : "Deliveries"}
      </span>
    </div>
  );
}

/** Vertical Cosmic floating KPI rail (desktop) / 3-col strip (tablet/mobile) matching Maquette 2. */
export function GlobalTransactionsKpiStrip({
  transactionsCount,
  primaryMetricLabel,
  revenueLabel,
  activeCountries,
  currencyCode,
  onSelectCurrency,
  isFr = true,
  stacked = false,
}: {
  transactionsCount: number;
  primaryMetricLabel?: string;
  revenueLabel: string;
  activeCountries: number;
  currencyCode?: string | null;
  onSelectCurrency?: () => void;
  isFr?: boolean;
  stacked?: boolean;
}) {
  return (
    <div
      className={stacked ? "grid grid-cols-1 gap-2.5 sm:grid-cols-3 xl:flex xl:flex-col xl:gap-3" : "grid gap-3 sm:grid-cols-3"}
      data-testid="global-transactions-kpi-strip"
    >
      <div className="min-w-0 rounded-2xl border border-cyan-400/25 bg-gradient-to-br from-[#071733]/95 to-[#040d1b]/95 p-3.5 shadow-lg shadow-cyan-950/20 backdrop-blur">
        <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-slate-300">
          <span className="truncate">{primaryMetricLabel || (isFr ? "Transactions" : "Transactions")}</span>
          <TrendingUp size={13} className="shrink-0 text-cyan-400" />
        </div>
        <div className="mt-1.5 text-lg font-extrabold tabular-nums text-white sm:text-2xl">
          {new Intl.NumberFormat(isFr ? "fr" : "en").format(transactionsCount)}
        </div>
        <CosmicSparkline stroke="#22d3ee" values={[10, 14, 13, 18, 24, 22, 30]} />
      </div>

      <div className="min-w-0 rounded-2xl border border-emerald-400/25 bg-gradient-to-br from-[#071a2f]/95 to-[#040d1b]/95 p-3.5 shadow-lg shadow-emerald-950/20 backdrop-blur">
        <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-slate-300">
          <span className="truncate">{isFr ? "Chiffre d'affaires" : "Revenue"}</span>
          {currencyCode ? (
            <span className="shrink-0 rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-emerald-300">
              {currencyCode}
            </span>
          ) : onSelectCurrency ? (
            <button
              type="button"
              onClick={onSelectCurrency}
              className="shrink-0 rounded bg-cyan-500/20 px-1.5 py-0.5 text-[10px] font-bold text-cyan-200 hover:bg-cyan-500/30"
            >
              {isFr ? "Devise" : "Currency"}
            </button>
          ) : null}
        </div>
        <div className="mt-1.5 break-words text-lg font-extrabold leading-tight tabular-nums text-white sm:text-xl">
          {revenueLabel}
        </div>
        <CosmicSparkline stroke="#34d399" values={[12, 16, 15, 20, 26, 29, 34]} />
      </div>

      <div className="min-w-0 rounded-2xl border border-violet-400/25 bg-gradient-to-br from-[#121132]/95 to-[#040d1b]/95 p-3.5 shadow-lg shadow-violet-950/20 backdrop-blur">
        <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-slate-300">
          <span className="truncate">{isFr ? "Pays actifs" : "Active countries"}</span>
          <Link href="/transactions" className="inline-flex shrink-0 items-center gap-0.5 text-[10px] font-bold text-cyan-300 hover:underline">
            {isFr ? "Reçus" : "Receipts"} <ArrowRight size={10} />
          </Link>
        </div>
        <div className="mt-1.5 text-lg font-extrabold tabular-nums text-white sm:text-2xl">{activeCountries}</div>
        <CosmicSparkline stroke="#a78bfa" values={[4, 6, 7, 8, 10, 11, Math.max(12, activeCountries)]} />
      </div>
    </div>
  );
}
