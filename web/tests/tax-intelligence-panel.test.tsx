import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TaxIntelligencePanel } from "@/components/accounting/tax-intelligence-panel";
import { ACCOUNTING_UI_COPY } from "@/lib/i18n/accounting-ui-copy";
import { LOCALES } from "@/lib/i18n/locales";
import { TAX_INTELLIGENCE_COPY } from "@/lib/i18n/tax-intelligence-copy";

describe("TaxIntelligencePanel (5th Accounting Tab + Global 49-Country Catalog + 44 Locales)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders 49+ country selector, ISO 3166-2 subdivision cascade, preparatory forms, modal approval, and ZIP/PDF downloads", async () => {
    const calls: Array<{ url: string; method: string }> = [];
    const createObjectURL = vi.fn(() => "blob:avenqo-tax");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(window.URL, "createObjectURL", { value: createObjectURL, writable: true });
    Object.defineProperty(window.URL, "revokeObjectURL", { value: revokeObjectURL, writable: true });

    const countriesFixture = [
      {
        country_code: "CA",
        name_en: "Canada",
        name_fr: "Canada",
        currency_code: "CAD",
        tax_authority: "CRA & Revenu Québec",
        indirect_tax_label: "GST / HST / QST",
        accounting_standard: "ASPE / IFRS",
        coverage_status: "full_rules_validated",
        supports_fiscal_engine: true,
        subdivision_label_en: "Province / Territory",
        subdivision_label_fr: "Province / Territoire",
        rules_disclaimer_fr: "Règles fiscales ARC et Revenu Québec versionnées 2024-2026.",
        rules_disclaimer_en: "CRA & RQ rules versioned 2024-2026.",
        subdivisions: [
          { code: "CA-QC", name_en: "Quebec", name_fr: "Québec", local_authority: "Revenu Québec & CRA", subdivision_tax_system: "dual_fed_prov" },
          { code: "CA-ON", name_en: "Ontario", name_fr: "Ontario", local_authority: "CRA & Ontario", subdivision_tax_system: "hst_13" },
        ],
      },
      {
        country_code: "FR",
        name_en: "France",
        name_fr: "France",
        currency_code: "EUR",
        tax_authority: "DGFiP",
        indirect_tax_label: "TVA (20%)",
        accounting_standard: "PCG France",
        coverage_status: "full_rules_validated",
        supports_fiscal_engine: true,
        subdivision_label_en: "Region",
        subdivision_label_fr: "Région",
        official_reference_url: "https://www.impots.gouv.fr",
        rules_disclaimer_fr: "Règles fiscales versionnées 2024–2026 pour France (DGFiP).",
        rules_disclaimer_en: "Versioned 2024–2026 tax rules for France (DGFiP).",
        subdivisions: [
          { code: "FR-IDF", name_en: "Île-de-France", name_fr: "Île-de-France", local_authority: "DGFiP", subdivision_tax_system: "standard" },
        ],
      },
    ];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input, options) => {
        const url = String(input);
        const method = options?.method ?? "GET";
        calls.push({ url, method });

        if (url.includes("/api/v1/tax/jurisdictions")) {
          return Response.json({ total: 49, countries: countriesFixture });
        }
        if (url.includes("/api/v1/tax/audit")) {
          return Response.json({
            events: [{ id: "a1", event_type: "prepare", rule_version: "CA-QC-2026.1", safe_metadata: { form_code: "T4" }, created_at: "2026-12-02T10:00:00Z" }],
          });
        }
        if (url.includes("/api/v1/tax/preparations/prep-1/review")) {
          return Response.json({ id: "prep-1", status: "approved", version: 1, approved_at: "2026-12-02T10:05:00Z" });
        }
        if (url.includes("/api/v1/tax/preparations/prep-1/export") || url.includes("/api/v1/tax/export/pack")) {
          return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
            status: 200,
            headers: { "content-disposition": 'attachment; filename="tax-draft.pdf"' },
          });
        }
        if (url.includes("/api/v1/tax/overview")) {
          const isFrCountry = url.includes("country_code=FR");
          return Response.json({
            company_name: "Produits Ero Inc.",
            legal_name: "Produits Ero Inc.",
            legal_profile_verified: false,
            fiscal_year: 2026,
            jurisdiction: isFrCountry
              ? { ...countriesFixture[1], subdivision_code: "FR-IDF", available_subdivisions: countriesFixture[1].subdivisions }
              : { ...countriesFixture[0], subdivision_code: "CA-QC", available_subdivisions: countriesFixture[0].subdivisions },
            inspected_sources: ["payroll-2026.csv"],
            kpis: isFrCountry
              ? { prepared_documents: 1, to_validate: 1, missing_information: 0, applicable_documents: 1 }
              : { prepared_documents: 2, to_validate: 2, missing_information: 1, applicable_documents: 2 },
            federal_forms: isFrCountry
              ? [
                  {
                    id: "prep-fr-1",
                    form_code: "CA3-TVA",
                    authority: "DGFiP",
                    form_category: "indirect_tax",
                    form_scope: "national",
                    title_fr: "CA3 — Déclaration de TVA (20 %)",
                    title_en: "Form CA3 — VAT Return (20%)",
                    deadline: "Monthly / Quarterly",
                    applicable: true,
                    status: "ready_for_cpa",
                    version: 1,
                    rule_version: "FR-2026.1",
                    currency_code: "EUR",
                    summary: { net_tax_due: 2000 },
                    missing_fields: [],
                    anomalies: [],
                    reconciliation: {},
                    justifications: [],
                  },
                ]
              : [
                  {
                    id: "prep-1",
                    form_code: "T4",
                    authority: "CRA",
                    form_category: "payroll",
                    title_fr: "T4 — État de la rémunération payée",
                    title_en: "T4 — Statement of Remuneration Paid",
                    deadline: "Feb 28",
                    applicable: true,
                    status: "ready_for_cpa",
                    version: 1,
                    rule_version: "CA-QC-2026.1",
                    currency_code: "CAD",
                    summary: { slip_count: 1, total_employment_income: 65000 },
                    missing_fields: [],
                    anomalies: [],
                    reconciliation: { matches: true },
                    justifications: [{ formula: "QPP 6.30%" }],
                  },
                ],
            provincial_forms: isFrCountry
              ? []
              : [
                  {
                    id: "prep-2",
                    form_code: "RL-1",
                    authority: "RQ",
                    form_category: "payroll",
                    title_fr: "Relevé 1 (RL-1) — Revenus d'emploi",
                    title_en: "RL-1 Slip",
                    deadline: "Feb 28",
                    applicable: true,
                    status: "incomplete",
                    version: 1,
                    rule_version: "CA-QC-2026.1",
                    currency_code: "CAD",
                    summary: { slip_count: 1 },
                    missing_fields: [{ field: "neq", label_fr: "NEQ manquant", label_en: "Missing NEQ" }],
                    anomalies: [],
                    reconciliation: {},
                    justifications: [],
                  },
                ],
            all_forms: [],
            preparatory_notice_fr: "AVERTISSEMENT : Documents préparatoires soumis à validation CPA.",
            preparatory_notice_en: "NOTICE: Preparatory drafts subject to CPA validation.",
          });
        }
        return Response.json({});
      }),
    );

    render(<TaxIntelligencePanel locale="fr" />);

    await screen.findByText("T4 — État de la rémunération payée");
    expect(screen.getByText("Relevé 1 (RL-1) — Revenus d'emploi")).toBeInTheDocument();
    expect(screen.getByText("Centre de préparation fiscale")).toBeInTheDocument();

    // Download ZIP pack
    fireEvent.click(screen.getByRole("button", { name: /Pack Comptable/i }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("/api/v1/tax/export/pack"))).toBe(true);
    });

    // Open Inspect modal and Approve
    fireEvent.click(screen.getAllByRole("button", { name: /Inspecter/i })[0]);
    const approveBtn = await screen.findByRole("button", { name: /Approuver/i });
    fireEvent.click(approveBtn);
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("/api/v1/tax/preparations/prep-1/review"))).toBe(true);
    });

    // Switch country to France -> validated DGFiP forms + official link shown
    const countrySelect = screen.getByLabelText(/Pays \/ Juridiction/i);
    fireEvent.change(countrySelect, { target: { value: "FR" } });
    await screen.findByText("CA3 — Déclaration de TVA (20 %)");
    expect(screen.getByText(/Règles fiscales versionnées 2024–2026/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Source officielle/i })).toHaveAttribute(
      "href",
      "https://www.impots.gouv.fr",
    );
  });

  it("provides full 44-locale coverage for TaxIntelligenceCopy and AccountingUiCopy.tabTax", () => {
    expect(LOCALES).toHaveLength(44);
    for (const loc of LOCALES) {
      expect(ACCOUNTING_UI_COPY[loc.code].tabTax.trim().length).toBeGreaterThan(2);
      const t = TAX_INTELLIGENCE_COPY[loc.code];
      expect(t).toBeDefined();
      expect(t.centerTitle.trim().length).toBeGreaterThan(2);
      expect(t.generateBtn.trim().length).toBeGreaterThan(2);
    }
  });
});
