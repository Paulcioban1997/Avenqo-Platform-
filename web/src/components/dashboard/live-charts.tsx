"use client";

import React, { useMemo, useState } from "react";

const BLUE = "#0076FF";
const GREEN = "#10B981";
const AMBER = "#F59E0B";
const PALETTE = ["#0076FF", "#10B981", "#F59E0B", "#8B5CF6", "#EC4899", "#14B8A6", "#EF4444", "#64748B"];

function formatNumber(value: number, locale: string): string {
  try {
    return value.toLocaleString(locale, { maximumFractionDigits: 2 });
  } catch {
    return String(value);
  }
}

function formatHour(period: string, locale: string): string {
  try {
    return new Date(period).toLocaleString(locale, { month: "numeric", day: "numeric", hour: "2-digit" });
  } catch {
    return period;
  }
}

export function LiveHourlyHistogram({
  points,
  locale,
  ariaLabel,
  selectedPeriod,
  onSelect,
}: {
  points: Array<{ period: string; events: number }>;
  locale: string;
  ariaLabel: string;
  selectedPeriod?: string | null;
  onSelect?: (period: string) => void;
}) {
  const [active, setActive] = useState<string | null>(null);
  if (points.length === 0) return null;
  const max = Math.max(1, ...points.map((p) => p.events));
  const readout = points.find((p) => p.period === (active ?? selectedPeriod ?? ""));
  return (
    <div className="mt-4" data-testid="live-hourly-histogram" data-avenqo-chart>
      <div className="flex h-44 items-end gap-1.5 overflow-x-auto pb-8 sm:gap-2.5 sm:pb-9" role="list" aria-label={ariaLabel}>
        {points.map((point) => {
          const selected = selectedPeriod === point.period;
          const label = `${formatHour(point.period, locale)}: ${point.events}`;
          const bar = (
            <div
              className={`w-full rounded-t-md transition-all duration-300 ${
                selected ? "bg-emerald-500 ring-2 ring-emerald-300" : "bg-[#0076FF] dark:bg-[#3B9BFF]"
              } ${onSelect ? "group-hover:brightness-110" : ""}`}
              style={{ height: `${Math.max(4, (point.events / max) * 100)}%` }}
            >
              <span className="block text-center text-[10px] font-bold text-white sm:text-xs">{point.events}</span>
            </div>
          );
          return (
            <div
              role="listitem"
              key={point.period}
              className="group relative flex h-full min-w-10 flex-1 items-end sm:min-w-12"
              title={label}
              onPointerEnter={() => setActive(point.period)}
              onPointerLeave={() => setActive(null)}
            >
              {onSelect ? (
                <button
                  type="button"
                  aria-label={label}
                  aria-pressed={selected}
                  onClick={() => onSelect(point.period)}
                  onFocus={() => setActive(point.period)}
                  onBlur={() => setActive(null)}
                  className="flex h-full w-full items-end focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-500"
                >
                  {bar}
                </button>
              ) : (
                bar
              )}
              <time
                dateTime={point.period}
                className="pointer-events-none absolute -bottom-7 start-0 w-full text-center text-[9px] text-slate-500 sm:text-[10px]"
              >
                {formatHour(point.period, locale)}
              </time>
            </div>
          );
        })}
      </div>
      <p className="mt-1 min-h-4 text-[11px] font-semibold text-slate-600 dark:text-slate-300" aria-live="polite">
        {readout ? `${formatHour(readout.period, locale)} · ${readout.events}` : ""}
      </p>
    </div>
  );
}

type SeriesKey = "revenue" | "settled" | "events";

