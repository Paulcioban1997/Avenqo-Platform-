import { companySectorLabel } from "@/lib/sectors/company-sectors";
import type {
  InventoryAnomaly,
  RecommendationItem,
  Resource,
  SalesSummaryPayload,
  SectorEntry,
  SectorProfilePayload,
} from "./types";

const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

/** A figure is only ever shown when the API returned it; `null` means "not measured". */
export function mean(values: number[]): number | null {
  const usable = values.filter(finite);
  return usable.length ? usable.reduce((sum, value) => sum + value, 0) / usable.length : null;
}

export const HORIZON_PERIOD = { "7d": "last_7_days", "30d": "last_30_days", "90d": "last_90_days" } as const;

/**
 * Relative change between the mean projected period and the mean of the most recent observed periods.
 * Only computed when both series use the same granularity; otherwise the comparison would be meaningless.
 */
export function forecastDeltaPercent(sales: SalesSummaryPayload | null): number | null {
  const forecast = sales?.forecast;
  const trend = sales?.trend;
  if (!forecast?.points?.length || !trend?.points?.length) return null;
  if (trend.granularity !== forecast.granularity) return null;
  const recent = mean(trend.points.slice(-Math.min(4, trend.points.length)).map((point) => point.revenue));
  const projected = mean(forecast.points.map((point) => point.value));
  if (recent === null || projected === null || recent <= 0) return null;
  return ((projected - recent) / recent) * 100;
}

export type AnomalyBucket = "critical" | "warning";

export function anomalyBucket(anomaly: Pick<InventoryAnomaly, "severity">): AnomalyBucket {
  const severity = (anomaly.severity || "").toLowerCase();
  return severity === "critical" || severity === "high" ? "critical" : "warning";
}

export function anomalyCounts(anomalies: InventoryAnomaly[]): { total: number; critical: number; warning: number } {
  const critical = anomalies.filter((anomaly) => anomalyBucket(anomaly) === "critical").length;
  return { total: anomalies.length, critical, warning: anomalies.length - critical };
}

export type RecommendationBucket = "high" | "medium" | "low";

export function recommendationBucket(item: Pick<RecommendationItem, "severity">): RecommendationBucket {
  const severity = (item.severity || "").toLowerCase();
  if (severity === "critical" || severity === "high") return "high";
  if (severity === "medium" || severity === "warning") return "medium";
  return "low";
}

/** Sum of the estimated impacts the engine actually produced; `null` when none was produced. */
export function estimatedImpactTotal(items: RecommendationItem[]): number | null {
  const impacts = items.map((item) => item.estimated_impact).filter((value): value is number => finite(value) && value > 0);
  return impacts.length ? impacts.reduce((sum, value) => sum + value, 0) : null;
}

/** Mean engine confidence in percent, `null` when no recommendation carries a confidence. */
export function meanConfidencePercent(items: RecommendationItem[]): number | null {
  const confidences = items.map((item) => item.confidence).filter(finite);
  const value = mean(confidences);
  return value === null ? null : Math.round(Math.min(1, Math.max(0, value)) * 100);
}

export function sectorName(entry: SectorEntry | null | undefined, locale: string): string {
  if (!entry) return "";
  if (entry.custom_name) return entry.custom_name;
  const localized = companySectorLabel(entry.code, locale);
  if (localized && localized !== entry.code) return localized;
  if (entry.label) return entry.label;
  return (locale.startsWith("fr") ? entry.label_fr : entry.label_en) || entry.code;
}

export function declaredSectors(profile: SectorProfilePayload | null): SectorEntry[] {
  return profile ? [profile.primary, ...profile.secondary] : [];
}

export type TileState = "ready" | "empty" | "forbidden" | "error" | "loading";

export function tileState<T>(resource: Resource<T>, hasContent: boolean): TileState {
  if (resource.state === "loading") return "loading";
  if (resource.state === "forbidden") return "forbidden";
  if (resource.state === "error" || resource.state === "unavailable") return "error";
  return hasContent ? "ready" : "empty";
}

/** Only in-app, same-origin routes returned by the API are ever turned into links. */
export function safeInternalRoute(route: string | null | undefined): string | null {
  if (!route || !route.startsWith("/") || route.startsWith("//") || route.includes("\\")) return null;
  return route;
}

export interface SeriesPoint {
  label: string;
  value: number;
  lower?: number | null;
  upper?: number | null;
}

