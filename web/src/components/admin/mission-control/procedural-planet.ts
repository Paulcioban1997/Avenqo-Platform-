/**
 * Fully procedural night-side planet map for the Mission Control backdrop.
 *
 * Every pixel comes from seeded noise computed in this file, so the artwork has no third-party
 * licence: it is an original, fictional planet and is never presented as Earth. The map is
 * equirectangular and sampled on the unit sphere, which keeps it seamless at the poles and the
 * antimeridian.
 */

export const PLANET_SEED = 20261113;

function hash3(seed: number, x: number, y: number, z: number): number {
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263) ^ Math.imul(z | 0, 2147483647) ^ Math.imul(seed | 0, 1274126177);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h = h ^ (h >>> 16);
  return (h >>> 0) / 4294967296;
}

const smooth = (t: number) => t * t * (3 - 2 * t);

function valueNoise(seed: number, x: number, y: number, z: number): number {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const zi = Math.floor(z);
  const xf = smooth(x - xi);
  const yf = smooth(y - yi);
  const zf = smooth(z - zi);
  let total = 0;
  for (let dz = 0; dz <= 1; dz += 1) {
    for (let dy = 0; dy <= 1; dy += 1) {
      for (let dx = 0; dx <= 1; dx += 1) {
        const weight = (dx ? xf : 1 - xf) * (dy ? yf : 1 - yf) * (dz ? zf : 1 - zf);
        total += weight * hash3(seed, xi + dx, yi + dy, zi + dz);
      }
    }
  }
  return total;
}

function fractal(seed: number, x: number, y: number, z: number, octaves: number): number {
  let amplitude = 0.5;
  let frequency = 1;
  let sum = 0;
  let norm = 0;
  for (let octave = 0; octave < octaves; octave += 1) {
    sum += amplitude * valueNoise(seed + octave * 101, x * frequency, y * frequency, z * frequency);
    norm += amplitude;
    amplitude *= 0.5;
    frequency *= 2.03;
  }
  return sum / norm;
}

export interface PlanetMap {
  width: number;
  height: number;
  /** One byte per texel: relative brightness of the settlement lights on the night side, 0-255. */
  lights: Uint8ClampedArray;
}

/** Builds the light map. Deterministic: the same seed always yields the same bytes. */
export function buildPlanetMap(width = 1024, height = 512, seed = PLANET_SEED): PlanetMap {
  const lights = new Uint8ClampedArray(width * height);
  for (let row = 0; row < height; row += 1) {
    const latitude = Math.PI * (0.5 - (row + 0.5) / height);
    const cosLat = Math.cos(latitude);
    const sinLat = Math.sin(latitude);
    for (let column = 0; column < width; column += 1) {
      const longitude = 2 * Math.PI * ((column + 0.5) / width - 0.5);
      const x = cosLat * Math.cos(longitude);
      const y = sinLat;
      const z = cosLat * Math.sin(longitude);
      const land = fractal(seed, x * 2.1 + 7, y * 2.1 + 3, z * 2.1 + 11, 6);
      const polar = Math.abs(sinLat) > 0.9 ? (Math.abs(sinLat) - 0.9) * 10 : 0;
      const coast = Math.max(0, Math.min(1, (land - 0.5) * 7)) * (1 - polar);
      if (coast <= 0) continue;
      const region = fractal(seed + 977, x * 5.5, y * 5.5, z * 5.5, 4);
      const density = Math.max(0, region - 0.42) * 2.4;
      const speckle = hash3(seed + 31, column, row, 1);
      const lit = density * (speckle > 0.74 ? 1 : speckle > 0.55 ? 0.35 : 0.08);
      const glow = coast * (0.1 + Math.min(1, density) * 0.28);
      lights[row * width + column] = Math.min(255, (lit * 0.8 + glow) * 255);
    }
  }
  return { width, height, lights };
}