function smoothPath(points: Array<[number, number]>): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M ${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
  let d = `M ${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i - 1] ?? points[i];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[i + 2] ?? p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

export function LiveDualAxisSeries({
  series,
  locale,
  revenueLabel,
  eventsLabel,
  settledLabel = "Settled",
  hint,
  selectedPeriod,
  onSelectPeriod,
}: {
  series: Array<{ period: string; revenue: number; settled: number; events: number }>;
  locale: string;
  revenueLabel: string;
  eventsLabel: string;
  settledLabel?: string;
  hint: string;
  selectedPeriod?: string | null;
  onSelectPeriod?: (period: string) => void;
}) {
  const [hidden, setHidden] = useState<Set<SeriesKey>>(new Set());
  const [hover, setHover] = useState<number | null>(null);

  const chart = useMemo(() => {
    if (!series.length) return null;
    const width = 640;
    const height = 180;
    const pad = { top: 16, right: 36, bottom: 28, left: 40 };
    const innerW = width - pad.left - pad.right;
    const innerH = height - pad.top - pad.bottom;
    const maxRev = Math.max(1, ...series.map((s) => Math.max(s.revenue, s.settled)));
    const maxEv = Math.max(1, ...series.map((s) => s.events));
    const x = (i: number) => pad.left + (series.length === 1 ? innerW / 2 : (i / (series.length - 1)) * innerW);
    const yRev = (v: number) => pad.top + innerH - (v / maxRev) * innerH;
    const yEv = (v: number) => pad.top + innerH - (v / maxEv) * innerH;
    const revPts = series.map((s, i) => [x(i), yRev(s.revenue)] as [number, number]);
    const setPts = series.map((s, i) => [x(i), yRev(s.settled)] as [number, number]);
    const evPts = series.map((s, i) => [x(i), yEv(s.events)] as [number, number]);
    return {
      width,
      height,
      pad,
      innerW,
      revPath: smoothPath(revPts),
      settledPath: smoothPath(setPts),
      evPath: smoothPath(evPts),
      revPts,
      evPts,
      x,
    };
  }, [series]);

  if (!chart) return null;

  const toggle = (key: SeriesKey) =>
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const nearest = (clientX: number, rect: DOMRect) => {
    const ratio = (clientX - rect.left) / Math.max(1, rect.width);
    const svgX = ratio * chart.width;
    let best = 0;
    let bestDist = Infinity;
    series.forEach((_, i) => {
      const dist = Math.abs(chart.x(i) - svgX);
      if (dist < bestDist) {
        bestDist = dist;
        best = i;
      }
    });
    return best;
  };

  const focusIndex = hover ?? (selectedPeriod ? series.findIndex((s) => s.period === selectedPeriod) : -1);
  const focused = focusIndex >= 0 ? series[focusIndex] : null;
  const legend: Array<{ key: SeriesKey; label: string; color: string }> = [
    { key: "revenue", label: revenueLabel, color: BLUE },
    { key: "settled", label: settledLabel, color: GREEN },
    { key: "events", label: eventsLabel, color: AMBER },
  ];

  return (
    <div className="mt-3" data-testid="live-dual-axis-series" data-avenqo-chart>
      <p className="text-[11px] text-slate-500">{hint}</p>
      <ul className="mt-2 flex flex-wrap gap-2 text-[11px]">
        {legend.map((item) => {
          const off = hidden.has(item.key);
          return (
            <li key={item.key}>
              <button
                type="button"
                aria-pressed={!off}
                onClick={() => toggle(item.key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-semibold transition ${
                  off
                    ? "border-slate-200 text-slate-400 line-through dark:border-white/10"
                    : "border-slate-300 text-slate-700 dark:border-white/20 dark:text-slate-200"
                }`}
              >
                <span className="h-0.5 w-3 rounded" style={{ backgroundColor: item.color }} />
                {item.label}
              </button>
            </li>
          );
        })}
      </ul>
      <div className="mt-2 overflow-x-auto">
        <svg
          viewBox={`0 0 ${chart.width} ${chart.height}`}
          className="h-44 w-full min-w-[20rem] touch-pan-x text-slate-400"
          role="img"
          aria-label={`${revenueLabel} / ${eventsLabel}`}
          onPointerMove={(e) => setHover(nearest(e.clientX, e.currentTarget.getBoundingClientRect()))}
          onPointerLeave={() => setHover(null)}
          onClick={(e) => {
            if (!onSelectPeriod) return;
            const idx = nearest(e.clientX, e.currentTarget.getBoundingClientRect());
            onSelectPeriod(series[idx].period);
          }}
        >
          {!hidden.has("revenue") && (
            <path d={chart.revPath} fill="none" stroke={BLUE} strokeWidth="2.5" className="transition-opacity" />
          )}
          {!hidden.has("settled") && (
            <path d={chart.settledPath} fill="none" stroke={GREEN} strokeWidth="2" strokeDasharray="4 3" />
          )}
          {!hidden.has("events") && <path d={chart.evPath} fill="none" stroke={AMBER} strokeWidth="2" />}
          {series.map((s, i) => (
            <text key={s.period} x={chart.x(i)} y={chart.height - 8} textAnchor="middle" className="fill-current text-[9px]">
              {new Date(s.period).toLocaleDateString(locale, { month: "short", day: "numeric" })}
            </text>
          ))}
          {focused && (
            <g pointerEvents="none">
              <line
                x1={chart.x(focusIndex)}
                x2={chart.x(focusIndex)}
                y1={chart.pad.top}
                y2={chart.height - chart.pad.bottom}
                stroke="currentColor"
                strokeDasharray="3 3"
                opacity="0.6"
              />
              {!hidden.has("revenue") && <circle cx={chart.revPts[focusIndex][0]} cy={chart.revPts[focusIndex][1]} r="4" fill={BLUE} />}
              {!hidden.has("events") && <circle cx={chart.evPts[focusIndex][0]} cy={chart.evPts[focusIndex][1]} r="4" fill={AMBER} />}
            </g>
          )}
        </svg>
      </div>
      <p className="mt-1 min-h-4 text-[11px] font-semibold text-slate-600 dark:text-slate-300" aria-live="polite" data-testid="live-series-readout">
        {focused
          ? `${new Date(focused.period).toLocaleDateString(locale, { dateStyle: "medium" })} · ${revenueLabel} ${formatNumber(focused.revenue, locale)} · ${settledLabel} ${formatNumber(focused.settled, locale)} · ${eventsLabel} ${focused.events}`
          : ""}
      </p>
    </div>
  );
}

