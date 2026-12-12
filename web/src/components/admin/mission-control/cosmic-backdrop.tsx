"use client";

import { useEffect, useRef, useState } from "react";

const TEXTURE_URL = "/earth/nasa-black-marble.jpg";
const SPHERE_PIXELS = 720;
const TWINKLES: ReadonlyArray<{ left: string; top: string; delay: string }> = [
  { left: "14%", top: "9%", delay: "0s" },
  { left: "31%", top: "21%", delay: "-1.2s" },
  { left: "47%", top: "6%", delay: "-2.4s" },
  { left: "63%", top: "17%", delay: "-0.6s" },
  { left: "78%", top: "8%", delay: "-3.1s" },
  { left: "90%", top: "23%", delay: "-1.8s" },
  { left: "8%", top: "54%", delay: "-2.9s" },
  { left: "24%", top: "78%", delay: "-0.9s" },
];

function seededRandom(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = Math.imul(state ^ (state >>> 15), 1 | state);
    value = (value + Math.imul(value ^ (value >>> 7), 61 | value)) ^ value;
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

function paintStars(canvas: HTMLCanvasElement) {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.scale(ratio, ratio);
  context.clearRect(0, 0, width, height);
  const random = seededRandom(20261113);
  const count = Math.round((width * height) / 5200);
  for (let index = 0; index < count; index += 1) {
    const x = random() * width;
    const y = random() * height;
    const bright = random();
    const radius = bright > 0.97 ? 1.5 : bright > 0.85 ? 1 : 0.6;
    context.globalAlpha = 0.25 + bright * 0.7;
    context.fillStyle = bright > 0.9 ? "#bfe6ff" : "#ffffff";
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.fill();
  }
}

/** Renders the night side of the Earth once, as an orthographic sphere, from the bundled NASA texture. */
function paintPlanet(canvas: HTMLCanvasElement, texture: HTMLImageElement): boolean {
  const size = SPHERE_PIXELS;
  const sample = document.createElement("canvas");
  sample.width = 1440;
  sample.height = 720;
  const sampleContext = sample.getContext("2d", { willReadFrequently: true });
  const output = canvas.getContext("2d");
  if (!sampleContext || !output) return false;
  sampleContext.drawImage(texture, 0, 0, sample.width, sample.height);
  let source: ImageData;
  try {
    source = sampleContext.getImageData(0, 0, sample.width, sample.height);
  } catch {
    return false;
  }
  canvas.width = size;
  canvas.height = size;
  const image = output.createImageData(size, size);
  const tilt = (-18 * Math.PI) / 180;
  const spin = (-72 * Math.PI) / 180;
  const cosTilt = Math.cos(tilt);
  const sinTilt = Math.sin(tilt);
  const half = size / 2;
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const nx = (x + 0.5 - half) / half;
      const ny = -(y + 0.5 - half) / half;
      const distance = nx * nx + ny * ny;
      const offset = (y * size + x) * 4;
      if (distance > 1) {
        image.data[offset + 3] = 0;
        continue;
      }
      const nz = Math.sqrt(1 - distance);
      const ty = ny * cosTilt - nz * sinTilt;
      const tz = ny * sinTilt + nz * cosTilt;
      const latitude = Math.asin(Math.max(-1, Math.min(1, ty)));
      const longitude = Math.atan2(nx, tz) + spin;
      const u = (((longitude / (2 * Math.PI) + 0.5) % 1) + 1) % 1;
      const v = 0.5 - latitude / Math.PI;
      const sx = Math.min(sample.width - 1, Math.floor(u * sample.width));
      const sy = Math.min(sample.height - 1, Math.floor(v * sample.height));
      const texel = (sy * sample.width + sx) * 4;
      const light = Math.min(1, source.data[texel] / 255 * 1.15 + source.data[texel + 1] / 255 * 0.6);
      const fresnel = Math.pow(1 - nz, 2.2);
      const base = 0.1 + 0.18 * nz;
      const red = 8 + light * 255 * 0.95 + fresnel * 20;
      const green = 18 + base * 70 + light * 215 + fresnel * 110;
      const blue = 44 + base * 190 + light * 120 + fresnel * 255;
      image.data[offset] = Math.min(255, red * (0.55 + 0.45 * nz));
      image.data[offset + 1] = Math.min(255, green);
      image.data[offset + 2] = Math.min(255, blue);
      image.data[offset + 3] = 255;
    }
  }
  output.putImageData(image, 0, 0);
  return true;
}

export function CosmicBackdrop() {
  const planetRef = useRef<HTMLCanvasElement>(null);
  const starsRef = useRef<HTMLCanvasElement>(null);
  const [planetReady, setPlanetReady] = useState(false);

  useEffect(() => {
    const canvas = starsRef.current;
    if (!canvas) return;
    let frame = 0;
    const draw = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => paintStars(canvas));
    };
    draw();
    window.addEventListener("resize", draw);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("resize", draw);
    };
  }, []);

  useEffect(() => {
    const canvas = planetRef.current;
    if (!canvas) return;
    let cancelled = false;
    const texture = new Image();
    texture.decoding = "async";
    texture.onload = () => {
      if (cancelled) return;
      const idle = (window as Window & { requestIdleCallback?: (callback: () => void) => number }).requestIdleCallback;
      const render = () => {
        if (!cancelled && paintPlanet(canvas, texture)) setPlanetReady(true);
      };
      if (idle) idle(render);
      else window.setTimeout(render, 0);
    };
    texture.src = TEXTURE_URL;
    return () => {
      cancelled = true;
      texture.onload = null;
    };
  }, []);

  return (
    <div className="mc-backdrop" aria-hidden="true" data-testid="mission-backdrop">
      <canvas ref={starsRef} className="mc-stars" />
      <div className="mc-glow-top" />
      <div className="mc-streak" />
      <div className="mc-streak" data-b="" />
      {TWINKLES.map((star) => (
        <span key={`${star.left}-${star.top}`} className="mc-twinkle" style={{ left: star.left, top: star.top, animationDelay: star.delay }} />
      ))}
      <div className="mc-planet-stage">
        <div className="mc-planet-wrap">
          <canvas ref={planetRef} data-ready={planetReady ? "true" : "false"} />
        </div>
      </div>
    </div>
  );
}
