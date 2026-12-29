"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useSession } from "@/lib/session-context";
import { HORIZON_PERIOD } from "./model";
import type {
  EnterpriseIntelligenceData,
  ForecastHorizon,
  InventoryPayload,
  LivePayload,
  RecommendationsPayload,
  BreakdownPayload,
  DimensionSplit,
  Resource,
  SalesSummaryPayload,
  SectorProfilePayload,
} from "./types";

const loading = <T,>(): Resource<T> => ({ state: "loading", data: null });

async function load<T>(url: string, normalize: (raw: unknown) => T): Promise<Resource<T>> {
  try {
    const response = await apiFetch(url);
    return { state: "ready", data: normalize(await response.json()) };
  } catch (error) {
    if (error instanceof ApiRequestError) {
      if (error.category === "session_expired") throw error;
      if (error.category === "unauthorized" || error.category === "subscription_error") return { state: "forbidden", data: null };
      return { state: "unavailable", data: null };
    }
    return { state: "error", data: null };
  }
}

const object = (raw: unknown): Record<string, unknown> => (raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {});
const list = <T,>(raw: unknown): T[] => (Array.isArray(raw) ? (raw as T[]) : []);

/**
 * Loads every Enterprise Intelligence signal through the authenticated tenant API.
 * No company identifier is ever sent: the server resolves the tenant from the session, and a change of
 * company or user discards everything that was loaded for the previous one.
 */
const split = (raw: unknown): DimensionSplit => {
  const body = object(raw);
  const items = list<Record<string, unknown>>(body.items)
    .filter((item) => typeof item.label === "string" && typeof item.revenue === "number")
    .map((item) => ({ label: item.label as string, revenue: item.revenue as number, orders: typeof item.orders === "number" ? item.orders : 0, share: typeof item.share === "number" ? item.share : 0 }));
  return { available: body.available === true && items.length > 0, reason: typeof body.reason === "string" ? body.reason : null, items };
};

export function normalizeBreakdown(raw: unknown): BreakdownPayload {
  const body = object(raw);
  const conversion = object(body.conversion);
  const company = object(body.company);
  const resolvedCurrency =
    typeof body.currency === "string" && body.currency.trim()
      ? body.currency
      : typeof company.currency === "string"
        ? company.currency
        : undefined;
  return {
    currency: resolvedCurrency,
    regional_split: split(body.regional_split),
    category_split: split(body.category_split),
    conversion: {
      available: conversion.available === true && typeof conversion.value === "number",
      reason: typeof conversion.reason === "string" ? conversion.reason : null,
      value: typeof conversion.value === "number" ? conversion.value : null,
      type: typeof conversion.type === "string" ? conversion.type : null,
    },
  };
}

export function useEnterpriseIntelligenceData(horizon: ForecastHorizon = "30d", options: { includeBreakdown?: boolean } = {}): EnterpriseIntelligenceData {
  const includeBreakdown = options.includeBreakdown === true;
  const { identity } = useSession();
  const hasIdentity = Boolean(identity);
  const scope = `${identity?.company.id ?? ""}:${identity?.user.id ?? ""}`;
  const [state, setState] = useState<Omit<EnterpriseIntelligenceData, "reload" | "refreshing">>({
    sales: loading(), inventory: loading(), recommendations: loading(), sector: loading(), live: loading(),
    ...(includeBreakdown ? { breakdown: loading<BreakdownPayload>() } : {}),
  });
  const [refreshing, setRefreshing] = useState(false);
  const revision = useRef(0);
  const loadedScope = useRef(scope);

  const run = useCallback(async () => {
    const current = ++revision.current;
    setRefreshing(true);
    const period = HORIZON_PERIOD[horizon];
    try {
      const [sales, inventory, recommendations, sector, live, breakdown] = await Promise.all([
        load<SalesSummaryPayload>(`/api/v1/sales/summary?period=${period}`, (raw) => raw as SalesSummaryPayload),
        load<InventoryPayload>("/api/v1/retail/inventory?limit=500", (raw) => {
          const body = object(raw);
          return { anomalies: list(body.anomalies), anomaly_state: typeof body.anomaly_state === "string" ? body.anomaly_state : undefined, anomaly_sample_size: typeof body.anomaly_sample_size === "number" ? body.anomaly_sample_size : undefined };
        }),
        load<RecommendationsPayload>("/api/v1/recommendations", (raw) => {
          const body = object(raw);
          return { currency: typeof body.currency === "string" ? body.currency : undefined, recommendation_state: typeof body.recommendation_state === "string" ? body.recommendation_state : undefined, recommendations: list(body.recommendations) };
        }),
        load<SectorProfilePayload>("/api/v1/company/sector-profile", (raw) => {
          const body = object(raw);
          return { ...(body as unknown as SectorProfilePayload), secondary: list(body.secondary), suggestions: list(body.suggestions), recommended_modules: list(body.recommended_modules), suggested_kpis: list(body.suggested_kpis) };
        }),
        load<LivePayload>("/api/v1/live/dashboard", (raw) => {
          const body = object(raw);
          return { live_status: typeof body.live_status === "string" ? body.live_status : undefined, is_live: body.is_live === true, currency: typeof body.currency === "string" ? body.currency : undefined, kpis: list(body.kpis), triggered_alerts: list(body.triggered_alerts) };
        }),
        includeBreakdown ? load<BreakdownPayload>("/api/v1/dashboard?period=all", normalizeBreakdown) : Promise.resolve(undefined),
      ]);
      if (current !== revision.current) return;
      setState({ sales, inventory, recommendations, sector, live, ...(breakdown ? { breakdown } : {}) });
    } catch {
      if (current !== revision.current) return;
      const failed = <T,>(): Resource<T> => ({ state: "error", data: null });
      setState({ sales: failed(), inventory: failed(), recommendations: failed(), sector: failed(), live: failed(), ...(includeBreakdown ? { breakdown: failed<BreakdownPayload>() } : {}) });
    } finally {
      if (current === revision.current) setRefreshing(false);
    }
  }, [horizon, includeBreakdown]);

  useEffect(() => {
    if (!hasIdentity) return;
    let disposed = false;
    const token = revision;
    queueMicrotask(() => {
      if (disposed) return;
      if (loadedScope.current !== scope) {
        loadedScope.current = scope;
        setState({ sales: loading(), inventory: loading(), recommendations: loading(), sector: loading(), live: loading(), ...(includeBreakdown ? { breakdown: loading<BreakdownPayload>() } : {}) });
      }
      void run();
    });
    const changed = () => { void run(); };
    window.addEventListener("avenqo:sources-changed", changed);
    return () => {
      disposed = true;
      token.current++;
      window.removeEventListener("avenqo:sources-changed", changed);
    };
    // `scope` restarts loading for another company or user so nothing leaks across tenants.
  }, [hasIdentity, includeBreakdown, run, scope]);

  const reload = useCallback(() => { void run(); }, [run]);
  return { ...state, reload, refreshing };
}
