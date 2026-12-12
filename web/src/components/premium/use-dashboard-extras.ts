"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api-request";
import { useSession, type ContextSource } from "@/lib/session-context";
import { normalizeScore, type QualityEnvelope, type QualityScoreEntry } from "@/components/connections/data-quality-explainer";

export type QualityScoreKey = "coverage" | "completeness" | "freshness" | "quality";

export interface QualityView {
  headline: number | null;
  scores: Array<{ key: QualityScoreKey; value: number | null; applicable: boolean }>;
  /** Server-side explanation kept as returned so the methodology can be shown without recomputing anything. */
  method: {
    engineVersion: string | null;
    historical: boolean;
    recomputeRecommended: boolean;
    entries: Array<{ key: QualityScoreKey; entry: QualityScoreEntry | null }>;
  };
}

export type QualityState =
  | { status: "loading" }
  | { status: "no-source" }
  | { status: "not-computed" }
  | { status: "error" }
  | { status: "ready"; view: QualityView };

/** Dataset-backed sources the signed-in company has selected. Never reads another tenant's sources. */
export function useQualitySources(): ContextSource[] {
  const { sourceContext } = useSession();
  return useMemo(() => {
    if (!sourceContext || sourceContext.state !== "READY") return [];
    const selected = sourceContext.source_type === "all"
      ? sourceContext.sources.filter((source) => source.enabled)
      : sourceContext.sources.filter((source) => source.source_type === sourceContext.source_type && source.source_id === sourceContext.source_id);
    return selected.filter((source) => Boolean(source.dataset_id));
  }, [sourceContext]);
}

export function useDatasetQuality(datasetId: string | null, hasAnySource: boolean, revision: unknown): QualityState {
  const key = `${datasetId ?? ""}:${String(revision)}`;
  const [loaded, setLoaded] = useState<{ key: string; state: QualityState } | null>(null);
  useEffect(() => {
    if (!datasetId) return undefined;
    let cancelled = false;
    const finish = (state: QualityState) => {
      if (!cancelled) setLoaded({ key, state });
    };
    void (async () => {
      try {
        const response = await apiFetch(`/api/v1/datasets/${encodeURIComponent(datasetId)}/quality`);
        if (!response.ok) {
          finish({ status: response.status === 404 ? "not-computed" : "error" });
          return;
        }
        const envelope = (await response.json()) as QualityEnvelope;
        const explanation = envelope.explanation;
        const headline = normalizeScore(explanation?.headline ?? envelope.stored_score);
        if (!explanation || headline === null) {
          finish({ status: "not-computed" });
          return;
        }
        const keys = ["coverage", "completeness", "freshness", "quality"] as const;
        finish({
          status: "ready",
          view: {
            headline,
            scores: keys.map((scoreKey) => {
              const entry = explanation.scores?.[scoreKey];
              const applicable = Boolean(entry?.applicable) && entry?.value !== null && entry?.value !== undefined;
              return { key: scoreKey, value: applicable ? normalizeScore(entry.value) : null, applicable };
            }),
            method: {
              engineVersion: typeof explanation.engine_version === "string" ? explanation.engine_version : null,
              historical: Boolean(explanation.historical),
              recomputeRecommended: Boolean(envelope.recompute_recommended),
              entries: (["quality", "completeness", "coverage", "freshness"] as const).map((scoreKey) => ({ key: scoreKey, entry: explanation.scores?.[scoreKey] ?? null })),
            },
          },
        });
      } catch {
        finish({ status: "error" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [datasetId, key]);
  if (!datasetId) return hasAnySource ? { status: "not-computed" } : { status: "no-source" };
  return loaded && loaded.key === key ? loaded.state : { status: "loading" };
}

export interface ProductRow {
  name: string;
  revenue: number;
  changePercent: number | null;
}
export interface CategoryRow {
  name: string;
  revenue: number;
  share: number | null;
}
export interface ProductSales {
  status: "loading" | "ready" | "empty" | "error";
  currency: string;
  products: ProductRow[];
  categories: CategoryRow[];
}

/** Top products and categories for the selected source (server resolves the company and source from the session). */
export function useProductSales(revision: unknown, enabled: boolean): ProductSales {
  const key = String(revision);
  const [loaded, setLoaded] = useState<{ key: string; sales: ProductSales } | null>(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    const finish = (sales: ProductSales) => {
      if (!cancelled) setLoaded({ key, sales });
    };
    const failed: ProductSales = { status: "error", currency: "CAD", products: [], categories: [] };
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/products/summary?page_size=5&sort_by=revenue&sort_direction=desc");
        if (!response.ok) {
          finish(failed);
          return;
        }
        const body = await response.json();
        const products: ProductRow[] = (Array.isArray(body.items) ? body.items : [])
          .filter((item: { name?: string | null; revenue?: number | null }) => item.name && typeof item.revenue === "number" && item.revenue > 0)
          .map((item: { name: string; revenue: number; change_percent?: number | null }) => ({
            name: item.name,
            revenue: item.revenue,
            changePercent: typeof item.change_percent === "number" ? item.change_percent : null,
          }));
        const categories: CategoryRow[] = (Array.isArray(body.categories) ? body.categories : [])
          .filter((item: { category?: string | null; revenue?: number | null }) => item.category && typeof item.revenue === "number" && item.revenue > 0)
          .map((item: { category: string; revenue: number; revenue_share?: number | null }) => ({ name: item.category, revenue: item.revenue, share: typeof item.revenue_share === "number" ? item.revenue_share : null }));
        finish({
          status: body.available === false || (products.length === 0 && categories.length === 0) ? "empty" : "ready",
          currency: typeof body.currency === "string" ? body.currency : "CAD",
          products,
          categories,
        });
      } catch {
        finish(failed);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, key]);
  if (!enabled) return { status: "empty", currency: "CAD", products: [], categories: [] };
  return loaded && loaded.key === key ? loaded.sales : { status: "loading", currency: "CAD", products: [], categories: [] };
}
