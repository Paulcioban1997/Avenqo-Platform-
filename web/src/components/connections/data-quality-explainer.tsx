"use client";

import { useCallback, useState } from "react";
import { ChevronDown, ChevronUp, RefreshCw } from "lucide-react";

import { apiFetch, ApiRequestError } from "@/lib/api-request";
import {
  formatQualityCopy,
  qualityCopyFor,
  type QualityCopy,
  type QualityCopyKey,
} from "@/lib/i18n/quality-copy";

export interface QualityReason {
  code: string;
  params?: Record<string, string | number | string[] | null | undefined>;
}

export interface QualityScoreEntry {
  key: string;
  value: number | null;
  level: string;
  applicable: boolean;
  affects_headline: boolean;
  components: Array<{ code: string; value: number }>;
  reasons: QualityReason[];
}

export interface QualityExplanation {
  engine_version?: string;
  headline: number;
  historical?: boolean;
  scores: Record<"quality" | "completeness" | "coverage" | "freshness", QualityScoreEntry>;
}

export interface QualityEnvelope {
  dataset_id: string;
  source: "persisted" | "live" | "unavailable";
  stored_score: number | null;
  recompute_recommended: boolean;
  explanation: QualityExplanation | null;
}

const SCORE_ORDER = ["quality", "completeness", "coverage", "freshness"] as const;

const LEVEL_STYLES: Record<string, string> = {
  excellent: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400",
  good: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400",
  fair: "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400",
  warning: "bg-orange-50 text-orange-700 dark:bg-orange-950/40 dark:text-orange-400",
  poor: "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-400",
};
const NEUTRAL_STYLE = "bg-slate-100 text-slate-600 dark:bg-white/[0.06] dark:text-slate-300";

export function normalizeScore(raw: number | null | undefined): number | null {
  if (raw === null || raw === undefined || Number.isNaN(raw)) return null;
  return Math.round(raw > 1 ? raw : raw * 100);
}

function formatPercent(value: number | null, locale: string): string {
  if (value === null) return "—";
  return `${Math.round(value).toLocaleString(locale)} %`;
}

export function reasonText(reason: QualityReason, copy: QualityCopy, locale: string): string {
  const template = copy[`reason.${reason.code}` as QualityCopyKey];
  if (!template) return reason.code;
  return formatQualityCopy(template, reason.params ?? {}, locale);
}

export function QualityBadge({
  score,
  locale,
  copy,
}: {
  score: number | null | undefined;
  locale: string;
  copy: QualityCopy;
}) {
  const value = normalizeScore(score);
  if (value === null) {
    return (
      <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold ${NEUTRAL_STYLE}`}>
        {copy.notComputed}
      </span>
    );
  }
  const level = value >= 90 ? "excellent" : value >= 80 ? "good" : value >= 65 ? "fair" : value >= 45 ? "warning" : "poor";
  return (
    <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold font-mono ${LEVEL_STYLES[level]}`}>
      {formatPercent(value, locale)}
    </span>
  );
}

export function DataQualityExplainer({
  datasetId,
  locale,
  onRecomputed,
}: {
  datasetId: string;
  locale: string;
  onRecomputed?: () => void;
}) {
  const copy = qualityCopyFor(locale);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [envelope, setEnvelope] = useState<QualityEnvelope | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await apiFetch(`/api/v1/datasets/${datasetId}/quality`);
      setEnvelope((await response.json()) as QualityEnvelope);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : null);
    } finally {
      setLoading(false);
    }
  }, [datasetId]);

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && envelope === null) void load();
  };

  const recompute = async () => {
    setLoading(true);
    setError(null);
    try {
      await apiFetch(`/api/v1/datasets/${datasetId}/quality/recompute`, { method: "POST" });
      await load();
      onRecomputed?.();
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : null);
      setLoading(false);
    }
  };

  const explanation = envelope?.explanation ?? null;

  return (
    <div className="mt-1">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className="inline-flex items-center gap-1 text-[10px] font-semibold text-[#0076FF] hover:underline"
      >
        {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        {copy.details}
      </button>
      {open && (
        <div
          className="mt-2 w-80 max-w-full space-y-3 rounded-xl border border-slate-200/80 bg-white p-3 text-[11px] leading-snug text-slate-600 shadow-sm dark:border-white/[0.08] dark:bg-[#0B1220] dark:text-slate-300"
          data-testid="quality-explainer"
        >
          {loading && <RefreshCw size={12} className="animate-spin" aria-hidden />}
          {error && <p className="text-red-600 dark:text-red-400">{error}</p>}
          {envelope?.recompute_recommended && (
            <div className="space-y-1.5">
              <p className="text-amber-700 dark:text-amber-400">{copy.outdated}</p>
              <button
                type="button"
                onClick={recompute}
                disabled={loading}
                className="inline-flex items-center gap-1 rounded-md bg-[#0076FF] px-2 py-1 text-[10px] font-bold text-white disabled:opacity-60"
              >
                <RefreshCw size={11} aria-hidden />
                {copy["action.recompute"]}
              </button>
            </div>
          )}
          {envelope && !explanation && <p>{copy.notComputed}</p>}
          {explanation &&
            SCORE_ORDER.map((key) => {
              const entry = explanation.scores[key];
              if (!entry) return null;
              const value = entry.value === null || !entry.applicable ? null : entry.value;
              return (
                <section key={key} data-score={key} className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="font-bold text-slate-900 dark:text-white">
                      {copy[`score.${key}` as QualityCopyKey]}
                    </h4>
                    <span
                      className={`rounded-md px-2 py-0.5 font-mono text-[10px] font-bold ${
                        value === null ? NEUTRAL_STYLE : LEVEL_STYLES[entry.level] ?? NEUTRAL_STYLE
                      }`}
                    >
                      {value === null ? copy.notComputed : formatPercent(value, locale)}
                    </span>
                  </div>
                  <p className="text-slate-500 dark:text-slate-400">
                    {copy[`desc.${key}` as QualityCopyKey]}
                  </p>
                  <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400">
                    {entry.affects_headline ? copy.counts : copy.informational}
                  </p>
                  {entry.components.length > 0 && (
                    <ul className="grid grid-cols-2 gap-x-3 gap-y-0.5">
                      {entry.components
                        .filter((component) => component.code !== "completeness")
                        .map((component) => (
                          <li key={component.code} className="flex justify-between gap-2">
                            <span>{copy[`component.${component.code}` as QualityCopyKey] ?? component.code}</span>
                            <span className="font-mono">{formatPercent(component.value, locale)}</span>
                          </li>
                        ))}
                    </ul>
                  )}
                  <ul className="list-disc space-y-0.5 pl-4">
                    {entry.reasons.map((reason, index) => (
                      <li key={`${reason.code}-${index}`}>{reasonText(reason, copy, locale)}</li>
                    ))}
                  </ul>
                </section>
              );
            })}
        </div>
      )}
    </div>
  );
}
