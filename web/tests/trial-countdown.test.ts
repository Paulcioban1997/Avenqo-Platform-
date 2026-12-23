import { describe, expect, it } from "vitest";
import { formatTrialCountdown } from "@/lib/billing/trial-countdown";

describe("formatTrialCountdown", () => {
  it("formats the exact remaining duration and clamps expired trials to zero", () => {
    const now = Date.parse("2026-01-01T00:00:00.000Z");
    expect(formatTrialCountdown("2026-01-08T01:02:03.000Z", now, "en")).toBe("7d 01h 02m 03s");
    expect(formatTrialCountdown("2025-12-31T23:59:59.000Z", now, "en")).toBe("0d 00h 00m 00s");
  });

  it("returns no countdown for absent or invalid expiry timestamps", () => {
    expect(formatTrialCountdown(null, Date.now(), "fr")).toBeNull();
    expect(formatTrialCountdown("not-a-date", Date.now(), "fr")).toBeNull();
  });
});
