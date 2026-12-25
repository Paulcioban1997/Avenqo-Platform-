"use client";

import Link from "next/link";
import { TrendingUp } from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import { buildForecastSeries, forecastDeltaPercent } from "@/lib/enterprise-intelligence/model";
import type { EnterpriseIntelligenceData, ForecastHorizon } from "@/lib/enterprise-intelligence/types";
import { fillCount, useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import { formatMoney } from "@/lib/money";
import { EiCard, EiChip, EiEmpty, EiForecastChart, EiNotice, EiSegmented, EiSkeleton } from "./cosmic-primitives";

const HORIZONS: ForecastHorizon[] = ["7d", "30d", "90d"];

export function ForecastSection({
  data,
  horizon,
  onHorizon,
  full,
}: {
  data: EnterpriseIntelligenceData;
  horizon: ForecastHorizon;
  onHorizon: (horizon: ForecastHorizon) => void;
  full: boolean;
}) {
  const { locale, c, shared } = useEiCopy();
  const resource = data.sales;
  const sales = resource.data;
  const forecast = sales?.forecast ?? null;
  const currency = sales?.currency ?? "CAD";
  const { history, forecast: projected } = buildForecastSeries(sales, locale, full ? 60 : 30);
  const delta = forecastDeltaPercent(sales);
  const money = (value: number) => formatMoney(value, currency, locale, 0);
  const days = (value: ForecastHorizon) => fillCount(c.days, value === "7d" ? 7 : value === "30d" ? 30 : 90);
  const methodLabel =
    forecast?.method === "trained_model"
      ? shared.forecastMethodModel
      : forecast?.method === "historical_weekly_mean"
        ? shared.forecastMethodHistorical
        : null;

  const switcher = (
    <EiSegmented
      variant="toggle"
      ariaLabel={shared.forecasts}
      items={HORIZONS.map((id) => ({ id, label: days(id) }))}
      value={horizon}
      onChange={onHorizon}
    />
  );

  const lastHistoryLabel = history.length ? history[history.length - 1]?.label ?? "" : "";
  const lastHistoryYearMatch = lastHistoryLabel.match(/\b(19|20)\d{2}\b/);
  const lastHistoryYear = lastHistoryYearMatch ? Number(lastHistoryYearMatch[0]) : null;
  const currentYear = new Date().getFullYear();
  const isHistoricalLag = Boolean(
    (forecast?.historical_context && forecast.historical_context.length > 0)
    || (lastHistoryYear !== null && currentYear - lastHistoryYear >= 1),
  );

  let body: React.ReactNode;
  if (resource.state === "loading") {
    body = <EiSkeleton style={{ height: full ? 300 : 240 }} />;
  } else if (resource.state === "forbidden") {
    body = <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />;
  } else if (resource.state === "error" || resource.state === "unavailable") {
    body = <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />;
  } else if (!forecast && history.length < 2) {
    body = (
      <EiEmpty
        title={shared.forecastUnavailable}
        body={shared.forecastNeedHistory}
        action={
          <Link href="/documents-storage" className="ei-link no-underline">
            {c.connectData}
          </Link>
        }
      />
    );
  } else {
    body = (
      <div className="flex flex-col gap-3">
        {isHistoricalLag ? (
          <div
            data-testid="ei-forecast-historical-notice"
            className="rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200"
          >
            {locale.startsWith("fr")
              ? `Projection basée sur la période historique réelle des données${lastHistoryYear ? ` (jusqu'en ${lastHistoryYear})` : ""}. Elle ne représente pas une prévision en temps réel de ${currentYear}.`
              : `Projection anchored to the dataset's actual historical period${lastHistoryYear ? ` (through ${lastHistoryYear})` : ""}. It does not represent a live ${currentYear} forecast.`}
          </div>
        ) : null}
        {forecast ? (
          <div className="flex flex-wrap items-end gap-x-8 gap-y-3" data-testid="ei-forecast-totals">
            <div>
              <div className="text-xs ei-muted">{c.projectedRevenue}</div>
              <div className="ei-big">
                <DisplayAmount amount={forecast.forecasted_total} currency={currency} locale={locale} />
              </div>
            </div>
            {forecast.forecasted_orders != null ? (
              <div>
                <div className="text-xs ei-muted">{c.projectedOrders}</div>
                <div className="ei-big">{Math.round(forecast.forecasted_orders).toLocaleString(locale)}</div>
              </div>
            ) : null}
            {delta !== null ? (
              <EiChip tone={delta >= 0 ? "green" : "rose"}>
                {delta > 0 ? "+" : ""}
                {new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(delta)}%
              </EiChip>
            ) : null}
            {methodLabel ? <EiChip tone="blue">{methodLabel}</EiChip> : null}
          </div>
        ) : (
          <EiEmpty compactSize title={shared.forecastUnavailable} body={shared.forecastNeedHistory} />
        )}
        <EiForecastChart
          history={history}
          forecast={projected}
          locale={locale}
          formatValue={money}
          ariaLabel={`${c.forecastChartTitle}: ${c.observedSeries} / ${c.forecastSeries}`}
          labels={{ observed: c.observedSeries, forecast: c.forecastSeries, interval: c.interval }}
          height={full ? 320 : 240}
        />
        {forecast?.historical_context ? (
          <p className="m-0 rounded-xl border px-3 py-2 text-xs ei-muted" style={{ borderColor: "var(--ei-line-soft)" }}>
            {forecast.historical_context}
          </p>
        ) : null}
        {full && projected.length ? (
          <div className="overflow-x-auto">
            <table className="ei-table" data-testid="ei-forecast-table">
              <thead>
                <tr>
                  <th>{c.period}</th>
                  <th className="num">{c.forecastSeries}</th>
                  <th className="num">{c.lowerBound}</th>
                  <th className="num">{c.upperBound}</th>
                  {projected.some((_, index) => forecast?.points[index]?.orders_volume != null) ? <th className="num">{c.projectedOrders}</th> : null}
                </tr>
              </thead>
              <tbody>
                {projected.map((point, index) => (
                  <tr key={`${point.label}-${index}`}>
                    <td>{point.label}</td>
                    <td className="num">{money(point.value)}</td>
                    <td className="num">{point.lower != null ? money(point.lower) : "—"}</td>
                    <td className="num">{point.upper != null ? money(point.upper) : "—"}</td>
                    {forecast?.points.some((item) => item.orders_volume != null) ? (
                      <td className="num">{forecast.points[index]?.orders_volume != null ? Math.round(forecast.points[index].orders_volume as number).toLocaleString(locale) : "—"}</td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <EiCard
      data-testid="ei-forecast-card"
      title={
        <span className="inline-flex items-center gap-2">
          <TrendingUp className="h-4 w-4" style={{ color: "var(--ei-accent)" }} aria-hidden="true" />
          {full ? officialSpaceLabel(locale, "predictive") : c.forecastChartTitle}
        </span>
      }
      action={switcher}
    >
      {body}
    </EiCard>
  );
}
