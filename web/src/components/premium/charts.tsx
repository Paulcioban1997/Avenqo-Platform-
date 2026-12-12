"use client";

import React, { useId, useState } from "react";

export const PALETTE = [
  "var(--pw-primary)",
  "var(--pw-violet)",
  "var(--pw-accent)",
  "var(--pw-warning)",
  "var(--pw-positive)",
  "var(--pw-negative)",
];

function smoothPath(points: [number, number][]): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M${points[0][0]},${points[0][1]}`;
  let d = `M${points[0][0]},${points[0][1]}`;
  for (let i = 0; i < points.length - 1; i += 1) {
    const [x0, y0] = points[i];
    const [x1, y1] = points[i + 1];
    const cx = (x0 + x1) / 2;
    d += ` C${cx},${y0} ${cx},${y1} ${x1},${y1}`;
  }
  return d;
}

function scalePoints(values: number[], width: number, height: number, pad: number, max?: number, min?: number): [number, number][] {
  const hi = max ?? Math.max(...values);
  const lo = min ?? Math.min(...values);
  const span = hi - lo || 1;
  const step = values.length > 1 ? width / (values.length - 1) : 0;
  return values.map((value, index) => [index * step, pad + (1 - (value - lo) / span) * (height - pad * 2)]);
}

/** Tiny trend line. Values must come from a real series; with fewer than two points nothing is drawn. */
export function Sparkline({ values, color = "var(--pw-positive)", className = "" }: { values: number[]; color?: string; className?: string }) {
  const id = useId().replace(/:/g, "");
  if (values.length < 2 || !values.every((value) => Number.isFinite(value))) return null;
  const width = 100;
  const height = 36;
  const points = scalePoints(values, width, height, 3);
  const line = smoothPath(points);
  const area = `${line} L${width},${height} L0,${height} Z`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id={`spark-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.38" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#spark-${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="1.8" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export interface DualSeriesPoint {
  label: string;
  primary: number;
  secondary: number;
}

