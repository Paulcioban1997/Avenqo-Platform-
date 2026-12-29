import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import * as companySectors from "@/lib/sectors/company-sectors";
import {
  COMPANY_SECTORS,
  COMPANY_SECTOR_LOCALES,
  companySectorCopy,
  companySectorLabel,
  companySectorOptions,
  companySubsectorOptions,
  isCompanySubsectorCode,
  preselectRecommendedModules,
  recommendedModulesForSectors,
} from "@/lib/sectors/company-sectors";
import { registrationSector, registrationSubsector } from "@/components/auth-form";
import { CompanySectorSettings } from "@/components/settings/company-sector-settings";
import { SectorEmptyGuidance } from "@/components/dashboard/sector-empty-guidance";
import { INDUSTRY_CATALOG } from "@/components/voice/voice-industry-catalog";

const localeState = vi.hoisted(() => ({ locale: "fr" }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: localeState.locale }) }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api-request", () => ({ apiFetch: request }));

const profile = (overrides: Record<string, unknown> = {}) => ({
  primary: { code: "retail", engine_sector: "retail", declared_source: "signup" },
  secondary: [],
  suggestions: [{
    id: "ev-1", code: "transport", engine_sector: "transport_logistics", confidence: 0.83,
    sources: [{ name: "Livraisons.csv", confidence: 0.83 }],
  }],
  recommended_modules: ["retail", "crm", "accounting", "marketing"],
  suggested_kpis: [{ key: "live_revenue", label_fr: "Revenus en direct", label_en: "Live revenue" }],
  needs_confirmation: false,
  can_edit: true,
  ...overrides,
});

beforeEach(() => {
  vi.clearAllMocks();
  localeState.locale = "fr";
});

describe("canonical company sector taxonomy", () => {
  it("covers the 54 sectors in every one of the 44 locales", () => {
    expect(COMPANY_SECTORS).toHaveLength(54);
    expect(COMPANY_SECTOR_LOCALES).toEqual(CANONICAL_LOCALES.map((item) => item.code));
    for (const sector of COMPANY_SECTORS) {
      for (const locale of COMPANY_SECTOR_LOCALES) expect(sector.labels[locale]?.trim()).toBeTruthy();
    }
    for (const locale of COMPANY_SECTOR_LOCALES) {
      expect(Object.values(companySectorCopy(locale)).every((value) => value.trim().length > 0)).toBe(true);
    }
  });

  it("uses genuine localized extension labels in signup, not English fallback", () => {
    expect(companySectorLabel("forestry", "es")).toBe("Silvicultura y madera");
    expect(companySubsectorOptions("forestry", "ja")[0]?.label).toBe("伐採");
    for (const locale of COMPANY_SECTOR_LOCALES) {
      for (const item of companySubsectorOptions("forestry", locale)) expect(item.label.trim()).not.toBe("");
    }
  });

  it("uses the same codes as the voice onboarding catalog", () => {
    const voiceIds = new Set(INDUSTRY_CATALOG.map((item) => item.id));
    for (const sector of COMPANY_SECTORS) expect(voiceIds.has(sector.code)).toBe(true);
  });

  it("does not export a silent retail default sector", () => {
    expect("DEFAULT_COMPANY_SECTOR" in companySectors).toBe(false);
  });

  it("localizes labels with a base-language fallback, including RTL locales", () => {
    expect(companySectorLabel("auto", "fr")).not.toBe(companySectorLabel("auto", "en"));
    expect(companySectorLabel("auto", "ar")).toBe(COMPANY_SECTORS[0].labels.ar);
    expect(companySectorLabel("auto", "fr-CA")).toBe(companySectorLabel("auto", "fr"));
    expect(companySectorLabel("auto", "xx-YY")).toBe(companySectorLabel("auto", "en"));
    const options = companySectorOptions("he");
    expect(options).toHaveLength(54);
    expect(options.at(-1)?.code).toBe("custom");
  });

  it("recommends real modules without exceeding the plan maximum", () => {
    const modules = recommendedModulesForSectors(["medical", "transport"]);
    expect(modules).toEqual(["crm", "voice", "ocr", "hr"]);
    expect(recommendedModulesForSectors(["medical"], ["crm", "ocr"])).toEqual(["crm", "ocr"]);
    expect(preselectRecommendedModules(modules, 2)).toEqual(["crm", "voice"]);
    expect(preselectRecommendedModules(modules, 5)).toEqual(modules);
    expect(preselectRecommendedModules(modules, null)).toEqual(modules);
  });

  it("sends a canonical code at signup and never an unknown value", () => {
    const form = new FormData();
    form.set("sector_code", "fitness_gym");
    expect(registrationSector(form.get("sector_code"), "en")).toEqual({ sector_code: "fitness_gym", industry: companySectorLabel("fitness_gym", "en") });
    expect(registrationSector("<script>", "fr")).toEqual({ sector_code: "", industry: "" });
    expect(registrationSector("", "fr")).toEqual({ sector_code: "", industry: "" });
    expect(registrationSector(null, "en")).toEqual({ sector_code: "", industry: "" });
  });

  it("nests a closed subsector list under every sector and accepts an omitted subsector", () => {
    for (const sector of COMPANY_SECTORS) {
      expect(sector.subsectors.length).toBeGreaterThan(0);
      expect(companySubsectorOptions(sector.code, "fr").length).toBe(sector.subsectors.length);
    }
    expect(isCompanySubsectorCode("retail.store", "retail")).toBe(true);
    expect(isCompanySubsectorCode("retail.store", "auto")).toBe(false);
    expect(registrationSubsector("retail.store", "retail")).toEqual({ subsector_code: "retail.store" });
    expect(registrationSubsector("retail.store", "auto")).toEqual({ subsector_code: "" });
    expect(registrationSubsector("", "retail")).toEqual({ subsector_code: "" });
  });
});

