import { describe, expect, it } from "vitest";
import { isMercatorLocation, latLngToWorldPx, worldPxToLatLng, nearestWorldDelta, wrapLongitude, TILE_SIZE } from "@/lib/urban-map-projection";

describe("worldwide urban imagery projection", () => {
  it("pans across the antimeridian in both directions", () => {
    const width = TILE_SIZE * 2 ** 8;
    expect(worldPxToLatLng(width + width/360, width/2, 8).longitude).toBeCloseTo(-179);
    expect(worldPxToLatLng(-width/360, width/2, 8).longitude).toBeCloseTo(179);
    expect(wrapLongitude(540)).toBe(-180);
  });
  it("keeps markers on the nearest world copy across the date line", () => {
    const zoom = 10;
    const a = latLngToWorldPx(-17, 179.9, zoom);
    const b = latLngToWorldPx(-17, -179.9, zoom);
    expect(nearestWorldDelta(b.x, a.x, zoom)).toBeCloseTo(TILE_SIZE * 2 ** zoom * .2/360);
  });
  it.each([[45.5,-73.6],[-33.9,151.2],[35.7,139.7],[-23.5,-46.6],[30,31],[52.5,13.4]])("round-trips coordinates across six inhabited continents (%s,%s)", (lat,lng) => {
    const p = latLngToWorldPx(lat,lng,12);
    const result = worldPxToLatLng(p.x,p.y,12);
    expect(result.latitude).toBeCloseTo(lat,6);
    expect(result.longitude).toBeCloseTo(lng,6);
  });
  it("does not misplace polar or invalid markers onto the Mercator boundary", () => {
    expect(isMercatorLocation(89, 30)).toBe(false);
    expect(isMercatorLocation(-90, 0)).toBe(false);
    expect(isMercatorLocation(0, 181)).toBe(false);
    expect(isMercatorLocation(NaN, 0)).toBe(false);
    expect(isMercatorLocation(80,180)).toBe(true);
  });
});
