"use client";

import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { AlertTriangle, Lock, RefreshCw, Sparkles } from "lucide-react";
import "./ei-cosmic.css";

export type EiTone = "blue" | "teal" | "violet" | "amber" | "rose";

export function EiRoot({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`ei-root ${className}`} {...rest}>
      {children}
    </div>
  );
}

export function EiCard({
  title,
  subtitle,
  action,
  children,
  className = "",
  interactive = false,
  tone,
  as: Tag = "section",
  ...rest
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children?: ReactNode;
  className?: string;
  interactive?: boolean;
  tone?: "alert";
  as?: "section" | "div" | "article";
} & Omit<React.HTMLAttributes<HTMLElement>, "title">) {
  return (
    <Tag className={`ei-card ${className}`} data-interactive={interactive || undefined} data-tone={tone} {...rest}>
      {title || action ? (
        <div className="mb-3 flex min-w-0 flex-wrap items-start justify-between gap-x-3 gap-y-1">
          <div className="min-w-0">
            {title ? <h3 className="ei-card-title">{title}</h3> : null}
            {subtitle ? <p className="ei-card-sub">{subtitle}</p> : null}
          </div>
          {action ? <div className="flex-none">{action}</div> : null}
        </div>
      ) : null}
      {children}
    </Tag>
  );
}

export function EiPlate({ icon: Icon, tone = "blue" }: { icon: LucideIcon; tone?: EiTone }) {
  return (
    <span className="ei-plate" data-tone={tone} aria-hidden="true">
      <Icon className="h-5 w-5" strokeWidth={2} />
    </span>
  );
}

export function EiChip({ children, tone, ...rest }: { children: ReactNode; tone?: "green" | "rose" | "amber" | "blue" } & React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span className="ei-chip" data-tone={tone} {...rest}>
      {children}
    </span>
  );
}

export function EiSkeleton({ className = "", style }: { className?: string; style?: React.CSSProperties }) {
  return <div className={`ei-skeleton ${className}`} style={style} aria-hidden="true" />;
}

export interface EiSegmentedItem<T extends string> {
  id: T;
  label: string;
  icon?: LucideIcon;
  count?: number | null;
}

