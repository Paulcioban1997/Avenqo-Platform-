"use client";

import { useEffect, useRef, useState } from "react";
import { Compass, Crosshair, Expand, Minus, Pause, Play, Plus } from "lucide-react";
import * as THREE from "three";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { earthFixedDirection, formatZonedDateTime, isDaylightAt, solarDirectionFromUtc } from "./solar-position";

declare global {
  interface Window {
    __AVENQO_WEBGL_CREATES__?: number;
    __AVENQO_GLOBE_ROTATION_Y__?: number;
    __AVENQO_GLOBE_HEADING_DEG__?: number;
  }
}

export interface EarthMarker {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  color?: string;
  city?: string | null;
  country?: string | null;
  timezone?: string | null;
  marker_count?: number;
  layer?: string;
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
  requestId?: number;
}

export const DEFAULT_AUTO_ROTATE_RAD_PER_SEC = (2 * Math.PI) / 48;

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
  autoRotateSpeedRadPerSec?: number;
  showLegend?: boolean;
  ariaLabel: string;
  emptyMessage: string;
  fallbackMessage?: string;
  onSelect?: (marker: EarthMarker) => void;
  onDeepZoom?: (target: { latitude: number; longitude: number; marker: EarthMarker | null }) => void;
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

function disposeGroupChildren(group: THREE.Group | null) {
  if (!group) return;
  while (group.children.length > 0) {
    const child = group.children[0];
    group.remove(child);
    if (child instanceof THREE.Mesh || child instanceof THREE.Line) {
      child.geometry.dispose();
      const mat = child.material;
      if (Array.isArray(mat)) {
        for (const m of mat) m.dispose();
      } else {
        mat.dispose();
      }
    }
  }
}

