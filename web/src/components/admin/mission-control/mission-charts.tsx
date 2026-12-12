"use client";

import { useEffect, useId, useRef, useState, type PointerEvent } from "react";
import { axisMoney, niceCeil, moneyCompact } from "./mission-model";

export interface ChartSeries {
  key: string;
  label: string;
  values: number[];
  color: string;
  dashed?: boolean;
}

function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const update = () => setSize({ width: node.clientWidth, height: node.clientHeight });
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, size] as const;
}

function smoothPath(points: Array<[number, number]>): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M${points[0][0]},${points[0][1]}`;
  let path = `M${points[0][0].toFixed(1)},${points[0][1].toFixed(1)}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const p0 = points[index - 1] ?? points[index];
    const p1 = points[index];
    const p2 = points[index + 1];
    const p3 = points[index + 2] ?? p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    path += ` C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return path;
}

export function monthLabel(month: string, locale: string, withYear: boolean): string {
  const date = new Date(`${month}-01T12:00:00Z`);
  if (Number.isNaN(date.getTime())) return month;
  try {
    return new Intl.DateTimeFormat(locale, { month: "short", ...(withYear ? { year: "numeric" } : {}), timeZone: "UTC" }).format(date).replace(".", "");
  } catch {
    return month;
  }
}

export function LineAreaChart({
  months,
  series,
  currency,
  locale,
  ariaLabel,
  formatValue,
}: {
  months: string[];
  series: ChartSeries[];
  currency: string;
  locale: string;
  ariaLabel: string;
  formatValue?: (value: number) => string;
}) {
  const [ref, size] = useSize<HTMLDivElement>();
  const gradientId = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const { width, height } = size;
  const left = 4;
  const bottom = 20;
  const top = 8;
  const maxValue = niceCeil(Math.max(0, ...series.flatMap((entry) => entry.values)));
  const labelWidth = 58;
  const axisWidth = 46;
  const plotLeft = axisWidth + left;
  const plotRight = Math.max(plotLeft + 10, width - 10);
  const plotTop = top;
  const plotBottom = Math.max(plotTop + 10, height - bottom);
  const steps = Math.max(1, months.length - 1);
  const x = (index: number) => plotLeft + ((plotRight - plotLeft) * index) / steps;
  const y = (value: number) => plotBottom - ((plotBottom - plotTop) * value) / maxValue;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((ratio) => maxValue * ratio);
  const labelStep = Math.max(1, Math.ceil((labelWidth * months.length) / Math.max(1, plotRight - plotLeft)));
  const format = formatValue ?? ((value: number) => moneyCompact(value, currency, locale));

  function onMove(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const ratio = (event.clientX - box.left - plotLeft) / Math.max(1, plotRight - plotLeft);
    setHover(Math.max(0, Math.min(months.length - 1, Math.round(ratio * steps))));
  }

  const ready = width > 40 && height > 40 && months.length > 0;
  return (
    <div ref={ref} className="mc-chart" data-testid="mission-revenue-chart">
      {ready && (
        <svg role="img" aria-label={ariaLabel} onPointerMove={onMove} onPointerLeave={() => setHover(null)} viewBox={`0 0 ${width} ${height}`}>
          <defs>
            {series.map((entry) => (
              <linearGradient key={entry.key} id={`${gradientId}-${entry.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={entry.color} stopOpacity={entry.dashed ? 0.12 : 0.42} />
                <stop offset="1" stopColor={entry.color} stopOpacity="0" />
              </linearGradient>
            ))}
          </defs>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="mc-grid" x1={plotLeft} x2={plotRight} y1={y(tick)} y2={y(tick)} />
              <text x={plotLeft - 8} y={y(tick) + 3} textAnchor="end">{axisMoney(tick, currency, locale)}</text>
            </g>
          ))}
          {months.map((month, index) => (index % labelStep === 0 || index === months.length - 1) && (
            <text key={month} x={x(index)} y={height - 5} textAnchor={index === 0 ? "start" : index === months.length - 1 ? "end" : "middle"}>
              {monthLabel(month, locale, index === 0 || month.endsWith("-01"))}
            </text>
          ))}
          {series.map((entry) => {
            const points = entry.values.map((value, index): [number, number] => [x(index), y(value)]);
            const line = smoothPath(points);
            const area = `${line} L${x(months.length - 1).toFixed(1)},${plotBottom} L${x(0).toFixed(1)},${plotBottom} Z`;
            return (
              <g key={entry.key}>
                {!entry.dashed && <path d={area} fill={`url(#${gradientId}-${entry.key})`} />}
                <path d={line} fill="none" stroke={entry.color} strokeWidth={2.2} strokeLinecap="round" strokeDasharray={entry.dashed ? "5 4" : undefined} style={{ filter: `drop-shadow(0 0 5px ${entry.color})` }} />
                {points.map(([px, py], index) => (
                  <circle key={months[index]} cx={px} cy={py} r={hover === index ? 4.2 : 2.6} fill={entry.color} stroke="#fff" strokeWidth={hover === index ? 1.4 : 0.6} />
                ))}
              </g>
            );
          })}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={plotTop} y2={plotBottom} stroke="currentColor" strokeOpacity={0.25} strokeDasharray="3 3" />}
        </svg>
      )}
      {ready && hover !== null && (
        <div className="mc-tip" style={{ left: Math.min(Math.max(x(hover) - 64, 0), Math.max(0, width - 150)), top: 4 }}>
          <b>{monthLabel(months[hover], locale, true)}</b>
          {series.map((entry) => (
            <span key={entry.key}><em style={{ color: entry.color, fontStyle: "normal" }}>{entry.label}</em><strong>{format(entry.values[hover] ?? 0)}</strong></span>
          ))}
        </div>
      )}
      <table className="mc-sr">
        <caption>{ariaLabel}</caption>
        <thead>
          <tr><th>{currency}</th>{series.map((entry) => <th key={entry.key}>{entry.label}</th>)}</tr>
        </thead>
        <tbody>
          {months.map((month, index) => (
            <tr key={month}><th>{month}</th>{series.map((entry) => <td key={entry.key}>{format(entry.values[index] ?? 0)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface DonutSlice {
  key: string;
  label: string;
  value: number;
  color: string;
}

export function DonutChart({ slices, centerValue, centerLabel, ariaLabel }: {
  slices: DonutSlice[];
  centerValue: string;
  centerLabel: string;
  ariaLabel: string;
}) {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  const gap = slices.length > 1 ? 1.4 : 0;
  return (
    <div className="mc-donut">
      <svg viewBox="0 0 100 100" role="img" aria-label={ariaLabel}>
        <circle cx="50" cy="50" r={radius} fill="none" stroke="currentColor" strokeOpacity="0.1" strokeWidth="13" />
        {total > 0 && slices.map((slice) => {
          const length = (slice.value / total) * circumference;
          const dash = Math.max(0, length - gap);
          const node = (
            <circle
              key={slice.key}
              cx="50"
              cy="50"
              r={radius}
              fill="none"
              stroke={slice.color}
              strokeWidth="13"
              strokeDasharray={`${dash} ${circumference - dash}`}
              strokeDashoffset={-offset}
              style={{ filter: `drop-shadow(0 0 3px ${slice.color})` }}
            />
          );
          offset += length;
          return node;
        })}
      </svg>
      <div className="mc-donut-center"><b>{centerValue}</b><span>{centerLabel}</span></div>
    </div>
  );
}

export function SparkBars({ values }: { values: number[] }) {
  const max = Math.max(0, ...values);
  return (
    <div className="mc-bars" aria-hidden="true">
      {values.map((value, index) => (
        <i key={index} style={{ height: `${max > 0 ? Math.max(12, (value / max) * 100) : 12}%` }} />
      ))}
    </div>
  );
}
