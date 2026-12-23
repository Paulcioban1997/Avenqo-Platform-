"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api-request";

/**
 * Typed client for the PMC metrics API (`/api/v1/platform/metrics/*`, contract v1):
 * MRR/ARR history, measured availability, probe-derived incidents and aggregate stats.
 * Every payload is validated. Anything the API does not state explicitly is left out, so
 * the UI shows "not evaluated" instead of a zero or a reassuring 100 %. Money stays in
 * integer minor units, one series per currency, never converted.
 */

export const PMC_METRICS_BASE = "/api/v1/platform/metrics";

export type MetricsView = "commercial" | "test" | "consolidated";

export interface MrrMovement {
  month: string;
  currency: string;
  openingMinor: number;
  newMinor: number;
  reactivationMinor: number;
  expansionMinor: number;
  contractionMinor: number;
  churnMinor: number;
  closingMinor: number;
  arrMinor: number;
  activeSubscriptions: number;
  isPartial: boolean;
}

export interface MrrCurrent {
  currency: string;
  mrrMinor: number;
  arrMinor: number;
  activeSubscriptions: number;
}

export interface MrrViewData {
  status: "stored" | "zero" | "unavailable";
  countsAsRevenue: boolean;
  currencies: string[];
  series: MrrMovement[];
  current: MrrCurrent[];
}

export interface MrrHistory {
  months: string[];
  views: { commercial: MrrViewData | null; test: MrrViewData | null };
}

export interface AvailabilityDay {
  date: string;
  probes: number;
  uptimePercent: number | null;
}

export interface AvailabilityGap {
  from: string;
  to: string;
  durationSeconds: number;
}

export interface AvailabilityComponent {
  key: string;
  labelFr: string;
  labelEn: string;
  measured: boolean;
  current: { status: "ok" | "degraded" | "down"; latencyMs: number | null; stale: boolean } | null;
  probes: number;
  uptimePercent: number | null;
  /** Probes the schedule should have produced in the observed span; null when the API does not say. */
  expectedProbes: number | null;
  /** Share of the observed span actually covered by probes: gaps are not uptime. */
  coveragePercent: number | null;
  gaps: AvailabilityGap[];
  gapThresholdSeconds: number | null;
  daily: AvailabilityDay[];
}

export interface Availability {
  evaluated: boolean;
  windowDays: number;
  probeIntervalSeconds: number | null;
  generatedAt: string;
  components: AvailabilityComponent[];
}

export interface Incident {
  id: string;
  component: string;
  severity: "minor" | "major";
  startedAt: string;
  resolvedAt: string | null;
  durationSeconds: number | null;
  ongoing: boolean;
}

export interface Incidents {
  openCount: number;
  total: number;
  incidents: Incident[];
}

export interface AiCreditMonth {
  period: string;
  creditsUsed: number;
  companiesWithBalance: number;
}

export interface MetricsStats {
  view: MetricsView;
  status: "stored" | "unavailable";
  aiHistory: AiCreditMonth[];
}

export type MetricState<T> =
  | { state: "loading" }
  | { state: "unavailable" }
  | { state: "ready"; data: T };

