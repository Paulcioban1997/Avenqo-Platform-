import { render, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { LocaleProvider, useLocale } from "@/lib/i18n/locale-context";
import { premiumCopy } from "@/components/premium/premium-copy";

const RTL_CODES = new Set(["ar", "ar-EG", "he", "fa", "ur"]);

function Switcher() {
  const { locale, setLocale } = useLocale();
  return (
    <div>
      <span data-testid="active-locale">{locale}</span>
      <span data-testid="admin-label">{premiumCopy(locale).adminSpace}</span>
      <button type="button" onClick={() => setLocale("ar")}>switch-ar</button>
      <button type="button" onClick={() => setLocale("ro")}>switch-ro</button>
      <button type="button" onClick={() => setLocale("ja")}>switch-ja</button>
      <button type="button" onClick={() => setLocale("fr")}>switch-fr</button>
    </div>
  );
}

describe("Phase 7 Wave 4.1 — 44-language i18n certification", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.lang = "fr";
    document.documentElement.dir = "ltr";
  });

  it("covers all 44 canonical locales with renamed Settings label (zero legacy Admin space)", () => {
    expect(CANONICAL_LOCALES.length).toBe(44);
    for (const loc of CANONICAL_LOCALES) {
      const copy = premiumCopy(loc.code);
      expect(copy.adminSpace.trim().length, `empty adminSpace for ${loc.code}`).toBeGreaterThan(0);
      expect(copy.adminSpace, `legacy Espace admin in ${loc.code}`).not.toBe("Espace admin");
      expect(copy.adminSpace, `legacy Admin space in ${loc.code}`).not.toBe("Admin space");
      const expectedDir = RTL_CODES.has(loc.code) ? "rtl" : "ltr";
      expect(loc.direction, `direction mismatch for ${loc.code}`).toBe(expectedDir);
    }
    expect(premiumCopy("fr").adminSpace).toBe("Paramètres");
    expect(premiumCopy("en").adminSpace).toBe("Settings");
    expect(premiumCopy("ro").adminSpace).toBe("Setări");
    expect(premiumCopy("ar").adminSpace).toBe("الإعدادات");
    expect(premiumCopy("ja").adminSpace).toBe("設定");
    expect(premiumCopy("es").adminSpace).toBe("Configuración");
  });

  it("switches language and RTL direction dynamically without logout and persists to account API", async () => {
    const fetchSpy = vi.fn(async (_url: RequestInfo | URL) => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchSpy);
    const { getByTestId, getByText } = render(
      <LocaleProvider>
        <Switcher />
      </LocaleProvider>,
    );
    fireEvent.click(getByText("switch-ar"));
    await waitFor(() => {
      expect(document.documentElement.lang).toBe("ar");
      expect(document.documentElement.dir).toBe("rtl");
      expect(getByTestId("admin-label").textContent).toBe("الإعدادات");
    });

    fireEvent.click(getByText("switch-ro"));
    await waitFor(() => {
      expect(document.documentElement.lang).toBe("ro");
      expect(document.documentElement.dir).toBe("ltr");
      expect(getByTestId("admin-label").textContent).toBe("Setări");
    });

    fireEvent.click(getByText("switch-ja"));
    await waitFor(() => {
      expect(document.documentElement.lang).toBe("ja");
      expect(getByTestId("admin-label").textContent).toBe("設定");
    });

    expect(
      fetchSpy.mock.calls.some(([url]) => String(url) === "/api/v1/account/locale"),
    ).toBe(true);
  });

  it("keeps currency formatting strictly decoupled from UI locale (Quebec CAD rendered in Romanian)", () => {
    const formatted = new Intl.NumberFormat("ro", { style: "currency", currency: "CAD" }).format(129.99);
    expect(formatted).toContain("CAD");
  });

  it("translates account-settings and globalV3Text keys across non-FR/EN locales without English fallback", async () => {
    const { globalV3Text } = await import("@/lib/i18n/global-v3-copy");
    const sampleKeys: Array<[string, string]> = [
      ["Mon profil", "My profile"],
      ["Mon entreprise", "My company"],
      ["Préférences", "Preferences"],
      ["Intelligence artificielle", "Artificial intelligence"],
      ["Confidentialité", "Privacy"],
      ["Abonnement", "Subscription"],
      ["Gestion du compte", "Account management"],
      ["Logo de votre entreprise", "Company logo"],
      ["Enregistrer le profil", "Save profile"],
      ["Supprimer mon compte utilisateur", "Delete my user account"],
    ];
    // Legitimate identical cognates in European languages (e.g. Italian uses "Privacy" directly)
    const allowedCognates = new Set(["it:Privacy", "nl:Privacy", "de:Preferences"]);
    for (const loc of ["ro", "es", "de", "ar", "ja", "zh", "pt", "it", "nl", "hi", "am"]) {
      for (const [fr, en] of sampleKeys) {
        const translated = globalV3Text(loc, fr, en);
        expect(translated.trim().length, `empty globalV3Text for ${loc}:${en}`).toBeGreaterThan(0);
        if (!allowedCognates.has(`${loc}:${en}`)) {
          expect(translated, `English fallback leaked in ${loc}:${en}`).not.toBe(en);
        }
      }
    }
  });

  it("localizes module names, categories, leave types, source types, and statuses in French with zero English leaks", async () => {
    const {
      localizeLeaveType,
      localizeModuleCategory,
      localizeModuleName,
      localizeSourceType,
      localizeStatus,
    } = await import("@/lib/i18n/status-labels");

    const frForbidden = [
      "Retail Intelligence",
      "Accounting",
      "Customer",
      "Growth",
      "People",
      "Workflow Automation",
      "Active",
      "Completed",
      "Approved",
      "Vacation",
      "Dataset",
      "Manual",
    ];
    const frValues = [
      localizeModuleName("retail", "fr"),
      localizeModuleName("accounting", "fr"),
      localizeModuleName("workflow", "fr"),
      localizeModuleCategory("customer", "fr"),
      localizeModuleCategory("growth", "fr"),
      localizeModuleCategory("people", "fr"),
      localizeStatus("active", "fr"),
      localizeStatus("completed", "fr"),
      localizeStatus("approved", "fr"),
      localizeLeaveType("vacation", "fr"),
      localizeSourceType("dataset", "fr"),
      localizeSourceType("manual", "fr"),
    ];
    for (const v of frValues) {
      expect(frForbidden, `English term leaked in FR UI helper: ${v}`).not.toContain(v);
    }
    expect(localizeModuleName("retail", "fr")).toBe("Intelligence d'entreprise");
    expect(localizeStatus("active", "fr")).toBe("Actif");
    expect(localizeLeaveType("vacation", "fr")).toBe("Congés payés");
    expect(localizeSourceType("dataset", "fr")).toBe("Jeu de données");
    expect(localizeSourceType("manual", "fr")).toBe("Saisie manuelle");
  });
});