/** Short display label for a period key (ISO date, ISO week or free text); falls back to the raw key. */
export function periodLabel(period: string, locale: string): string {
  if (/^\d{4}-\d{2}-\d{2}/.test(period)) {
    const date = new Date(`${period.slice(0, 10)}T12:00:00Z`);
    if (!Number.isNaN(date.getTime())) {
      try {
        return new Intl.DateTimeFormat(locale, { month: "short", day: "numeric", timeZone: "UTC" }).format(date);
      } catch {
        return period.slice(5, 10);
      }
    }
  }
  const month = /^(\d{4})-(\d{2})$/.exec(period);
  if (month) {
    try {
      return new Intl.DateTimeFormat(locale, { month: "short", year: "2-digit", timeZone: "UTC" }).format(new Date(Date.UTC(Number(month[1]), Number(month[2]) - 1, 15)));
    } catch {
      return period;
    }
  }
  if (/^\d+$/.test(period)) return `+${period}`;
  const week = /^\d{4}-W?(\d{1,2})$/.exec(period);
  if (week) return `W${week[1]}`;
  return period;
}

const DAY_MS = 86_400_000;

function utcDay(period: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(period);
  if (!match) return null;
  return Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) / DAY_MS;
}

function isoFromDay(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

/**
 * Re-aggregates the observed daily trend into the forecast granularity so both series share one scale.
 * Only sums of real observed points are produced; an incomplete oldest bucket is dropped rather than extrapolated.
 * Returns null when the pair of granularities is not supported (the chart then shows the projection alone).
 */
export function rebucketTrend(
  points: Array<{ period: string; revenue: number }>,
  from: string,
  to: string,
): Array<{ period: string; revenue: number }> | null {
  if (from === to) return points;
  if (from !== "day") return null;
  const dated = points
    .map((point) => ({ day: utcDay(point.period), revenue: point.revenue }))
    .filter((point): point is { day: number; revenue: number } => point.day !== null && finite(point.revenue));
  if (!dated.length) return [];
  if (to === "week") {
    const last = Math.max(...dated.map((point) => point.day));
    const first = Math.min(...dated.map((point) => point.day));
    const buckets = new Map<number, number>();
    for (const point of dated) {
      const index = Math.floor((last - point.day) / 7);
      buckets.set(index, (buckets.get(index) ?? 0) + point.revenue);
    }
    const oldestComplete = Math.floor((last - first + 1) / 7) - 1;
    return [...buckets.entries()]
      .filter(([index]) => index <= oldestComplete)
      .sort((a, b) => b[0] - a[0])
      .map(([index, revenue]) => ({ period: isoFromDay(last - index * 7), revenue }));
  }
  if (to === "month") {
    const months = new Map<string, number>();
    for (const point of dated) {
      const key = isoFromDay(point.day).slice(0, 7);
      months.set(key, (months.get(key) ?? 0) + point.revenue);
    }
    const keys = [...months.keys()].sort();
    return keys.length > 2 ? keys.slice(1, -1).map((key) => ({ period: key, revenue: months.get(key) ?? 0 })) : keys.map((key) => ({ period: key, revenue: months.get(key) ?? 0 }));
  }
  return null;
}

/** Observed history (most recent first N) and projected points, exactly as returned by the sales API. */
export function buildForecastSeries(
  sales: SalesSummaryPayload | null,
  locale: string,
  maxHistory = 30,
): { history: SeriesPoint[]; forecast: SeriesPoint[] } {
  if (!sales) return { history: [], forecast: [] };
  const forecastPoints = sales.forecast?.points ?? [];
  const trendPoints = sales.trend?.points ?? [];
  const aligned =
    sales.forecast?.granularity && sales.trend?.granularity && forecastPoints.length
      ? rebucketTrend(trendPoints, sales.trend.granularity, sales.forecast.granularity) ?? []
      : trendPoints;
  const history = aligned
    .filter((point) => finite(point.revenue))
    .slice(-maxHistory)
    .map((point) => ({ label: periodLabel(point.period, locale), value: point.revenue }));
  const forecast = forecastPoints
    .filter((point) => finite(point.value))
    .map((point) => ({
      label: periodLabel(point.period, locale),
      value: point.value,
      lower: finite(point.lower_bound) ? point.lower_bound : null,
      upper: finite(point.upper_bound) ? point.upper_bound : null,
    }));
  return { history, forecast };
}
