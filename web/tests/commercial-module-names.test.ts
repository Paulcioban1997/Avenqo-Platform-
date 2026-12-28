import { describe, expect, it } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { COMMERCIAL_MODULE_KEYS, commercialModuleName } from "@/lib/i18n/commercial-module-names";
import { localizeModuleName } from "@/lib/i18n/status-labels";
import { commercialPlanCopy } from "@/lib/commercial-plan-copy";

describe("commercial catalog", () => {
  it("has exactly ten stable commercial keys and localized labels for all official locales", () => {
    expect(COMMERCIAL_MODULE_KEYS).toHaveLength(10);
    expect(new Set(COMMERCIAL_MODULE_KEYS).size).toBe(10);
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) {
      const labels = COMMERCIAL_MODULE_KEYS.map(key => commercialModuleName(key, code));
      expect(labels.every(Boolean), code).toBe(true);
      expect(new Set(labels).size, code).toBe(10);
      expect(COMMERCIAL_MODULE_KEYS.map(key => localizeModuleName(key, code))).toEqual(labels);
    }
    expect(commercialModuleName("appointments", "fr")).toBeUndefined();
    expect(commercialModuleName("retail", "fr")).toBe("Ventes et commerce");
    expect(commercialModuleName("crm", "fr")).toBe("Clients et rendez-vous");
  });

  it("distinguishes module caps from seats and credits", () => {
    const [base, pro, enterprise] = commercialPlanCopy("fr");
    expect(base.items).toContain("2 modules professionnels au choix");
    expect(base.items).toContain("3 utilisateurs inclus");
    expect(pro.items).toContain("5 modules professionnels au choix");
    expect(pro.items).toContain("10 utilisateurs inclus");
    expect(enterprise.items).toContain("Tous les modules disponibles, sans plafond numérique");
  });
});
