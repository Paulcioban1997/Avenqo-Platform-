"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { Activity, AlertTriangle, CheckCircle2, CircleHelp, FileUp, Info, Layers, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { Donut, DualAreaChart, MiniBar, PALETTE, RingGauge, type DonutSlice } from "./charts";
import { locateRegion } from "./geo-centroids";
import { ReliabilityMethod } from "./reliability-method";
import { WorldDotMap, type MapMarker } from "./world-dot-map";
import type { PremiumCopy } from "./premium-copy";
import type { ProductSales, QualityState } from "./use-dashboard-extras";
import type { SignalState, SyncHistoryItem, SystemStatus } from "./workspace-signals";
import type { ContextSource } from "@/lib/session-context";

export interface SplitItem {
  label: string;
  revenue: number;
  orders?: number;
  share: number;
}
export interface TrendPoint {
  period: string;
  revenue: number;
  orders: number;
}

export function PanelCard({
  title,
  icon,
  action,
  children,
  className = "",
  testId,
}: {
  title: string;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  testId?: string;
}) {
  return (
    <section data-testid={testId} className={`pw-card pw-fade-in flex min-h-0 min-w-0 flex-col p-3 ${className}`}>
      <div className="mb-2 flex min-w-0 items-center justify-between gap-2">
        <h2 className="pw-card-title min-w-0">
          {icon && <span className="shrink-0 text-(--pw-accent)">{icon}</span>}
          <span className="truncate">{title}</span>
        </h2>
        {action}
      </div>
      <div className="pw-panel-body flex min-h-0 flex-1 flex-col">{children}</div>
    </section>
  );
}

export function PanelEmpty({ children, icon }: { children: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div role="note" className="flex flex-1 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-(--pw-border) px-3 py-5 text-center text-[12px] leading-relaxed text-(--pw-muted)">
      <span className="text-(--pw-accent)">{icon ?? <Info size={18} aria-hidden="true" />}</span>
      <p className="max-w-[26ch] sm:max-w-none">{children}</p>
    </div>
  );
}

