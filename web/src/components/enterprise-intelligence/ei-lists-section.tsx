"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, ArrowRight, Lightbulb } from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import { anomalyBucket, recommendationBucket, safeInternalRoute, type AnomalyBucket, type RecommendationBucket } from "@/lib/enterprise-intelligence/model";
import type { EnterpriseIntelligenceData, InventoryAnomaly, RecommendationItem } from "@/lib/enterprise-intelligence/types";
import { useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { EiCard, EiChip, EiEmpty, EiNotice, EiSkeleton } from "./cosmic-primitives";

function ListSkeleton({ rows }: { rows: number }) {
  return (
    <div className="flex flex-col gap-2" aria-hidden="true">
      {Array.from({ length: rows }, (_, index) => (
        <EiSkeleton key={index} style={{ height: 64 }} />
      ))}
    </div>
  );
}

function FilterChips<T extends string>({ items, value, onChange, label }: { items: { id: T; label: string; count: number }[]; value: T; onChange: (id: T) => void; label: string }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={label}>
      {items.map((item) => (
        <button key={item.id} type="button" className="ei-chip" aria-pressed={value === item.id} onClick={() => onChange(item.id)}>
          {item.label}
          <span>{item.count}</span>
        </button>
      ))}
    </div>
  );
}

export function AnomaliesSection({ data, full, limit }: { data: EnterpriseIntelligenceData; full: boolean; limit?: number }) {
  const { locale, c, shared, text } = useEiCopy();
  const [filter, setFilter] = useState<"all" | AnomalyBucket>("all");
  const resource = data.inventory;
  const all = resource.data?.anomalies ?? [];
  const currency = data.sales.data?.currency ?? data.recommendations.data?.currency ?? "";
  const critical = all.filter((item) => anomalyBucket(item) === "critical").length;
  const visibleAll = filter === "all" ? all : all.filter((item) => anomalyBucket(item) === filter);
  const rows = typeof limit === "number" ? visibleAll.slice(0, limit) : visibleAll;
  const number = (value: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(value);
  const metricValue = (value: number | null | undefined, metric?: string) => {
    if (value == null || !Number.isFinite(value)) return "—";
    if (metric === "product_revenue" && currency) return <DisplayAmount amount={value} currency={currency} locale={locale} />;
    return `${number(value)}${metric === "inventory_stock_quantity" ? ` ${shared.unit}` : ""}`;
  };

  let body: React.ReactNode;
  if (resource.state === "loading") body = <ListSkeleton rows={full ? 3 : 2} />;
  else if (resource.state === "forbidden") body = <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />;
  else if (resource.state !== "ready") body = <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />;
  else if (all.length === 0) {
    const insufficient = resource.data?.anomaly_state === "insufficient_data";
    body = (
      <EiEmpty
        icon={AlertTriangle}
        title={insufficient ? shared.insufficient : shared.noAnomalies}
        action={
          insufficient ? (
            <Link href="/data" className="ei-link no-underline">
              {c.connectData}
            </Link>
          ) : undefined
        }
      />
    );
  } else {
    body = (
      <div className="flex flex-col gap-2.5">
        {full ? (
          <FilterChips
            label={shared.anomalies}
            value={filter}
            onChange={setFilter}
            items={[
              { id: "all", label: c.filterAll, count: all.length },
              { id: "critical", label: shared.severityCritical, count: critical },
              { id: "warning", label: c.moderate, count: all.length - critical },
            ]}
          />
        ) : null}
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0" data-testid="ei-anomaly-list">
          {rows.map((item: InventoryAnomaly) => {
            const bucket = anomalyBucket(item);
            const source = text.sourceLabel(item.source);
            return (
              <li key={item.id} className="ei-row" data-tone={bucket === "critical" ? "rose" : "amber"}>
                <span className="ei-plate" data-tone={bucket === "critical" ? "rose" : "amber"} style={{ width: 34, height: 34, borderRadius: 10 }} aria-hidden="true">
                  <AlertTriangle className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="text-sm font-bold" style={{ overflowWrap: "anywhere" }}>
                      {item.product}
                    </span>
                    {item.sku ? <span className="font-mono text-[10px] ei-muted">({item.sku})</span> : null}
                    <EiChip tone={bucket === "critical" ? "rose" : "amber"}>{bucket === "critical" ? shared.severityCritical : c.moderate}</EiChip>
                  </div>
                  <p className="m-0 mt-1 text-xs ei-muted">{text.anomalyExplanation(item)}</p>
                  {source ? <p className="m-0 mt-0.5 text-[10px] ei-muted">{source}</p> : null}
                  {full ? (
                    <dl className="m-0 mt-2 grid gap-x-6 gap-y-1 text-xs" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(9rem, max-content))" }}>
                      <div>
                        <dt className="ei-muted">{shared.observed}</dt>
                        <dd className="m-0 font-semibold">{metricValue(item.observed_value, item.metric)}</dd>
                      </div>
                      <div>
                        <dt className="ei-muted">{shared.expectedRange}</dt>
                        <dd className="m-0 font-semibold">
                          {metricValue(item.expected_range.lower, item.metric)}
                          {item.expected_range.upper == null ? "+" : <> – {metricValue(item.expected_range.upper, item.metric)}</>}
                        </dd>
                      </div>
                      <div>
                        <dt className="ei-muted">{shared.difference}</dt>
                        <dd className="m-0 font-semibold">{metricValue(item.delta, item.metric)}</dd>
                      </div>
                    </dl>
                  ) : null}
                </div>
                {full ? (
                  <Link href="/retail/products" className="ei-btn no-underline" style={{ flex: "none" }}>
                    {shared.products}
                  </Link>
                ) : null}
              </li>
            );
          })}
        </ul>
      </div>
    );
  }

  return (
    <EiCard
      data-testid="ei-anomalies-card"
      tone={critical > 0 ? "alert" : undefined}
      title={shared.anomalies}
      action={
        !full && all.length > 0 ? (
          <Link href="/enterprise-intelligence?tab=anomalies" className="ei-link no-underline">
            {c.viewFull}
            <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
          </Link>
        ) : undefined
      }
    >
      {body}
    </EiCard>
  );
}

