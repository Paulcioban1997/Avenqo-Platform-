/** Earth-fixed solar direction from UTC, in the same frame as the globe markers. */

const DEG_TO_RAD = Math.PI / 180;

export interface SolarDirection {
  x: number;
  y: number;
  z: number;
}

/** Earth-fixed unit vector for a latitude/longitude, matching three.js SphereGeometry UVs on an equirectangular map. */
export function earthFixedDirection(latitude: number, longitude: number): SolarDirection {
  const lat = latitude * DEG_TO_RAD;
  const lon = longitude * DEG_TO_RAD;
  return { x: Math.cos(lat) * Math.cos(lon), y: Math.sin(lat), z: -Math.cos(lat) * Math.sin(lon) };
}

export function solarDirectionFromUtc(now: Date): SolarDirection {
  const yearStart = Date.UTC(now.getUTCFullYear(), 0, 0);
  const day = Math.floor((now.getTime() - yearStart) / 86_400_000);
  const declination = DEG_TO_RAD * (
    23.44 * Math.sin(DEG_TO_RAD * ((360 / 365) * (day - 81)))
  );
  const utcHours = now.getUTCHours() + now.getUTCMinutes() / 60;
  return earthFixedDirection(declination / DEG_TO_RAD, (12 - utcHours) * 15);
}

/** Same subsolar point as the globe shader: daylight when the sun is above the site's horizon. */
export function isDaylightAt(now: Date, latitude: number, longitude: number): boolean {
  const sun = solarDirectionFromUtc(now);
  const declination = Math.asin(sun.y);
  const subsolarLongitude = Math.atan2(-sun.z, sun.x);
  const lat = latitude * DEG_TO_RAD;
  const hourAngle = longitude * DEG_TO_RAD - subsolarLongitude;
  const elevation = Math.sin(lat) * Math.sin(declination)
    + Math.cos(lat) * Math.cos(declination) * Math.cos(hourAngle);
  return elevation > 0;
}

export function formatZonedDateTime(now: Date, timeZone: string, locale: string): string | null {
  try {
    return new Intl.DateTimeFormat(locale, {
      timeZone,
      dateStyle: "medium",
      timeStyle: "short",
    }).format(now);
  } catch (error) {
    if (error instanceof RangeError) return null;
    throw error;
  }
}
