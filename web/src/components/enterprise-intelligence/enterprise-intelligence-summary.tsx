"use client";

import Link from "next/link";
import { AlertTriangle, ArrowRight, Compass, Lightbulb, Lock, TrendingUp } from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import {
  anomalyCounts,
  estimatedImpactTotal,
  forecastDeltaPercent,
  recommendationBucket,
  sectorName,
  tileState,
  type TileState,
} from "@/lib/enterprise-intelligence/model";
import type { EnterpriseIntelligenceData } from "@/lib/enterprise-intelligence/types";
import { fillCount, useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { useEnterpriseIntelligenceData } from "@/lib/enterprise-intelligence/use-enterprise-intelligence-data";
import { officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import { useLocale } from "@/lib/i18n/locale-context";
import { EiCard, EiPlate, EiRoot, EiSkeleton, EiSpark, type EiTone } from "./cosmic-primitives";

export const ENTERPRISE_INTELLIGENCE_PATH = "/enterprise-intelligence";

interface TileProps {
  href: string;
  tone: EiTone;
  icon: typeof Compass;
  title: string;
  state: TileState;
  value?: React.ReactNode;
  valueTone?: "up" | "down";
  textual?: boolean;
  spark?: number[];
  caption?: React.ReactNode;
  forbiddenText: string;
  errorText: string;
  emptyText: string;
}

function Tile({ href, tone, icon, title, state, value, valueTone, textual, spark, caption, forbiddenText, errorText, emptyText }: TileProps) {
  const body =
    state === "loading" ? (
      <div className="mt-3 flex flex-col gap-2" aria-hidden="true">
        <EiSkeleton style={{ height: 22, width: "55%" }} />
        <EiSkeleton style={{ height: 12, width: "80%" }} />
      </div>
    ) : state === "forbidden" ? (
      <p className="m-0 mt-3 flex items-start gap-1.5 text-xs ei-muted">
        <Lock className="mt-0.5 h-3.5 w-3.5 flex-none" aria-hidden="true" />
        {forbiddenText}
      </p>
    ) : state === "error" ? (
      <p className="m-0 mt-3 text-xs ei-muted">{errorText}</p>
    ) : state === "empty" ? (
      <p className="m-0 mt-3 text-xs ei-muted" style={{ lineHeight: 1.45 }}>
        {emptyText}
      </p>
    ) : (
      <>
        <div data-text={textual || undefined} className={`ei-big mt-2 ${valueTone === "up" ? "ei-delta-up" : valueTone === "down" ? "ei-delta-down" : ""}`}>{value}</div>
        {caption ? <div className="mt-1 text-xs ei-muted">{caption}</div> : null}
        {spark && spark.length > 1 ? (
          <div className="mt-2" data-testid="ei-tile-spark">
            <EiSpark values={spark} color="var(--ei-green)" height={26} />
          </div>
        ) : null}
      </>
    );
  return (
    <Link href={href} className="ei-card block no-underline" data-interactive="true" data-testid={`ei-tile-${href.split("=")[1] ?? "overview"}`} style={{ color: "inherit", padding: "0.85rem 0.85rem" }}>
      <div className="flex items-center gap-2.5">
        <EiPlate icon={icon} tone={tone} />
        <span className="min-w-0 text-[0.8rem] font-bold leading-tight" style={{ overflowWrap: "break-word", hyphens: "auto" }}>
          {title}
        </span>
      </div>
      {body}
    </Link>
  );
}

/** The four tiles; shared by the summary block and the module overview so both read the same model. */
export function EiSummaryTiles({ data, base = ENTERPRISE_INTELLIGENCE_PATH }: { data: EnterpriseIntelligenceData; base?: string }) {
  const { locale, c, shared } = useEiCopy();
  const sector = data.sector.data;
  const forecast = data.sales.data?.forecast ?? null;
  const delta = forecastDeltaPercent(data.sales.data);
  const anomalies = data.inventory.data?.anomalies ?? [];
  const anomalyTotals = anomalyCounts(anomalies);
  const recommendations = data.recommendations.data?.recommendations ?? [];
  const impact = estimatedImpactTotal(recommendations);
  const highPriority = recommendations.filter((item) => recommendationBucket(item) === "high").length;
  const currency = data.sales.data?.currency ?? data.recommendations.data?.currency ?? "CAD";
  const common = { forbiddenText: c.forbidden, errorText: c.unavailable };
  const percent = (value: number) => `${value > 0 ? "+" : ""}${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(value)}%`;

  const anomalyEmpty = data.inventory.data?.anomaly_state === "insufficient_data" ? shared.insufficient : shared.noAnomalies;

  return (
    <div className="ei-grid-tiles">
      <Tile
        {...common}
        href={`${base}?tab=sector`}
        tone="blue"
        icon={Compass}
        title={c.tabSector}
        textual
        state={tileState(data.sector, Boolean(sector?.primary))}
        value={sector ? sectorName(sector.primary, locale) : null}
        caption={sector ? (sector.needs_confirmation ? c.sectorToConfirm : fillCount(c.sectorIndicators, sector.suggested_kpis.length)) : null}
        emptyText={shared.insufficient}
      />
      <Tile
        {...common}
        href={`${base}?tab=forecasts`}
        tone="teal"
        icon={TrendingUp}
        title={shared.forecasts}
        state={tileState(data.sales, Boolean(forecast?.points?.length))}
        value={
          delta !== null ? (
            percent(delta)
          ) : forecast ? (
            <DisplayAmount amount={forecast.forecasted_total} currency={currency} locale={locale} />
          ) : null
        }
        spark={[...(data.sales.data?.trend?.points ?? []).slice(-12).map((point) => point.revenue), ...(forecast?.points ?? []).map((point) => point.value)]}
        valueTone={delta === null ? undefined : delta >= 0 ? "up" : "down"}
        caption={forecast ? `${fillCount(c.forecastAhead, forecast.points.length)}${delta !== null ? "" : ` · ${c.projectedRevenue}`}` : null}
        emptyText={shared.forecastUnavailable}
      />
      <Tile
        {...common}
        href={`${base}?tab=anomalies`}
        tone="amber"
        icon={AlertTriangle}
        title={shared.anomalies}
        state={tileState(data.inventory, anomalies.length > 0)}
        value={`${anomalyTotals.total} ${c.unitAlerts}`}
        caption={anomalyTotals.critical > 0 ? `${anomalyTotals.critical} ${shared.severityCritical} · ${c.toReview}` : c.toReview}
        emptyText={anomalyEmpty}
      />
      <Tile
        {...common}
        href={`${base}?tab=recommendations`}
        tone="violet"
        icon={Lightbulb}
        title={shared.recommendations}
        state={tileState(data.recommendations, recommendations.length > 0)}
        value={`${recommendations.length} ${c.unitActions}`}
        caption={
          impact !== null ? (
            <span className="inline-flex flex-wrap gap-x-1">
              {shared.businessImpact}: <DisplayAmount amount={impact} currency={currency} locale={locale} />
            </span>
          ) : (
            `${highPriority} ${c.priorityHigh}`
          )
        }
        emptyText={shared.recommendationsEmpty}
      />
    </div>
  );
}

/**
 * Reusable Enterprise Intelligence summary block for the dashboard / app shell.
 * Self-contained: it loads its own tenant-scoped data (session resolved server-side, no company id sent) unless
 * the caller passes `data` it already holds.
 */
export function EnterpriseIntelligenceSummary({ data, className = "", href = ENTERPRISE_INTELLIGENCE_PATH }: { data?: EnterpriseIntelligenceData; className?: string; href?: string }) {
  if (data) return <SummaryBody data={data} className={className} href={href} />;
  return <SelfFetchingSummary className={className} href={href} />;
}

function SelfFetchingSummary({ className, href }: { className: string; href: string }) {
  const data = useEnterpriseIntelligenceData("30d");
  return <SummaryBody data={data} className={className} href={href} />;
}

function SummaryBody({ data, className, href }: { data: EnterpriseIntelligenceData; className: string; href: string }) {
  const { c } = useEiCopy();
  const { locale } = useLocale();
  return (
    <EiRoot className={className} data-testid="ei-summary">
      <EiCard
        title={officialSpaceLabel(locale, "enterprise")}
        action={
          <Link href={href} className="ei-link no-underline">
            {c.viewFull}
            <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
          </Link>
        }
      >
        <EiSummaryTiles data={data} base={href} />
      </EiCard>
    </EiRoot>
  );
}
