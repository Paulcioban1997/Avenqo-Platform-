import { describe, expect, it } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { COMMERCIAL_MODULE_KEYS, commercialModuleName } from "@/lib/i18n/commercial-module-names";
import { localizeModuleName } from "@/lib/i18n/status-labels";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialModuleCount, commercialPlanCopy } from "@/lib/commercial-plan-copy";

describe("commercial catalog", () => {
  it("has exactly ten stable commercial keys and localized labels for all official locales", () => {
    expect(COMMERCIAL_MODULE_KEYS).toHaveLength(11);
    expect(new Set(COMMERCIAL_MODULE_KEYS).size).toBe(11);
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) {
      const labels = COMMERCIAL_MODULE_KEYS.map(key => commercialModuleName(key, code));
      expect(labels.every(Boolean), code).toBe(true);
      expect(new Set(labels).size, code).toBe(11);
      expect(COMMERCIAL_MODULE_KEYS.map(key => localizeModuleName(key, code))).toEqual(labels);
    }
    expect(commercialModuleName("appointments", "fr")).toBeUndefined();
    expect(commercialModuleName("retail", "fr")).toBe("Commerce");
    expect(commercialModuleName("crm", "fr")).toBe("CRM");
    expect(commercialModuleName("procurement", "fr")).toBe("Approvisionnement");
    expect(commercialModuleName("projects", "fr")).toBe("Projets");
    expect(commercialModuleName("manufacturing", "fr")).toBe("Fabrication");
  });

  it("updates the display as the commercial catalog expands", () => {
    expect(commercialModuleCount("fr", 2, 12)).toBe("2 modules sur 12");
    expect(commercialModuleCount("fr", 5, 12)).toBe("5 modules sur 12");
    expect(commercialModuleCount("fr", null, 12)).toBe("12 modules sur 12");
    expect(commercialModuleCount("en", null, 12)).toBe("12 of 12 modules");
  });

  it("distinguishes module caps and credits without a per-plan employee row", () => {
    const [base, pro, enterprise] = commercialPlanCopy("fr");
    expect(base.moduleCount).toBe("2 modules sur 11");
    expect(base.items).not.toContain("Utilisateurs illimités");
    expect(pro.moduleCount).toBe("5 modules sur 11");
    expect(pro.items).not.toContain("Utilisateurs illimités");
    expect(enterprise.moduleCount).toBe("11 modules sur 11");
    expect(enterprise.items).not.toContain("Utilisateurs illimités");
    expect(base.items.map(item => item.replace(/\s/g, " "))).toContain("Stockage total des documents par entreprise: 250 Go");
    expect(pro.items.map(item => item.replace(/\s/g, " "))).toContain("Stockage total des documents par entreprise: 750 Go");
    expect(enterprise.moduleSubtitle).toContain("catalogue AVENQO");
    expect(enterprise.items.map(item => item.replace(/\s/g, " "))).toContain("Stockage total des documents par entreprise: 2 To");
    for (const { code } of CANONICAL_LOCALES) {
      const copy = commercialBillingCopy(code);
      for (const plan of commercialPlanCopy(code)) expect(plan.items, code).not.toContain(copy.unlimitedUsers);
    }
  });
});