/** Revenue (left axis) and orders (right axis) area chart with an accessible, hoverable point layer. */
export function DualAreaChart({
  points,
  primaryLabel,
  secondaryLabel,
  formatPrimary,
  formatSecondary,
  formatCompactPrimary,
  formatCompactSecondary,
  formatTick,
  selected,
  onSelect,
  ariaLabelFor,
}: {
  points: DualSeriesPoint[];
  primaryLabel: string;
  secondaryLabel: string;
  formatPrimary: (value: number) => string;
  formatSecondary: (value: number) => string;
  formatCompactPrimary: (value: number) => string;
  formatCompactSecondary: (value: number) => string;
  formatTick: (label: string, index: number) => string;
  selected: number | null;
  onSelect: (index: number | null) => void;
  ariaLabelFor: (point: DualSeriesPoint) => string;
}) {
  const id = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const active = hover ?? selected;
  const width = 1000;
  const height = 300;
  const maxPrimary = niceMax(Math.max(...points.map((point) => point.primary), 1));
  const maxSecondary = niceMax(Math.max(...points.map((point) => point.secondary), 1));
  const primaryPts = scalePoints(points.map((point) => point.primary), width, height, 8, maxPrimary, 0);
  const secondaryPts = scalePoints(points.map((point) => point.secondary), width, height, 8, maxSecondary, 0);
  const primaryLine = smoothPath(primaryPts);
  const secondaryLine = smoothPath(secondaryPts);
  const ticks = [1, 0.75, 0.5, 0.25, 0];
  const xTickCount = Math.min(points.length, 7);
  const xTickIdx = Array.from(new Set(Array.from({ length: xTickCount }, (_, i) => Math.round((i * (points.length - 1)) / Math.max(xTickCount - 1, 1)))));
  const activePoint = active !== null ? points[active] : null;
  const activeLeft = active !== null && points.length > 1 ? (active / (points.length - 1)) * 100 : 0;

  return (
    <div className="flex h-full min-h-0 w-full gap-1.5" data-testid="premium-trend-chart">
      <div className="flex w-9 shrink-0 flex-col justify-between pb-5 text-[11px] font-semibold tabular-nums text-(--pw-muted)" aria-hidden="true">
        {ticks.map((tick) => <span key={tick}>{formatCompactPrimary(maxPrimary * tick)}</span>)}
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative min-h-0 flex-1" onMouseLeave={() => setHover(null)}>
          <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full" aria-hidden="true">
            <defs>
              <linearGradient id={`p-${id}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--pw-primary)" stopOpacity="0.45" />
                <stop offset="100%" stopColor="var(--pw-primary)" stopOpacity="0" />
              </linearGradient>
              <linearGradient id={`s-${id}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--pw-series-2)" stopOpacity="0.38" />
                <stop offset="100%" stopColor="var(--pw-series-2)" stopOpacity="0" />
              </linearGradient>
            </defs>
            {ticks.map((tick) => (
              <line key={tick} x1="0" x2={width} y1={8 + (1 - tick) * (height - 16)} y2={8 + (1 - tick) * (height - 16)} stroke="var(--pw-border-soft)" strokeDasharray="3 5" vectorEffect="non-scaling-stroke" />
            ))}
            <path d={`${secondaryLine} L${width},${height} L0,${height} Z`} fill={`url(#s-${id})`} />
            <path d={`${primaryLine} L${width},${height} L0,${height} Z`} fill={`url(#p-${id})`} />
            <path d={secondaryLine} fill="none" stroke="var(--pw-series-2)" strokeWidth="2" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            <path d={primaryLine} fill="none" stroke="var(--pw-primary)" strokeWidth="2.4" strokeLinecap="round" vectorEffect="non-scaling-stroke" style={{ filter: "drop-shadow(0 0 6px var(--pw-primary))" }} />
          </svg>
          {active !== null && activePoint && (
            <>
              <div className="pointer-events-none absolute inset-y-0 w-px bg-(--pw-border)" style={{ left: `${activeLeft}%` }} />
              <span className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-(--pw-primary)" style={{ left: `${activeLeft}%`, top: `${(primaryPts[active][1] / height) * 100}%` }} />
              <span className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-(--pw-violet)" style={{ left: `${activeLeft}%`, top: `${(secondaryPts[active][1] / height) * 100}%` }} />
              <div
                role="status"
                className="pointer-events-none absolute top-1 z-10 w-max min-w-28 max-w-44 rounded-lg border border-(--pw-border) bg-(--pw-card-solid) px-2.5 py-1.5 text-[11px] shadow-xl"
                style={{ left: `clamp(0%, calc(${activeLeft}% - 3.5rem), calc(100% - 8rem))` }}
              >
                <p className="font-semibold text-(--pw-muted)">{activePoint.label}</p>
                <p className="mt-0.5 flex items-center gap-1 text-sm font-bold tabular-nums text-(--pw-text)"><i className="size-1.5 rounded-full bg-(--pw-primary)" />{formatPrimary(activePoint.primary)}</p>
                <p className="flex items-center gap-1 font-semibold tabular-nums text-(--pw-muted)"><i className="size-1.5 rounded-full bg-(--pw-violet)" />{formatSecondary(activePoint.secondary)} {secondaryLabel.toLowerCase()}</p>
              </div>
            </>
          )}
          <div className="absolute inset-0 flex">
            {points.map((point, index) => (
              <button
                key={`${point.label}-${index}`}
                type="button"
                aria-label={ariaLabelFor(point)}
                aria-pressed={selected === index}
                onMouseEnter={() => setHover(index)}
                onFocus={() => setHover(index)}
                onBlur={() => setHover(null)}
                onClick={() => onSelect(selected === index ? null : index)}
                className="h-full min-w-0 flex-1 cursor-crosshair focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
                title={`${primaryLabel}: ${formatPrimary(point.primary)}`}
              />
            ))}
          </div>
        </div>
        <div className="relative mt-1 h-4 text-[11px] font-semibold text-(--pw-muted)" aria-hidden="true">
          {xTickIdx.map((index) => (
            <span key={index} className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${points.length > 1 ? (index / (points.length - 1)) * 100 : 0}%`, ...(index === 0 ? { transform: "none" } : {}), ...(index === points.length - 1 && points.length > 1 ? { transform: "translateX(-100%)" } : {}) }}>
              {formatTick(points[index].label, index)}
            </span>
          ))}
        </div>
      </div>
      <div className="flex w-8 shrink-0 flex-col justify-between pb-5 text-end text-[11px] font-semibold tabular-nums text-(--pw-violet)" aria-hidden="true">
        {ticks.map((tick) => <span key={tick}>{formatCompactSecondary(maxSecondary * tick)}</span>)}
      </div>
    </div>
  );
}

export function niceMax(value: number): number {
  if (value <= 10) return Math.max(1, Math.ceil(value));
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = magnitude / 2;
  return Math.ceil(value / step) * step;
}

/** Circular score gauge. `value` is 0-100 and must be a real computed score. */
export function RingGauge({ value, label, sublabel, size = 112 }: { value: number; label: string; sublabel: string; size?: number }) {
  const id = useId().replace(/:/g, "");
  const clamped = Math.min(100, Math.max(0, value));
  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const arc = circumference * 0.75;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="size-full -rotate-[225deg]" aria-hidden="true">
        <defs>
          <linearGradient id={`g-${id}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="var(--pw-positive)" />
            <stop offset="100%" stopColor="var(--pw-accent)" />
          </linearGradient>
        </defs>
        <circle cx="50" cy="50" r={radius} fill="none" stroke="var(--pw-border-soft)" strokeWidth="9" strokeLinecap="round" strokeDasharray={`${arc} ${circumference}`} />
        <circle cx="50" cy="50" r={radius} fill="none" stroke={`url(#g-${id})`} strokeWidth="9" strokeLinecap="round" strokeDasharray={`${(arc * clamped) / 100} ${circumference}`} style={{ filter: "drop-shadow(0 0 5px var(--pw-accent))" }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-2xl font-extrabold leading-none tabular-nums text-(--pw-text)">{label}</span>
        <span className="mt-1 max-w-[70%] text-[11px] font-semibold leading-tight text-(--pw-muted)">{sublabel}</span>
      </div>
    </div>
  );
}

export interface DonutSlice { label: string; value: number; share: number; color: string }

export function Donut({ slices, centerTop, centerBottom, size = 108 }: { slices: DonutSlice[]; centerTop: string; centerBottom: string; size?: number }) {
  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const total = slices.reduce((sum, slice) => sum + Math.max(slice.value, 0), 0) || 1;
  const segments = slices.reduce<Array<{ slice: DonutSlice; length: number; offset: number }>>((list, slice) => {
    const previous = list[list.length - 1];
    list.push({ slice, length: (Math.max(slice.value, 0) / total) * circumference, offset: previous ? previous.offset + previous.length : 0 });
    return list;
  }, []);
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="size-full -rotate-90" role="img" aria-label={slices.map((slice) => `${slice.label} ${slice.share.toFixed(0)}%`).join(", ")}>
        <circle cx="50" cy="50" r={radius} fill="none" stroke="var(--pw-border-soft)" strokeWidth="11" />
        {segments.map(({ slice, length, offset }) => (
          <circle key={slice.label} cx="50" cy="50" r={radius} fill="none" stroke={slice.color} strokeWidth="11" strokeDasharray={`${Math.max(length - (slices.length > 1 ? 1.2 : 0), 0)} ${circumference}`} strokeDashoffset={-offset} strokeLinecap="butt" />
        ))}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="max-w-[68%] truncate text-[13px] font-extrabold leading-tight tabular-nums text-(--pw-text)">{centerTop}</span>
        <span className="mt-0.5 text-[11px] font-semibold text-(--pw-muted)">{centerBottom}</span>
      </div>
    </div>
  );
}

export function MiniBar({ percent, color = "var(--pw-primary)", className = "" }: { percent: number; color?: string; className?: string }) {
  const width = Math.min(100, Math.max(0, percent));
  return (
    <div className={`h-1.5 overflow-hidden rounded-full bg-(--pw-border-soft) ${className}`} role="presentation">
      <div className="h-full rounded-full" style={{ width: `${width}%`, background: `linear-gradient(90deg, ${color}, color-mix(in srgb, ${color} 55%, var(--pw-accent)))` }} />
    </div>
  );
}