/** High-contrast procedural fallback texture so the Earth is NEVER a black sphere. */
function buildProceduralEarthTexture(nightMode: boolean): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    const grad = ctx.createLinearGradient(0, 0, 0, 256);
    if (nightMode) {
      grad.addColorStop(0, "#050d1f");
      grad.addColorStop(0.5, "#081733");
      grad.addColorStop(1, "#040a18");
    } else {
      grad.addColorStop(0, "#0b2e5e");
      grad.addColorStop(0.5, "#0f4c81");
      grad.addColorStop(1, "#0b2e5e");
    }
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 512, 256);
    ctx.strokeStyle = nightMode ? "rgba(34,211,238,0.16)" : "rgba(125,211,252,0.22)";
    ctx.lineWidth = 1;
    for (let x = 0; x <= 512; x += 32) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, 256);
      ctx.stroke();
    }
    for (let y = 0; y <= 256; y += 32) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(512, y);
      ctx.stroke();
    }
    // Stylized continent silhouettes for fallback visibility only
    ctx.fillStyle = nightMode ? "rgba(30,58,95,0.65)" : "rgba(34,139,94,0.65)";
    const land: Array<[number, number, number, number]> = [
      [85, 65, 65, 42], // North America
      [135, 145, 34, 52], // South America
      [255, 62, 52, 30], // Europe
      [268, 125, 42, 46], // Africa
      [345, 68, 92, 48], // Asia
      [415, 168, 38, 24], // Oceania
    ];
    for (const [cx, cy, rx, ry] of land) {
      ctx.beginPath();
      ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function EarthGlobe({
  markers,
  arcs = [],
  pulses = [],
  paused = false,
  focusTarget = null,
  autoRotateSpeedRadPerSec = DEFAULT_AUTO_ROTATE_RAD_PER_SEC,
  showLegend = false,
  ariaLabel,
  emptyMessage,
  fallbackMessage = "3D rendering is unavailable on this device.",
  onSelect,
  onDeepZoom,
  className = "",
}: EarthGlobeProps) {
  const onDeepZoomRef = useRef(onDeepZoom);
  const selectedMarkerForZoomRef = useRef<EarthMarker | null>(null);
  const deepZoomFiredRef = useRef(false);
  useEffect(() => {
    onDeepZoomRef.current = onDeepZoom;
  }, [onDeepZoom]);
  const hostRef = useRef<HTMLDivElement>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const globeRef = useRef<THREE.Group | null>(null);
  const markersGroupRef = useRef<THREE.Group | null>(null);
  const arcsGroupRef = useRef<THREE.Group | null>(null);
  const pulsesGroupRef = useRef<THREE.Group | null>(null);
  const markerMeshesRef = useRef<THREE.Mesh[]>([]);
  const pulseEntriesRef = useRef<Array<{ mesh: THREE.Mesh; phase: number; mat: THREE.MeshBasicMaterial }>>([]);
  const targetRotationRef = useRef<{ x: number; y: number } | null>(null);
  const targetZoomRef = useRef<number | null>(null);
  const lastAppliedFocusKeyRef = useRef<string | null>(null);
  const autoRotateSpeedRef = useRef(autoRotateSpeedRadPerSec);
  const fittedDistanceRef = useRef(3.15);
  const zoomFactorRef = useRef(1);
  const rotatingRef = useRef(!paused);
  const pausedRef = useRef(paused);
  const onSelectRef = useRef(onSelect);
  const [rotating, setRotating] = useState(!paused);
  const [headingDeg, setHeadingDeg] = useState(0);
  const [clock, setClock] = useState(() => new Date());
  const [webglFailed, setWebglFailed] = useState(false);
  const [hoveredMarker, setHoveredMarker] = useState<EarthMarker | null>(null);
  const { locale } = useLocale();
  const label = (french: string, english: string) => globalV3Text(locale, french, english);

  useEffect(() => {
    pausedRef.current = paused;
    rotatingRef.current = !paused;
    setRotating(!paused);
  }, [paused]);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    autoRotateSpeedRef.current =
      Number.isFinite(autoRotateSpeedRadPerSec) && autoRotateSpeedRadPerSec >= 0
        ? autoRotateSpeedRadPerSec
        : DEFAULT_AUTO_ROTATE_RAD_PER_SEC;
  }, [autoRotateSpeedRadPerSec]);

  useEffect(() => {
    if (!focusTarget) {
      lastAppliedFocusKeyRef.current = null;
      targetRotationRef.current = null;
      targetZoomRef.current = null;
      return;
    }
    const focusKey =
      focusTarget.requestId !== undefined
        ? `id:${focusTarget.requestId}`
        : `${focusTarget.latitude.toFixed(5)}:${focusTarget.longitude.toFixed(5)}:${
            typeof focusTarget.zoom === "number" ? focusTarget.zoom.toFixed(3) : ""
          }`;
    if (lastAppliedFocusKeyRef.current === focusKey) {
      return;
    }
    lastAppliedFocusKeyRef.current = focusKey;
    targetRotationRef.current = focusAngles(focusTarget.latitude, focusTarget.longitude);
    if (typeof focusTarget.zoom === "number") {
      targetZoomRef.current = THREE.MathUtils.clamp(focusTarget.zoom, 0.72, 1.65);
    }
  }, [focusTarget]);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  // MOUNT-ONLY WebGL scene: NEVER torn down when markers/arcs/pulses change!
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
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      showFallback();
      return;
    }

    // Diagnostic counter certified by Playwright to prove scene stability across SSE updates
    window.__AVENQO_WEBGL_CREATES__ = (window.__AVENQO_WEBGL_CREATES__ ?? 0) + 1;

    setWebglFailed(false);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.touchAction = "none";
    host.appendChild(renderer.domElement);

    const globe = new THREE.Group();
    // Realistic initial orientation with axial tilt ~23.4 deg softened for readability
    globe.rotation.x = THREE.MathUtils.degToRad(-12);
    globeRef.current = globe;
    scene.add(globe);

    const markersGroup = new THREE.Group();
    const arcsGroup = new THREE.Group();
    const pulsesGroup = new THREE.Group();
    globe.add(markersGroup);
    globe.add(arcsGroup);
    globe.add(pulsesGroup);
    markersGroupRef.current = markersGroup;
    arcsGroupRef.current = arcsGroup;
    pulsesGroupRef.current = pulsesGroup;

    // Immediate procedural fallback textures so frame 1 is never black, then upgraded seamlessly
    const fallbackDay = buildProceduralEarthTexture(false);
    const fallbackNight = buildProceduralEarthTexture(true);

    const earthMaterial = new THREE.ShaderMaterial({
      uniforms: {
        dayTexture: { value: fallbackDay },
        nightTexture: { value: fallbackNight },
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
          vec3 day = daySample * (0.48 + max(sunlight, 0.0) * 0.72);
          vec3 nightAmbient = daySample * 0.30 + vec3(0.03, 0.11, 0.26);
          vec3 night = max(nightAmbient, nightSample * 1.55) + nightSample * 0.48;
          vec3 color = mix(night, day, dayMix);
          gl_FragColor = vec4(color, 1.0);
        }
      `,
    });

    const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 64), earthMaterial);
    globe.add(earth);

    const atmosphere = new THREE.Mesh(
      new THREE.SphereGeometry(1.04, 96, 64),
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
            float intensity = pow(max(0.72 - dot(vNormal, vec3(0.0, 0.0, 1.0)), 0.0), 2.1);
            gl_FragColor = vec4(0.06, 0.68, 1.0, intensity * 0.85);
          }
        `,
      }),
    );
    globe.add(atmosphere);

    // Load high-resolution Natural Earth day & night textures asynchronously without destroying scene on error
    const loader = new THREE.TextureLoader();
    let disposed = false;
    let loadedDay: THREE.Texture | null = null;
    let loadedNight: THREE.Texture | null = null;
    loader.load(
      "/earth/natural-earth-day.jpg",
      (tex) => {
        if (disposed) {
          tex.dispose();
          return;
        }
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
        loadedDay = tex;
        earthMaterial.uniforms.dayTexture.value = tex;
      },
      undefined,
      () => {
        // Keep procedural fallback texture — never crash to black!
      },
    );
    loader.load(
      "/earth/natural-earth-night-lights.jpg",
      (tex) => {
        if (disposed) {
          tex.dispose();
          return;
        }
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
        loadedNight = tex;
        earthMaterial.uniforms.nightTexture.value = tex;
      },
      undefined,
      () => {
        // Keep procedural fallback texture
      },
    );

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
      const bounds = renderer.domElement.getBoundingClientRect();
      if (dragging) {
        const dx = event.clientX - previousX;
        const dy = event.clientY - previousY;
        if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
        targetRotationRef.current = null;
        globe.rotation.y += dx * 0.006;
        globe.rotation.x = THREE.MathUtils.clamp(globe.rotation.x + dy * 0.004, -1.15, 1.15);
        previousX = event.clientX;
        previousY = event.clientY;
        return;
      }
      if (bounds.width > 0 && bounds.height > 0 && markerMeshesRef.current.length > 0) {
        pointer.x = ((event.clientX - bounds.left) / bounds.width) * 2 - 1;
        pointer.y = -((event.clientY - bounds.top) / bounds.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hit = raycaster.intersectObjects(markerMeshesRef.current, false)[0];
        const marker = (hit?.object.userData.marker as EarthMarker | undefined) ?? null;
        setHoveredMarker((cur) => (cur?.id === marker?.id ? cur : marker));
        renderer.domElement.style.cursor = marker ? "pointer" : "grab";
      }
    };
    const pointerUp = (event: PointerEvent) => {
      dragging = false;
      try {
        renderer.domElement.releasePointerCapture(event.pointerId);
      } catch {
        // Ignore if not captured
      }
      if (moved || !onSelectRef.current) return;
      const bounds = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX - bounds.left) / bounds.width) * 2 - 1;
      pointer.y = -((event.clientY - bounds.top) / bounds.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hit = raycaster.intersectObjects(markerMeshesRef.current, false)[0];
      const marker = hit?.object.userData.marker as EarthMarker | undefined;
      if (marker) onSelectRef.current(marker);
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      zoomFactorRef.current = THREE.MathUtils.clamp(
        zoomFactorRef.current + event.deltaY * 0.0008,
        0.62,
        1.65,
      );
      camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
      if (zoomFactorRef.current <= 0.69 && event.deltaY < 0 && onDeepZoomRef.current && !deepZoomFiredRef.current) {
        const m = selectedMarkerForZoomRef.current;
        if (m) {
          deepZoomFiredRef.current = true;
          onDeepZoomRef.current({ latitude: m.latitude, longitude: m.longitude, marker: m });
        }
      } else if (zoomFactorRef.current > 0.78) {
        deepZoomFiredRef.current = false;
      }
    };

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      showFallback();
    };

    renderer.domElement.addEventListener("pointerdown", pointerDown);
    renderer.domElement.addEventListener("pointermove", pointerMove);
    renderer.domElement.addEventListener("pointerup", pointerUp);
    renderer.domElement.addEventListener("wheel", wheel, { passive: false });
    renderer.domElement.addEventListener("webglcontextlost", handleContextLost);

    const resize = () => {
      const width = Math.max(host.clientWidth, 1);
      const height = Math.max(host.clientHeight, 1);
      camera.aspect = width / height;
      const verticalFov = THREE.MathUtils.degToRad(camera.fov);
      const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * camera.aspect);
      const limitingFov = Math.min(verticalFov, horizontalFov);
      fittedDistanceRef.current = 1.12 / Math.sin(limitingFov / 2);
      camera.position.set(0, 0, fittedDistanceRef.current * zoomFactorRef.current);
      camera.lookAt(0, 0, 0);
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    resize();

    let frame = 0;
    let lastFrameTime = 0;
    let lastSunUpdate = 0;
    let lastHeadingUpdate = 0;
    const render = (time: number) => {
      const dt = lastFrameTime > 0 ? Math.min(Math.max((time - lastFrameTime) / 1000, 0), 0.1) : 0;
      lastFrameTime = time;

      if (targetRotationRef.current && !dragging) {
        const lerpAlpha = dt > 0 ? 1 - Math.exp(-5.5 * dt) : 0.08;
        globe.rotation.x += (targetRotationRef.current.x - globe.rotation.x) * lerpAlpha;
        const dy = Math.atan2(
          Math.sin(targetRotationRef.current.y - globe.rotation.y),
          Math.cos(targetRotationRef.current.y - globe.rotation.y),
        );
        globe.rotation.y += dy * lerpAlpha;
        if (Math.abs(targetRotationRef.current.x - globe.rotation.x) < 0.004 && Math.abs(dy) < 0.004) {
          targetRotationRef.current = null;
        }
      } else if (rotatingRef.current && !pausedRef.current && !dragging) {
        // Continuous monotonic rotation independent of display refresh rate (never wraps backward)
        globe.rotation.y += autoRotateSpeedRef.current * dt;
      }
      if (targetZoomRef.current !== null && !dragging) {
        const zoomAlpha = dt > 0 ? 1 - Math.exp(-5.5 * dt) : 0.08;
        zoomFactorRef.current += (targetZoomRef.current - zoomFactorRef.current) * zoomAlpha;
        camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
        if (Math.abs(targetZoomRef.current - zoomFactorRef.current) < 0.004) {
          zoomFactorRef.current = targetZoomRef.current;
          targetZoomRef.current = null;
        }
      }
      window.__AVENQO_GLOBE_ROTATION_Y__ = globe.rotation.y;
      if (!pausedRef.current && pulseEntriesRef.current.length > 0) {
        const tSec = time * 0.001;
        for (const p of pulseEntriesRef.current) {
          const cycle = (tSec / 3.0 + p.phase) % 1;
          const scale = 1 + cycle * 4.5;
          p.mesh.scale.set(scale, scale, 1);
          p.mat.opacity = Math.max(0, (1 - cycle) * 0.92);
        }
      }
      if (time - lastHeadingUpdate > 120) {
        const rawDeg = ((-THREE.MathUtils.radToDeg(globe.rotation.y)) % 360 + 360) % 360;
        const rounded = Math.round(rawDeg) % 360;
        setHeadingDeg(rounded);
        window.__AVENQO_GLOBE_HEADING_DEG__ = rounded;
        lastHeadingUpdate = time;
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
      disposed = true;
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener("pointerdown", pointerDown);
      renderer.domElement.removeEventListener("pointermove", pointerMove);
      renderer.domElement.removeEventListener("pointerup", pointerUp);
      renderer.domElement.removeEventListener("wheel", wheel);
      renderer.domElement.removeEventListener("webglcontextlost", handleContextLost);
      disposeGroupChildren(markersGroupRef.current);
      disposeGroupChildren(arcsGroupRef.current);
      disposeGroupChildren(pulsesGroupRef.current);
      earth.geometry.dispose();
      earthMaterial.dispose();
      atmosphere.geometry.dispose();
      (atmosphere.material as THREE.Material).dispose();
      fallbackDay.dispose();
      fallbackNight.dispose();
      loadedDay?.dispose();
      loadedNight?.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === host) {
        host.removeChild(renderer.domElement);
      }
      cameraRef.current = null;
      globeRef.current = null;
      markersGroupRef.current = null;
      arcsGroupRef.current = null;
      pulsesGroupRef.current = null;
      markerMeshesRef.current = [];
      pulseEntriesRef.current = [];
    };
  }, []);

  // DYNAMIC DATA EFFECT: swaps ONLY marker/arc/pulse child groups — camera & WebGL untouched!
  useEffect(() => {
    const markersGroup = markersGroupRef.current;
    const arcsGroup = arcsGroupRef.current;
    const pulsesGroup = pulsesGroupRef.current;
    if (!markersGroup || !arcsGroup || !pulsesGroup) return;

    disposeGroupChildren(markersGroup);
    disposeGroupChildren(arcsGroup);
    disposeGroupChildren(pulsesGroup);
    const meshes: THREE.Mesh[] = [];
    const pulseEntries: Array<{ mesh: THREE.Mesh; phase: number; mat: THREE.MeshBasicMaterial }> = [];

    const denseMode = markers.length > 40;
    for (const marker of markers) {
      if (!Number.isFinite(marker.latitude) || !Number.isFinite(marker.longitude)) continue;
      const dotColor =
        marker.color ?? (marker.layer === "deliveries" ? "#a855f7" : marker.layer === "sites" ? "#10b981" : "#22d3ee");
      const sizeScale = denseMode
        ? (marker.marker_count && marker.marker_count > 100 ? 0.65 : marker.marker_count && marker.marker_count > 20 ? 0.48 : 0.34)
        : (marker.marker_count && marker.marker_count > 100 ? 1.25 : marker.marker_count && marker.marker_count > 10 ? 1.1 : 1);
      const markerMesh = new THREE.Mesh(
        new THREE.SphereGeometry(0.02 * sizeScale, denseMode ? 10 : 16, denseMode ? 10 : 16),
        new THREE.MeshBasicMaterial({ color: dotColor }),
      );
      markerMesh.position.copy(globePosition(marker.latitude, marker.longitude, 1.028));
      markerMesh.userData.marker = marker;
      markersGroup.add(markerMesh);
      meshes.push(markerMesh);

      if (!denseMode || (marker.marker_count && marker.marker_count > 120)) {
        const halo = new THREE.Mesh(
          new THREE.RingGeometry(0.027 * sizeScale, 0.044 * sizeScale, 24),
          new THREE.MeshBasicMaterial({
            color: dotColor,
            transparent: true,
            opacity: denseMode ? 0.48 : 0.72,
            side: THREE.DoubleSide,
          }),
        );
        halo.position.copy(markerMesh.position);
        halo.lookAt(new THREE.Vector3(0, 0, 0));
        halo.userData.marker = marker;
        markersGroup.add(halo);
        meshes.push(halo);
      }
    }
    markerMeshesRef.current = meshes;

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
      const material = new THREE.LineBasicMaterial({ color: arcColor, transparent: true, opacity: 0.85 });
      const line = new THREE.Line(geometry, material);
      line.userData.arc = arc;
      arcsGroup.add(line);
    }

    const activePulses = pulses.slice(0, 16);
    activePulses.forEach((pulse, idx) => {
      if (!Number.isFinite(pulse.latitude) || !Number.isFinite(pulse.longitude)) return;
      const color = PULSE_COLORS[pulse.kind ?? "sale"] ?? "#22d3ee";
      const mat = new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.92,
        side: THREE.DoubleSide,
      });
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.024, 0.04, 32), mat);
      ring.position.copy(globePosition(pulse.latitude, pulse.longitude, 1.03));
      ring.lookAt(new THREE.Vector3(0, 0, 0));
      pulsesGroup.add(ring);
      pulseEntries.push({ mesh: ring, phase: (idx * 0.37) % 1, mat });
    });
    pulseEntriesRef.current = pulseEntries;
  }, [markers, arcs, pulses]);

  const zoom = (delta: number) => {
    const camera = cameraRef.current;
    if (!camera) return;
    zoomFactorRef.current = THREE.MathUtils.clamp(zoomFactorRef.current + delta, 0.72, 1.65);
    camera.position.z = fittedDistanceRef.current * zoomFactorRef.current;
  };

  const recenter = () => {
    zoomFactorRef.current = 1;
    if (cameraRef.current) {
      cameraRef.current.position.z = fittedDistanceRef.current;
    }
    targetRotationRef.current = focusTarget
      ? focusAngles(focusTarget.latitude, focusTarget.longitude)
      : { x: THREE.MathUtils.degToRad(-12), y: 0 };
  };

  const orientNorth = () => {
    targetRotationRef.current = { x: THREE.MathUtils.degToRad(-12), y: 0 };
  };

  useEffect(() => {
    selectedMarkerForZoomRef.current = focusTarget && markers.length > 0
      ? markers.reduce<EarthMarker | null>((best, cur) => {
          if (!Number.isFinite(cur.latitude) || !Number.isFinite(cur.longitude)) return best;
          const dCur = Math.hypot(cur.latitude - focusTarget.latitude, cur.longitude - focusTarget.longitude);
          if (!best) return cur;
          const dBest = Math.hypot(best.latitude - focusTarget.latitude, best.longitude - focusTarget.longitude);
          return dCur < dBest ? cur : best;
        }, null)
      : markers[0] ?? null;
  }, [focusTarget, markers]);

  return (
    <div
      className={`relative h-[clamp(440px,62vh,680px)] min-h-0 overflow-hidden rounded-3xl border border-cyan-400/25 bg-[radial-gradient(circle_at_50%_50%,#0c264f_0%,#051226_48%,#020611_100%)] shadow-2xl shadow-cyan-950/30 ${className}`}
      aria-label={ariaLabel}
    >
      <div ref={hostRef} className="absolute inset-0 cursor-grab active:cursor-grabbing" hidden={webglFailed} />

      {/* Non-WebGL accessible interactive fallback */}
      <div hidden={!webglFailed} className="absolute inset-0 overflow-y-auto px-6 py-16">
        <div className="mx-auto flex min-h-full w-full max-w-md flex-col justify-center gap-4 text-cyan-50">
          <p className="text-center text-sm">{fallbackMessage}</p>
          {markers.length === 0 ? (
            <p className="text-center text-sm text-amber-100">{emptyMessage}</p>
          ) : (
            <ul className="space-y-2" aria-label={ariaLabel}>
              {markers.slice(0, 30).map((marker) => {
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
                      {marker.timezone && localTime && (
                        <span className="mt-1 block text-xs text-cyan-100">
                          {label("Heure locale", "Local time")}: {localTime}
                        </span>
                      )}
                      <span className="mt-1 block text-xs text-cyan-100">
                        {label("Jour / nuit", "Day / night")}:{" "}
                        {isDaylightAt(clock, marker.latitude, marker.longitude)
                          ? label("Jour", "Daytime")
                          : label("Nuit", "Night-time")}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      {/* Left vertical control stack matching Maquette A */}
      {!webglFailed && (
        <div className="absolute start-3.5 top-3.5 flex flex-col gap-1.5">
          <button
            type="button"
            onClick={() =>
              setRotating((value) => {
                rotatingRef.current = !value;
                return !value;
              })
            }
            aria-label={
              rotating
                ? label("Mettre la rotation en pause", "Pause rotation")
                : label("Reprendre la rotation", "Resume rotation")
            }
            aria-pressed={!rotating}
            className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/75 text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600/80"
          >
            {rotating ? <Pause size={15} /> : <Play size={15} />}
          </button>
          <button
            type="button"
            onClick={() => zoom(-0.14)}
            aria-label={label("Zoom avant", "Zoom in")}
            title={label("Zoom avant", "Zoom in")}
            className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/75 text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600/80"
          >
            <Plus size={15} />
          </button>
          <button
            type="button"
            onClick={() => zoom(0.14)}
            aria-label={label("Zoom arrière", "Zoom out")}
            title={label("Zoom arrière", "Zoom out")}
            className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/75 text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600/80"
          >
            <Minus size={15} />
          </button>
          <button
            type="button"
            onClick={recenter}
            aria-label={label("Recentrer le globe", "Recenter globe")}
            title={label("Recentrer le globe", "Recenter globe")}
            className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/75 text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600/80"
          >
            <Crosshair size={15} />
          </button>
          <button
            type="button"
            onClick={() => void hostRef.current?.parentElement?.requestFullscreen?.()}
            aria-label={label("Plein écran", "Full screen")}
            title={label("Plein écran", "Full screen")}
            className="flex size-9 items-center justify-center rounded-xl border border-cyan-300/25 bg-slate-950/75 text-cyan-50 backdrop-blur transition hover:border-cyan-300/60 hover:bg-blue-600/80"
          >
            <Expand size={15} />
          </button>
        </div>
      )}

      {/* Interactive North Compass matching Maquette A */}
      {!webglFailed && (
        <button
          type="button"
          onClick={orientNorth}
          title={label("Réorienter vers le Nord", "Reset North")}
          aria-label={label("Boussole numérique : réorienter vers le Nord", "Digital compass: reset North")}
          className="absolute end-4 top-3.5 flex size-14 flex-col items-center justify-center rounded-full border border-cyan-300/35 bg-slate-950/75 text-cyan-100 backdrop-blur transition hover:border-cyan-300/70 hover:bg-slate-900/90"
        >
          <span className="text-[10px] font-extrabold leading-none text-cyan-300">N</span>
          <Compass
            size={20}
            className="my-0.5 text-cyan-200 transition-transform duration-150"
            style={{ transform: `rotate(${-headingDeg}deg)` }}
          />
          <span className="font-mono text-[9px] leading-none text-cyan-200/80">
            {String(headingDeg).padStart(3, "0")}°
          </span>
        </button>
      )}

      {/* Hover tooltip — non-overlapping */}
      {hoveredMarker && !webglFailed && (
        <div className="pointer-events-none absolute start-16 top-4 rounded-xl border border-cyan-300/35 bg-slate-950/90 px-3 py-1.5 text-xs text-cyan-50 shadow-lg backdrop-blur">
          <p className="font-bold text-white">{hoveredMarker.name}</p>
          <p className="text-[11px] text-cyan-200/85">
            {[hoveredMarker.city, hoveredMarker.country].filter(Boolean).join(" · ")}
            {hoveredMarker.marker_count && hoveredMarker.marker_count > 1
              ? ` — ${new Intl.NumberFormat(locale).format(hoveredMarker.marker_count)}`
              : ""}
          </p>
        </div>
      )}

      {!webglFailed && markers.length === 0 && (
        <div
          data-testid="globe-empty-state"
          className="pointer-events-none absolute inset-x-4 bottom-20 rounded-2xl border border-amber-300/25 bg-slate-950/85 p-3 text-center text-xs text-amber-100 backdrop-blur sm:inset-x-12"
        >
          {emptyMessage}
        </div>
      )}

      {/* Clean legend at bottom-end without ever overlapping markers or names */}
      {showLegend && !webglFailed && (
        <div
          aria-label={label("Légende cartographique", "Map legend")}
          className="absolute bottom-3 end-3.5 flex flex-wrap items-center gap-3 rounded-xl border border-cyan-300/20 bg-slate-950/75 px-3 py-1.5 text-[10px] text-cyan-50 backdrop-blur"
        >
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2 rounded-full bg-cyan-400" />
            {label("Ventes", "Sales")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2 rounded-full bg-emerald-400" />
            {label("Sites / Paiements", "Sites / Payments")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2 rounded-full bg-purple-400" />
            {label("Livraisons", "Deliveries")}
          </span>
        </div>
      )}

      <div className="absolute bottom-3 start-3.5 flex items-center gap-2 rounded-full bg-slate-950/75 px-2.5 py-0.5 text-[10px] text-slate-300 backdrop-blur">
        <span>UTC {new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit" }).format(clock)}</span>
        <span aria-hidden>·</span>
        <span>Natural Earth</span>
      </div>
    </div>
  );
}
