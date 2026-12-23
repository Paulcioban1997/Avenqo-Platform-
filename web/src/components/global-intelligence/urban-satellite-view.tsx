"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Compass, Crosshair, Minus, Package, Plus, Truck } from "lucide-react";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import type { EarthArc, EarthMarker } from "./earth-globe";

interface UrbanSatelliteViewProps {
  locale: string;
  center: { latitude: number; longitude: number };
  city: string | null;
  region?: string | null;
  country: string;
  markers: EarthMarker[];
  arcs?: EarthArc[];
  selectedMarkerId?: string | null;
  onSelectMarker?: (marker: EarthMarker) => void;
  onBackToWorld: () => void;
  onBreadcrumbLevel?: (level: "world" | "country" | "region" | "city") => void;
}

const TILE_SIZE = 256;

function latLngToWorldPx(lat: number, lng: number, zoom: number) {
  const clampedLat = Math.max(-85.0511, Math.min(85.0511, lat));
  const scale = TILE_SIZE * Math.pow(2, zoom);
  const x = ((lng + 180) / 360) * scale;
  const sinLat = Math.sin((clampedLat * Math.PI) / 180);
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
  return { x, y };
}

function worldPxToLatLng(x: number, y: number, zoom: number) {
  const scale = TILE_SIZE * Math.pow(2, zoom);
  const lng = (x / scale) * 360 - 180;
  const n = Math.PI - (2 * Math.PI * y) / scale;
  const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
  return { latitude: Math.max(-85, Math.min(85, lat)), longitude: Math.max(-180, Math.min(180, lng)) };
}

function scaleLabelForZoom(latitude: number, zoom: number): string {
  const metersPerPx = (156543.03392 * Math.cos((latitude * Math.PI) / 180)) / Math.pow(2, zoom);
  const meters100Px = metersPerPx * 96;
  if (meters100Px >= 1000) {
    const km = meters100Px / 1000;
    return km >= 10 ? `${Math.round(km)} km` : `${km.toFixed(1)} km`;
  }
  return `${Math.round(meters100Px / 10) * 10} m`;
}

/**
 * High-resolution in-place urban satellite map view matching Maquette C.
 * Zero extra npm dependencies — uses Esri World Imagery tiles with Carto labels
 * and OpenStreetMap fallback, inside the exact same interactive frame as EarthGlobe.
 */
