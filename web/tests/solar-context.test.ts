import { describe, expect, it } from "vitest";
import {
  localTemporalContext,
  seasonAtLocation,
  solarAltitudeDegrees,
  solarDirectionEarthFixed,
  solarPhaseAtLocation,
} from "@/components/global-intelligence/solar-context";

describe("solar and local temporal context", () => {
  it("keeps Montreal in daylight at 13:00 local on December 5", () => {
    const now = new Date("2026-12-05T18:00:00Z");
    const context = localTemporalContext({
      now,
      timeZone: "America/Toronto",
      latitude: 45.5019,
      longitude: -73.5674,
      locale: "fr-CA",
    });

    expect(context.localDateTime).toContain("13");
    expect(context.season).toBe("winter");
    expect(context.solarPhase).toBe("day");
    expect(context.solarAltitudeDegrees).toBeGreaterThan(0);
  });

  it("uses the southern hemisphere season and real twilight in Sao Paulo", () => {
    const now = new Date("2026-12-05T22:00:00Z");
    const context = localTemporalContext({
      now,
      timeZone: "America/Sao_Paulo",
      latitude: -23.5505,
      longitude: -46.6333,
      locale: "pt-BR",
    });

    expect(context.localDateTime).toContain("19");
    expect(context.season).toBe("summer");
    expect(context.solarPhase).toBe("civil_twilight");
    expect(context.solarAltitudeDegrees).toBeLessThan(0);
  });

  it("does not invent temperate seasons near the equator", () => {
    expect(seasonAtLocation(12, -3.1)).toBe("tropical");
    expect(seasonAtLocation(12, null)).toBe("unknown");
  });

  it("places the subsolar point on the lit hemisphere", () => {
    const now = new Date("2026-06-21T12:00:00Z");
    const sun = solarDirectionEarthFixed(now);
    const altitude = solarAltitudeDegrees(
      now,
      sun.declinationDegrees,
      sun.subsolarLongitudeDegrees,
    );

    expect(altitude).toBeGreaterThan(89.9);
    expect(solarPhaseAtLocation(now, 51.5074, -0.1278)).toBe("day");
  });
});