export function EiSegmented<T extends string>({
  items,
  value,
  onChange,
  ariaLabel,
  variant = "tabs",
  idPrefix,
}: {
  items: EiSegmentedItem<T>[];
  value: T;
  onChange: (id: T) => void;
  ariaLabel: string;
  variant?: "tabs" | "toggle";
  idPrefix?: string;
}) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const isTabs = variant === "tabs";
  const move = (from: number, step: number) => {
    const next = (from + step + items.length) % items.length;
    refs.current[next]?.focus();
    if (isTabs) onChange(items[next].id);
  };
  return (
    <div className="ei-tabs-scroll">
      <div className="ei-seg" role={isTabs ? "tablist" : "group"} aria-label={ariaLabel}>
        {items.map((item, index) => {
          const selected = item.id === value;
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              ref={(node) => {
                refs.current[index] = node;
              }}
              type="button"
              id={idPrefix ? `${idPrefix}-${item.id}` : undefined}
              role={isTabs ? "tab" : undefined}
              aria-selected={isTabs ? selected : undefined}
              aria-controls={isTabs && idPrefix ? `${idPrefix}-panel` : undefined}
              aria-pressed={isTabs ? undefined : selected}
              tabIndex={isTabs ? (selected ? 0 : -1) : 0}
              onClick={() => onChange(item.id)}
              onKeyDown={(event) => {
                if (!isTabs) return;
                const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
                if (event.key === "ArrowRight") move(index, rtl ? -1 : 1);
                else if (event.key === "ArrowLeft") move(index, rtl ? 1 : -1);
                else if (event.key === "Home") move(0, 0);
                else if (event.key === "End") move(items.length - 1, 0);
                else return;
                event.preventDefault();
              }}
            >
              {Icon ? <Icon className="h-4 w-4" aria-hidden="true" /> : null}
              <span>{item.label}</span>
              {typeof item.count === "number" ? <span className="ei-chip" data-tone={item.count > 0 ? "blue" : undefined}>{item.count}</span> : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Small area sparkline, drawn only from numbers the API returned. */
export function EiSpark({ values, color = "var(--ei-accent)", height = 38 }: { values: number[]; color?: string; height?: number }) {
  const id = useId();
  const usable = values.filter((value) => Number.isFinite(value));
  if (usable.length < 2) return <div style={{ height }} aria-hidden="true" />;
  const min = Math.min(...usable);
  const max = Math.max(...usable);
  const span = max - min || 1;
  const width = 100;
  const points = usable.map((value, index) => [(index / (usable.length - 1)) * width, height - 4 - ((value - min) / span) * (height - 10)] as const);
  const line = points.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`).join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" width="100%" height={height} aria-hidden="true" style={{ display: "block", overflow: "visible", ["--series" as string]: color }}>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.38" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" className="ei-glow-line" />
    </svg>
  );
}

/** Circular gauge. `percent === null` means "not measured" and shows an empty ring, never a made-up value. */
export function EiGauge({ percent, label, size = 132 }: { percent: number | null; label: string; size?: number }) {
  const id = useId();
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const value = percent === null ? 0 : Math.min(100, Math.max(0, percent));
  return (
    <div style={{ width: size, height: size, position: "relative", flex: "none" }} role="img" aria-label={percent === null ? label : `${label}: ${value}%`}>
      <svg viewBox="0 0 120 120" width={size} height={size} aria-hidden="true">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="var(--ei-green)" />
            <stop offset="55%" stopColor="var(--ei-accent)" />
            <stop offset="100%" stopColor="var(--ei-primary)" />
          </linearGradient>
        </defs>
        <circle cx="60" cy="60" r={radius} fill="none" stroke="color-mix(in srgb, var(--ei-text) 10%, transparent)" strokeWidth="10" />
        {percent !== null ? (
          <circle
            cx="60"
            cy="60"
            r={radius}
            fill="none"
            stroke={`url(#${id})`}
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={`${(value / 100) * circumference} ${circumference}`}
            transform="rotate(-90 60 60)"
            style={{ filter: "drop-shadow(0 0 6px color-mix(in srgb, var(--ei-accent) 65%, transparent))" }}
          />
        ) : null}
      </svg>
      <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <span style={{ fontSize: size * 0.24, fontWeight: 750, lineHeight: 1 }}>{percent === null ? "—" : `${value}%`}</span>
        <span className="ei-muted" style={{ fontSize: 10, marginTop: 4, maxWidth: size * 0.62, lineHeight: 1.2 }}>
          {label}
        </span>
      </div>
    </div>
  );
}

export interface EiChartPoint {
  label: string;
  value: number;
  lower?: number | null;
  upper?: number | null;
}

function compact(value: number, locale: string): string {
  try {
    return new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(value);
  } catch {
    return String(Math.round(value));
  }
}

/**
 * Observed history + projected forecast with its estimated interval. Axis, ticks and tooltip are all derived
 * from the supplied points; nothing is interpolated beyond the straight segments between real values.
 */
export function EiForecastChart({
  history,
  forecast,
  locale,
  formatValue,
  ariaLabel,
  labels,
  height = 250,
}: {
  history: EiChartPoint[];
  forecast: EiChartPoint[];
  locale: string;
  formatValue: (value: number) => string;
  ariaLabel: string;
  labels: { observed: string; forecast: string; interval: string };
  height?: number;
}) {
  const boxRef = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState<number | null>(null);
  const id = useId();

  useEffect(() => {
    const node = boxRef.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const next = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (next > 0) setWidth(next);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const model = useMemo(() => {
    const all = [...history.map((point) => ({ ...point, kind: "observed" as const })), ...forecast.map((point) => ({ ...point, kind: "forecast" as const }))];
    const values = all.flatMap((point) => [point.value, point.lower ?? point.value, point.upper ?? point.value]).filter((value) => Number.isFinite(value));
    const rawMin = Math.min(0, ...values);
    const rawMax = Math.max(1, ...values);
    const pad = (rawMax - rawMin) * 0.08;
    return { all, min: rawMin, max: rawMax + pad };
  }, [history, forecast]);

  const margin = { top: 12, right: 12, bottom: 26, left: width < 420 ? 40 : 52 };
  const innerW = Math.max(10, width - margin.left - margin.right);
  const innerH = height - margin.top - margin.bottom;
  const count = model.all.length;
  const x = (index: number) => margin.left + (count <= 1 ? innerW / 2 : (index / (count - 1)) * innerW);
  const y = (value: number) => margin.top + innerH - ((value - model.min) / (model.max - model.min || 1)) * innerH;

  const path = (indexes: number[], pick: (point: (typeof model.all)[number]) => number) =>
    indexes.map((index, step) => `${step ? "L" : "M"}${x(index).toFixed(1)},${y(pick(model.all[index])).toFixed(1)}`).join(" ");

  const histIdx = history.map((_, index) => index);
  const fcIdx = forecast.map((_, index) => history.length + index);
  const bridge = history.length ? [history.length - 1, ...fcIdx] : fcIdx;
  const bandIdx = fcIdx.filter((index) => model.all[index].lower != null && model.all[index].upper != null);
  const band =
    bandIdx.length > 1
      ? `${bandIdx.map((index, step) => `${step ? "L" : "M"}${x(index).toFixed(1)},${y(model.all[index].upper as number).toFixed(1)}`).join(" ")} ${[...bandIdx]
          .reverse()
          .map((index) => `L${x(index).toFixed(1)},${y(model.all[index].lower as number).toFixed(1)}`)
          .join(" ")} Z`
      : "";
  const area = histIdx.length > 1 ? `${path(histIdx, (point) => point.value)} L${x(histIdx[histIdx.length - 1]).toFixed(1)},${y(model.min).toFixed(1)} L${x(0).toFixed(1)},${y(model.min).toFixed(1)} Z` : "";

  const ticks = [0, 1, 2, 3].map((step) => model.min + ((model.max - model.min) * step) / 3);
  const labelEvery = Math.max(1, Math.ceil(count / Math.max(2, Math.floor(innerW / 78))));
  const active = hover !== null ? model.all[hover] : null;
  const tipLeft = hover !== null ? Math.min(Math.max(x(hover), 70), width - 70) : 0;

  return (
    <div ref={boxRef} style={{ position: "relative", width: "100%" }}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={ariaLabel}
        style={{ display: "block", touchAction: "pan-y" }}
        onPointerMove={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          const px = event.clientX - rect.left;
          const index = Math.round(((px - margin.left) / innerW) * (count - 1));
          setHover(count ? Math.min(count - 1, Math.max(0, index)) : null);
        }}
        onPointerLeave={() => setHover(null)}
      >
        <defs>
          <linearGradient id={`${id}-area`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--ei-primary)" stopOpacity="0.4" />
            <stop offset="100%" stopColor="var(--ei-primary)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id={`${id}-band`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--ei-violet)" stopOpacity="0.32" />
            <stop offset="100%" stopColor="var(--ei-violet)" stopOpacity="0.08" />
          </linearGradient>
        </defs>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={margin.left} x2={width - margin.right} y1={y(tick)} y2={y(tick)} stroke="color-mix(in srgb, var(--ei-text) 9%, transparent)" strokeDasharray="3 5" />
            <text x={margin.left - 8} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="var(--ei-muted)">
              {compact(tick, locale)}
            </text>
          </g>
        ))}
        {model.all.map((point, index) =>
          index % labelEvery === 0 ? (
            <text key={`${point.label}-${index}`} x={x(index)} y={height - 8} textAnchor="middle" fontSize="10" fill="var(--ei-muted)">
              {point.label}
            </text>
          ) : null,
        )}
        {history.length && forecast.length ? (
          <line x1={x(history.length - 1)} x2={x(history.length - 1)} y1={margin.top} y2={margin.top + innerH} stroke="color-mix(in srgb, var(--ei-text) 22%, transparent)" strokeDasharray="2 4" />
        ) : null}
        {area ? <path d={area} fill={`url(#${id}-area)`} /> : null}
        {band ? <path d={band} fill={`url(#${id}-band)`} /> : null}
        {histIdx.length > 1 ? <path d={path(histIdx, (point) => point.value)} fill="none" stroke="var(--ei-primary)" strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" className="ei-glow-line" style={{ ["--series" as string]: "var(--ei-primary)" }} /> : null}
        {bridge.length > 1 ? <path d={path(bridge, (point) => point.value)} fill="none" stroke="var(--ei-violet)" strokeWidth="2.4" strokeDasharray="6 5" strokeLinejoin="round" strokeLinecap="round" className="ei-glow-line" style={{ ["--series" as string]: "var(--ei-violet)" }} /> : null}
        {model.all.map((point, index) =>
          count <= 40 || index === hover ? (
            <circle key={`${point.label}-${index}-dot`} cx={x(index)} cy={y(point.value)} r={index === hover ? 5 : 2.6} fill={point.kind === "observed" ? "var(--ei-primary)" : "var(--ei-violet)"} stroke="var(--ei-card)" strokeWidth="1.5" />
          ) : null,
        )}
        {hover !== null ? <line x1={x(hover)} x2={x(hover)} y1={margin.top} y2={margin.top + innerH} stroke="color-mix(in srgb, var(--ei-text) 30%, transparent)" /> : null}
      </svg>
      {active ? (
        <div
          role="status"
          style={{
            position: "absolute",
            top: 6,
            left: tipLeft,
            transform: "translateX(-50%)",
            pointerEvents: "none",
            minWidth: 128,
            padding: "0.4rem 0.6rem",
            borderRadius: 10,
            fontSize: 11,
            lineHeight: 1.35,
            border: "1px solid var(--ei-line)",
            background: "color-mix(in srgb, var(--ei-card-deep) 94%, transparent)",
            boxShadow: "0 8px 24px -8px rgb(0 0 0 / 0.5)",
            color: "var(--ei-text)",
          }}
        >
          <div className="ei-muted">
            {active.label} · {active.kind === "observed" ? labels.observed : labels.forecast}
          </div>
          <div style={{ fontWeight: 700, fontSize: 13 }}>{formatValue(active.value)}</div>
          {active.lower != null && active.upper != null ? (
            <div className="ei-muted">
              {labels.interval}: {formatValue(active.lower)} – {formatValue(active.upper)}
            </div>
          ) : null}
        </div>
      ) : null}
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] ei-muted">
        <span className="inline-flex items-center gap-1.5">
          <i style={{ width: 14, height: 3, borderRadius: 2, background: "var(--ei-primary)", boxShadow: "0 0 8px var(--ei-primary)" }} />
          {labels.observed}
        </span>
        {forecast.length ? (
          <>
            <span className="inline-flex items-center gap-1.5">
              <i style={{ width: 14, height: 0, borderTop: "3px dashed var(--ei-violet)" }} />
              {labels.forecast}
            </span>
            {band ? (
              <span className="inline-flex items-center gap-1.5">
                <i style={{ width: 14, height: 10, borderRadius: 3, background: "color-mix(in srgb, var(--ei-violet) 30%, transparent)" }} />
                {labels.interval}
              </span>
            ) : null}
          </>
        ) : null}
      </div>
    </div>
  );
}

/** Pedagogical empty state: says why nothing is shown and what to do, never fills the space with figures. */
export function EiEmpty({ title, body, action, icon: Icon = Sparkles, compactSize = false }: { title: string; body?: string; action?: ReactNode; icon?: LucideIcon; compactSize?: boolean }) {
  return (
    <div className="flex flex-col items-start gap-2" style={{ padding: compactSize ? "0.25rem 0" : "0.75rem 0" }} data-testid="ei-empty">
      <span className="ei-plate" data-tone="blue" style={{ width: 34, height: 34, borderRadius: 10, opacity: 0.85 }} aria-hidden="true">
        <Icon className="h-4 w-4" />
      </span>
      <p className="m-0 text-sm font-semibold" style={{ color: "var(--ei-text)" }}>
        {title}
      </p>
      {body ? (
        <p className="m-0 text-xs ei-muted" style={{ lineHeight: 1.45 }}>
          {body}
        </p>
      ) : null}
      {action}
    </div>
  );
}

/** Forbidden / unavailable notice with an optional retry. */
export function EiNotice({ kind, message, retryLabel, onRetry }: { kind: "forbidden" | "error"; message: string; retryLabel: string; onRetry?: () => void }) {
  const Icon = kind === "forbidden" ? Lock : AlertTriangle;
  return (
    <div className="flex flex-col items-start gap-2" role={kind === "error" ? "alert" : "status"} data-testid={`ei-${kind}`}>
      <span className="ei-plate" data-tone={kind === "forbidden" ? "amber" : "rose"} style={{ width: 34, height: 34, borderRadius: 10 }} aria-hidden="true">
        <Icon className="h-4 w-4" />
      </span>
      <p className="m-0 text-xs ei-muted" style={{ lineHeight: 1.45 }}>
        {message}
      </p>
      {kind === "error" && onRetry ? (
        <button type="button" className="ei-btn" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {retryLabel}
        </button>
      ) : null}
    </div>
  );
}
