"use client";

import { useEffect, useRef, useState } from "react";
import { Crosshair, Expand, Minus, Moon, Pause, Play, Plus, Sun } from "lucide-react";
import * as THREE from "three";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { earthFixedDirection, formatZonedDateTime, isDaylightAt, solarDirectionFromUtc } from "./solar-position";

export interface EarthMarker {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  color?: string;
  city?: string | null;
  country?: string | null;
  timezone?: string | null;
}

export interface EarthArc {
  id: string;
  fromLat: number;
  fromLng: number;
  toLat: number;
  toLng: number;
  kind?: "delivery" | "relation";
  label?: string;
  color?: string;
}

export interface EarthFocusTarget {
  latitude: number;
  longitude: number;
  zoom?: number;
}

export interface EarthPulse {
  id: string;
  latitude: number;
  longitude: number;
  kind?: "sale" | "payment" | "delivery" | "warning" | "error";
  label?: string;
  createdAt?: number;
}

const PULSE_COLORS: Record<NonNullable<EarthPulse["kind"]>, string> = {
  sale: "#22d3ee",
  payment: "#10b981",
  delivery: "#a855f7",
  warning: "#f59e0b",
  error: "#ef4444",
};

interface EarthGlobeProps {
  markers: EarthMarker[];
  arcs?: EarthArc[];
  pulses?: EarthPulse[];
  paused?: boolean;
  focusTarget?: EarthFocusTarget | null;
  showLegend?: boolean;
  ariaLabel: string;
  emptyMessage: string;
  fallbackMessage?: string;
  onSelect?: (marker: EarthMarker) => void;
  className?: string;
}

function focusAngles(latitude: number, longitude: number) {
  const direction = earthFixedDirection(latitude, longitude);
  const yaw = -Math.atan2(direction.x, direction.z);
  const pitch = Math.asin(THREE.MathUtils.clamp(direction.y, -0.92, 0.92));
  return { x: THREE.MathUtils.clamp(pitch, -1.15, 1.15), y: yaw };
}

function globePosition(latitude: number, longitude: number, radius: number) {
  const direction = earthFixedDirection(latitude, longitude);
  return new THREE.Vector3(direction.x, direction.y, direction.z).multiplyScalar(radius);
}

function currentSunDirection(now: Date) {
  const direction = solarDirectionFromUtc(now);
  return new THREE.Vector3(direction.x, direction.y, direction.z);
}

