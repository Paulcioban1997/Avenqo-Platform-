"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Compass,
  Crosshair,
  History,
  Layers,
  Minus,
  Package,
  Plus,
  Radio,
  Truck,
} from "lucide-react";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import type { EarthArc, EarthMarker } from "./earth-globe";
import { TILE_SIZE, latLngToWorldPx, worldPxToLatLng, nearestWorldDelta, isMercatorLocation } from "@/lib/urban-map-projection";

interface UrbanSatelliteViewProps {
  locale: string;
  center: { latitude: number; longitude: number };
  initialZoom?: number;
  city: string | null;
  continent?: string | null;
  region?: string | null;
  country: string;
  activeTab?: "history" | "live";
  onSwitchTab?: (tab: "history" | "live") => void;
  markers: EarthMarker[];
  arcs?: EarthArc[];
  selectedMarkerId?: string | null;
  onSelectMarker?: (marker: EarthMarker) => void;
  onBackToWorld: () => void;
  onBreadcrumbLevel?: (level: "world" | "continent" | "country" | "region" | "city") => void;
}

function scaleLabelForZoom(latitude: number, zoom: number): string {
  const metersPerPx = (156543.03392 * Math.cos((latitude * Math.PI) / 180)) / Math.pow(2, zoom);
  const meters100Px = metersPerPx * 40;
  if (meters100Px >= 1000) {
    const km = meters100Px / 1000;
    return km >= 10 ? `${Math.round(km)} km` : `${km.toFixed(1)} km`;
  }
  return `${Math.round(meters100Px / 10) * 10} m`;
}

/**
 * High-resolution Google-Earth-style satellite view (Continent -> Country -> Region -> City/Street).
 * Uses ONLY free imagery tiles (Esri World Imagery + World Boundaries & Places, with OSM fallback).
 * Supports smooth 2D / 3D aerial perspective tilt, interactive rotating compass, and in-place
 * Historical <-> Live toggle inside the same Cosmic frame.
 */