function evidenceText(item: RecommendationItem, locale: string, currency: string, shared: { evidence: string }) {
  const current = item.evidence?.current;
  if (typeof current !== "number" || !Number.isFinite(current)) return null;
  const revenue = item.metric === "revenue" || item.metric === "product_revenue";
  const base =
    revenue && currency
      ? new Intl.NumberFormat(locale, { style: "currency", currency, maximumFractionDigits: 0 }).format(current)
      : item.metric === "revenue_share"
        ? `${new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(current)}%`
        : new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(current);
  const change = item.evidence?.change_percent;
  const changeText = typeof change === "number" && Number.isFinite(change) ? ` · ${new Intl.NumberFormat(locale, { maximumFractionDigits: 1, signDisplay: "exceptZero" }).format(change)}%` : "";
  return `${shared.evidence}: ${base}${changeText}`;
}

export function RecommendationsSection({ data, full, limit }: { data: EnterpriseIntelligenceData; full: boolean; limit?: number }) {
  const { locale, c, shared, text } = useEiCopy();
  const [filter, setFilter] = useState<"all" | RecommendationBucket>("all");
  const resource = data.recommendations;
  const all = resource.data?.recommendations ?? [];
  const currency = resource.data?.currency ?? data.sales.data?.currency ?? "";
  const counts = { high: 0, medium: 0, low: 0 };
  all.forEach((item) => {
    counts[recommendationBucket(item)] += 1;
  });
  const visible = filter === "all" ? all : all.filter((item) => recommendationBucket(item) === filter);
  const rows = typeof limit === "number" ? visible.slice(0, limit) : visible;
  const bucketLabel = { high: c.priorityHigh, medium: c.priorityMedium, low: c.priorityLow } as const;

  let body: React.ReactNode;
  if (resource.state === "loading") body = <ListSkeleton rows={full ? 3 : 2} />;
  else if (resource.state === "forbidden") body = <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />;
  else if (resource.state !== "ready") body = <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />;
  else if (all.length === 0) {
    const needOrders = resource.data?.recommendation_state === "INSUFFICIENT_DATA";
    body = (
      <EiEmpty
        icon={Lightbulb}
        title={needOrders ? shared.recommendationsNeedOrders : shared.recommendationsEmpty}
        body={needOrders ? undefined : shared.recommendationsUnavailable}
        action={
          <Link href="/data" className="ei-link no-underline">
            {c.connectData}
          </Link>
        }
      />
    );
  } else {
    body = (
      <div className="flex flex-col gap-2.5">
        {full ? (
          <FilterChips
            label={shared.recommendations}
            value={filter}
            onChange={setFilter}
            items={[
              { id: "all", label: c.filterAll, count: all.length },
              { id: "high", label: bucketLabel.high, count: counts.high },
              { id: "medium", label: bucketLabel.medium, count: counts.medium },
              { id: "low", label: bucketLabel.low, count: counts.low },
            ]}
          />
        ) : null}
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0" data-testid="ei-recommendation-list">
          {rows.map((item) => {
            const bucket = recommendationBucket(item);
            const route = safeInternalRoute(item.action_route);
            const source = text.sourceLabel(item.source);
            const evidence = evidenceText(item, locale, currency, shared);
            return (
              <li key={item.id} className="ei-row" data-tone={bucket === "high" ? "amber" : undefined}>
                <span className="ei-plate" data-tone={bucket === "high" ? "amber" : "violet"} style={{ width: 34, height: 34, borderRadius: 10 }} aria-hidden="true">
                  <Lightbulb className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="text-sm font-bold" style={{ overflowWrap: "anywhere" }}>
                      {text.recommendationTitle(item)}
                    </span>
                    <EiChip tone={bucket === "high" ? "amber" : bucket === "medium" ? "blue" : undefined}>{bucketLabel[bucket]}</EiChip>
                  </div>
                  {full ? <p className="m-0 mt-1 text-xs ei-muted">{text.recommendationDescription(item)}</p> : null}
                  {evidence ? <p className="m-0 mt-1 text-xs font-medium">{evidence}</p> : null}
                  {full && source ? <p className="m-0 mt-0.5 text-[10px] ei-muted">{source}</p> : null}
                  {full && (typeof item.confidence === "number" || (typeof item.estimated_impact === "number" && item.estimated_impact > 0)) ? (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {typeof item.confidence === "number" ? (
                        <EiChip tone="blue">
                          {c.confidence}: {Math.round(Math.min(1, Math.max(0, item.confidence)) * 100)}%
                        </EiChip>
                      ) : null}
                      {typeof item.estimated_impact === "number" && item.estimated_impact > 0 && currency ? (
                        <EiChip tone="green">
                          {shared.businessImpact}: <DisplayAmount amount={item.estimated_impact} currency={currency} locale={locale} />
                        </EiChip>
                      ) : null}
                    </div>
                  ) : null}
                  {full && route ? (
                    <Link href={route} className="ei-btn no-underline mt-2.5" style={{ width: "fit-content" }}>
                      {text.routeLabel(route)}
                      <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
                    </Link>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    );
  }

  return (
    <EiCard
      data-testid="ei-recommendations-card"
      title={shared.recommendations}
      action={
        !full && all.length > 0 ? (
          <Link href="/enterprise-intelligence?tab=recommendations" className="ei-link no-underline">
            {c.viewFull}
            <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
          </Link>
        ) : undefined
      }
    >
      {body}
    </EiCard>
  );
}
