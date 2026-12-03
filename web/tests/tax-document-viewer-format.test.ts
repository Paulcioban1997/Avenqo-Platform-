import { describe, expect, it } from "vitest";
import { formatTaxValue, humanizeTaxKey } from "@/components/accounting/tax-intelligence-panel";

describe("Tax document viewer formatting (never raw JSON for clients)", () => {
  it("humanizes backend keys into readable labels", () => {
    expect(humanizeTaxKey("total_employment_income")).toBe("Total employment income");
    expect(humanizeTaxKey("grossPayroll")).toBe("Gross Payroll");
    expect(humanizeTaxKey("")).toBe("—");
  });

  it("formats numbers per locale, booleans as words and empties as a dash", () => {
    expect(formatTaxValue(1234.5, "en-CA", false)).toBe("1,234.5");
    expect(formatTaxValue(true, "fr-CA", true)).toBe("Oui");
    expect(formatTaxValue(false, "en", false)).toBe("No");
    expect(formatTaxValue(null, "fr-CA", true)).toBe("—");
    expect(formatTaxValue([], "fr-CA", true)).toBe("—");
  });

  it("renders nested objects as labelled lines without JSON braces or quotes", () => {
    const out = formatTaxValue(
      { employee_count: 3, slips: [{ box_14: 52000 }], verified: false },
      "en-CA",
      false,
    );
    expect(out).toContain("Employee count : 3");
    expect(out).toContain("Box 14 : 52,000");
    expect(out).toContain("Verified : No");
    expect(out).not.toMatch(/[{}"]/);
  });
});