export function UrbanSatelliteView({
  locale,
  center,
  initialZoom = 12,
  city,
  continent,
  region,
  country,
  activeTab,
  onSwitchTab,
  markers,
  arcs = [],
  selectedMarkerId,
  onSelectMarker,
  onBackToWorld,
  onBreadcrumbLevel,
}: UrbanSatelliteViewProps) {
  const t = useCallback((fr: string, en: string) => globalV3Text(locale, fr, en), [locale]);
  const containerRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 900, height: 560 });
  const [zoom, setZoom] = useState(initialZoom);
  const [viewCenter, setViewCenter] = useState(center);
  const [useOsmFallback, setUseOsmFallback] = useState(false);
  const [tilt3d, setTilt3d] = useState(false);
  const [headingDeg, setHeadingDeg] = useState(0);
  const dragRef = useRef<{ x: number; y: number; startPx: { x: number; y: number } } | null>(null);

  useEffect(() => {
    setViewCenter(center);
    setZoom(initialZoom);
  }, [center.latitude, center.longitude, initialZoom]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const update = () => setSize({ width: Math.max(el.clientWidth, 320), height: Math.max(el.clientHeight, 360) });
    update();
    const obs = new ResizeObserver(update);
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const centerPx = useMemo(() => latLngToWorldPx(viewCenter.latitude, viewCenter.longitude, zoom), [viewCenter, zoom]);
  const maxTile = Math.pow(2, zoom);

  const tiles = useMemo(() => {
    const padX = tilt3d ? size.width * 0.28 : 0;
    const padY = tilt3d ? size.height * 0.35 : 0;
    const halfW = size.width / 2 + padX;
    const halfH = size.height / 2 + padY;
    const minTileX = Math.floor((centerPx.x - halfW) / TILE_SIZE);
    const maxTileX = Math.floor((centerPx.x + halfW) / TILE_SIZE);
    const minTileY = Math.max(0, Math.floor((centerPx.y - halfH) / TILE_SIZE));
    const maxTileY = Math.min(maxTile - 1, Math.floor((centerPx.y + halfH) / TILE_SIZE));

    const list: Array<{ key: string; left: number; top: number; imgUrl: string; labelUrl: string | null }> = [];
    for (let tx = minTileX; tx <= maxTileX; tx++) {
      const wrappedX = ((tx % maxTile) + maxTile) % maxTile;
      for (let ty = minTileY; ty <= maxTileY; ty++) {
        const left = tx * TILE_SIZE - (centerPx.x - size.width / 2);
        const top = ty * TILE_SIZE - (centerPx.y - size.height / 2);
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
  }, [centerPx, maxTile, size.height, size.width, tilt3d, useOsmFallback, zoom]);

  const project = useCallback(
    (lat: number, lng: number) => {
      const px = latLngToWorldPx(lat, lng, zoom);
      return {
        x: nearestWorldDelta(px.x, centerPx.x, zoom) + size.width / 2,
        y: px.y - (centerPx.y - size.height / 2),
      };
    },
    [centerPx, size.height, size.width, zoom],
  );

  const visibleMarkers = useMemo(() => {
    return markers
      .filter((m) => isMercatorLocation(m.latitude, m.longitude))
      .map((m) => ({ marker: m, pos: project(m.latitude, m.longitude) }))
      .filter(({ pos }) => pos.x >= -80 && pos.x <= size.width + 80 && pos.y >= -80 && pos.y <= size.height + 80);
  }, [markers, project, size.height, size.width]);

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button")) return;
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

  const applyZoom = (nextZoom: number) => {
    if (nextZoom <= 2) {
      onBackToWorld();
      return;
    }
    setZoom(Math.max(3, Math.min(17, nextZoom)));
  };

  const jumpLevel = (level: "world" | "continent" | "country" | "region" | "city") => {
    if (onBreadcrumbLevel) onBreadcrumbLevel(level);
    if (level === "world") {
      onBackToWorld();
    } else if (level === "continent") {
      setZoom(3);
    } else if (level === "country") {
      setZoom(5);
    } else if (level === "region") {
      setZoom(8);
    } else {
      setViewCenter(center);
      setZoom(13);
    }
  };

  return (
    <div
      ref={containerRef}
      data-testid="urban-satellite-view"
      className="relative h-[clamp(440px,62vh,680px)] min-h-0 overflow-hidden rounded-3xl border border-cyan-400/30 bg-[#071426] select-none shadow-2xl shadow-cyan-950/30"
    >
      {!isMercatorLocation(center.latitude, center.longitude) && <p role="note" className="absolute inset-x-3 top-20 z-30 rounded-xl bg-slate-950/90 p-3 text-sm text-white">{t("Imagerie urbaine indisponible à cette latitude ; retour au globe pour la position exacte.", "Urban imagery unavailable at this latitude; return to the globe for the exact position.")}</p>}
      {/* Perspective projection of raster imagery; not a building or terrain mesh. */}
      <div
        className="absolute inset-0 cursor-grab active:cursor-grabbing"
        style={{
          perspective: tilt3d ? "980px" : undefined,
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onWheel={(e) => {
          e.preventDefault();
          applyZoom(zoom + (e.deltaY < 0 ? 1 : -1));
        }}
      >
        <div
          className="absolute inset-0 transition-transform duration-500 ease-out"
          style={{
            transform: tilt3d
              ? `rotateX(38deg) rotateZ(${headingDeg}deg) scale(1.28)`
              : headingDeg !== 0
                ? `rotateZ(${headingDeg}deg)`
                : undefined,
            transformOrigin: "center 55%",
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

          {/* Animated dashed route lines ONLY for real geolocated arcs */}
          {arcs.length > 0 && (
            <svg className="pointer-events-none absolute inset-0 h-full w-full">
              {arcs.map((arc) => {
                if (!isMercatorLocation(arc.fromLat, arc.fromLng) || !isMercatorLocation(arc.toLat, arc.toLng)) return null;
                const p1 = project(arc.fromLat, arc.fromLng);
                const p2 = project(arc.toLat, arc.toLng);
                if (Math.abs(p1.x - p2.x) > TILE_SIZE * 2 ** zoom / 2) return null;
                return (
                  <line
                    key={arc.id}
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke={arc.color ?? (arc.kind === "delivery" ? "#a855f7" : "#22d3ee")}
                    strokeWidth={3}
                    strokeDasharray="7 5"
                    strokeLinecap="round"
                  />
                );
              })}
            </svg>
          )}

          {/* Clickable pulsing markers */}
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
                    ? "z-20 scale-125 border-white bg-purple-600/95 text-white ring-4 ring-cyan-400/50"
                    : isDelivery
                      ? "z-10 border-purple-200 bg-purple-600/85 text-white"
                      : "z-10 border-cyan-100 bg-cyan-500/90 text-slate-950"
                }`}
                title={marker.name}
                aria-label={marker.name}
              >
                {activeTab === "live" && (
                  <span className="pointer-events-none absolute -inset-2 animate-ping rounded-full bg-cyan-400/40" />
                )}
                {isDelivery ? <Truck size={14} /> : <Package size={14} />}
              </button>
            );
          })}
        </div>

        {/* Subtle Cosmic vignette overlay for crisp UI readability */}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#041022]/40 via-transparent to-[#041022]/55" />
      </div>

      {/* Top bar: Back to world + Breadcrumb + optional in-place Historical/Live switch */}
      <div className="pointer-events-none absolute inset-x-3.5 top-3.5 z-30 flex flex-wrap items-start justify-between gap-2">
        <div className="pointer-events-auto flex min-w-0 max-w-full flex-wrap items-center gap-1.5 rounded-2xl border border-cyan-300/30 bg-[#040d1b]/85 px-2.5 py-1.5 text-xs text-white backdrop-blur">
          <button
            type="button"
            onClick={onBackToWorld}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-1 font-bold text-white shadow-sm hover:opacity-95"
          >
            <ArrowLeft size={13} />
            {t("Retour au monde", "Back to world")}
          </button>
          <span className="text-slate-500">/</span>
          <button type="button" onClick={() => jumpLevel("world")} className="text-cyan-200 hover:underline">
            {t("Monde", "World")}
          </button>
          <span className="text-slate-500">/</span>
          {continent && (
            <>
              <span aria-hidden="true">/</span>
              <button type="button" onClick={() => jumpLevel("continent")} className="text-cyan-200 hover:underline">{continent}</button>
            </>
          )}
          <button type="button" onClick={() => jumpLevel("country")} className="text-cyan-200 hover:underline">
            {country}
          </button>
          {region && (
            <>
              <span className="text-slate-500">/</span>
              <button type="button" onClick={() => jumpLevel("region")} className="text-cyan-200 hover:underline">
                {region}
              </button>
            </>
          )}
          {city && (
            <>
              <span className="text-slate-500">/</span>
              <button type="button" onClick={() => jumpLevel("city")} className="font-bold text-cyan-300 hover:underline">
                {city}
              </button>
            </>
          )}
        </div>

        <div className="pointer-events-auto flex shrink-0 items-center gap-2">
          {activeTab && onSwitchTab && (
            <div className="inline-flex rounded-xl border border-cyan-300/30 bg-[#040d1b]/85 p-0.5 text-[11px] backdrop-blur">
              <button
                type="button"
                onClick={() => onSwitchTab("history")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-bold transition ${
                  activeTab === "history" ? "bg-[#0076FF] text-white" : "text-slate-300 hover:text-white"
                }`}
              >
                <History size={11} />
                {t("Historique", "History")}
              </button>
              <button
                type="button"
                onClick={() => onSwitchTab("live")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-bold transition ${
                  activeTab === "live" ? "bg-emerald-500 text-slate-950" : "text-slate-300 hover:text-white"
                }`}
              >
                <Radio size={11} />
                {t("Live", "Live")}
              </button>
            </div>
          )}

          {/* Interactive North Compass */}
          <button
            type="button"
            onClick={() => {
              setHeadingDeg(0);
              setTilt3d(false);
            }}
            title={t("Réorienter vers le Nord", "Reset North")}
            aria-label={t("Boussole : réorienter vers le Nord", "Compass: reset North")}
            className="flex size-12 flex-col items-center justify-center rounded-full border border-cyan-300/35 bg-[#040d1b]/85 text-cyan-100 backdrop-blur transition hover:border-cyan-300/70"
          >
            <span className="text-[9px] font-extrabold leading-none text-cyan-300">N</span>
            <Compass
              size={16}
              className="my-0.5 text-cyan-200 transition-transform duration-300"
              style={{ transform: `rotate(${headingDeg}deg)` }}
            />
            <span className="font-mono text-[8px] leading-none text-cyan-200/80">
              {String((headingDeg + 360) % 360).padStart(3, "0")}°
            </span>
          </button>
        </div>
      </div>

      {/* Left zoom & 3D satellite tilt controls — vertically centered to never collide with wrapped top bar */}
      <div className="absolute start-3.5 top-1/2 z-30 flex -translate-y-1/2 flex-col gap-1.5">
        <button
          type="button"
          onClick={() => applyZoom(zoom + 1)}
          aria-label={t("Zoom avant", "Zoom in")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-[#040d1b]/85 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Plus size={15} />
        </button>
        <button
          type="button"
          onClick={() => applyZoom(zoom - 1)}
          aria-label={t("Zoom arrière", "Zoom out")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-[#040d1b]/85 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Minus size={15} />
        </button>
        <button
          type="button"
          onClick={() => {
            setViewCenter(center);
            setZoom(13);
          }}
          aria-label={t("Recentrer", "Recenter")}
          className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-[#040d1b]/85 text-white backdrop-blur hover:bg-blue-600/80"
        >
          <Crosshair size={15} />
        </button>
        <button
          type="button"
          onClick={() => setTilt3d((v) => !v)}
          aria-pressed={tilt3d}
          title={tilt3d ? t("Vue 2D satellite", "2D satellite view") : t("Vue satellite inclinée", "Tilt satellite imagery")}
          className={`flex size-9 items-center justify-center rounded-xl border text-[10px] font-extrabold backdrop-blur transition ${
            tilt3d
              ? "border-cyan-300 bg-cyan-500 text-slate-950"
              : "border-cyan-300/25 bg-[#040d1b]/85 text-cyan-100 hover:bg-blue-600/80"
          }`}
        >
          <Layers size={14} className="sr-only" />
          {tilt3d ? "↗" : "2D"}
        </button>
      </div>

      {/* Bottom scale bar & required free-imagery attribution */}
      <div className="absolute inset-x-3.5 bottom-3 z-30 flex flex-wrap items-center justify-between gap-2 text-[10px]">
        <div className="flex items-center gap-3 rounded-xl border border-cyan-300/20 bg-[#040d1b]/85 px-3 py-1.5 text-cyan-100 backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-cyan-400" />
            {t("Commande", "Order")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-purple-400" />
            {t("Livraison", "Delivery")}
          </span>
          <span className="font-mono text-cyan-300/90">z{zoom}</span>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-white/10 bg-[#040d1b]/85 px-2.5 py-1 text-slate-300 backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-10 bg-cyan-300" />
            {tilt3d ? t("Perspective", "Perspective") : scaleLabelForZoom(viewCenter.latitude, zoom)}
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

