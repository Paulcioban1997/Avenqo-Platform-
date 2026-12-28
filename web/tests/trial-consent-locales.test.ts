import { describe, expect, it } from "vitest";
import { LOCALES } from "@/lib/i18n/locales";
import { trialConsentCopy } from "@/lib/i18n/trial-consent-copy";

describe("trial consent across all canonical locales", () => {
  it("provides all five explicit consent messages in 44 locales without English fallback", () => {
    expect(LOCALES).toHaveLength(44);
    const en = trialConsentCopy("en");
    for (const { code } of LOCALES) {
      const localized = trialConsentCopy(code);
      expect(Object.keys(localized)).toHaveLength(5);
      for (const key of Object.keys(en) as (keyof typeof en)[]) {
        expect(localized[key].trim(), code + ":" + key).not.toBe("");
        if (!code.startsWith("en")) {
          expect(localized[key], code + ":" + key).not.toBe(en[key]);
        }
      }
    }
  });
  it("keeps regional variants consistent", () => {
    expect(trialConsentCopy("fr-FR")).toEqual(trialConsentCopy("fr"));
    expect(trialConsentCopy("en-GB")).toEqual(trialConsentCopy("en"));
    expect(trialConsentCopy("ar-EG")).toEqual(trialConsentCopy("ar"));
  });
});
