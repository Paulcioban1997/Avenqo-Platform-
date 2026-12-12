"use client";

import React, { useMemo } from "react";
import { Sparkles } from "lucide-react";
import type { LiveBiCopy } from "@/lib/i18n/live-bi-copy";
import type { LiveOpsCopy } from "@/lib/i18n/live-ops-copy";
import { liveEventLabel } from "@/lib/i18n/live-labels";
import { liveSectorChartSpec } from "@/lib/sectors/live-sector-charts";
import { LiveDonut, LiveDualAxisSeries, LiveHourlyHistogram } from "@/components/dashboard/live-charts";

const HOURLY_PATTERN = [1, 2, 4, 7, 9, 6, 5, 8, 11, 9, 6, 3];
const DAILY_PATTERN = [8, 11, 9, 14, 17, 13, 10];

/**
 * Deterministic sample workspace. It is generated locally, never read from or written to the API,
 * and replaces (never merges with) the company's real analytics while demo mode is on.
 */
export function LiveDemoWorkspace({
  copy,
  ops,
  locale,
  sectorCode,
}: {
  copy: LiveBiCopy;
  ops: LiveOpsCopy;
  locale: string;
  sectorCode?: string | null;
}) {
  const spec = liveSectorChartSpec(sectorCode);
  const sample = useMemo(() => {
    const base = Date.UTC(2026, 0, 12, 8, 0, 0);
    const hourly = HOURLY_PATTERN.map((events, index) => ({
      period: new Date(base + index * 3_600_000).toISOString(),
      events,
    }));
    const series = DAILY_PATTERN.map((events, index) => ({
      period: new Date(Date.UTC(2026, 0, 6 + index)).toISOString().slice(0, 10),
      events,
      revenue: events * 118,
      settled: Math.round(events * 118 * 0.82),
    }));
    const mix = spec.emphasis.map((key, index) => ({ key, value: 24 - index * 6 }));
    return { hourly, series, mix, events: DAILY_PATTERN.reduce((a, b) => a + b, 0) };
  }, [spec]);
  const revenue = sample.events * 118;

  return (
    <section
      data-testid="live-demo-workspace"
      aria-label={ops.demoTitle}
      className="space-y-4 rounded-2xl border-2 border-dashed border-amber-400/60 bg-amber-500/[0.04] p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Sparkles size={15} className="text-amber-600" aria-hidden />
        <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{ops.demoTitle}</h3>
        <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-[11px] font-extrabold text-amber-900 dark:text-amber-100">
          {ops.demoBadge}
        </span>
      </div>
      <p className="text-xs font-semibold text-amber-900 dark:text-amber-100">{ops.demoHidden}</p>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <div className="rounded-2xl border border-amber-400/30 bg-white p-4 dark:bg-[#0B132B]">
          <div className="text-xs text-slate-500">{copy.eventsCount}</div>
          <div className="mt-1 text-2xl font-extrabold">{sample.events.toLocaleString(locale)}</div>
        </div>
        <div className="rounded-2xl border border-amber-400/30 bg-white p-4 dark:bg-[#0B132B]">
          <div className="text-xs text-slate-500">{copy.revenueLabel}</div>
          <div className="mt-1 text-2xl font-extrabold">{revenue.toLocaleString(locale)}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <section className="rounded-2xl border border-amber-400/30 bg-white p-4 sm:p-5 dark:bg-[#0B132B]">
          <h4 className="font-bold">{copy.hourlyTitle}</h4>
          <LiveHourlyHistogram points={sample.hourly} locale={locale} ariaLabel={`${copy.hourlyTitle} — ${ops.demoBadge}`} />
        </section>
        <section className="rounded-2xl border border-amber-400/30 bg-white p-4 sm:p-5 dark:bg-[#0B132B]">
          <h4 className="font-bold">{copy.seriesTitle}</h4>
          <LiveDualAxisSeries
            series={sample.series}
            locale={locale}
            revenueLabel={copy.revenueLabel}
            eventsLabel={copy.eventsCount}
            settledLabel={ops.settled}
            hint={copy.dualAxisHint}
          />
        </section>
      </div>

      <LiveDonut title={ops.operationMix} items={sample.mix} labelForKey={(key) => liveEventLabel(key, locale)} />
    </section>
  );
}