export function LiveDistributionBars({
  title,
  items,
  labelForKey,
  selectedKey,
  onSelect,
}: {
  title: string;
  items: Array<{ key: string; value: number }>;
  labelForKey?: (key: string) => string;
  selectedKey?: string | null;
  onSelect?: (key: string) => void;
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div data-avenqo-chart className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3 dark:border-white/10 dark:bg-[#111D3D]">
      <h4 className="text-xs font-bold text-slate-700 dark:text-slate-200">{title}</h4>
      {items.length === 0 ? (
        <p className="mt-2 text-[11px] text-slate-500">—</p>
      ) : (
        <ul className="mt-2 space-y-1.5">
          {items.map((item) => {
            const label = labelForKey ? labelForKey(item.key) : item.key;
            const selected = selectedKey === item.key;
            const body = (
              <>
                <div className="mb-0.5 flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-slate-700 dark:text-slate-200">{label}</span>
                  <span className="shrink-0 font-mono text-slate-500">{item.value}</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${selected ? "bg-emerald-500" : "bg-[#0076FF]"}`}
                    style={{ width: `${(item.value / max) * 100}%` }}
                  />
                </div>
              </>
            );
            return (
              <li key={item.key} className="text-[11px]">
                {onSelect ? (
                  <button
                    type="button"
                    aria-pressed={selected}
                    aria-label={`${label}: ${item.value}`}
                    onClick={() => onSelect(item.key)}
                    className="block w-full rounded-md p-0.5 text-start hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-500 dark:hover:bg-white/5"
                  >
                    {body}
                  </button>
                ) : (
                  body
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function LiveDonut({
  title,
  items,
  labelForKey,
  highlightKeys = [],
  selectedKey,
  onSelect,
}: {
  title: string;
  items: Array<{ key: string; value: number }>;
  labelForKey?: (key: string) => string;
  highlightKeys?: string[];
  selectedKey?: string | null;
  onSelect?: (key: string) => void;
}) {
  const total = items.reduce((sum, item) => sum + item.value, 0);
  const radius = 15.9155;
  const offsets = items.map((_, index) => items.slice(0, index).reduce((sum, item) => sum + (total > 0 ? (item.value / total) * 100 : 0), 0));
  return (
    <div className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3 dark:border-white/10 dark:bg-[#111D3D]" data-testid="live-donut">
      <h4 className="text-xs font-bold text-slate-700 dark:text-slate-200">{title}</h4>
      {total <= 0 ? (
        <p className="mt-2 text-[11px] text-slate-500">—</p>
      ) : (
        <div className="mt-2 flex flex-col items-center gap-3 sm:flex-row">
          <svg viewBox="0 0 36 36" className="h-32 w-32 shrink-0 -rotate-90" role="img" aria-label={title}>
            <circle cx="18" cy="18" r={radius} fill="none" stroke="currentColor" strokeWidth="4" className="text-slate-200 dark:text-white/10" />
            {items.map((item, index) => {
              const share = (item.value / total) * 100;
              const dash = `${share} ${100 - share}`;
              const rot = offsets[index];
              const selected = selectedKey === item.key;
              return (
                <circle
                  key={item.key}
                  cx="18"
                  cy="18"
                  r={radius}
                  fill="none"
                  stroke={PALETTE[index % PALETTE.length]}
                  strokeWidth={selected ? 5.5 : 4}
                  strokeDasharray={dash}
                  strokeDashoffset={-rot}
                  className={onSelect ? "cursor-pointer transition-all" : "transition-all"}
                  onClick={onSelect ? () => onSelect(item.key) : undefined}
                />
              );
            })}
          </svg>
          <ul className="min-w-0 flex-1 space-y-1 text-[11px]">
            {items.map((item, index) => {
              const label = labelForKey ? labelForKey(item.key) : item.key;
              const row = (
                <span className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ backgroundColor: PALETTE[index % PALETTE.length] }} />
                  <span className={`truncate ${highlightKeys.includes(item.key) ? "font-extrabold" : "font-medium"} text-slate-700 dark:text-slate-200`}>
                    {label}
                  </span>
                  <span className="ms-auto shrink-0 font-mono text-slate-500">{Math.round((item.value / total) * 100)}%</span>
                </span>
              );
              return (
                <li key={item.key}>
                  {onSelect ? (
                    <button
                      type="button"
                      aria-pressed={selectedKey === item.key}
                      aria-label={`${label}: ${item.value}`}
                      onClick={() => onSelect(item.key)}
                      className="block w-full rounded-md px-1 py-0.5 text-start hover:bg-slate-100 dark:hover:bg-white/5"
                    >
                      {row}
                    </button>
                  ) : (
                    row
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

export function LiveComparisonBars({
  title,
  rows,
  currentLabel,
  previousLabel,
}: {
  title: string;
  rows: Array<{ label: string; current: number; previous: number; format?: (value: number) => string }>;
  currentLabel: string;
  previousLabel: string;
}) {
  return (
    <div className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3 dark:border-white/10 dark:bg-[#111D3D]" data-testid="live-comparison-bars">
      <h4 className="text-xs font-bold text-slate-700 dark:text-slate-200">{title}</h4>
      <div className="mt-2 space-y-3">
        {rows.map((row) => {
          const max = Math.max(1, row.current, row.previous);
          const fmt = row.format ?? ((v: number) => String(v));
          return (
            <div key={row.label} className="text-[11px]">
              <div className="mb-1 font-semibold text-slate-600 dark:text-slate-300">{row.label}</div>
              {[
                { label: currentLabel, value: row.current, color: "bg-[#0076FF]" },
                { label: previousLabel, value: row.previous, color: "bg-slate-400 dark:bg-slate-500" },
              ].map((bar) => (
                <div key={bar.label} className="mb-1 flex items-center gap-2">
                  <span className="w-16 shrink-0 truncate text-slate-500">{bar.label}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                    <div className={`h-full rounded-full transition-all duration-300 ${bar.color}`} style={{ width: `${(bar.value / max) * 100}%` }} />
                  </div>
                  <span className="w-20 shrink-0 text-end font-mono text-slate-600 dark:text-slate-300">{fmt(bar.value)}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
