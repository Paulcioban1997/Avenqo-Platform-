"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CreditCard,
  RefreshCw,
  Sparkles,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { DisplayAmount } from "@/components/common/display-amount";

interface HeadlineKpi {
  key: string;
  label_fr: string;
  label_en: string;
  value: number | null;
  previous_value: number | null;
  change_percent: number | null;
  currency: string | null;
  available: boolean;
  unavailable_reason_fr: string | null;
  unavailable_reason_en: string | null;
  source_type: string;
  source_name: string | null;
  period_label: string | null;
  synced_at: string | null;
  formula: string;
}

interface ProactiveItem {
  id: string;
  category: "risk" | "opportunity" | "receivables" | "action";
  severity: "critical" | "warning" | "positive" | "info";
  title_fr: string;
  title_en: string;
  detail_fr: string;
  detail_en: string;
  source_type: string;
  source_name: string | null;
  action_label_fr: string;
  action_label_en: string;
  action_route: string;
}

interface ExecutiveQuestion {
  id: string;
  question_fr: string;
  question_en: string;
  answer_fr: string;
  answer_en: string;
  status: "positive" | "attention" | "risk" | "unavailable";
  action_route: string;
}

interface SeriesPoint {
  label: string;
  current: number;
  previous: number;
}

export interface ProactiveBriefingPayload {
  generated_at_utc: string;
  ai_credits_consumed: number;
  sector_code: string;
  role_lens: string;
  currency: string;
  currency_confirmed: boolean;
  currency_provenance: string;
  source_context: {
    source_name: string | null;
    source_type: string;
    is_realtime: boolean;
    period_label: string | null;
    synced_at: string | null;
    row_count: number;
    note_fr: string;
    note_en: string;
  };
  headline_kpis: HeadlineKpi[];
  proactive_items: ProactiveItem[];
  executive_questions: ExecutiveQuestion[];
  performance_series: {
    available: boolean;
    is_forecast: boolean;
    currency: string;
    source_name: string;
    period_label: string | null;
    comparison_label: string | null;
    points: SeriesPoint[];
  };
}

interface SynthesisResult {
  summary: string;
  priorities: string[];
  provider?: string | null;
  model?: string | null;
  ai_credits_consumed: number;
}

function sourceBadgeLabel(sourceType: string, isFr: boolean): string {
  if (sourceType === "posted") return isFr ? "Comptabilisé" : "Posted";
  if (sourceType === "synced") return isFr ? "Synchronisé" : "Synced";
  if (sourceType === "imported") return isFr ? "Importé" : "Imported";
  if (sourceType === "forecast") return isFr ? "Prévision" : "Forecast";
  return isFr ? "Indisponible" : "Unavailable";
}

function ComparableChart({
  points,
  currency,
  locale,
  periodLabel,
  comparisonLabel,
  isFr,
}: {
  points: SeriesPoint[];
  currency: string;
  locale: string;
  periodLabel: string | null;
  comparisonLabel: string | null;
  isFr: boolean;
}) {
  if (!points.length) return null;
  const W = 680;
  const H = 200;
  const padL = 56;
  const padR = 16;
  const padT = 16;
  const padB = 28;
  const maxVal = Math.max(1, ...points.flatMap((p) => [p.current, p.previous])) * 1.12;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;
  const xFor = (i: number) =>
    points.length === 1 ? padL + innerW / 2 : padL + (i / (points.length - 1)) * innerW;
  const yFor = (v: number) => padT + innerH - (Math.max(0, v) / maxVal) * innerH;

  const currentPath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${xFor(i).toFixed(1)},${yFor(p.current).toFixed(1)}`)
    .join(" ");
  const prevPath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${xFor(i).toFixed(1)},${yFor(p.previous).toFixed(1)}`)
    .join(" ");

  const ticks = [0, 0.5, 1];
  const shortMoney = (n: number) => {
    if (n >= 1000) return `${Math.round(n / 1000)}k`;
    return `${Math.round(n)}`;
  };

  return (
    <div
      data-testid="proactive-performance-chart"
      className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs dark:border-white/10 dark:bg-[#081730]"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-white">
            {isFr ? "Performance des ventes" : "Sales performance"}
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            {periodLabel && comparisonLabel
              ? `${periodLabel} vs ${comparisonLabel}`
              : isFr
                ? "Comparaison de deux périodes équivalentes"
                : "Comparable period comparison"}
          </p>
        </div>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[10px] font-semibold text-slate-600 dark:bg-white/10 dark:text-slate-300">
          {currency} · {isFr ? "Données réelles (non prévisionnelles)" : "Actual data (non-forecast)"}
        </span>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="h-48 w-full" role="img" aria-label={isFr ? "Graphique de performance des ventes" : "Sales performance chart"}>
        {ticks.map((t) => {
          const val = maxVal * t;
          const y = yFor(val);
          return (
            <g key={t}>
              <line x1={padL} x2={W - padR} y1={y} y2={y} stroke="currentColor" className="text-slate-200 dark:text-white/10" strokeDasharray="4 4" />
              <text x={padL - 8} y={y + 4} textAnchor="end" className="fill-slate-400 text-[10px] tabular-nums">
                {shortMoney(val)}
              </text>
            </g>
          );
        })}
        <path d={prevPath} fill="none" stroke="#10B981" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" opacity="0.85" />
        <path d={currentPath} fill="none" stroke="#3B82F6" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        {points.map((p, i) => (
          <g key={`${p.label}-${i}`}>
            <circle cx={xFor(i)} cy={yFor(p.previous)} r="3.2" fill="#10B981" />
            <circle cx={xFor(i)} cy={yFor(p.current)} r="3.8" fill="#3B82F6" />
            <text x={xFor(i)} y={H - 8} textAnchor="middle" className="fill-slate-400 text-[10px]">
              {p.label}
            </text>
          </g>
        ))}
      </svg>

      <div className="mt-2 flex flex-wrap items-center justify-center gap-5 text-xs text-slate-600 dark:text-slate-300">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-blue-500" />
          {isFr ? "Ventes (période récente)" : "Sales (recent period)"}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-emerald-500" />
          {isFr ? "Période précédente comparable" : "Prior comparable period"}
        </span>
      </div>
      <span className="sr-only">{locale}</span>
    </div>
  );
}

