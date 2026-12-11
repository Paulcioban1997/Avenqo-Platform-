import { describe, expect, it } from "vitest";
import { earthFixedDirection, formatZonedDateTime, isDaylightAt, solarDirectionFromUtc } from "@/components/global-intelligence/solar-position";

describe("solar position from UTC", () => {
  it("moves the sun when UTC changes and keeps a summer declination at the June solstice", () => {
    const noon = solarDirectionFromUtc(new Date("2026-06-21T12:00:00Z"));
    const midnight = solarDirectionFromUtc(new Date("2026-06-21T00:00:00Z"));

    expect(noon.y).toBeGreaterThan(0.3);
    expect(Math.abs(noon.z)).toBeLessThan(0.05);
    expect(midnight.x).not.toBeCloseTo(noon.x, 1);
    expect(Math.hypot(noon.x, noon.y, noon.z)).toBeCloseTo(1, 5);
  });

  it("lights the hemisphere under the subsolar point in the marker frame", () => {
    const dot = (a: { x: number; y: number; z: number }, b: { x: number; y: number; z: number }) => a.x * b.x + a.y * b.y + a.z * b.z;
    const afternoon = new Date("2026-12-11T15:12:00Z");
    const sun = solarDirectionFromUtc(afternoon);
    const montreal = earthFixedDirection(45.5017, -73.5673);
    const tokyo = earthFixedDirection(35.68, 139.69);
    expect(dot(sun, montreal)).toBeGreaterThan(0);
    expect(dot(sun, tokyo)).toBeLessThan(0);
    expect(isDaylightAt(afternoon, 45.5017, -73.5673)).toBe(true);
    expect(isDaylightAt(afternoon, 35.68, 139.69)).toBe(false);
    const sixUtc = solarDirectionFromUtc(new Date("2026-03-20T06:00:00Z"));
    expect(dot(sixUtc, earthFixedDirection(0, 90))).toBeGreaterThan(0.95);
  });

  it("formats a real local time from the stored timezone", () => {
    const local = formatZonedDateTime(
      new Date("2026-12-05T18:00:00Z"),
      "America/Toronto",
      "fr-CA",
    );

    expect(local).toContain("13");
    expect(formatZonedDateTime(new Date(), "Not/AZone", "en")).toBeNull();
  });
});
