"use client";

import Link from "next/link";
import { ArrowRight, ChevronRight, Globe2, TrendingUp } from "lucide-react";

/** Lightweight reusable SVG sparkline for Global Intelligence floating KPI cards (Maquette 2). */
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
    <svg viewBox="0 0 120 30" className="h-7 w-full" aria-hidden="true">
      <polyline fill="none" stroke={stroke} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={pts} />
    </svg>
  );
}

/** Breadcrumb bar matching Maquette 1 (Monde / Pays / Région / Ville). */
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
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-slate-300">
      <button type="button" onClick={() => onSelectLevel("world")} className="inline-flex items-center gap-1 rounded-lg px-2 py-1 hover:bg-white/10 hover:text-white">
        <Globe2 size={13} className="text-cyan-400" />
        {worldLabel}
      </button>
      {country && (
        <>
          <ChevronRight size={13} className="text-slate-500" />
          <span className="rounded-lg px-2 py-1 text-slate-200">{country}</span>
        </>
      )}
      {region && (
        <>
          <ChevronRight size={13} className="text-slate-500" />
          <span className="rounded-lg px-2 py-1 text-slate-200">{region}</span>
        </>
      )}
      {city && (
        <>
          <ChevronRight size={13} className="text-slate-500" />
          <span className="rounded-lg bg-cyan-500/20 px-2 py-1 font-bold text-cyan-200">{city}</span>
        </>
      )}
    </nav>
  );
}

/** Legend matching Maquette 1 (Ventes · Paiements · Livraisons). */
export function GeoArcLegend({ isFr = true }: { isFr?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/15 bg-[#040d1b]/90 px-3 py-2 text-[11px] font-medium text-slate-200 backdrop-blur">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2 w-2 rounded-full bg-cyan-400" />
        {isFr ? "Ventes (transactions)" : "Sales (transactions)"}
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2 w-2 rounded-full border-2 border-emerald-400 bg-transparent" />
        {isFr ? "Paiements (confirmés)" : "Payments (confirmed)"}
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-0.5 w-4 bg-violet-400" />
        {isFr ? "Livraisons (trajets)" : "Deliveries (routes)"}
      </span>
    </div>
  );
}

/** Floating KPI strip matching Maquette 2 (strict currency separation!). */
export function GlobalTransactionsKpiStrip({
  transactionsCount,
  revenueLabel,
  activeCountries,
  currencyNote,
  isFr = true,
}: {
  transactionsCount: number;
  revenueLabel: string;
  activeCountries: number;
  currencyNote: string;
  isFr?: boolean;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-3" data-testid="global-transactions-kpi-strip">
      <div className="rounded-2xl border border-cyan-400/20 bg-[#040d1b]/90 p-3.5 backdrop-blur">
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>{isFr ? "Transactions" : "Transactions"}</span>
          <TrendingUp size={13} className="text-cyan-400" />
        </div>
        <div className="mt-1 text-2xl font-extrabold text-white">{new Intl.NumberFormat(isFr ? "fr" : "en").format(transactionsCount)}</div>
        <CosmicSparkline stroke="#22d3ee" values={[10, 14, 13, 18, 24, 22, 30]} />
      </div>
      <div className="rounded-2xl border border-emerald-400/20 bg-[#040d1b]/90 p-3.5 backdrop-blur">
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>{isFr ? "Chiffre d'affaires" : "Revenue"}</span>
          <span className="text-[10px] text-emerald-300">{currencyNote}</span>
        </div>
        <div className="mt-1 text-2xl font-extrabold text-white">{revenueLabel}</div>
        <CosmicSparkline stroke="#34d399" values={[12, 16, 15, 20, 26, 29, 34]} />
      </div>
      <div className="rounded-2xl border border-violet-400/20 bg-[#040d1b]/90 p-3.5 backdrop-blur">
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>{isFr ? "Pays actifs" : "Active countries"}</span>
          <Link href="/transactions" className="inline-flex items-center gap-0.5 text-[10px] font-bold text-cyan-300 hover:underline">
            {isFr ? "Reçus" : "Receipts"} <ArrowRight size={10} />
          </Link>
        </div>
        <div className="mt-1 text-2xl font-extrabold text-white">{activeCountries}</div>
        <CosmicSparkline stroke="#a78bfa" values={[4, 6, 7, 8, 10, 11, Math.max(12, activeCountries)]} />
      </div>
    </div>
  );
}
