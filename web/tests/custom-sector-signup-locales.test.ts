import { expect, it } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { customSectorSignupCopy } from "@/lib/i18n/custom-sector-signup-copy";

it("provides custom sector labels and validation in every canonical locale", () => {
  expect(CANONICAL_LOCALES).toHaveLength(44);
  const english = customSectorSignupCopy("en");
  for (const { code } of CANONICAL_LOCALES) {
    const copy = customSectorSignupCopy(code);
    expect(copy.label, code).not.toBe("");
    expect(copy.required, code).not.toBe("");
    if (!code.startsWith("en")) {
      expect(copy.label, code).not.toBe(english.label);
      expect(copy.required, code).not.toBe(english.required);
    }
  }
});