export interface PmcMetrics {
  mrr: MetricState<MrrHistory>;
  availability: MetricState<Availability>;
  incidents: MetricState<Incidents>;
  stats: MetricState<MetricsStats>;
}

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function int(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function scoped(payload: unknown): Record<string, unknown> | null {
  return isRecord(payload) && payload.scope === "platform_metadata_only" ? payload : null;
}

function parseMrrView(raw: unknown): MrrViewData | null {
  if (!isRecord(raw)) return null;
  const status = raw.status === "stored" || raw.status === "zero" || raw.status === "unavailable" ? raw.status : null;
  if (!status) return null;
  const series: MrrMovement[] = [];
  for (const entry of Array.isArray(raw.series) ? raw.series : []) {
    if (!isRecord(entry) || typeof entry.month !== "string" || !MONTH.test(entry.month) || typeof entry.currency !== "string") continue;
    if (!int(entry.closing_mrr_minor) || !int(entry.opening_mrr_minor)) continue;
    series.push({
      month: entry.month,
      currency: entry.currency,
      openingMinor: entry.opening_mrr_minor,
      newMinor: int(entry.new_mrr_minor) ? entry.new_mrr_minor : 0,
      reactivationMinor: int(entry.reactivation_mrr_minor) ? entry.reactivation_mrr_minor : 0,
      expansionMinor: int(entry.expansion_mrr_minor) ? entry.expansion_mrr_minor : 0,
      contractionMinor: int(entry.contraction_mrr_minor) ? entry.contraction_mrr_minor : 0,
      churnMinor: int(entry.churn_mrr_minor) ? entry.churn_mrr_minor : 0,
      closingMinor: entry.closing_mrr_minor,
      arrMinor: int(entry.arr_minor) ? entry.arr_minor : entry.closing_mrr_minor * 12,
      activeSubscriptions: int(entry.active_subscriptions) ? entry.active_subscriptions : 0,
      isPartial: entry.is_partial === true,
    });
  }
  series.sort((a, b) => a.month.localeCompare(b.month) || a.currency.localeCompare(b.currency));
  const current: MrrCurrent[] = [];
  for (const entry of Array.isArray(raw.current) ? raw.current : []) {
    if (!isRecord(entry) || typeof entry.currency !== "string" || !int(entry.mrr_minor)) continue;
    current.push({
      currency: entry.currency,
      mrrMinor: entry.mrr_minor,
      arrMinor: int(entry.arr_minor) ? entry.arr_minor : entry.mrr_minor * 12,
      activeSubscriptions: int(entry.active_subscriptions) ? entry.active_subscriptions : 0,
    });
  }
  const currencies = Array.isArray(raw.currencies) ? raw.currencies.filter((code): code is string => typeof code === "string") : [];
  return { status, countsAsRevenue: raw.counts_as_commercial_revenue === true, currencies, series, current };
}

export function parseMrrHistory(payload: unknown): MrrHistory | null {
  const root = scoped(payload);
  if (!root || !Array.isArray(root.months) || !isRecord(root.views)) return null;
  const months = root.months.filter((month): month is string => typeof month === "string" && MONTH.test(month));
  return {
    months,
    views: { commercial: parseMrrView(root.views.commercial), test: parseMrrView(root.views.test) },
  };
}

function parseDaily(raw: unknown): AvailabilityDay[] {
  const days: AvailabilityDay[] = [];
  for (const entry of Array.isArray(raw) ? raw : []) {
    if (!isRecord(entry) || typeof entry.date !== "string" || !DAY.test(entry.date) || !int(entry.probes) || entry.probes <= 0) continue;
    days.push({
      date: entry.date,
      probes: entry.probes,
      uptimePercent: int(entry.uptime_percent) ? Math.max(0, Math.min(100, entry.uptime_percent)) : null,
    });
  }
  return days.sort((a, b) => a.date.localeCompare(b.date));
}

function parseGaps(raw: unknown): AvailabilityGap[] {
  const gaps: AvailabilityGap[] = [];
  for (const entry of Array.isArray(raw) ? raw : []) {
    if (!isRecord(entry) || typeof entry.from !== "string" || typeof entry.to !== "string") continue;
    if (Number.isNaN(Date.parse(entry.from)) || Number.isNaN(Date.parse(entry.to)) || !int(entry.duration_seconds) || entry.duration_seconds <= 0) continue;
    gaps.push({ from: entry.from, to: entry.to, durationSeconds: entry.duration_seconds });
  }
  return gaps.sort((a, b) => b.durationSeconds - a.durationSeconds);
}

function probeStatus(value: unknown): "ok" | "degraded" | "down" | null {
  return value === "ok" || value === "degraded" || value === "down" ? value : null;
}

export function parseAvailability(payload: unknown): Availability | null {
  const root = scoped(payload);
  if (!root || !Array.isArray(root.components) || !isRecord(root.window)) return null;
  const components: AvailabilityComponent[] = [];
  for (const entry of root.components) {
    if (!isRecord(entry) || typeof entry.key !== "string") continue;
    const measured = entry.status === "measured";
    const windowStats = isRecord(entry.window) ? entry.window : null;
    const raw = isRecord(entry.current) ? entry.current : null;
    const status = probeStatus(raw?.status);
    const current = raw && status
      ? { status, latencyMs: int(raw.latency_ms) ? raw.latency_ms : null, stale: raw.stale === true }
      : null;
    components.push({
      key: entry.key,
      labelFr: typeof entry.label_fr === "string" ? entry.label_fr : entry.key,
      labelEn: typeof entry.label_en === "string" ? entry.label_en : entry.key,
      measured,
      current: measured ? current : null,
      probes: measured && windowStats && int(windowStats.probes) ? windowStats.probes : 0,
      uptimePercent: measured && windowStats && int(windowStats.uptime_percent) ? Math.max(0, Math.min(100, windowStats.uptime_percent)) : null,
      expectedProbes: measured && windowStats && int(windowStats.expected_probes) && windowStats.expected_probes > 0 ? windowStats.expected_probes : null,
      coveragePercent: measured && windowStats && int(windowStats.coverage_percent) ? Math.max(0, Math.min(100, windowStats.coverage_percent)) : null,
      gaps: measured && windowStats ? parseGaps(windowStats.gaps) : [],
      gapThresholdSeconds: measured && windowStats && int(windowStats.gap_threshold_seconds) ? windowStats.gap_threshold_seconds : null,
      daily: measured ? parseDaily(entry.daily) : [],
    });
  }
  return {
    evaluated: root.evaluated === true,
    windowDays: int(root.window.days) ? root.window.days : 30,
    probeIntervalSeconds: int(root.probe_interval_seconds) && root.probe_interval_seconds > 0 ? root.probe_interval_seconds : null,
    generatedAt: typeof root.generated_at === "string" ? root.generated_at : new Date().toISOString(),
    components,
  };
}

export function parseIncidents(payload: unknown): Incidents | null {
  const root = scoped(payload);
  if (!root || !Array.isArray(root.incidents)) return null;
  const incidents: Incident[] = [];
  for (const entry of root.incidents) {
    if (!isRecord(entry) || typeof entry.id !== "string" || typeof entry.component !== "string") continue;
    if (typeof entry.started_at !== "string" || Number.isNaN(Date.parse(entry.started_at))) continue;
    const resolved = typeof entry.resolved_at === "string" && !Number.isNaN(Date.parse(entry.resolved_at)) ? entry.resolved_at : null;
    incidents.push({
      id: entry.id,
      component: entry.component,
      severity: entry.severity === "major" ? "major" : "minor",
      startedAt: entry.started_at,
      resolvedAt: resolved,
      durationSeconds: int(entry.duration_seconds) ? entry.duration_seconds : null,
      ongoing: entry.ongoing === true || resolved === null,
    });
  }
  incidents.sort((a, b) => b.startedAt.localeCompare(a.startedAt));
  return {
    openCount: int(root.open_count) ? root.open_count : incidents.filter((incident) => incident.ongoing).length,
    total: int(root.total) ? root.total : incidents.length,
    incidents,
  };
}

export function parseStats(payload: unknown): MetricsStats | null {
  const root = scoped(payload);
  if (!root || (root.view !== "commercial" && root.view !== "test" && root.view !== "consolidated")) return null;
  const credits = isRecord(root.ai_credits) ? root.ai_credits : null;
  const aiHistory: AiCreditMonth[] = [];
  for (const entry of Array.isArray(credits?.history) ? credits.history : []) {
    if (!isRecord(entry) || typeof entry.period !== "string" || !MONTH.test(entry.period) || !int(entry.credits_used)) continue;
    aiHistory.push({
      period: entry.period,
      creditsUsed: entry.credits_used,
      companiesWithBalance: int(entry.companies_with_balance) ? entry.companies_with_balance : 0,
    });
  }
  aiHistory.sort((a, b) => a.period.localeCompare(b.period));
  return { view: root.view, status: root.status === "stored" ? "stored" : "unavailable", aiHistory };
}

function useMetric<T>(url: string, parse: (payload: unknown) => T | null, enabled: boolean): MetricState<T> {
  const [result, setResult] = useState<{ url: string; state: MetricState<T> }>({ url: "", state: { state: "loading" } });
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    (async () => {
      let next: MetricState<T> = { state: "unavailable" };
      try {
        const response = await apiFetch(url, { signal: controller.signal });
        const data = parse(await response.json());
        if (data) next = { state: "ready", data };
      } catch {
        next = { state: "unavailable" };
      }
      if (!controller.signal.aborted) setResult({ url, state: next });
    })();
    return () => controller.abort();
    // `parse` is a stable module-level function.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, enabled]);
  return result.url === url ? result.state : { state: "loading" };
}

export function usePmcMetrics(view: MetricsView, enabled = true): PmcMetrics {
  return {
    mrr: useMetric(`${PMC_METRICS_BASE}/mrr-history?months=12`, parseMrrHistory, enabled),
    availability: useMetric(`${PMC_METRICS_BASE}/availability?days=30`, parseAvailability, enabled),
    incidents: useMetric(`${PMC_METRICS_BASE}/incidents?days=90&status=all&limit=100`, parseIncidents, enabled),
    stats: useMetric(`${PMC_METRICS_BASE}/stats?view=${view}`, parseStats, enabled),
  };
}

export function mrrViewFor(history: MrrHistory | null, scope: "commercial" | "test"): MrrViewData | null {
  return history ? history.views[scope] : null;
}

/** MRR movements of one currency, never mixed with another currency. */
export function mrrSeriesFor(view: MrrViewData | null, currency: string, windowSize: number): MrrMovement[] {
  if (!view) return [];
  return view.series.filter((point) => point.currency === currency).slice(-Math.max(1, windowSize));
}

export function mrrCurrenciesOf(view: MrrViewData | null): string[] {
  if (!view) return [];
  return [...new Set([...view.currencies, ...view.series.map((point) => point.currency)])];
}

/** Below this coverage the uptime figure only describes part of the period and is flagged as partial. */
export const LOW_COVERAGE_PERCENT = 95;

export interface AvailabilitySummary {
  windowDays: number;
  /** Worst measured component: the platform is only as available as its weakest probe. */
  percent: number | null;
  /** Lowest probe coverage among measured components; null when the API does not report it. */
  coveragePercent: number | null;
  partial: boolean;
}

export function availabilitySummary(state: MetricState<Availability>): AvailabilitySummary | null {
  if (state.state !== "ready" || !state.data.evaluated) return null;
  const measured = state.data.components.filter((component) => component.measured && component.uptimePercent !== null);
  if (measured.length === 0) return { windowDays: state.data.windowDays, percent: null, coveragePercent: null, partial: false };
  const coverages = measured.map((component) => component.coveragePercent).filter((value): value is number => value !== null);
  const coveragePercent = coverages.length > 0 ? Math.min(...coverages) : null;
  return {
    windowDays: state.data.windowDays,
    percent: Math.min(...measured.map((component) => component.uptimePercent as number)),
    coveragePercent,
    partial: coveragePercent !== null && coveragePercent < LOW_COVERAGE_PERCENT,
  };
}
