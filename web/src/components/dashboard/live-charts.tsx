"use client";

import React, { useMemo } from "react";

export function LiveHourlyHistogram({
  points,
  locale,
  ariaLabel,
}: {
  points: Array<{ period: string; events: number }>;
  locale: string;
  ariaLabel: string;
}) {
  const max = Math.max(1, ...points.map((p) => p.events));
  if (points.length === 0) return null;
  return (
    <div
      data-avenqo-chart
      className="mt-4 flex h-44 items-end gap-1.5 overflow-x-auto pb-8 sm:gap-2.5 sm:pb-9"
      role="list"
      aria-label={ariaLabel}
    >
      {points.map((point) => (
        <div
          role="listitem"
          key={point.period}
          className="relative flex h-full min-w-10 flex-1 items-end sm:min-w-12"
          title={`${new Date(point.period).toLocaleString(locale)}: ${point.events}`}
        >
          <div
            className="w-full rounded-t-md bg-[#0076FF] dark:bg-[#3B9BFF]"
            style={{ height: `${Math.max(4, (point.events / max) * 100)}%` }}
          >
            <span className="block text-center text-[10px] font-bold text-white sm:text-xs">{point.events}</span>
          </div>
          <time
            dateTime={point.period}
            className="absolute -bottom-7 start-0 w-full text-center text-[9px] text-slate-500 sm:text-[10px]"
          >
            {new Date(point.period).toLocaleString(locale, { month: "numeric", day: "numeric", hour: "2-digit" })}
          </time>
        </div>
      ))}
    </div>
  );
}

export function LiveDualAxisSeries({
  series,
  locale,
  revenueLabel,
  eventsLabel,
  hint,
}: {
  series: Array<{ period: string; revenue: number; settled: number; events: number }>;
  locale: string;
  revenueLabel: string;
  eventsLabel: string;
  hint: string;
}) {
  const chart = useMemo(() => {
    if (!series.length) return null;
    const width = 640;
    const height = 180;
    const pad = { top: 12, right: 36, bottom: 28, left: 40 };
    const innerW = width - pad.left - pad.right;
    const innerH = height - pad.top - pad.bottom;
    const maxRev = Math.max(1, ...series.map((s) => Math.max(s.revenue, s.settled)));
    const maxEv = Math.max(1, ...series.map((s) => s.events));
    const x = (i: number) => pad.left + (series.length === 1 ? innerW / 2 : (i / (series.length - 1)) * innerW);
    const yRev = (v: number) => pad.top + innerH - (v / maxRev) * innerH;
    const yEv = (v: number) => pad.top + innerH - (v / maxEv) * innerH;
    const revPath = series.map((s, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${yRev(s.revenue).toFixed(1)}`).join(" ");
    const settledPath = series.map((s, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${yRev(s.settled).toFixed(1)}`).join(" ");
    const evPath = series.map((s, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${yEv(s.events).toFixed(1)}`).join(" ");
    return { width, height, pad, revPath, settledPath, evPath, maxRev, maxEv, x, yRev };
  }, [series]);

  if (!chart) return null;

  return (
    <div className="mt-3" data-testid="live-dual-axis-series" data-avenqo-chart>
      <p className="text-[11px] text-slate-500">{hint}</p>
      <div className="mt-2 overflow-x-auto">
        <svg
          viewBox={`0 0 ${chart.width} ${chart.height}`}
          className="h-44 w-full min-w-[20rem] text-slate-400"
          role="img"
          aria-label={`${revenueLabel} / ${eventsLabel}`}
        >
          <path d={chart.revPath} fill="none" stroke="#0076FF" strokeWidth="2.5" />
          <path d={chart.settledPath} fill="none" stroke="#10B981" strokeWidth="2" strokeDasharray="4 3" />
          <path d={chart.evPath} fill="none" stroke="#F59E0B" strokeWidth="2" />
          {series.map((s, i) => (
            <text
              key={s.period}
              x={chart.x(i)}
              y={chart.height - 8}
              textAnchor="middle"
              className="fill-current text-[9px]"
            >
              {new Date(s.period).toLocaleDateString(locale, { month: "short", day: "numeric" })}
            </text>
          ))}
          <text x={8} y={14} className="fill-[#0076FF] text-[10px] font-semibold">
            {revenueLabel}
          </text>
          <text x={chart.width - 8} y={14} textAnchor="end" className="fill-[#F59E0B] text-[10px] font-semibold">
            {eventsLabel}
          </text>
        </svg>
      </div>
      <ul className="mt-1 flex flex-wrap gap-3 text-[10px] text-slate-500">
        <li className="inline-flex items-center gap-1"><span className="h-0.5 w-3 bg-[#0076FF]" /> {revenueLabel}</li>
        <li className="inline-flex items-center gap-1"><span className="h-0.5 w-3 bg-emerald-500" /> Settled</li>
        <li className="inline-flex items-center gap-1"><span className="h-0.5 w-3 bg-amber-500" /> {eventsLabel}</li>
      </ul>
    </div>
  );
}

export function LiveDistributionBars({
  title,
  items,
  labelForKey,
}: {
  title: string;
  items: Array<{ key: string; value: number }>;
  labelForKey?: (key: string) => string;
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div data-avenqo-chart className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3 dark:border-white/10 dark:bg-[#111D3D]">
      <h4 className="text-xs font-bold text-slate-700 dark:text-slate-200">{title}</h4>
      {items.length === 0 ? (
        <p className="mt-2 text-[11px] text-slate-500">—</p>
      ) : (
        <ul className="mt-2 space-y-1.5">
          {items.map((item) => (
            <li key={item.key} className="text-[11px]">
              <div className="mb-0.5 flex items-center justify-between gap-2">
                <span className="truncate font-medium text-slate-700 dark:text-slate-200">
                  {labelForKey ? labelForKey(item.key) : item.key}
                </span>
                <span className="shrink-0 font-mono text-slate-500">{item.value}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                <div className="h-full rounded-full bg-[#0076FF]" style={{ width: `${(item.value / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
