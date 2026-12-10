const DAY_MS = 86_400_000;
const DEG_TO_RAD = Math.PI / 180;
const RAD_TO_DEG = 180 / Math.PI;

export type SolarPhase = "day" | "civil_twilight" | "night";
export type LocalSeason = "winter" | "spring" | "summer" | "autumn" | "tropical" | "unknown";

export const SEASON_COPY: Record<LocalSeason, readonly [string, string]> = {
  winter: ["Hiver local", "Local winter"],
  spring: ["Printemps local", "Local spring"],
  summer: ["Été local", "Local summer"],
  autumn: ["Automne local", "Local autumn"],
  tropical: ["Zone tropicale", "Tropical zone"],
  unknown: ["Saison non déterminée", "Season not determined"],
};

export const SOLAR_PHASE_COPY: Record<SolarPhase, readonly [string, string]> = {
  day: ["Jour astronomique", "Astronomical daylight"],
  civil_twilight: ["Crépuscule civil", "Civil twilight"],
  night: ["Nuit astronomique", "Astronomical night"],
};

export interface EarthFixedDirection {
  x: number;
  y: number;
  z: number;
  declinationDegrees: number;
  subsolarLongitudeDegrees: number;
}

export interface LocalTemporalContext {
  localDateTime: string;
  season: LocalSeason;
  solarPhase: SolarPhase | null;
  solarAltitudeDegrees: number | null;
}

function dayOfYear(now: Date): number {
  const start = Date.UTC(now.getUTCFullYear(), 0, 1);
  return Math.floor((now.getTime() - start) / DAY_MS) + 1;
}

function normalizeLongitude(longitude: number): number {
  return ((longitude + 540) % 360) - 180;
}

export function solarDirectionEarthFixed(now: Date): EarthFixedDirection {
  const utcHours = now.getUTCHours()
    + now.getUTCMinutes() / 60
    + now.getUTCSeconds() / 3600;
  const fractionalYear = 2 * Math.PI / 365
    * (dayOfYear(now) - 1 + (utcHours - 12) / 24);
  const equationOfTimeMinutes = 229.18 * (
    0.000075
    + 0.001868 * Math.cos(fractionalYear)
    - 0.032077 * Math.sin(fractionalYear)
    - 0.014615 * Math.cos(2 * fractionalYear)
    - 0.040849 * Math.sin(2 * fractionalYear)
  );
  const declination = (
    0.006918
    - 0.399912 * Math.cos(fractionalYear)
    + 0.070257 * Math.sin(fractionalYear)
    - 0.006758 * Math.cos(2 * fractionalYear)
    + 0.000907 * Math.sin(2 * fractionalYear)
    - 0.002697 * Math.cos(3 * fractionalYear)
    + 0.00148 * Math.sin(3 * fractionalYear)
  );
  const subsolarLongitude = normalizeLongitude(
    -15 * (utcHours - 12 + equationOfTimeMinutes / 60),
  );
  const longitudeRadians = subsolarLongitude * DEG_TO_RAD;
  const cosDeclination = Math.cos(declination);

  return {
    x: cosDeclination * Math.cos(longitudeRadians),
    y: Math.sin(declination),
    z: -cosDeclination * Math.sin(longitudeRadians),
    declinationDegrees: declination * RAD_TO_DEG,
    subsolarLongitudeDegrees: subsolarLongitude,
  };
}

export function solarAltitudeDegrees(
  now: Date,
  latitude: number,
  longitude: number,
): number {
  if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) {
    throw new RangeError("Latitude must be between -90 and 90 degrees.");
  }
  if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) {
    throw new RangeError("Longitude must be between -180 and 180 degrees.");
  }
  const latitudeRadians = latitude * DEG_TO_RAD;
  const longitudeRadians = longitude * DEG_TO_RAD;
  const location = {
    x: Math.cos(latitudeRadians) * Math.cos(longitudeRadians),
    y: Math.sin(latitudeRadians),
    z: -Math.cos(latitudeRadians) * Math.sin(longitudeRadians),
  };
  const sun = solarDirectionEarthFixed(now);
  const dot = Math.max(-1, Math.min(1,
    location.x * sun.x + location.y * sun.y + location.z * sun.z,
  ));
  return Math.asin(dot) * RAD_TO_DEG;
}

export function solarPhaseAtLocation(
  now: Date,
  latitude: number,
  longitude: number,
): SolarPhase {
  const altitude = solarAltitudeDegrees(now, latitude, longitude);
  if (altitude >= -0.833) return "day";
  if (altitude >= -6) return "civil_twilight";
  return "night";
}

export function seasonAtLocation(month: number, latitude: number | null): LocalSeason {
  if (!Number.isInteger(month) || month < 1 || month > 12) {
    throw new RangeError("Month must be between 1 and 12.");
  }
  if (latitude === null || !Number.isFinite(latitude)) return "unknown";
  if (Math.abs(latitude) < 10) return "tropical";

  const northernSeason: LocalSeason = month <= 2 || month === 12
    ? "winter"
    : month <= 5
      ? "spring"
      : month <= 8
        ? "summer"
        : "autumn";
  if (latitude >= 0) return northernSeason;
  const southernSeason: Partial<Record<LocalSeason, LocalSeason>> = {
    winter: "summer",
    spring: "autumn",
    summer: "winter",
    autumn: "spring",
  };
  return southernSeason[northernSeason] ?? northernSeason;
}

export function localTemporalContext({
  now,
  timeZone,
  latitude,
  longitude,
  locale,
}: {
  now: Date;
  timeZone: string;
  latitude: number | null;
  longitude: number | null;
  locale: string;
}): LocalTemporalContext {
  const monthParts = new Intl.DateTimeFormat("en-US-u-nu-latn", {
    timeZone,
    month: "numeric",
  }).formatToParts(now);
  const month = Number(monthParts.find((part) => part.type === "month")?.value);
  const hasCoordinates = latitude !== null
    && longitude !== null
    && Number.isFinite(latitude)
    && Number.isFinite(longitude);
  const altitude = hasCoordinates
    ? solarAltitudeDegrees(now, latitude, longitude)
    : null;

  return {
    localDateTime: new Intl.DateTimeFormat(locale, {
      timeZone,
      dateStyle: "medium",
      timeStyle: "short",
    }).format(now),
    season: seasonAtLocation(month, latitude),
    solarPhase: altitude === null
      ? null
      : altitude >= -0.833
        ? "day"
        : altitude >= -6
          ? "civil_twilight"
          : "night",
    solarAltitudeDegrees: altitude,
  };
}
