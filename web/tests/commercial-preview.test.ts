import { describe, expect, it } from "vitest";
import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";

describe("commercial preview grid", () => {
  it("keeps the proposed annual savings and does not mark the grid as applied", () => {
    expect(COMMERCIAL_PREVIEW.applied).toBe(false);
    expect(COMMERCIAL_PREVIEW.base.monthly * 12 - COMMERCIAL_PREVIEW.base.annual).toBeCloseTo(79.89, 2);
    expect(COMMERCIAL_PREVIEW.professional.monthly * 12 - COMMERCIAL_PREVIEW.professional.annual).toBeCloseTo(179.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.monthly * 12 - COMMERCIAL_PREVIEW.enterprise.annual).toBeCloseTo(499.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.annual / 12).toBeCloseTo(208.33, 2);
  });
});
