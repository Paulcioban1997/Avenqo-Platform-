"use client";

import { BarChart3, Info, MapPin, Percent } from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import type { DimensionSplit, EnterpriseIntelligenceData } from "@/lib/enterprise-intelligence/types";
import { fillCount, useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import { EiCard, EiEmpty, EiGauge, EiNotice, EiPlate, EiSkeleton } from "./cosmic-primitives";

const MAX_ROWS = 6;

function SplitBars({ split, currency, color }: { split: DimensionSplit; currency: string | undefined; color: string }) {
  const { locale, c } = useEiCopy();
  const items = split.items.slice(0, MAX_ROWS);
  const percent = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  return (
    <ul className="m-0 flex list-none flex-col gap-3 p-0">
      {items.map((item) => {
        const share = Math.min(100, Math.max(0, item.share));
        return (
          <li key={item.label} className="text-xs" data-testid="ei-split-row">
            <div className="mb-1 flex items-baseline justify-between gap-3">
              <span className="min-w-0 font-medium" style={{ overflowWrap: "anywhere" }}>
                {item.label}
              </span>
              <span className="flex-none font-semibold">{percent.format(share)}%</span>
            </div>
            <div style={{ height: 7, borderRadius: 5, background: "color-mix(in srgb, var(--ei-text) 10%, transparent)" }} aria-hidden="true">
              <div style={{ height: "100%", width: `${share}%`, borderRadius: 5, background: color, boxShadow: `0 0 10px ${color}` }} />
            </div>
            <div className="mt-1 flex flex-wrap justify-between gap-x-3 ei-muted">
              {currency ? <DisplayAmount amount={item.revenue} currency={currency} locale={locale} /> : <span>{new Intl.NumberFormat(locale).format(item.revenue)}</span>}
              {item.orders > 0 ? <span>{fillCount(c.ordersCount, new Intl.NumberFormat(locale).format(item.orders))}</span> : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function SplitCard({
  title,
  icon,
  tone,
  color,
  data,
  pick,
  testId,
}: {
  title: string;
  icon: typeof MapPin;
  tone: "teal" | "violet";
  color: string;
  data: EnterpriseIntelligenceData;
  pick: (payload: NonNullable<EnterpriseIntelligenceData["breakdown"]>["data"]) => DimensionSplit | undefined;
  testId: string;
}) {
  const { c, shared } = useEiCopy();
  const resource = data.breakdown;
  const split = resource?.data ? pick(resource.data) : undefined;
  const currency = resource?.data?.currency ?? data.sales.data?.currency;
  return (
    <EiCard
      title={
        <span className="inline-flex items-center gap-2">
          <EiPlate icon={icon} tone={tone} />
          {title}
        </span>
      }
      subtitle={c.breakdownScope}
      data-testid={testId}
    >
      {!resource || resource.state === "loading" ? (
        <EiSkeleton style={{ height: 150 }} />
      ) : resource.state === "forbidden" ? (
        <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />
      ) : resource.state !== "ready" ? (
        <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />
      ) : split && split.available ? (
        <SplitBars split={split} currency={currency} color={color} />
      ) : (
        <EiEmpty compactSize title={c.breakdownEmpty} />
      )}
    </EiCard>
  );
}

function ConversionCard({ data }: { data: EnterpriseIntelligenceData }) {
  const { locale, c, shared } = useEiCopy();
  const resource = data.breakdown;
  const conversion = resource?.data?.conversion;
  const available = conversion?.available === true && typeof conversion.value === "number";
  const label = conversion?.type === "sessions" ? c.conversionSessions : c.conversionRepeat;
  return (
    <EiCard
      title={
        <span className="inline-flex items-center gap-2">
          <EiPlate icon={Percent} tone="amber" />
          {c.conversionTitle}
        </span>
      }
      data-testid="ei-conversion-card"
    >
      {!resource || resource.state === "loading" ? (
        <EiSkeleton style={{ height: 130 }} />
      ) : resource.state === "forbidden" ? (
        <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />
      ) : resource.state !== "ready" ? (
        <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />
      ) : available ? (
        <div className="flex flex-wrap items-center gap-4">
          <EiGauge percent={conversion.value ?? null} label={label} size={120} />
          <div className="min-w-0 flex-1 basis-32">
            <div className="text-2xl font-extrabold">{new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(conversion.value ?? 0)}%</div>
            <div className="text-xs ei-muted">{label}</div>
          </div>
        </div>
      ) : (
        <EiEmpty compactSize title={c.conversionEmpty} />
      )}
    </EiCard>
  );
}

/** Revenue by region / category and conversion, strictly from the tenant's own imported data. */
export function BreakdownSection({ data }: { data: EnterpriseIntelligenceData }) {
  const { c } = useEiCopy();
  return (
    <div className="ei-grid-triple" data-testid="ei-breakdown">
      <SplitCard title={c.regionsTitle} icon={MapPin} tone="teal" color="var(--ei-accent)" data={data} pick={(payload) => payload?.regional_split} testId="ei-regions-card" />
      <SplitCard title={c.categoriesTitle} icon={BarChart3} tone="violet" color="var(--ei-violet, var(--ei-primary))" data={data} pick={(payload) => payload?.category_split} testId="ei-categories-card" />
      <ConversionCard data={data} />
    </div>
  );
}

function ChangeRow({ label, value }: { label: string; value: number | null | undefined }) {
  const { locale } = useEiCopy();
  return (
    <li className="ei-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
      <span className="text-xs ei-muted">{label}</span>
      {typeof value === "number" ? (
        <span className={`text-sm font-bold ${value >= 0 ? "ei-delta-up" : "ei-delta-down"}`}>
          {value > 0 ? "+" : ""}
          {new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(value)}%
        </span>
      ) : (
        <span className="text-sm font-bold">—</span>
      )}
    </li>
  );
}

/**
 * No external sector benchmark source exists in the platform, so none is displayed. The only comparison offered is the
 * tenant's own current period against its previous period, taken from the real sales summary.
 */
export function BenchmarkCard({ data }: { data: EnterpriseIntelligenceData }) {
  const { locale, c } = useEiCopy();
  const summary = data.sales.data?.summary;
  const hasComparison = typeof summary?.revenue_change_percent === "number" || typeof summary?.orders_change_percent === "number";
  return (
    <EiCard
      title={
        <span className="inline-flex items-center gap-2">
          <EiPlate icon={Info} tone="blue" />
          {officialSpaceLabel(locale, "comparative")}
        </span>
      }
      data-testid="ei-benchmark-card"
    >
      <p className="m-0 flex items-start gap-2 text-xs ei-muted" style={{ lineHeight: 1.5 }} data-testid="ei-benchmark-note">
        {c.benchmarkNote}
      </p>
      {hasComparison ? (
        <div className="mt-3" data-testid="ei-self-compare">
          <div className="mb-1.5 text-xs font-semibold">{c.benchmarkSelfCompare}</div>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            <ChangeRow label={c.revenueLabel} value={summary?.revenue_change_percent} />
            <ChangeRow label={c.ordersLabel} value={summary?.orders_change_percent} />
          </ul>
        </div>
      ) : null}
    </EiCard>
  );
}
