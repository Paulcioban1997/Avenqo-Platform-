"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { clusterPoints, suggestMapScale, type GeoPoint } from "./map-scale";

export interface ActivityMapMarker extends GeoPoint {
  id: string;
  name: string;
  layer: string;
}

interface TenantActivityMapProps {
  markers: ActivityMapMarker[];
  selectedId?: string | null;
  heatmap?: boolean;
  ariaLabel: string;
  emptyMessage: string;
  onSelect?: (marker: ActivityMapMarker) => void;
}

function project(latitude: number, longitude: number, width: number, height: number, view: {
  centerLat: number;
  centerLng: number;
  zoom: number;
}) {
  const x = ((longitude - view.centerLng) * view.zoom + 180) / 360 * width;
  const y = ((view.centerLat - latitude) * view.zoom + 90) / 180 * height;
  return { x, y };
}

export function TenantActivityMap({
  markers,
  selectedId,
  heatmap = false,
  ariaLabel,
  emptyMessage,
  onSelect,
}: TenantActivityMapProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const fitted = useMemo(() => suggestMapScale(markers), [markers]);
  const [zoomBoost, setZoomBoost] = useState(1);
  const [pan, setPan] = useState({ lat: 0, lng: 0 });
  const drag = useRef<{ x: number; y: number; lat: number; lng: number } | null>(null);

  const view = useMemo(() => {
    const span = Math.max(fitted.span, 0.04);
    const zoom = Math.min(80, Math.max(1, 18 / span)) * zoomBoost;
    return {
      centerLat: (fitted.center?.latitude ?? 20) + pan.lat,
      centerLng: (fitted.center?.longitude ?? 0) + pan.lng,
      zoom,
    };
  }, [fitted, pan, zoomBoost]);

  const clustered = useMemo(() => {
    const cell = view.zoom > 20 ? 0 : view.zoom > 8 ? 0.35 : 2.5;
    return clusterPoints(markers, cell);
  }, [markers, view.zoom]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = hostRef.current;
    if (!canvas || !host) return;
    const width = host.clientWidth || 640;
    const height = Math.max(280, Math.round(width * 0.52));
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#071426";
    ctx.fillRect(0, 0, width, height);
    ctx.strokeStyle = "rgba(125, 211, 252, 0.12)";
    for (let lng = -180; lng <= 180; lng += 30) {
      const a = project(80, lng, width, height, view);
      const b = project(-80, lng, width, height, view);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }
    if (heatmap) {
      for (const marker of markers) {
        const { x, y } = project(marker.latitude, marker.longitude, width, height, view);
        const gradient = ctx.createRadialGradient(x, y, 2, x, y, 28);
        gradient.addColorStop(0, "rgba(34, 211, 238, 0.45)");
        gradient.addColorStop(1, "rgba(34, 211, 238, 0)");
        ctx.fillStyle = gradient;
        ctx.beginPath();
        ctx.arc(x, y, 28, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    for (const cluster of clustered) {
      const { x, y } = project(cluster.latitude, cluster.longitude, width, height, view);
      const selected = cluster.members.some((member) => member.id === selectedId);
      ctx.fillStyle = selected ? "#fbbf24" : "#22d3ee";
      ctx.beginPath();
      ctx.arc(x, y, cluster.count > 1 ? 11 : 6, 0, Math.PI * 2);
      ctx.fill();
      if (cluster.count > 1) {
        ctx.fillStyle = "#04101d";
        ctx.font = "11px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(String(cluster.count), x, y + 4);
      }
    }
  }, [clustered, heatmap, markers, selectedId, view]);

  const handleClick = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas || !onSelect) return;
    const rect = canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    let nearest: ActivityMapMarker | null = null;
    let best = 16;
    for (const cluster of clustered) {
      const point = project(cluster.latitude, cluster.longitude, canvas.width, canvas.height, view);
      const distance = Math.hypot(point.x - x, point.y - y);
      if (distance < best) {
        best = distance;
        nearest = cluster.members[0] ?? null;
      }
    }
    if (nearest) onSelect(nearest);
  };

  return (
    <div ref={hostRef} className="relative overflow-hidden rounded-3xl border border-cyan-400/20 bg-[#071426]">
      <canvas
        ref={canvasRef}
        role="img"
        aria-label={ariaLabel}
        className="block h-auto w-full cursor-grab"
        onClick={handleClick}
        onPointerDown={(event) => {
          drag.current = { x: event.clientX, y: event.clientY, lat: pan.lat, lng: pan.lng };
        }}
        onPointerMove={(event) => {
          if (!drag.current) return;
          const canvas = canvasRef.current;
          if (!canvas) return;
          const dx = event.clientX - drag.current.x;
          const dy = event.clientY - drag.current.y;
          setPan({
            lng: drag.current.lng - (dx / canvas.width) * (360 / view.zoom),
            lat: drag.current.lat + (dy / canvas.height) * (180 / view.zoom),
          });
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
      />
      {markers.length === 0 ? (
        <p className="absolute inset-x-4 bottom-4 rounded-xl bg-black/50 p-3 text-sm text-cyan-50">{emptyMessage}</p>
      ) : null}
      <div className="absolute right-3 top-3 flex flex-col gap-2">
        <button type="button" className="rounded-lg bg-white/10 px-2 py-1 text-white" onClick={() => setZoomBoost((value) => Math.min(8, value * 1.3))} aria-label="Zoom in">+</button>
        <button type="button" className="rounded-lg bg-white/10 px-2 py-1 text-white" onClick={() => setZoomBoost((value) => Math.max(0.4, value / 1.3))} aria-label="Zoom out">−</button>
        <button
          type="button"
          className="rounded-lg bg-white/10 px-2 py-1 text-xs text-white"
          onClick={() => {
            setZoomBoost(1);
            setPan({ lat: 0, lng: 0 });
          }}
        >
          {fitted.scale}
        </button>
        <button
          type="button"
          className="rounded-lg bg-white/10 px-2 py-1 text-xs text-white"
          onClick={() => void hostRef.current?.requestFullscreen()}
          aria-label="Full screen"
        >
          ⛶
        </button>
      </div>
    </div>
  );
}
