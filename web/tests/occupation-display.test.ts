import { describe, expect, it } from "vitest";
import {
  invitationFromResponsibility,
  occupationTitle,
  occupationTitleFromStored,
  responsibilityById,
} from "@/lib/workspace/company-responsibilities";
import catalog from "../../shared/occupations/occupation_display.json";
import generatedCatalog from "@/lib/workspace/occupation-display.generated.json";
import locales from "../../shared/locales/canonical_locales.json";

describe("occupation display catalog", () => {
  it("covers every canonical locale and keeps invitation titles in French or English", () => {
    const codes = (locales as Array<{ code: string }>).map((item) => item.code);
    expect(codes).toHaveLength(44);
    const receptionist = responsibilityById("receptionniste");
    for (const code of codes) {
      expect(catalog.titles.receptionniste[code as keyof typeof catalog.titles.receptionniste]).toBeTruthy();
      const displayed = occupationTitle(receptionist, code);
      expect(displayed.trim()).not.toBe("");
    }
    expect(occupationTitle(receptionist, "es")).toBe("Recepcionista");
    expect(occupationTitle(receptionist, "de")).toBe("Empfangskraft");
    expect(occupationTitle(receptionist, "ja")).toBe("受付");
    expect(invitationFromResponsibility("receptionniste", "es").job_title).toBe("Receptionist");
    expect(invitationFromResponsibility("receptionniste", "fr").job_title).toBe("Réceptionniste");
    expect(occupationTitleFromStored("Receptionist", "de")).toBe("Empfangskraft");
    expect(occupationTitleFromStored("Réceptionniste", "ja")).toBe("受付");
    expect(occupationTitleFromStored("Owner", "fr")).toBe("Propriétaire");
    expect(occupationTitleFromStored("Owner", "es")).toBe("Propietario");
    expect(generatedCatalog).toEqual(catalog);
  });
});