export function EarthGlobe({
  markers,
  arcs = [],
  pulses = [],
  paused = false,
  focusTarget = null,
  showLegend = false,
  ariaLabel,
  emptyMessage,
  fallbackMessage = "3D rendering is unavailable on this device.",
  onSelect,
  className = "",
}: EarthGlobeProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const globeRef = useRef<THREE.Group | null>(null);
  const targetRotationRef = useRef<{ x: number; y: number } | null>(null);
  const targetZoomRef = useRef<number | null>(null);
  const fittedDistanceRef = useRef(3.25);
  const zoomFactorRef = useRef(1);
  const rotatingRef = useRef(!paused);
  const pausedRef = useRef(paused);
  const onSelectRef = useRef(onSelect);
  const [rotating, setRotating] = useState(!paused);
  const [clock, setClock] = useState(() => new Date());
  const [webglFailed, setWebglFailed] = useState(false);
  const { locale } = useLocale();
  const label = (french: string, english: string) => globalV3Text(locale, french, english);

  useEffect(() => {
    pausedRef.current = paused;
    rotatingRef.current = !paused;
  }, [paused]);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    if (!focusTarget) {
      targetRotationRef.current = null;
      targetZoomRef.current = null;
      return;
    }
    targetRotationRef.current = focusAngles(focusTarget.latitude, focusTarget.longitude);
    if (typeof focusTarget.zoom === "number") {
      targetZoomRef.current = THREE.MathUtils.clamp(focusTarget.zoom, 0.72, 1.65);
    }
  }, [focusTarget]);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const showFallback = () => {
      cameraRef.current = null;
      setWebglFailed(true);
    };
    if (!("WebGLRenderingContext" in window)) {
      showFallback();
      return;
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(0, 0, fittedDistanceRef.current);
    camera.lookAt(0, 0, 0);
    cameraRef.current = camera;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      showFallback();
      setWebglFailed(true);
      return;
    }
    setWebglFailed(false);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    host.appendChild(renderer.domElement);

    const globe = new THREE.Group();
    globe.rotation.x = THREE.MathUtils.degToRad(-8);
    globeRef.current = globe;
    scene.add(globe);

    const loader = new THREE.TextureLoader();
    const dayTexture = loader.load(
      "/earth/natural-earth-day.jpg",
      undefined,
      undefined,
      () => {
        showFallback();
      },
    );
    const nightTexture = loader.load(
      "/earth/natural-earth-night-lights.jpg",
      undefined,
      undefined,
      () => {
        showFallback();
      },
    );
    dayTexture.colorSpace = THREE.SRGBColorSpace;
    nightTexture.colorSpace = THREE.SRGBColorSpace;
    dayTexture.anisotropy = renderer.capabilities.getMaxAnisotropy();
    nightTexture.anisotropy = renderer.capabilities.getMaxAnisotropy();

    const earthMaterial = new THREE.ShaderMaterial({
      uniforms: {
        dayTexture: { value: dayTexture },
        nightTexture: { value: nightTexture },
        sunDirection: { value: currentSunDirection(new Date()) },
      },
      vertexShader: `
        varying vec2 vUv;
        varying vec3 vEarthFixedNormal;
        void main() {
          vUv = uv;
          vEarthFixedNormal = normalize(normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform sampler2D dayTexture;
        uniform sampler2D nightTexture;
        uniform vec3 sunDirection;
        varying vec2 vUv;
        varying vec3 vEarthFixedNormal;
        void main() {
          float sunlight = dot(normalize(vEarthFixedNormal), normalize(sunDirection));
          float dayMix = smoothstep(-0.22, 0.24, sunlight);
          vec3 daySample = texture2D(dayTexture, vUv).rgb;
          vec3 nightSample = texture2D(nightTexture, vUv).rgb;
          vec3 day = daySample * (0.42 + max(sunlight, 0.0) * 0.78);
          vec3 nightAmbient = daySample * 0.28 + vec3(0.025, 0.09, 0.22);
          vec3 night = max(nightAmbient, nightSample * 1.45) + nightSample * 0.45;
          vec3 color = mix(night, day, dayMix);
          gl_FragColor = vec4(color, 1.0);
        }
      `,
    });
    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(1, 96, 64),
      earthMaterial,
    );
    globe.add(earth);

    const atmosphere = new THREE.Mesh(
      new THREE.SphereGeometry(1.035, 96, 64),
      new THREE.ShaderMaterial({
        transparent: true,
        side: THREE.BackSide,
        blending: THREE.AdditiveBlending,
        vertexShader: `
          varying vec3 vNormal;
          void main() {
            vNormal = normalize(normalMatrix * normal);
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }
        `,
        fragmentShader: `
          varying vec3 vNormal;
          void main() {
            float intensity = pow(0.7 - dot(vNormal, vec3(0.0, 0.0, 1.0)), 2.2);
            gl_FragColor = vec4(0.05, 0.62, 1.0, intensity * 0.7);
          }
        `,
      }),
    );
    globe.add(atmosphere);

    const markerMeshes: THREE.Mesh[] = [];
    for (const marker of markers) {
      const markerMesh = new THREE.Mesh(
        new THREE.SphereGeometry(0.018, 16, 16),
        new THREE.MeshBasicMaterial({ color: marker.color ?? "#22d3ee" }),
      );
      markerMesh.position.copy(globePosition(marker.latitude, marker.longitude, 1.025));
      markerMesh.userData.marker = marker;
      globe.add(markerMesh);
      markerMeshes.push(markerMesh);

      const halo = new THREE.Mesh(
        new THREE.RingGeometry(0.025, 0.04, 24),
        new THREE.MeshBasicMaterial({
          color: marker.color ?? "#22d3ee",
          transparent: true,
          opacity: 0.65,
          side: THREE.DoubleSide,
        }),
      );
      halo.position.copy(markerMesh.position);
      halo.lookAt(new THREE.Vector3(0, 0, 0));
      halo.userData.marker = marker;
      globe.add(halo);
      markerMeshes.push(halo);
    }

    const arcLines: THREE.Line[] = [];
    for (const arc of arcs) {
      if (
        !Number.isFinite(arc.fromLat) ||
        !Number.isFinite(arc.fromLng) ||
        !Number.isFinite(arc.toLat) ||
        !Number.isFinite(arc.toLng)
      ) {
        continue;
      }
      const start = globePosition(arc.fromLat, arc.fromLng, 1.025);
      const end = globePosition(arc.toLat, arc.toLng, 1.025);
      const distance = start.distanceTo(end);
      if (distance < 0.001) continue;
      const mid = start
        .clone()
        .add(end)
        .multiplyScalar(0.5)
        .normalize()
        .multiplyScalar(1.025 + Math.min(0.32, distance * 0.24));
      const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
      const geometry = new THREE.BufferGeometry().setFromPoints(curve.getPoints(48));
      const arcColor = arc.color ?? (arc.kind === "delivery" ? "#a855f7" : "#22d3ee");
      const material = new THREE.LineBasicMaterial({
        color: arcColor,
        transparent: true,
        opacity: 0.85,
      });
      const line = new THREE.Line(geometry, material);
      line.userData.arc = arc;
      globe.add(line);
      arcLines.push(line);
    }

    // Animated real-time geographic pulse waves (capped at 16 active for WebGL perf)
    const activePulses = pulses.slice(0, 16);
    const pulseMeshes: Array<{ mesh: THREE.Mesh; phase: number; mat: THREE.MeshBasicMaterial }> = [];
    activePulses.forEach((pulse, idx) => {
      if (!Number.isFinite(pulse.latitude) || !Number.isFinite(pulse.longitude)) return;
      const color = PULSE_COLORS[pulse.kind ?? "sale"] ?? "#22d3ee";
      const mat = new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.9,
        side: THREE.DoubleSide,
      });
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.022, 0.036, 32), mat);
      ring.position.copy(globePosition(pulse.latitude, pulse.longitude, 1.028));
      ring.lookAt(new THREE.Vector3(0, 0, 0));
      globe.add(ring);
      pulseMeshes.push({ mesh: ring, phase: (idx * 0.37) % 1, mat });
    });

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let dragging = false;
    let moved = false;
    let previousX = 0;
    let previousY = 0;

    const pointerDown = (event: PointerEvent) => {
      dragging = true;
      moved = false;
      previousX = event.clientX;
      previousY = event.clientY;
      renderer.domElement.setPointerCapture(event.pointerId);
    };
    const pointerMove = (event: PointerEvent) => {
      if (!dragging) return;
      const dx = event.clientX - previousX;
      const dy = event.clientY - previousY;
      if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
      globe.rotation.y += dx * 0.006;
      globe.rotation.x = THREE.MathUtils.clamp(
        globe.rotation.x + dy * 0.004,
        -1.15,
        1.15,
      );
      previousX = event.clientX;
      previousY = event.clientY;
    };
    const pointerUp = (event: PointerEvent) => {
      dragging = false;
      renderer.domElement.releasePointerCapture(event.pointerId);
      if (moved || !onSelectRef.current) return;
      const bounds = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX - bounds.left) / bounds.width) * 2 - 1;
      pointer.y = -((event.clientY - bounds.top) / bounds.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hit = raycaster.intersectObjects(markerMeshes, false)[0];
      const marker = hit?.object.userData.marker as EarthMarker | undefined;
      if (marker) onSelectRef.current(marker);
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      zoomFactorRef.current = THREE.MathUtils.clamp(
        zoomFactorRef.current + event.deltaY * 0.0008,
        0.72,
        1.65,
      );
      camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
    };

    renderer.domElement.addEventListener("pointerdown", pointerDown);
    renderer.domElement.addEventListener("pointermove", pointerMove);
    renderer.domElement.addEventListener("pointerup", pointerUp);
    renderer.domElement.addEventListener("wheel", wheel, { passive: false });

    const resize = () => {
      const width = Math.max(host.clientWidth, 1);
      const height = Math.max(host.clientHeight, 1);
      camera.aspect = width / height;
      const verticalFov = THREE.MathUtils.degToRad(camera.fov);
      const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * camera.aspect);
      const limitingFov = Math.min(verticalFov, horizontalFov);
      fittedDistanceRef.current = 1.14 / Math.sin(limitingFov / 2);
      camera.position.set(0, 0, fittedDistanceRef.current * zoomFactorRef.current);
      camera.lookAt(0, 0, 0);
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    resize();

    let frame = 0;
    let lastSunUpdate = 0;
    const render = (time: number) => {
      if (targetRotationRef.current && !dragging) {
        globe.rotation.x += (targetRotationRef.current.x - globe.rotation.x) * 0.08;
        const dy = Math.atan2(
          Math.sin(targetRotationRef.current.y - globe.rotation.y),
          Math.cos(targetRotationRef.current.y - globe.rotation.y),
        );
        globe.rotation.y += dy * 0.08;
        if (Math.abs(targetRotationRef.current.x - globe.rotation.x) < 0.004 && Math.abs(dy) < 0.004) {
          targetRotationRef.current = null;
        }
      } else if (rotatingRef.current && !pausedRef.current && !dragging) {
        globe.rotation.y += 0.0007;
      }
      if (targetZoomRef.current !== null && !dragging) {
        zoomFactorRef.current += (targetZoomRef.current - zoomFactorRef.current) * 0.08;
        camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
        if (Math.abs(targetZoomRef.current - zoomFactorRef.current) < 0.004) {
          zoomFactorRef.current = targetZoomRef.current;
          targetZoomRef.current = null;
        }
      }
      if (!pausedRef.current && pulseMeshes.length > 0) {
        const tSec = time * 0.001;
        for (const p of pulseMeshes) {
          const cycle = (tSec / 3.2 + p.phase) % 1;
          const scale = 1 + cycle * 4.2;
          p.mesh.scale.set(scale, scale, 1);
          p.mat.opacity = Math.max(0, (1 - cycle) * 0.9);
        }
      }
      if (time - lastSunUpdate > 60_000) {
        earthMaterial.uniforms.sunDirection.value.copy(currentSunDirection(new Date()));
        lastSunUpdate = time;
      }
      renderer.render(scene, camera);
      frame = window.requestAnimationFrame(render);
    };
    frame = window.requestAnimationFrame(render);

    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener("pointerdown", pointerDown);
      renderer.domElement.removeEventListener("pointermove", pointerMove);
      renderer.domElement.removeEventListener("pointerup", pointerUp);
      renderer.domElement.removeEventListener("wheel", wheel);
      renderer.dispose();
      earth.geometry.dispose();
      earthMaterial.dispose();
      dayTexture.dispose();
      nightTexture.dispose();
      for (const mesh of markerMeshes) {
        mesh.geometry.dispose();
        (mesh.material as THREE.Material).dispose();
      }
      for (const line of arcLines) {
        line.geometry.dispose();
        (line.material as THREE.Material).dispose();
      }
      for (const p of pulseMeshes) {
        p.mesh.geometry.dispose();
        p.mat.dispose();
      }
      host.removeChild(renderer.domElement);
      cameraRef.current = null;
      globeRef.current = null;
    };
  }, [markers, arcs, pulses]);

  const zoom = (delta: number) => {
    const camera = cameraRef.current;
    if (!camera) return;
    zoomFactorRef.current = THREE.MathUtils.clamp(
      zoomFactorRef.current + delta,
      0.72,
      1.65,
    );
    camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
  };

  const recenter = () => {
    zoomFactorRef.current = 1;
    if (cameraRef.current) {
      cameraRef.current.position.z = fittedDistanceRef.current;
    }
    targetRotationRef.current = focusTarget
      ? focusAngles(focusTarget.latitude, focusTarget.longitude)
      : { x: THREE.MathUtils.degToRad(-8), y: 0 };
  };

  return (
    <div
      className={`relative h-[clamp(320px,62vw,620px)] min-h-0 overflow-hidden rounded-3xl border border-cyan-400/20 bg-[radial-gradient(circle_at_50%_50%,#102b57_0%,#061329_45%,#020611_100%)] ${className}`}
      aria-label={ariaLabel}
    >
      <div ref={hostRef} className="absolute inset-0 cursor-grab active:cursor-grabbing" hidden={webglFailed} />
      <div
        hidden={!webglFailed}
        className="absolute inset-0 overflow-y-auto px-6 py-16"
      >
        <div className="mx-auto flex min-h-full w-full max-w-md flex-col justify-center gap-4 text-cyan-50">
          <p className="text-center text-sm">{fallbackMessage}</p>
          {markers.length === 0 ? (
            <p className="text-center text-sm text-amber-100">{emptyMessage}</p>
          ) : (
            <ul className="space-y-2" aria-label={ariaLabel}>
              {markers.map((marker) => {
                const place = [marker.city, marker.country].filter(Boolean).join(", ");
                const localTime = marker.timezone
                  ? formatZonedDateTime(clock, marker.timezone, locale)
                  : null;
                return (
                  <li key={marker.id}>
                    <button
                      type="button"
                      onClick={() => onSelectRef.current?.(marker)}
                      className="w-full rounded-2xl border border-cyan-300/30 bg-slate-950/80 px-4 py-3 text-start focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                    >
                      <span className="block font-semibold">{marker.name}</span>
                      {place && (
                        <span className="mt-1 block text-xs text-cyan-100">
                          {label("Localisation", "Location")}: {place}
                        </span>
                      )}
                      {marker.timezone && (
                        <span className="mt-1 block text-xs text-cyan-100">
                          {label("Fuseau horaire", "Timezone")}: {marker.timezone}
                        </span>
                      )}
                      {marker.timezone && (
                        <span className="mt-1 block text-xs text-cyan-100">
                          {label("Heure locale", "Local time")}: {localTime ?? label("Fuseau horaire invalide", "Invalid timezone")}
                        </span>
                      )}
                      <span className="mt-1 block text-xs text-cyan-100">
                        {label("Jour / nuit", "Day / night")}: {isDaylightAt(clock, marker.latitude, marker.longitude) ? label("Jour", "Daytime") : label("Nuit", "Night-time")}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
      <div className="absolute start-4 top-4 rounded-full border border-white/10 bg-slate-950/70 px-3 py-1.5 text-xs font-medium text-cyan-100 backdrop-blur">
        UTC {new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(clock)}
      </div>
      {!webglFailed && <div className="absolute end-4 top-4 flex gap-2">
        <button type="button" onClick={() => zoom(-0.12)} aria-label={label("Zoom avant", "Zoom in")} title={label("Zoom avant", "Zoom in")} className="rounded-xl border border-white/10 bg-slate-950/70 p-2 text-white backdrop-blur hover:bg-blue-600"><Plus size={16} /></button>
        <button type="button" onClick={() => zoom(0.12)} aria-label={label("Zoom arrière", "Zoom out")} title={label("Zoom arrière", "Zoom out")} className="rounded-xl border border-white/10 bg-slate-950/70 p-2 text-white backdrop-blur hover:bg-blue-600"><Minus size={16} /></button>
        <button type="button" onClick={recenter} aria-label={label("Recentrer le globe", "Recenter globe")} title={label("Recentrer le globe", "Recenter globe")} className="rounded-xl border border-white/10 bg-slate-950/70 p-2 text-white backdrop-blur hover:bg-blue-600"><Crosshair size={16} /></button>
        <button type="button" onClick={() => setRotating((value) => {
          rotatingRef.current = !value;
          return !value;
        })} aria-label={rotating ? label("Mettre la rotation en pause", "Pause rotation") : label("Reprendre la rotation", "Resume rotation")} aria-pressed={!rotating} className="rounded-xl border border-white/10 bg-slate-950/70 p-2 text-white backdrop-blur hover:bg-blue-600">{rotating ? <Pause size={16} /> : <Play size={16} />}</button>
        <button type="button" onClick={() => void hostRef.current?.parentElement?.requestFullscreen()} aria-label={label("Plein écran", "Full screen")} title={label("Plein écran", "Full screen")} className="rounded-xl border border-white/10 bg-slate-950/70 p-2 text-white backdrop-blur hover:bg-blue-600"><Expand size={16} /></button>
      </div>}
      {!webglFailed && markers.length === 0 && (
        <div className="pointer-events-none absolute inset-x-6 bottom-6 rounded-2xl border border-amber-300/20 bg-slate-950/80 p-4 text-center text-sm text-amber-100 backdrop-blur">
          {emptyMessage}
        </div>
      )}
      {!webglFailed && markers.length > 0 && onSelect && (
        <div className="absolute inset-x-12 bottom-7 flex gap-2 overflow-x-auto px-2 py-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {markers.map((marker) => (
            <button
              key={marker.id}
              type="button"
              onClick={() => onSelectRef.current?.(marker)}
              className="shrink-0 rounded-full border border-cyan-300/20 bg-slate-950/75 px-3 py-1.5 text-xs font-semibold text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
            >
              <span className="me-1.5 inline-block size-2 rounded-full" style={{ backgroundColor: marker.color ?? "#22d3ee" }} />
              {marker.name}
              {isDaylightAt(clock, marker.latitude, marker.longitude)
                ? <><Sun aria-hidden className="ms-1.5 inline h-3 w-3 text-amber-300" /><span className="sr-only"> · {label("Jour", "Daytime")}</span></>
                : <><Moon aria-hidden className="ms-1.5 inline h-3 w-3 text-indigo-200" /><span className="sr-only"> · {label("Nuit", "Night-time")}</span></>}
            </button>
          ))}
        </div>
      )}
      {showLegend && !webglFailed && (
        <div
          aria-label={label("Légende cartographique", "Map legend")}
          className="absolute start-4 top-14 rounded-2xl border border-cyan-300/20 bg-slate-950/75 px-3 py-2 text-[11px] text-cyan-50 backdrop-blur"
        >
          <p className="mb-1 font-semibold tracking-wide text-cyan-200">
            {label("Ventes · Paiements · Livraisons", "Sales · Payments · Deliveries")}
          </p>
          <ul className="space-y-1">
            <li className="flex items-center gap-2">
              <span aria-hidden className="inline-block size-2 rounded-full bg-cyan-400" />
              <span>{label("Ventes (transactions)", "Sales (transactions)")}</span>
            </li>
            <li className="flex items-center gap-2">
              <span aria-hidden className="inline-block size-2 rounded-full border-2 border-teal-300 bg-transparent" />
              <span>{label("Paiements (confirmés)", "Payments (confirmed)")}</span>
            </li>
            <li className="flex items-center gap-2">
              <span aria-hidden className="inline-block h-0.5 w-3 rounded bg-purple-400" />
              <span>{label("Livraisons (trajets)", "Deliveries (routes)")}</span>
            </li>
          </ul>
        </div>
      )}
      <p className="absolute bottom-3 start-4 rounded-full bg-slate-950/75 px-2 py-0.5 text-[11px] text-slate-300">
        Made with Natural Earth
      </p>
    </div>
  );
}