function PanelSkeleton({ className = "h-28" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-xl bg-(--pw-chip) ${className}`} />;
}

export function formatTick(intlLocale: string, label: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(label)) {
    const date = new Date(`${label}T00:00:00Z`);
    if (!Number.isNaN(date.getTime())) return new Intl.DateTimeFormat(intlLocale, { day: "numeric", month: "short", timeZone: "UTC" }).format(date);
  }
  if (/^\d{4}-\d{2}$/.test(label)) {
    const date = new Date(`${label}-01T00:00:00Z`);
    if (!Number.isNaN(date.getTime())) return new Intl.DateTimeFormat(intlLocale, { month: "short", year: "2-digit", timeZone: "UTC" }).format(date);
  }
  return label;
}

const compact = (intlLocale: string, value: number, currency?: string) =>
  new Intl.NumberFormat(intlLocale, { notation: "compact", maximumFractionDigits: 1, ...(currency ? { style: "currency", currency } : {}) }).format(value);

const money = (intlLocale: string, value: number, currency: string) =>
  new Intl.NumberFormat(intlLocale, { style: "currency", currency: currency || "CAD", maximumFractionDigits: 0 }).format(value);

export function TrendPanel({
  copy,
  title,
  points,
  currency,
  intlLocale,
  revenueLabel,
  ordersLabel,
  selectedIdx,
  onSelect,
  loading,
  emptyText,
  renderSelectedAmount,
}: {
  copy: PremiumCopy;
  title: string;
  points: TrendPoint[];
  currency: string;
  intlLocale: string;
  revenueLabel: string;
  ordersLabel: string;
  selectedIdx: number | null;
  onSelect: (index: number | null) => void;
  loading: boolean;
  emptyText: string;
  renderSelectedAmount: (point: TrendPoint) => React.ReactNode;
}) {
  const selected = selectedIdx !== null ? points[selectedIdx] : null;
  return (
    <PanelCard
      title={title}
      testId="trend-panel"
      action={
        <div className="flex items-center gap-3 text-[11px] font-semibold text-(--pw-muted)">
          <span className="inline-flex items-center gap-1"><i className="size-2 rounded-full bg-(--pw-primary)" />{revenueLabel}</span>
          <span className="inline-flex items-center gap-1"><i className="size-2 rounded-full bg-(--pw-violet)" />{ordersLabel}</span>
        </div>
      }
    >
      {loading ? (
        <PanelSkeleton className="h-40" />
      ) : points.length === 0 ? (
        <PanelEmpty icon={<Activity size={18} aria-hidden="true" />}>{emptyText}</PanelEmpty>
      ) : (
        <>
          {points.length >= 2 ? (
            <div className="h-40 min-h-0 flex-1">
              <DualAreaChart
                points={points.map((point) => ({ label: point.period, primary: point.revenue, secondary: point.orders }))}
                primaryLabel={revenueLabel}
                secondaryLabel={ordersLabel}
                formatPrimary={(value) => money(intlLocale, value, currency)}
                formatSecondary={(value) => value.toLocaleString(intlLocale)}
                formatCompactPrimary={(value) => compact(intlLocale, value)}
                formatCompactSecondary={(value) => compact(intlLocale, value)}
                formatTick={(label) => formatTick(intlLocale, label)}
                selected={selectedIdx}
                onSelect={onSelect}
                ariaLabelFor={(point) => `${point.label}. ${revenueLabel} ${money(intlLocale, point.primary, currency)}. ${ordersLabel} ${point.secondary.toLocaleString(intlLocale)}`}
              />
            </div>
          ) : (
            <button
              type="button"
              aria-pressed={selectedIdx === 0}
              aria-label={`${points[0].period}. ${revenueLabel} ${money(intlLocale, points[0].revenue, currency)}. ${ordersLabel} ${points[0].orders.toLocaleString(intlLocale)}`}
              onClick={() => onSelect(selectedIdx === 0 ? null : 0)}
              className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-(--pw-border) bg-(--pw-chip) p-4 text-sm font-bold text-(--pw-text) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
            >
              {points[0].period}
            </button>
          )}
          {selected ? (
            <div role="status" className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-0.5 rounded-lg border border-(--pw-border-soft) bg-(--pw-chip) px-3 py-1.5 text-[12px]">
              <span className="font-semibold text-(--pw-muted)">{selected.period}</span>
              <span className="font-bold tabular-nums text-(--pw-text)">{renderSelectedAmount(selected)}</span>
              <span className="font-semibold tabular-nums text-(--pw-muted)">{selected.orders.toLocaleString(intlLocale)} {copy.chartOrdersAxis}</span>
            </div>
          ) : (
            <p className="mt-1.5 text-[11px] text-(--pw-muted)">{copy.chartHint} {copy.chartCurrencyNote}</p>
          )}
        </>
      )}
    </PanelCard>
  );
}

const SUB_LABEL = (copy: PremiumCopy, key: "coverage" | "completeness" | "freshness" | "quality") =>
  key === "coverage" ? copy.qualityCoverage : key === "completeness" ? copy.qualityCompleteness : key === "freshness" ? copy.qualityFreshness : copy.qualityQuality;

export function QualityPanel({
  copy,
  state,
  sources,
  selectedId,
  onSelect,
  intlLocale,
  locale,
}: {
  copy: PremiumCopy;
  state: QualityState;
  sources: ContextSource[];
  selectedId: string | null;
  onSelect: (datasetId: string) => void;
  intlLocale: string;
  locale: string;
}) {
  const level = state.status === "ready" && state.view.headline !== null
    ? state.view.headline >= 90 ? copy.qualityExcellent : state.view.headline >= 75 ? copy.qualityGood : state.view.headline >= 50 ? copy.qualityFair : copy.qualityPoor
    : "";
  return (
    <PanelCard
      title={copy.qualityTitle}
      testId="quality-panel"
      action={
        state.status === "ready"
          ? <ReliabilityMethod copy={copy} view={state.view} locale={locale} intlLocale={intlLocale} />
          : <Link href="/connections" className="pw-link" aria-label={copy.qualityDetails} title={`${copy.qualityDetails}. ${copy.qualityBasis}`}><CircleHelp size={15} aria-hidden="true" /></Link>
      }
    >
      {state.status === "loading" ? (
        <PanelSkeleton className="h-40" />
      ) : state.status === "no-source" ? (
        <PanelEmpty icon={<ShieldCheck size={18} aria-hidden="true" />}>{copy.qualityNoSource}</PanelEmpty>
      ) : state.status === "not-computed" || state.status === "error" ? (
        <PanelEmpty icon={<ShieldCheck size={18} aria-hidden="true" />}>{copy.qualityNotComputed}</PanelEmpty>
      ) : (
        <div className="flex flex-1 flex-col items-center gap-2">
          <RingGauge
            value={state.view.headline ?? 0}
            label={`${(state.view.headline ?? 0).toLocaleString(intlLocale)}%`}
            sublabel={copy.reliabilityScore}
            size={104}
          />
          <p className="text-center text-[12px] font-bold text-(--pw-positive)">{level}</p>
          <dl className="grid w-full grid-cols-3 gap-x-2 gap-y-1.5 text-center">
            {state.view.scores.filter((score) => score.key !== "quality").map((score) => (
              <div key={score.key} className="min-w-0 rounded-lg bg-(--pw-chip) px-1.5 py-1">
                <dt className="truncate text-[11px] font-semibold text-(--pw-muted)">{SUB_LABEL(copy, score.key)}</dt>
                <dd className="text-[13px] font-extrabold tabular-nums text-(--pw-text)">
                  {score.applicable && score.value !== null ? `${score.value.toLocaleString(intlLocale)}%` : <span className="text-[11px] font-semibold text-(--pw-muted)">{copy.qualityNotApplicable}</span>}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {sources.length > 1 && (
        <label className="mt-2 block text-[11px] text-(--pw-muted)">
          <span className="sr-only">{copy.assistantSource}</span>
          <select
            value={selectedId ?? ""}
            onChange={(event) => onSelect(event.target.value)}
            className="w-full truncate rounded-lg border border-(--pw-border) bg-(--pw-surface) px-2 py-1 text-[12px] text-(--pw-text)"
          >
            {sources.map((source) => <option key={source.dataset_id ?? source.source_id} value={source.dataset_id ?? ""}>{source.display_name}</option>)}
          </select>
        </label>
      )}
    </PanelCard>
  );
}

export function ProductsPanel({
  copy,
  sales,
  intlLocale,
}: {
  copy: PremiumCopy;
  sales: ProductSales;
  intlLocale: string;
}) {
  const [tab, setTab] = useState<"products" | "categories">("products");
  const hasCategories = sales.categories.length > 0;
  const rows = tab === "products" || !hasCategories
    ? sales.products.map((item) => ({ name: item.name, revenue: item.revenue, change: item.changePercent }))
    : sales.categories.map((item) => ({ name: item.name, revenue: item.revenue, change: null as number | null }));
  const max = Math.max(...rows.map((row) => row.revenue), 1);
  return (
    <PanelCard
      title={copy.salesByProduct}
      testId="products-panel"
      action={
        <Link href="/retail?tab=products" className="pw-link">{copy.seeAll}</Link>
      }
    >
      {sales.status === "loading" ? (
        <PanelSkeleton className="h-36" />
      ) : sales.status !== "ready" ? (
        <PanelEmpty icon={<Layers size={18} aria-hidden="true" />}>{copy.productsEmpty}</PanelEmpty>
      ) : (
        <>
          {hasCategories && sales.products.length > 0 && (
            <div className="pw-segment mb-2 self-start" role="group" aria-label={copy.salesByProduct}>
              <button type="button" aria-pressed={tab === "products"} onClick={() => setTab("products")}>{copy.productsTab}</button>
              <button type="button" aria-pressed={tab === "categories"} onClick={() => setTab("categories")}>{copy.salesByCategory}</button>
            </div>
          )}
          <ul className="space-y-2">
            {rows.map((row, index) => (
              <li key={row.name} className="min-w-0">
                <div className="flex items-center justify-between gap-2 text-[12px]">
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="flex size-5 shrink-0 items-center justify-center rounded-md text-[11px] font-bold" style={{ background: `color-mix(in srgb, ${PALETTE[index % PALETTE.length]} 22%, transparent)`, color: PALETTE[index % PALETTE.length] }}>{index + 1}</span>
                    <span className="truncate font-semibold text-(--pw-text)" title={row.name}>{row.name}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-1.5 tabular-nums">
                    <span className="font-bold text-(--pw-text)">{money(intlLocale, row.revenue, sales.currency)}</span>
                    {row.change !== null && (
                      <span className="font-bold" style={{ color: row.change >= 0 ? "var(--pw-positive)" : "var(--pw-negative)" }}>{row.change >= 0 ? "+" : ""}{row.change.toFixed(0)}%</span>
                    )}
                  </span>
                </div>
                <MiniBar percent={(row.revenue / max) * 100} color={PALETTE[index % PALETTE.length]} className="mt-1" />
              </li>
            ))}
          </ul>
        </>
      )}
    </PanelCard>
  );
}

export function DistributionPanel({
  copy,
  items,
  currency,
  intlLocale,
  loading,
}: {
  copy: PremiumCopy;
  items: SplitItem[];
  currency: string;
  intlLocale: string;
  loading: boolean;
}) {
  const slices: DonutSlice[] = useMemo(() => {
    const top = items.slice(0, 5);
    const rest = items.slice(5);
    const result = top.map((item, index) => ({ label: item.label, value: item.revenue, share: item.share, color: PALETTE[index % PALETTE.length] }));
    if (rest.length > 0) {
      result.push({ label: "…", value: rest.reduce((sum, item) => sum + item.revenue, 0), share: rest.reduce((sum, item) => sum + item.share, 0), color: "var(--pw-muted)" });
    }
    return result;
  }, [items]);
  const total = items.reduce((sum, item) => sum + item.revenue, 0);
  return (
    <PanelCard title={copy.salesDistribution} testId="distribution-panel">
      {loading ? (
        <PanelSkeleton className="h-36" />
      ) : items.length === 0 ? (
        <PanelEmpty icon={<Layers size={18} aria-hidden="true" />}>{copy.distributionEmpty}</PanelEmpty>
      ) : (
        <div className="flex flex-1 items-center gap-3">
          <Donut slices={slices} centerTop={compact(intlLocale, total, currency)} centerBottom={copy.totalRevenue} size={112} />
          <ul className="min-w-0 flex-1 space-y-1.5">
            {slices.map((slice) => (
              <li key={slice.label} className="flex items-center justify-between gap-2 text-[12px]">
                <span className="flex min-w-0 items-center gap-1.5">
                  <i className="size-2 shrink-0 rounded-full" style={{ background: slice.color }} />
                  <span className="truncate text-(--pw-text)" title={slice.label}>{slice.label}</span>
                </span>
                <span className="shrink-0 font-semibold tabular-nums text-(--pw-muted)">{slice.share.toFixed(0)}%</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </PanelCard>
  );
}

export function RegionPanel({
  copy,
  items,
  currency,
  intlLocale,
  loading,
}: {
  copy: PremiumCopy;
  items: SplitItem[];
  currency: string;
  intlLocale: string;
  loading: boolean;
}) {
  const { markers, unplaced } = useMemo(() => {
    const placed: MapMarker[] = [];
    let missing = 0;
    for (const item of items) {
      const position = locateRegion(item.label);
      if (!position) {
        missing += 1;
        continue;
      }
      placed.push({ label: item.label, lat: position.lat, lon: position.lon, weight: item.share, caption: `${money(intlLocale, item.revenue, currency)} · ${item.share.toFixed(0)}%` });
    }
    return { markers: placed, unplaced: missing };
  }, [items, currency, intlLocale]);
  return (
    <PanelCard title={copy.salesByRegion} testId="region-panel">
      {loading ? (
        <PanelSkeleton className="h-36" />
      ) : items.length === 0 ? (
        <PanelEmpty icon={<Info size={18} aria-hidden="true" />}>{copy.regionEmpty}</PanelEmpty>
      ) : (
        <div className="flex flex-1 flex-col gap-2">
          <div className="h-28 min-h-0 flex-1">
            <WorldDotMap markers={markers} ariaLabel={copy.salesByRegion} />
          </div>
          <ul className="grid grid-cols-2 gap-x-3 gap-y-1">
            {items.slice(0, 4).map((item, index) => (
              <li key={item.label} className="flex min-w-0 items-center justify-between gap-1.5 text-[12px]">
                <span className="flex min-w-0 items-center gap-1.5">
                  <i className="size-1.5 shrink-0 rounded-full" style={{ background: PALETTE[index % PALETTE.length] }} />
                  <span className="truncate text-(--pw-text)" title={item.label}>{item.label}</span>
                </span>
                <span className="shrink-0 font-semibold tabular-nums text-(--pw-muted)">{item.share.toFixed(0)}%</span>
              </li>
            ))}
          </ul>
          {unplaced > 0 && <p className="text-[11px] text-(--pw-muted)">{copy.regionUnplaced(unplaced)}</p>}
        </div>
      )}
    </PanelCard>
  );
}

export interface ActivityEntry {
  id: string;
  kind: string;
  title: string;
  at: string | null;
}

function relativeTime(intlLocale: string, iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = (date.getTime() - Date.now()) / 1000;
  const rtf = new Intl.RelativeTimeFormat(intlLocale, { numeric: "auto" });
  const abs = Math.abs(diff);
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(diff / 86400), "day");
  return new Intl.DateTimeFormat(intlLocale, { day: "numeric", month: "short", year: "numeric" }).format(date);
}

export function buildActivity(recent: Array<{ kind?: string; title?: string; occurred_at?: string }> | undefined, sync: SyncHistoryItem[] | null): ActivityEntry[] {
  const entries: ActivityEntry[] = [];
  (recent ?? []).forEach((item, index) => {
    if (item?.title) entries.push({ id: `dash-${index}`, kind: item.kind ?? "event", title: item.title, at: item.occurred_at ?? null });
  });
  (sync ?? []).slice(0, 5).forEach((item, index) => {
    if (!item.provider) return;
    entries.push({ id: `sync-${item.id ?? index}`, kind: /fail|error/i.test(item.status ?? "") ? "sync_failed" : "sync", title: `${item.provider}`, at: item.timestamp ?? null });
  });
  return entries
    .sort((a, b) => (b.at ? Date.parse(b.at) : 0) - (a.at ? Date.parse(a.at) : 0))
    .slice(0, 5);
}

export function ActivityPanel({ copy, entries, intlLocale, loading }: { copy: PremiumCopy; entries: ActivityEntry[]; intlLocale: string; loading: boolean }) {
  return (
    <PanelCard title={copy.activityTitle} testId="activity-panel" action={<Link href="/connections" className="pw-link">{copy.seeAll}</Link>}>
      {loading ? (
        <PanelSkeleton className="h-32" />
      ) : entries.length === 0 ? (
        <PanelEmpty icon={<Activity size={18} aria-hidden="true" />}>{copy.activityEmpty}</PanelEmpty>
      ) : (
        <ul className="space-y-2">
          {entries.map((entry) => {
            const failed = entry.kind === "sync_failed";
            const label = entry.kind === "sync" || failed ? copy.activitySync : entry.kind.includes("model") ? copy.activityModel : copy.activityImported;
            return (
              <li key={entry.id} className="flex min-w-0 items-center gap-2.5 text-[12px]">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-lg" style={{ background: failed ? "color-mix(in srgb, var(--pw-negative) 20%, transparent)" : "color-mix(in srgb, var(--pw-primary) 20%, transparent)", color: failed ? "var(--pw-negative)" : "var(--pw-primary)" }}>
                  {failed ? <AlertTriangle size={12} aria-hidden="true" /> : entry.kind === "sync" ? <RefreshCw size={12} aria-hidden="true" /> : <FileUp size={12} aria-hidden="true" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold text-(--pw-text)" title={entry.title}>{entry.title}</span>
                  <span className="block truncate text-[11px] text-(--pw-muted)">{label}</span>
                </span>
                <time className="shrink-0 text-[11px] text-(--pw-muted)" dateTime={entry.at ?? undefined}>{relativeTime(intlLocale, entry.at)}</time>
              </li>
            );
          })}
        </ul>
      )}
    </PanelCard>
  );
}

const STATE_COLOR: Record<SignalState, string> = {
  ok: "var(--pw-status-ok)",
  degraded: "var(--pw-status-degraded)",
  down: "var(--pw-status-down)",
  unknown: "var(--pw-status-unknown)",
};

export function StatusPanel({ copy, status }: { copy: PremiumCopy; status: SystemStatus }) {
  const stateLabel = (state: SignalState) => state === "ok" ? copy.stateOk : state === "degraded" ? copy.stateDegraded : state === "down" ? copy.stateDown : copy.stateUnknown;
  const overall = status.overall === "ok" ? copy.statusAllOk : status.overall === "degraded" ? copy.statusDegraded : status.overall === "down" ? copy.statusDown : copy.statusUnknown;
  return (
    <PanelCard title={copy.statusTitle} testId="status-panel" icon={status.overall === "ok" ? <CheckCircle2 size={14} aria-hidden="true" /> : <Activity size={14} aria-hidden="true" />}>
      <p className="mb-2 flex items-center gap-1.5 text-[12px] font-bold" style={{ color: STATE_COLOR[status.overall] }}>
        <i className="size-2 rounded-full" style={{ background: STATE_COLOR[status.overall], boxShadow: `0 0 8px ${STATE_COLOR[status.overall]}` }} />
        {overall}
      </p>
      <ul className="space-y-1.5">
        {status.rows.map((row) => (
          <li key={row.id} className="flex items-center justify-between gap-2 text-[12px]">
            <span className="text-(--pw-text)">{copy.statusRows[row.id]}</span>
            <span className="inline-flex items-center gap-1.5 font-semibold" style={{ color: STATE_COLOR[row.state] }}>
              <i className="size-1.5 rounded-full" style={{ background: STATE_COLOR[row.state] }} />
              {stateLabel(row.state)}
            </span>
          </li>
        ))}
      </ul>
    </PanelCard>
  );
}

export function IntelligencePanel({ copy, children, footer }: { copy: PremiumCopy; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <PanelCard title={copy.intelligenceTitle} testId="intelligence-panel" icon={<Sparkles size={14} aria-hidden="true" />} action={<Link href="/enterprise-intelligence" className="pw-link">{copy.seeAll}</Link>}>
      {children}
      {footer}
    </PanelCard>
  );
}