export function UrbanSatelliteView({
  locale,
  center,
  city,
  region,
  country,
  markers,
  arcs = [],
  selectedMarkerId,
  onSelectMarker,
  onBackToWorld,
  onBreadcrumbLevel,
}: UrbanSatelliteViewProps) {
  const t = useCallback((fr: string, en: string) => globalV3Text(locale, fr, en), [locale]);
  const containerRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 840, height: 500 });
  const [zoom, setZoom] = useState(12);
  const [viewCenter, setViewCenter] = useState(center);
  const [useOsmFallback, setUseOsmFallback] = useState(false);
  const dragRef = useRef<{ x: number; y: number; startPx: { x: number; y: number } } | null>(null);

  useEffect(() => {
    setViewCenter(center);
    setZoom(12);
  }, [center.latitude, center.longitude]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const update = () => setSize({ width: Math.max(el.clientWidth, 320), height: Math.max(el.clientHeight, 320) });
    update();
    const obs = new ResizeObserver(update);
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const centerPx = useMemo(() => latLngToWorldPx(viewCenter.latitude, viewCenter.longitude, zoom), [viewCenter, zoom]);
  const maxTile = Math.pow(2, zoom);

  const tiles = useMemo(() => {
    const halfW = size.width / 2;
    const halfH = size.height / 2;
    const minTileX = Math.floor((centerPx.x - halfW) / TILE_SIZE);
    const maxTileX = Math.floor((centerPx.x + halfW) / TILE_SIZE);
    const minTileY = Math.max(0, Math.floor((centerPx.y - halfH) / TILE_SIZE));
    const maxTileY = Math.min(maxTile - 1, Math.floor((centerPx.y + halfH) / TILE_SIZE));

    const list: Array<{ key: string; left: number; top: number; imgUrl: string; labelUrl: string | null }> = [];
    for (let tx = minTileX; tx <= maxTileX; tx++) {
      const wrappedX = ((tx % maxTile) + maxTile) % maxTile;
      for (let ty = minTileY; ty <= maxTileY; ty++) {
        const left = tx * TILE_SIZE - (centerPx.x - halfW);
        const top = ty * TILE_SIZE - (centerPx.y - halfH);
        const imgUrl = useOsmFallback
          ? `https://tile.openstreetmap.org/${zoom}/${wrappedX}/${ty}.png`
          : `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${zoom}/${ty}/${wrappedX}`;
        const labelUrl = useOsmFallback
          ? null
          : `https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/${zoom}/${ty}/${wrappedX}`;
        list.push({ key: `${zoom}-${tx}-${ty}-${useOsmFallback ? "osm" : "sat"}`, left, top, imgUrl, labelUrl });
      }
    }
    return list;
  }, [centerPx, maxTile, size.height, size.width, useOsmFallback, zoom]);

  const project = useCallback(
    (lat: number, lng: number) => {
      const px = latLngToWorldPx(lat, lng, zoom);
      return {
        x: px.x - (centerPx.x - size.width / 2),
        y: px.y - (centerPx.y - size.height / 2),
      };
    },
    [centerPx, size.height, size.width, zoom],
  );

  const visibleMarkers = useMemo(() => {
    return markers
      .filter((m) => Number.isFinite(m.latitude) && Number.isFinite(m.longitude))
      .map((m) => ({ marker: m, pos: project(m.latitude, m.longitude) }))
      .filter(({ pos }) => pos.x >= -60 && pos.x <= size.width + 60 && pos.y >= -60 && pos.y <= size.height + 60);
  }, [markers, project, size.height, size.width]);

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    dragRef.current = { x: e.clientX, y: e.clientY, startPx: centerPx };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current) return;
    const dx = e.clientX - dragRef.current.x;
    const dy = e.clientY - dragRef.current.y;
    setViewCenter(worldPxToLatLng(dragRef.current.startPx.x - dx, dragRef.current.startPx.y - dy, zoom));
  };
  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    dragRef.current = null;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      // Ignore
    }
  };

  return (
    <div
      ref={containerRef}
      data-testid="urban-satellite-view"
      className="relative h-[clamp(360px,46vw,540px)] min-h-0 overflow-hidden rounded-3xl border border-cyan-400/30 bg-[#071426] select-none shadow-2xl shadow-cyan-950/30"
    >
      {/* Interactive satellite tile plane */}
      <div
        className="absolute inset-0 cursor-grab active:cursor-grabbing"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onWheel={(e) => {
          e.preventDefault();
          setZoom((z) => Math.max(3, Math.min(16, z + (e.deltaY < 0 ? 1 : -1))));
        }}
      >
        {tiles.map((tile) => (
          <div
            key={tile.key}
            className="pointer-events-none absolute"
            style={{ left: tile.left, top: tile.top, width: TILE_SIZE, height: TILE_SIZE }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={tile.imgUrl}
              alt=""
              width={TILE_SIZE}
              height={TILE_SIZE}
              className="block h-full w-full object-cover"
              onError={() => {
                if (!useOsmFallback) setUseOsmFallback(true);
              }}
            />
            {tile.labelUrl && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={tile.labelUrl}
                alt=""
                width={TILE_SIZE}
                height={TILE_SIZE}
                className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-90"
              />
            )}
          </div>
        ))}
        {/* Subtle Cosmic tint overlay for high legibility */}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#041022]/35 via-transparent to-[#041022]/55" />
      </div>

      {/* Real origin-destination route lines ONLY when arcs exist */}
      {arcs.length > 0 && (
        <svg className="pointer-events-none absolute inset-0 h-full w-full">
          {arcs.map((arc) => {
            const p1 = project(arc.fromLat, arc.fromLng);
            const p2 = project(arc.toLat, arc.toLng);
            return (
              <line
                key={arc.id}
                x1={p1.x}
                y1={p1.y}
                x2={p2.x}
                y2={p2.y}
                stroke={arc.color ?? (arc.kind === "delivery" ? "#a855f7" : "#22d3ee")}
                strokeWidth={3}
                strokeDasharray="6 4"
                strokeLinecap="round"
              />
            );
          })}
        </svg>
      )}

      {/* Clickable markers */}
      {visibleMarkers.map(({ marker, pos }) => {
        const isSelected = marker.id === selectedMarkerId;
        const isDelivery = marker.layer === "deliveries";
        return (
          <button
            key={marker.id}
            type="button"
            onClick={() => onSelectMarker?.(marker)}
            style={{ left: pos.x, top: pos.y }}
            className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 p-2 shadow-lg transition hover:scale-110 ${
              isSelected
                ? "z-20 scale-125 border-white bg-purple-600/95 text-white ring-4 ring-purple-400/40"
                : isDelivery
                  ? "z-10 border-purple-200 bg-purple-600/85 text-white"
                  : "z-10 border-cyan-100 bg-cyan-500/90 text-slate-950"
            }`}
            title={marker.name}
            aria-label={marker.name}
          >
            {isDelivery ? <Truck size={14} /> : <Package size={14} />}
          </button>
        );
      })}

      {/* Top bar: Back to world + Breadcrumb matching Maquette C */}
      <div className="absolute inset-x-3.5 top-3.5 z-30 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-cyan-300/30 bg-slate-950/80 px-2.5 py-1.5 text-xs text-white backdrop-blur">
          <button
            type="button"
            onClick={onBackToWorld}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-1 font-bold text-white shadow-sm hover:opacity-95"
          >
            <ArrowLeft size={13} />
            {t("Retour au monde", "Back to world")}
          </button>
          <span className="text-slate-400">/</span>
          <button
            type="button"
            onClick={() => (onBreadcrumbLevel ? onBreadcrumbLevel("world") : onBackToWorld())}
            className="text-cyan-200 hover:underline"
          >
            {t("Monde", "World")}
          </button>
          <span className="text-slate-500">/</span>
          <button
            type="button"
            onClick={() => (onBreadcrumbLevel ? onBreadcrumbLevel("country") : setZoom(5))}
            className="text-cyan-200 hover:underline"
          >
            {country}
          </button>
          {region && (
            <>
              <span className="text-slate-500">/</span>
              <button
                type="button"
                onClick={() => (onBreadcrumbLevel ? onBreadcrumbLevel("region") : setZoom(8))}
                className="text-cyan-200 hover:underline"
              >
                {region}
              </button>
            </>
          )}
          {city && (
            <>
              <span className="text-slate-500">/</span>
              <span className="font-bold text-cyan-300">{city}</span>
            </>
          )}
        </div>

        {/* Interactive Compass */}
        <div className="flex size-14 flex-col items-center justify-center rounded-full border border-cyan-300/35 bg-slate-950/80 text-cyan-100 backdrop-blur">
          <span className="text-[10px] font-extrabold leading-none text-cyan-300">N</span>
          <Compass size={19} className="my-0.5 text-cyan-200" />
          <span className="font-mono text-[9px] leading-none text-cyan-200/80">000°</span>
        </div>
      </div>

      {/* Left zoom controls */}
      <div className="absolute start-3.5 top-20 z-30 flex flex-col gap-1.5">
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(16, z + 1))}
          aria-label={t("Zoom avant", "Zoom in")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/80 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Plus size={15} />
        </button>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.max(3, z - 1))}
          aria-label={t("Zoom arrière", "Zoom out")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/80 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Minus size={15} />
        </button>
        <button
          type="button"
          onClick={() => {
            setViewCenter(center);
            setZoom(12);
          }}
          aria-label={t("Recentrer", "Recenter")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/80 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Crosshair size={15} />
        </button>
      </div>

      {/* Bottom scale bar & required attribution */}
      <div className="absolute inset-x-3.5 bottom-3 z-30 flex flex-wrap items-center justify-between gap-2 text-[10px]">
        <div className="flex items-center gap-3 rounded-xl border border-cyan-300/20 bg-slate-950/80 px-3 py-1.5 text-cyan-100 backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-cyan-400" />
            {t("Commande (géolocalisée)", "Order (geolocated)")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-purple-400" />
            {t("Livraison (géolocalisée)", "Delivery (geolocated)")}
          </span>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-white/10 bg-slate-950/80 px-2.5 py-1 text-slate-300 backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-10 bg-cyan-300" />
            {scaleLabelForZoom(viewCenter.latitude, zoom)}
          </span>
          <span aria-hidden>·</span>
          <span>
            {useOsmFallback ? "© OpenStreetMap contributors" : "Esri World Imagery & Labels"}
          </span>
        </div>
      </div>
    </div>
  );
}
