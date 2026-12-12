"use client";

import { useId } from "react";
import { useChartCursor } from "./chart-cursor";
import { ChartLegend, useSeriesVisibility, useSize, type ChartSeries } from "./mission-charts";
import { niceCeil } from "./mission-model";

export interface BarCategory {
  key: string;
  /** Short axis label. */
  label: string;
  /** Full label for the tooltip and the accessible table. */
  title: string;
}

/**
 * Stacked histogram. Each category is one focusable position: the pointer, the arrow keys,
 * Home and End all drive the same tooltip, and every value is also exposed in a table.
 */
export function StackedBarChart({
  categories,
  series,
  ariaLabel,
  legendLabel,
  formatValue,
  formatAxis,
  testId,
}: {
  categories: BarCategory[];
  series: ChartSeries[];
  ariaLabel: string;
  legendLabel: string;
  formatValue: (value: number) => string;
  formatAxis: (value: number) => string;
  testId: string;
}) {
  const [ref, size] = useSize<HTMLDivElement>();
  const liveId = useId();
  const cursor = useChartCursor(categories.length);
  const active = cursor.index;
  const [hidden, toggle] = useSeriesVisibility(series.map((entry) => entry.key));
  const visible = series.filter((entry) => !hidden.has(entry.key));
  const { width, height } = size;
  const axisWidth = 46;
  const plotLeft = axisWidth + 4;
  const plotRight = Math.max(plotLeft + 10, width - 8);
  const plotTop = 8;
  const plotBottom = Math.max(plotTop + 10, height - 20);
  const totals = categories.map((_, index) => visible.reduce((sum, entry) => sum + (entry.values[index] ?? 0), 0));
  const maxValue = niceCeil(Math.max(0, ...totals));
  const band = (plotRight - plotLeft) / Math.max(1, categories.length);
  const barWidth = Math.max(4, Math.min(34, band * 0.62));
  const y = (value: number) => plotBottom - ((plotBottom - plotTop) * value) / maxValue;
  const labelStep = Math.max(1, Math.ceil((54 * categories.length) / Math.max(1, plotRight - plotLeft)));
  const ready = width > 40 && height > 40 && categories.length > 0;
  const summary = active === null ? "" : `${categories[active].title}: ${visible.map((entry) => `${entry.label} ${formatValue(entry.values[active] ?? 0)}`).join(", ")}`;

  return (
    <div className="mc-chart-wrap">
      <ChartLegend series={series} hidden={hidden} onToggle={toggle} label={legendLabel} />
      <div
        ref={ref}
        className="mc-chart"
        data-testid={testId}
        role="group"
        tabIndex={0}
        aria-label={ariaLabel}
        aria-describedby={liveId}
        onKeyDown={cursor.onKeyDown}
        onFocus={cursor.onFocus}
        onBlur={cursor.onBlur}
      >
        {ready && (
          <svg role="img" aria-label={ariaLabel} viewBox={`0 0 ${width} ${height}`} onPointerLeave={() => cursor.setIndex(null)}>
            {[0, 0.25, 0.5, 0.75, 1].map((ratio) => (
              <g key={ratio}>
                <line className="mc-grid" x1={plotLeft} x2={plotRight} y1={y(maxValue * ratio)} y2={y(maxValue * ratio)} />
                <text x={plotLeft - 8} y={y(maxValue * ratio) + 3} textAnchor="end">{formatAxis(maxValue * ratio)}</text>
              </g>
            ))}
            {categories.map((category, index) => {
              const centre = plotLeft + band * index + band / 2;
              let base = 0;
              return (
                <g key={category.key} onPointerEnter={() => cursor.setIndex(index)} onPointerMove={() => cursor.setIndex(index)}>
                  <rect x={centre - band / 2} y={plotTop} width={band} height={plotBottom - plotTop} fill="currentColor" fillOpacity={active === index ? 0.08 : 0} />
                  {visible.map((entry) => {
                    const value = entry.values[index] ?? 0;
                    const top = y(base + value);
                    const heightPx = Math.max(0, y(base) - top);
                    base += value;
                    return heightPx > 0 ? (
                      <rect key={entry.key} x={centre - barWidth / 2} y={top} width={barWidth} height={heightPx} rx={2} fill={entry.color} fillOpacity={active === null || active === index ? 0.92 : 0.5} />
                    ) : null;
                  })}
                  {(index % labelStep === 0 || index === categories.length - 1) && (
                    <text x={centre} y={height - 5} textAnchor="middle">{category.label}</text>
                  )}
                </g>
              );
            })}
          </svg>
        )}
        {active !== null && (
          <div
            className="mc-tip"
            role="tooltip"
            style={{ left: Math.min(Math.max(plotLeft + band * active + band / 2 - 64, 0), Math.max(0, width - 150)), top: 4 }}
          >
            <b>{categories[active].title}</b>
            {visible.map((entry) => (
              <span key={entry.key}><em style={{ color: entry.color, fontStyle: "normal" }}>{entry.label}</em><strong>{formatValue(entry.values[active] ?? 0)}</strong></span>
            ))}
          </div>
        )}
        <p id={liveId} className="mc-sr" aria-live="polite">{summary}</p>
        <table className="mc-sr">
          <caption>{ariaLabel}</caption>
          <thead>
            <tr><th />{series.map((entry) => <th key={entry.key}>{entry.label}</th>)}</tr>
          </thead>
          <tbody>
            {categories.map((category, index) => (
              <tr key={category.key}><th>{category.title}</th>{series.map((entry) => <td key={entry.key}>{formatValue(entry.values[index] ?? 0)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export interface HistogramRow {
  key: string;
  label: string;
  value: number;
  detail: string;
}

/** Horizontal histogram: each row is focusable and carries its exact figure as visible text. */
export function HorizontalBars({ rows, color = "var(--mc-accent)", testId, ariaLabel }: {
  rows: HistogramRow[];
  color?: string;
  testId: string;
  ariaLabel: string;
}) {
  const max = Math.max(1, ...rows.map((row) => row.value));
  return (
    <ul className="mc-hbars" data-testid={testId} aria-label={ariaLabel}>
      {rows.map((row) => (
        <li key={row.key} className="mc-hbar" tabIndex={0} title={`${row.label}: ${row.detail}`}>
          <span className="mc-hbar-label">{row.label}</span>
          <span className="mc-hbar-track" aria-hidden="true">
            <span className="mc-hbar-fill" style={{ width: `${Math.max(3, (row.value / max) * 100)}%`, background: color }} />
          </span>
          <b className="mc-hbar-value">{row.detail}</b>
        </li>
      ))}
    </ul>
  );
}

export interface AvailabilityCell {
  key: string;
  title: string;
  percent: number | null;
  detail: string;
}

function availabilityTone(percent: number | null): "ok" | "warn" | "bad" | "muted" {
  if (percent === null) return "muted";
  if (percent >= 99.9) return "ok";
  if (percent >= 99) return "warn";
  return "bad";
}

/** One cell per measured day; a day without checks stays grey, never green. */
export function AvailabilityStrip({ cells, ariaLabel }: { cells: AvailabilityCell[]; ariaLabel: string }) {
  const liveId = useId();
  const cursor = useChartCursor(cells.length);
  const active = cursor.index === null ? null : cells[cursor.index];
  return (
    <div
      className="mc-uptime"
      data-testid="mission-availability-strip"
      role="group"
      tabIndex={0}
      aria-label={ariaLabel}
      aria-describedby={liveId}
      onKeyDown={cursor.onKeyDown}
      onFocus={cursor.onFocus}
      onBlur={cursor.onBlur}
      onPointerLeave={() => cursor.setIndex(null)}
    >
      <div className="mc-uptime-cells">
        {cells.map((cell, index) => (
          <i
            key={cell.key}
            data-tone={availabilityTone(cell.percent)}
            data-active={cursor.index === index ? "true" : undefined}
            onPointerEnter={() => cursor.setIndex(index)}
          />
        ))}
      </div>
      <p id={liveId} className="mc-uptime-tip" aria-live="polite">
        {active ? `${active.title} · ${active.detail}` : "\u00a0"}
      </p>
    </div>
  );
}
