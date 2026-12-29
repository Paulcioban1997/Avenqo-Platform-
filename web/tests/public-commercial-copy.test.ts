import { describe, expect, it } from "vitest";
import { publicCommercialCopy } from "@/lib/i18n/public-commercial-copy";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
describe("public commerce internationalization", () => {
  it.each(CANONICAL_LOCALES.map(item => item.code))("has explicit navigation and hero in %s", locale => {
    const copy = publicCommercialCopy(locale);
    for (const value of Object.values(copy)) expect(value.trim()).not.toBe("");
    if (!locale.startsWith("en")) {
      expect(copy.home).not.toBe("Home");
      expect(copy.pricingHero).not.toBe(publicCommercialCopy("en").pricingHero);
      expect(copy.trialDays).not.toBe(publicCommercialCopy("en").trialDays);
    }
  });
  it("provides the Turkish copy from the customer report", () => {
    expect(publicCommercialCopy("tr")).toMatchObject({
      home: "Ana sayfa", solutions: "Çözümler", about: "Hakkımızda",
      contact: "İletişim", pricingHero: "Şirketinizi ileriye taşıyan planı seçin.",
      trialDays: "7 günlük ücretsiz deneme",
    });
  });
});
