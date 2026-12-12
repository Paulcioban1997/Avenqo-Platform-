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

/** Observed history (most recent first N) and projected points, exactly as returned by the sales API. */
export function buildForecastSeries(
  sales: SalesSummaryPayload | null,
  locale: string,
  maxHistory = 30,
): { history: SeriesPoint[]; forecast: SeriesPoint[] } {
  if (!sales) return { history: [], forecast: [] };
  const forecastPoints = sales.forecast?.points ?? [];
  const history = (sales.trend?.points ?? [])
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
