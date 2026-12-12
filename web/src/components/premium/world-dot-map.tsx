"use client";

import React, { useMemo, useRef, useState, useEffect } from "react";
import {
  LAND_MASK_COLS,
  LAND_MASK_LAT_BOTTOM,
  LAND_MASK_LAT_TOP,
  LAND_MASK_ROWS,
  isLand,
} from "./land-mask";

export interface MapMarker {
  label: string;
  lat: number;
  lon: number;
  weight: number;
  caption: string;
}

/** Dot-matrix world map built from a land mask derived from the public-domain Natural Earth day texture. Markers are real regional sales only. */
export function WorldDotMap({ markers, ariaLabel }: { markers: MapMarker[]; ariaLabel: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [active, setActive] = useState<string | null>(null);

  useEffect(() => {
    const node = wrapRef.current;
    if (!node) return undefined;
    const update = () => setSize({ width: node.clientWidth, height: node.clientHeight });
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(node);
    return () => observer?.disconnect();
  }, []);

  const projection = useMemo(() => {
    const { width, height } = size;
    if (!width || !height) return null;
    const aspect = LAND_MASK_COLS / LAND_MASK_ROWS;
    let drawW = width;
    let drawH = width / aspect;
    if (drawH > height) {
      drawH = height;
      drawW = height * aspect;
    }
    const left = (width - drawW) / 2;
    const top = (height - drawH) / 2;
    const project = (lat: number, lon: number) => ({
      x: left + ((lon + 180) / 360) * drawW,
      y: top + ((LAND_MASK_LAT_TOP - lat) / (LAND_MASK_LAT_TOP - LAND_MASK_LAT_BOTTOM)) * drawH,
    });
    return { left, top, drawW, drawH, project };
  }, [size]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !projection) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = size.width * ratio;
    canvas.height = size.height * ratio;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, size.width, size.height);
    const styles = getComputedStyle(canvas);
    const primary = styles.getPropertyValue("--pw-primary").trim() || "#0076ff";
    const cellW = projection.drawW / LAND_MASK_COLS;
    const cellH = projection.drawH / LAND_MASK_ROWS;
    const radius = Math.max(0.7, Math.min(cellW, cellH) * 0.34);
    ctx.fillStyle = primary;
    for (let row = 0; row < LAND_MASK_ROWS; row += 1) {
      for (let col = 0; col < LAND_MASK_COLS; col += 1) {
        if (!isLand(col, row)) continue;
        ctx.globalAlpha = 0.28 + ((row * 7 + col * 3) % 5) * 0.09;
        ctx.beginPath();
        ctx.arc(projection.left + (col + 0.5) * cellW, projection.top + (row + 0.5) * cellH, radius, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }, [projection, size]);

  const maxWeight = Math.max(...markers.map((marker) => marker.weight), 1);

  return (
    <div ref={wrapRef} className="relative size-full min-h-24" role="img" aria-label={ariaLabel}>
      <canvas ref={canvasRef} className="absolute inset-0 size-full" aria-hidden="true" />
      {projection && markers.map((marker) => {
        const { x, y } = projection.project(marker.lat, marker.lon);
        const diameter = 7 + (marker.weight / maxWeight) * 11;
        const shown = active === marker.label;
        return (
          <button
            key={marker.label}
            type="button"
            aria-label={`${marker.label} ${marker.caption}`}
            onMouseEnter={() => setActive(marker.label)}
            onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(marker.label)}
            onBlur={() => setActive(null)}
            className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
            style={{ left: x, top: y, width: diameter, height: diameter, background: "radial-gradient(circle, #fff 0%, var(--pw-accent) 38%, color-mix(in srgb, var(--pw-accent) 0%, transparent) 72%)", boxShadow: "0 0 12px var(--pw-accent)" }}
          >
            {shown && (
              <span className="pointer-events-none absolute bottom-full start-1/2 z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded-md border border-(--pw-border) bg-(--pw-card-solid) px-2 py-1 text-[10px] font-semibold text-(--pw-text) shadow-lg">
                {marker.label} · {marker.caption}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