describe("company sector settings", () => {
  it("keeps the sector selector editable in Settings so owners can correct their declared sector", async () => {
    request.mockResolvedValueOnce(Response.json(profile()));
    render(<CompanySectorSettings />);
    const select = await screen.findByLabelText(companySectorCopy("fr").primary);
    expect(select).toHaveValue("retail");
    expect(select).not.toBeDisabled();
  });

  it("lets the owner complete a missing sector without preselecting an inferred one", async () => {
    request.mockResolvedValueOnce(Response.json(profile({
      needs_confirmation: true,
      primary: { code: "retail", engine_sector: "retail", declared_source: "inferred" },
    })))
      .mockResolvedValueOnce(Response.json(profile({
        needs_confirmation: false,
        primary: { code: "wholesale", engine_sector: "retail", declared_source: "settings" },
        secondary: [{ code: "medical", engine_sector: "healthcare_services", declared_source: "settings" }],
      })));
    render(<CompanySectorSettings />);
    const select = await screen.findByLabelText(companySectorCopy("fr").primary);
    expect(select).toHaveValue("");
    fireEvent.change(select, { target: { value: "wholesale" } });
    fireEvent.click(screen.getByRole("button", { name: new RegExp(companySectorLabel("medical", "fr")) }));
    fireEvent.click(screen.getByRole("button", { name: companySectorCopy("fr").save }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    const [url, options] = request.mock.calls[1];
    expect(url).toBe("/api/v1/company/sector-profile");
    expect(options.method).toBe("PUT");
    expect(JSON.parse(options.body)).toEqual({ primary_code: "wholesale", secondary_codes: ["medical"] });
  });

  it("shows detected sectors as suggestions during profile completion", async () => {
    request.mockResolvedValueOnce(Response.json(profile({ needs_confirmation: true })))
      .mockResolvedValueOnce(Response.json(profile({
        needs_confirmation: true,
        secondary: [{ code: "transport", engine_sector: "transport_logistics", declared_source: "suggestion_accepted" }],
        suggestions: [],
      })));
    render(<CompanySectorSettings />);
    expect(await screen.findByText(/Livraisons\.csv/)).toBeVisible();
    expect(screen.getByText(/83%/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: companySectorCopy("fr").accept }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(request.mock.calls[1]).toEqual(["/api/v1/company/sector-profile/suggestions/ev-1/accept", { method: "POST" }]);
    await waitFor(() => expect(screen.queryByText(/Livraisons\.csv/)).toBeNull());
  });

  it("is read-only for members during profile completion", async () => {
    localeState.locale = "ar";
    request.mockResolvedValueOnce(Response.json(profile({ can_edit: false, needs_confirmation: true })));
    render(<CompanySectorSettings />);
    expect(await screen.findByText(companySectorCopy("ar").adminOnly)).toBeVisible();
    expect(screen.getByLabelText(companySectorCopy("ar").primary)).toBeDisabled();
    expect(screen.queryByRole("button", { name: companySectorCopy("ar").save })).toBeNull();
    expect(screen.queryByRole("button", { name: companySectorCopy("ar").accept })).toBeNull();
  });
});

describe("dashboard empty-state guidance", () => {
  it("lists what will be measured for the declared sector without any value", () => {
    render(<SectorEmptyGuidance locale="en" profile={{
      primary: "medical",
      guidance: {
        recommended_modules: ["crm", "voice"],
        suggested_kpis: [{ key: "appointments_completed", label_fr: "Rendez-vous complétés", label_en: "Completed appointments" }],
      },
    }} />);
    expect(screen.getByText(companySectorLabel("medical", "en"))).toBeVisible();
    expect(screen.getByText(companySectorCopy("en").emptyState)).toBeVisible();
    expect(screen.getByText("Completed appointments")).toBeVisible();
    expect(screen.getByTestId("sector-empty-guidance").textContent).not.toMatch(/\d/);
  });

  it("stays hidden once a source provides data", () => {
    const { container } = render(<SectorEmptyGuidance locale="fr" profile={{ primary: "retail" }} />);
    expect(container).toBeEmptyDOMElement();
  });
});

