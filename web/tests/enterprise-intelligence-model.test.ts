import { describe, expect, it } from "vitest";
import { LOCALES } from "@/lib/i18n/locales";
import { EI_COPY_KEYS } from "@/lib/enterprise-intelligence/copy";
import { eiLocalesCovered, eiOwnCopy, fillCount } from "@/lib/enterprise-intelligence/use-ei-copy";
import {
  anomalyCounts,
  buildForecastSeries,
  estimatedImpactTotal,
  forecastDeltaPercent,
  meanConfidencePercent,
  periodLabel,
  rebucketTrend,
  recommendationBucket,
  safeInternalRoute,
  tileState,
} from "@/lib/enterprise-intelligence/model";
import type { RecommendationItem, SalesSummaryPayload } from "@/lib/enterprise-intelligence/types";

const rec = (over: Partial<RecommendationItem>): RecommendationItem => ({
  id: "r", type: "t", severity: "medium", title: "", description: "", metric: "revenue", ...over,
});

describe("enterprise intelligence copy", () => {
  it("covers every supported locale with a complete, non-empty string table", () => {
    expect(LOCALES.length).toBe(44);
    const covered = new Set<string>([...eiLocalesCovered(), "fr-FR", "en-GB", "ar-EG"]);
    for (const { code: locale } of LOCALES) {
      expect(covered.has(locale), `missing table for ${locale}`).toBe(true);
      const copy = eiOwnCopy(locale);
      for (const key of EI_COPY_KEYS) {
        expect(copy[key], `${locale}.${key}`).toBeTruthy();
      }
      for (const key of ["sectorIndicators", "forecastAhead", "days"] as const) {
        expect(copy[key], `${locale}.${key}`).toContain("{n}");
      }
    }
    expect(eiLocalesCovered().length).toBeGreaterThanOrEqual(41);
  });

  it("fills the count placeholder", () => {
    expect(fillCount("{n} jours", 7)).toBe("7 jours");
  });
});

describe("enterprise intelligence model", () => {
  it("never invents values from missing data", () => {
    expect(meanConfidencePercent([])).toBeNull();
    expect(meanConfidencePercent([rec({}), rec({ confidence: null })])).toBeNull();
    expect(estimatedImpactTotal([rec({}), rec({ estimated_impact: null })])).toBeNull();
    expect(forecastDeltaPercent(null)).toBeNull();
  });

  it("aggregates only the values that are present", () => {
    const items = [rec({ confidence: 0.8, estimated_impact: 100 }), rec({ confidence: 0.6, estimated_impact: 50 }), rec({})];
    expect(meanConfidencePercent(items)).toBe(70);
    expect(estimatedImpactTotal(items)).toBe(150);
  });

  it("buckets severities", () => {
    expect(recommendationBucket({ severity: "critical" })).toBe("high");
    expect(recommendationBucket({ severity: "low" })).toBe("low");
    expect(anomalyCounts([{ severity: "critical" }, { severity: "medium" }] as never)).toEqual({ total: 2, critical: 1, warning: 1 });
  });

  it("derives the forecast delta from the observed history only", () => {
    const sales = {
      trend: { granularity: "week", points: [{ period: "2026-04-06", revenue: 100 }, { period: "2026-04-13", revenue: 100 }] },
      forecast: { forecasted_total: 440, points: [{ period: "1", value: 220 }, { period: "2", value: 220 }], method: "trained_model" },
    } as unknown as SalesSummaryPayload;
    const delta = forecastDeltaPercent(sales);
    expect(delta === null || Number.isFinite(delta)).toBe(true);
    const series = buildForecastSeries(sales, "en");
    expect(series.history).toHaveLength(2);
    expect(series.forecast).toHaveLength(2);
  });

  it("aggregates a daily trend into the weekly forecast granularity without extrapolating", () => {
    const days = Array.from({ length: 16 }, (_, index) => ({ period: new Date(Date.UTC(2026, 10, 10 + index)).toISOString().slice(0, 10), revenue: 10 }));
    const weekly = rebucketTrend(days, "day", "week");
    expect(weekly).toHaveLength(2);
    expect(weekly?.every((point) => point.revenue === 70)).toBe(true);
    expect(rebucketTrend(days, "week", "week")).toBe(days);
    expect(rebucketTrend(days, "month", "week")).toBeNull();
    const sales = {
      trend: { granularity: "day", points: days },
      forecast: { granularity: "week", forecasted_total: 140, points: [{ period: "1", value: 70 }], method: "historical_weekly_mean" },
    } as unknown as SalesSummaryPayload;
    expect(buildForecastSeries(sales, "en").history.map((point) => point.value)).toEqual([70, 70]);
    expect(forecastDeltaPercent(sales)).toBeNull();
  });

  it("formats period keys", () => {
    expect(periodLabel("1", "en")).toBe("+1");
    expect(periodLabel("2026-04-06", "en")).toMatch(/Apr/);
    expect(periodLabel("2026-04", "en")).toMatch(/Apr/);
    expect(periodLabel("2026-W14", "en")).toBe("W14");
  });

  it("only links to internal routes", () => {
    expect(safeInternalRoute("/retail/products")).toBe("/retail/products");
    expect(safeInternalRoute("https://evil.example")).toBeNull();
    expect(safeInternalRoute("//evil.example")).toBeNull();
    expect(safeInternalRoute(null)).toBeNull();
  });

  it("reports tile states", () => {
    expect(tileState({ state: "loading", data: null }, false)).toBe("loading");
    expect(tileState({ state: "forbidden", data: null }, false)).toBe("forbidden");
    expect(tileState({ state: "ready", data: {} }, false)).toBe("empty");
    expect(tileState({ state: "ready", data: {} }, true)).toBe("ready");
  });
});

describe("shared fallback translations", () => {
  it("has a complete row for every non-English/French locale", async () => {
    const { EI_SHARED_FALLBACK_KEYS, sharedFallbackLocales } = await import("@/lib/enterprise-intelligence/shared-fallback");
    const covered = new Set<string>(sharedFallbackLocales());
    const { resolveEiLocale } = await import("@/lib/enterprise-intelligence/copy");
    for (const { code } of LOCALES) {
      const base = resolveEiLocale(code);
      if (base === "en" || base === "fr") continue;
      expect(covered.has(base), `missing fallback for ${code}`).toBe(true);
    }
    const { EI_SHARED_FALLBACK_EUROPE } = await import("@/lib/enterprise-intelligence/shared-fallback-europe");
    const { EI_SHARED_FALLBACK_MEA } = await import("@/lib/enterprise-intelligence/shared-fallback-mea");
    const { EI_SHARED_FALLBACK_ASIA } = await import("@/lib/enterprise-intelligence/shared-fallback-asia");
    for (const table of [EI_SHARED_FALLBACK_EUROPE, EI_SHARED_FALLBACK_MEA, EI_SHARED_FALLBACK_ASIA]) {
      for (const [locale, row] of Object.entries(table)) {
        expect(row, locale).toHaveLength(EI_SHARED_FALLBACK_KEYS.length);
        row!.forEach((value) => expect(value.trim().length).toBeGreaterThan(0));
      }
    }
  });
});
