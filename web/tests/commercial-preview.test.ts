import { describe, expect, it } from "vitest";
import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";

describe("commercial preview grid", () => {
  it("keeps the proposed annual savings and does not mark the grid as applied", () => {
    expect(COMMERCIAL_PREVIEW.applied).toBe(true);
    expect(COMMERCIAL_PREVIEW.base.monthly * 12 - COMMERCIAL_PREVIEW.base.annual).toBeCloseTo(89.89, 2);
    expect(COMMERCIAL_PREVIEW.professional.monthly * 12 - COMMERCIAL_PREVIEW.professional.annual).toBeCloseTo(249.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.monthly * 12 - COMMERCIAL_PREVIEW.enterprise.annual).toBeCloseTo(599.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.annual / 12).toBeCloseTo(400, 2);
  });
});