export function ProactiveIntelligencePanel({
  compact = false,
  revision,
}: {
  compact?: boolean;
  revision?: unknown;
}) {
  const { locale } = useLocale();
  const isFr = locale.toLowerCase().startsWith("fr");
  const [data, setData] = useState<ProactiveBriefingPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [synthesis, setSynthesis] = useState<SynthesisResult | null>(null);
  const [synthesisErr, setSynthesisErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(false);
    try {
      const res = await apiFetch("/api/v1/intelligence/proactive");
      if (!res.ok) {
        setError(true);
        return;
      }
      const body = (await res.json()) as Partial<ProactiveBriefingPayload> | null;
      if (
        !body ||
        typeof body !== "object" ||
        !body.source_context ||
        !Array.isArray(body.headline_kpis) ||
        !Array.isArray(body.proactive_items)
      ) {
        setData(null);
        setError(true);
        return;
      }
      setData(body as ProactiveBriefingPayload);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, revision]);

  const runSynthesis = async () => {
    setSynthesizing(true);
    setSynthesisErr(null);
    try {
      const res = await apiFetch(`/api/v1/intelligence/proactive/synthesize?locale=${isFr ? "fr" : "en"}`, {
        method: "POST",
      });
      if (!res.ok) {
        setSynthesisErr(
          isFr
            ? "Synthèse IA indisponible (vérifiez vos crédits ou la passerelle IA)."
            : "AI synthesis unavailable (check credits or gateway status).",
        );
        return;
      }
      setSynthesis((await res.json()) as SynthesisResult);
    } catch {
      setSynthesisErr(isFr ? "Erreur réseau lors de la synthèse IA." : "Network error during AI synthesis.");
    } finally {
      setSynthesizing(false);
    }
  };

  if (loading) {
    if (compact) return null;
    return (
      <div
        data-testid="proactive-intelligence-loading"
        className="rounded-2xl border border-cyan-500/20 bg-white/80 p-5 text-xs text-slate-500 dark:bg-[#081730]/80 dark:text-slate-400"
      >
        {isFr ? "Analyse proactive déterministe en cours…" : "Running deterministic proactive analysis…"}
      </div>
    );
  }

  if (error || !data) {
    if (compact) return null;
    return (
      <div
        role="alert"
        data-testid="proactive-intelligence-error"
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-400/30 bg-amber-50/70 p-4 text-xs text-amber-900 dark:bg-amber-950/25 dark:text-amber-100"
      >
        <span>
          {isFr
            ? "Impossible de charger l'intelligence proactive pour le moment."
            : "Unable to load proactive intelligence right now."}
        </span>
        <button type="button" onClick={() => void load()} className="font-semibold underline">
          {isFr ? "Réessayer" : "Retry"}
        </button>
      </div>
    );
  }

  const numFmt = new Intl.NumberFormat(isFr ? "fr-CA" : "en-CA");

  return (
    <section
      data-testid="proactive-intelligence-panel"
      aria-label={isFr ? "Intelligence proactive Avenqo" : "Avenqo Proactive Intelligence"}
      className="space-y-4"
    >
      {/* Status Banner */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-semibold text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 size={12} />
            {data.source_context?.is_realtime
              ? isFr ? "Synchronisé" : "Synced"
              : data.source_context?.source_name
                ? isFr ? "Source importée" : "Imported source"
                : isFr ? "En attente de source" : "Awaiting source"}
          </span>
          {data.source_context?.source_name && (
            <span className="font-semibold text-slate-700 dark:text-slate-200">
              {data.source_context.source_name}
            </span>
          )}
          <span className="text-slate-500 dark:text-slate-400">
            · {isFr ? data.source_context?.note_fr : data.source_context?.note_en}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="rounded-full border border-cyan-500/25 bg-cyan-500/10 px-2.5 py-0.5 font-semibold text-cyan-700 dark:text-cyan-200">
            {isFr ? "0 crédit IA" : "0 AI credits"}
          </span>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-100 dark:border-white/15 dark:text-slate-300 dark:hover:bg-white/10"
          >
            <RefreshCw size={12} />
            {isFr ? "Actualiser" : "Refresh"}
          </button>
        </div>
      </div>

      {/* 4 Verifiable Headline KPIs */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {data.headline_kpis.map((kpi) => {
          const isPositive = typeof kpi.change_percent === "number" && kpi.change_percent >= 0;
          const isNeg = typeof kpi.change_percent === "number" && kpi.change_percent < 0;
          const isPriority = kpi.key === "priority_actions";
          return (
            <div
              key={kpi.key}
              data-testid={`proactive-kpi-${kpi.key}`}
              className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs dark:border-white/10 dark:bg-[#081730]"
              title={`${kpi.formula}${kpi.source_name ? ` · ${kpi.source_name}` : ""}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                  {isFr ? kpi.label_fr : kpi.label_en}
                </span>
                <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold text-slate-600 dark:bg-white/10 dark:text-slate-300">
                  {sourceBadgeLabel(kpi.source_type, isFr)}
                </span>
              </div>
              <div className="mt-2">
                {kpi.available && kpi.value !== null ? (
                  <p className={`text-2xl font-extrabold tabular-nums ${isPriority && kpi.value > 0 ? "text-amber-500" : "text-slate-900 dark:text-white"}`}>
                    {kpi.currency ? (
                      <DisplayAmount amount={kpi.value} currency={kpi.currency} locale={locale} />
                    ) : (
                      numFmt.format(kpi.value)
                    )}
                  </p>
                ) : (
                  <p className="text-base font-bold text-slate-400 dark:text-slate-500">
                    {isFr ? "Indisponible" : "Unavailable"}
                  </p>
                )}
              </div>
              <p className="mt-1.5 text-[11px] leading-snug text-slate-500 dark:text-slate-400">
                {kpi.available ? (
                  kpi.change_percent !== null ? (
                    <span className={isPositive ? "font-semibold text-emerald-600 dark:text-emerald-400" : isNeg ? "font-semibold text-rose-500 dark:text-rose-400" : ""}>
                      {kpi.change_percent > 0 ? "+" : ""}
                      {kpi.change_percent.toFixed(1)} % {isFr ? "vs période comparable" : "vs comparable period"}
                    </span>
                  ) : kpi.period_label ? (
                    <span>{kpi.period_label}</span>
                  ) : (
                    <span>{isFr ? "À traiter aujourd'hui" : "To review today"}</span>
                  )
                ) : (
                  <span>{isFr ? kpi.unavailable_reason_fr : kpi.unavailable_reason_en}</span>
                )}
              </p>
            </div>
          );
        })}
      </div>

      {/* Main Executive Card: Intelligence proactive Avenqo */}
      <div className="rounded-2xl border border-cyan-500/25 bg-white p-5 shadow-xs dark:bg-[#081730]">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="flex size-8 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-500">
              <Sparkles size={16} />
            </span>
            <div>
              <h2 className="text-sm font-extrabold text-slate-900 dark:text-white">
                {isFr ? "Intelligence proactive Avenqo" : "Avenqo Proactive Intelligence"}
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {isFr
                  ? "Règles déterministes exécutées automatiquement sur vos données autorisées."
                  : "Deterministic rules executed automatically on your authorized data."}
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={synthesizing}
            onClick={() => void runSynthesis()}
            data-testid="proactive-ai-synthesize-btn"
            className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-bold text-cyan-700 transition hover:bg-cyan-500/20 disabled:opacity-50 dark:text-cyan-200"
          >
            <Sparkles size={13} />
            {synthesizing
              ? isFr ? "Synthèse en cours…" : "Synthesizing…"
              : isFr ? "Synthèse IA (sur demande)" : "AI Synthesis (on demand)"}
          </button>
        </div>

        {synthesisErr && (
          <p className="mb-3 rounded-xl border border-amber-400/40 bg-amber-50/70 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
            {synthesisErr}
          </p>
        )}

        {synthesis && (
          <div
            data-testid="proactive-ai-synthesis-result"
            className="mb-4 rounded-xl border border-cyan-400/35 bg-cyan-500/5 p-3.5 text-xs text-slate-700 dark:text-slate-200"
          >
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <span className="font-bold text-cyan-700 dark:text-cyan-300">
                {isFr ? "Synthèse exécutive IA" : "AI Executive Brief"}
              </span>
              <span className="text-[10px] text-slate-500 dark:text-slate-400">
                {synthesis.provider ? `${synthesis.provider} · ` : ""}
                {synthesis.model ? `${synthesis.model} · ` : ""}
                {synthesis.ai_credits_consumed} {isFr ? "crédit(s)" : "credit(s)"}
              </span>
            </div>
            <p className="leading-relaxed">{synthesis.summary}</p>
            {synthesis.priorities.length > 0 && (
              <ul className="mt-2 list-disc space-y-1 ps-4">
                {synthesis.priorities.map((p, idx) => (
                  <li key={idx}>{p}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {data.proactive_items.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-300 p-4 text-xs text-slate-500 dark:border-white/15 dark:text-slate-400">
            {isFr
              ? "Aucune anomalie ou alerte critique détectée sur les données autorisées actuellement."
              : "No anomalies or critical alerts detected on your currently authorized data."}
          </p>
        ) : (
          <div className="divide-y divide-slate-200/70 dark:divide-white/10">
            {data.proactive_items.slice(0, compact ? 4 : 8).map((item) => {
              const Icon =
                item.category === "opportunity"
                  ? TrendingUp
                  : item.category === "receivables"
                    ? CreditCard
                    : item.category === "action"
                      ? Wallet
                      : AlertTriangle;
              const toneCls =
                item.category === "opportunity"
                  ? "text-emerald-500"
                  : item.category === "receivables"
                    ? "text-blue-500"
                    : item.category === "action"
                      ? "text-cyan-500"
                      : "text-amber-500";
              return (
                <div key={item.id} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-1 last:pb-1">
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <Icon size={18} className={`mt-0.5 shrink-0 ${toneCls}`} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm font-bold text-slate-900 dark:text-white">
                        {isFr ? item.title_fr : item.title_en}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">
                        {isFr ? item.detail_fr : item.detail_en}
                      </p>
                    </div>
                  </div>
                  <Link
                    href={item.action_route}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] font-semibold text-cyan-700 transition hover:border-cyan-400/60 hover:bg-cyan-500/10 dark:border-white/15 dark:text-cyan-300"
                  >
                    {isFr ? item.action_label_fr : item.action_label_en}
                  </Link>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 5 Executive Questions adapted by sector & role */}
      {!compact && Array.isArray(data.executive_questions) && data.executive_questions.length > 0 && (
        <div
          data-testid="proactive-executive-questions"
          className="grid gap-3 md:grid-cols-2 xl:grid-cols-5"
        >
          {data.executive_questions.map((q) => {
            const dotCls =
              q.status === "positive"
                ? "bg-emerald-500"
                : q.status === "risk"
                  ? "bg-rose-500"
                  : q.status === "attention"
                    ? "bg-amber-500"
                    : "bg-slate-400";
            return (
              <Link
                key={q.id}
                href={q.action_route}
                className="group flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-3.5 transition hover:border-cyan-400/60 dark:border-white/10 dark:bg-[#081730]"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className={`size-2 shrink-0 rounded-full ${dotCls}`} />
                    <p className="text-[11px] font-bold leading-snug text-slate-900 dark:text-white">
                      {isFr ? q.question_fr : q.question_en}
                    </p>
                  </div>
                  <p className="mt-2 text-xs leading-snug text-slate-600 dark:text-slate-300">
                    {isFr ? q.answer_fr : q.answer_en}
                  </p>
                </div>
                <span className="mt-2 inline-flex items-center gap-1 text-[10px] font-semibold text-cyan-600 group-hover:translate-x-0.5 dark:text-cyan-400">
                  {isFr ? "Explorer" : "Explore"} <ArrowRight size={10} />
                </span>
              </Link>
            );
          })}
        </div>
      )}

      {/* Comparable Period Chart */}
      {data.performance_series?.available && (
        <ComparableChart
          points={data.performance_series.points}
          currency={data.performance_series.currency}
          locale={locale}
          periodLabel={data.performance_series.period_label}
          comparisonLabel={data.performance_series.comparison_label}
          isFr={isFr}
        />
      )}
    </section>
  );
}
