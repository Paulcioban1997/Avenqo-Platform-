import { describe, expect, it } from "vitest";
import { COMMERCIAL_PREVIEW, formatCad } from "@/lib/commercial-preview";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";

describe("commercial preview grid", () => {
  it("keeps the approved annual savings", () => {
    expect(COMMERCIAL_PREVIEW.applied).toBe(true);
    expect(COMMERCIAL_PREVIEW.base.monthly * 12 - COMMERCIAL_PREVIEW.base.annual).toBeCloseTo(79.89, 2);
    expect(COMMERCIAL_PREVIEW.professional.monthly * 12 - COMMERCIAL_PREVIEW.professional.annual).toBeCloseTo(179.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.monthly * 12 - COMMERCIAL_PREVIEW.enterprise.annual).toBeCloseTo(499.89, 2);
    expect(COMMERCIAL_PREVIEW.enterprise.annual / 12).toBeCloseTo(208.33, 2);
  });
  it("matches the approved cents for all six displayed amounts", () => {
    expect([COMMERCIAL_PREVIEW.base, COMMERCIAL_PREVIEW.professional, COMMERCIAL_PREVIEW.enterprise]
      .map(p => [Math.round(p.monthly * 100), Math.round(p.annual * 100)]))
      .toEqual([[3999, 39999], [8999, 89999], [24999, 249999]]);
  });
  it("formats the six CAD amounts in each canonical locale without throwing", () => {
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) {
      for (const p of [COMMERCIAL_PREVIEW.base, COMMERCIAL_PREVIEW.professional, COMMERCIAL_PREVIEW.enterprise]) {
        expect(formatCad(p.monthly, code)).not.toBe("");
        expect(formatCad(p.annual, code)).not.toBe("");
      }
    }
  });
});
