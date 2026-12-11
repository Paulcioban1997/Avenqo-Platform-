import { describe, expect, it } from "vitest";
import { formatZonedDateTime, solarDirectionFromUtc } from "@/components/global-intelligence/solar-position";

describe("solar position from UTC", () => {
  it("moves the sun when UTC changes and keeps a summer declination at the June solstice", () => {
    const noon = solarDirectionFromUtc(new Date("2026-06-21T12:00:00Z"));
    const midnight = solarDirectionFromUtc(new Date("2026-06-21T00:00:00Z"));

    expect(noon.y).toBeGreaterThan(0.3);
    expect(Math.abs(noon.z)).toBeLessThan(0.05);
    expect(midnight.x).not.toBeCloseTo(noon.x, 1);
    expect(Math.hypot(noon.x, noon.y, noon.z)).toBeCloseTo(1, 5);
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
