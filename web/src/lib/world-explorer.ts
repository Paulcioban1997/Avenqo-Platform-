import { countryCode } from "@/lib/worldwide-location";
import { groupedCountryOptions } from "@/lib/i18n/region-menu-copy";

export interface WorldPlace {
  name: string;
  latitude: number;
  longitude: number;
  country: string;
  country_code?: string | null;
  region?: string | null;
  city?: string | null;
  timezone?: string | null;
  precision?: string | null;
  source: string;
}

export function validCoordinates(lat: unknown, lon: unknown): boolean {
  return typeof lat === "number" && typeof lon === "number" && Number.isFinite(lat) && Number.isFinite(lon) &&
    lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180;
}

export function normalizePlaceText(s: string | null | undefined): string {
  return (s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
}

type GeoIdentity = { city?: string | null; region?: string | null; country?: string | null; country_code?: string | null; latitude: number; longitude: number };

export function sameOperationPlace(a: GeoIdentity, b: GeoIdentity): boolean {
  if (!validCoordinates(a.latitude, a.longitude) || !validCoordinates(b.latitude, b.longitude)) return false;
  const country = (v: GeoIdentity) => normalizePlaceText(v.country_code || countryCode(v.country || "") || v.country);
  const cityA = normalizePlaceText(a.city), cityB = normalizePlaceText(b.city);
  // Same city name by itself cannot establish geographic identity (Paris, Texas vs France).
  if (country(a) && country(b) && country(a) !== country(b)) return false;
  const regionA = normalizePlaceText(a.region), regionB = normalizePlaceText(b.region);
  if (regionA && regionB && regionA !== regionB) return false;
  if (cityA && cityB && cityA !== cityB) return false;
  const longitudeDistance = Math.min(Math.abs(a.longitude - b.longitude), 360 - Math.abs(a.longitude - b.longitude));
  // Small radius avoids grouping separate municipalities or a missing country across the planet.
  return Math.abs(a.latitude-b.latitude) <= 0.1 && longitudeDistance <= 0.1;
}

// ISO territories in the UN South America geographic grouping. All other
// American territories remain in North America (including Central America
// and the Caribbean); Antarctica retains its separate non-inhabited group.
const SOUTH_AMERICA = new Set("AR BO BR CL CO EC FK GF GY PE PY SR UY VE".split(" "));

export function worldCountryGroups(locale: string) {
  const regionName = (code: string, fallback: string) => {
    try { return new Intl.DisplayNames([locale], {type:"region"}).of(code) || fallback; }
    catch { return fallback; }
  };
  return groupedCountryOptions(locale).flatMap<{key:string; label:string; options:ReturnType<typeof groupedCountryOptions>[number]["options"]}>(group => group.key !== "americas" ? [group] : [
    {key:"north-america", label:regionName("003", "North America"), options:group.options.filter(c => !SOUTH_AMERICA.has(c.code))},
    {key:"south-america", label:regionName("005", "South America"), options:group.options.filter(c => SOUTH_AMERICA.has(c.code))},
  ]);
}

export function continentForPlace(code: string | null | undefined, locale: string): string | null {
  if (!code) return null;
  return worldCountryGroups(locale).find(group => group.options.some(option => option.code === code.toUpperCase()))?.label ?? null;
}

export function parseWorldPlace(value: unknown): WorldPlace | null {
  if (!value || typeof value !== "object") return null;
  const p = value as Record<string, unknown>;
  if (typeof p.name !== "string" || !p.name.trim() || typeof p.country !== "string" || !validCoordinates(p.latitude, p.longitude)) return null;
  const optional = (k: string) => typeof p[k] === "string" ? p[k] as string : null;
  let timezone = optional("timezone");
  if (timezone) {
    try { new Intl.DateTimeFormat("en", { timeZone: timezone }); } catch { timezone = null; }
  }
  return { name: p.name, country: p.country, latitude: p.latitude as number, longitude: p.longitude as number,
    country_code: optional("country_code"), region: optional("region"), city: optional("city"), timezone,
    precision: optional("precision"), source: optional("source") || "unknown" };
}

