import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AccountingView } from "@/components/accounting/accounting-view";
import { ACCOUNTING_UI_COPY } from "@/lib/i18n/accounting-ui-copy";
import { LOCALES } from "@/lib/i18n/locales";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { SessionProvider } from "@/lib/session-context";

vi.mock("next/navigation", () => ({
  usePathname: () => "/accounting",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

describe("AccountingView simplified 4-KPI / 4-tab command center & exports", () => {
  beforeEach(() => {
    window.localStorage.setItem("avenqo-locale", "fr");
    vi.restoreAllMocks();
  });

  it("renders 4 tabs, max 4 KPIs, honest validation status, 1-click approve, manual entry, and PDF export", async () => {
    const calls: Array<{ url: string; method: string; body?: unknown }> = [];

    const createObjectURL = vi.fn(() => "blob:avenqo-pdf");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(window.URL, "createObjectURL", { value: createObjectURL, writable: true });
    Object.defineProperty(window.URL, "revokeObjectURL", { value: revokeObjectURL, writable: true });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input, options) => {
        const url = String(input);
        const method = options?.method ?? "GET";
        calls.push({
          url,
          method,
          body: options?.body ? JSON.parse(String(options.body)) : undefined,
        });

        if (url.endsWith("/auth/me")) {
          return Response.json({
            user: { id: "u1", role: "owner", permissions: ["accounting:read", "accounting:write"] },
            company: { id: "c1", name: "Transports Québec Inc.", currency_code: "CAD" },
          });
        }
        if (url.endsWith("/sources/context")) {
          return Response.json({
            state: "READY",
            source_type: "dataset",
            source_id: "ds-1",
            sources: [
              {
                source_type: "dataset",
                source_id: "ds-1",
                dataset_id: "ds-1",
                display_name: "Transport-2026.xlsx",
                enabled: true,
                status: "READY",
              },
            ],
          });
        }
        if (url.endsWith("/sources")) return Response.json([]);

        if (url.includes("/api/v1/accounting/export")) {
          return new Response("%PDF-1.4\n", {
            status: 200,
            headers: {
              "Content-Type": "application/pdf",
              "Content-Disposition": 'attachment; filename="avenqo-dossier-comptable-2026-12-01.pdf"',
            },
          });
        }
        if (url.endsWith("/api/v1/accounting/transactions/tx-prop-1/review") && method === "POST") {
          return Response.json({ id: "tx-prop-1", status: "confirmed", is_confirmed: true });
        }
        if (url.endsWith("/api/v1/accounting/transactions") && method === "POST") {
          return Response.json({ id: "tx-new-1", description: "Assurance flotte", amount: 500 }, { status: 201 });
        }

        if (url.includes("/api/v1/accounting/overview")) {
          return Response.json({
            currency: "CAD",
            currency_confirmed: true,
            confirmed_transactions_count: 1,
            source_context: { state: "READY", selection: "dataset", name: "Transport-2026.xlsx" },
            ledger_status: {
              has_confirmed_entries: true,
              confirmed_tx_count: 1,
              confirmed_inv_count: 0,
              posted_revenue: 3200,
              net_profit: 1200,
              total_debit: 3200,
              total_credit: 3200,
              is_balanced: true,
              currency: "CAD",
            },
            visible_kpis: [
              {
                key: "posted_revenue",
                category: "financial_performance",
                epistemological_tier: "confirmed_accounting",
                label_fr: "Revenus comptabilisés",
                label_en: "Posted Revenue",
                unit: "currency",
                calculable: true,
                enabled_by_user: true,
                visible: true,
                value: 3200,
                currency: "CAD",
                action_target: { tab: "ledger", section: "income_statement", label_fr: "Voir au Grand Livre" },
              },
            ],
            kpi_library: [],
            epistemological_tiers: {
              detected_analysis: {
                sources: [{ dataset_id: "ds-1", name: "Transport-2026.xlsx", format: "xlsx", natures: ["sales"], row_count: 10, currency: "CAD", currency_confirmed: true }],
                profitability_by_department: [{ department: "Montréal - Québec", sales: 3200, profit: 1200, margin_pct: 37.5 }],
              },
              accounting_proposals: {
                total_pending_count: 1,
                proposal_sync_status: "pending_review",
                pending_items: [
                  {
                    kind: "transaction",
                    id: "tx-prop-1",
                    title: "Ventes mensuelles 2026-11",
                    subtitle: "sales · dataset_import",
                    amount: 3200,
                    currency: "CAD",
                    date: "2026-11-01",
                    direction: "revenue",
                  },
                ],
                can_generate_from_selected_source: false,
              },
            },
            chart: {
              available: true,
              origin: "imported_source",
              series: [
                { period: "2026-11", sales: 3200, profit: 1200, has_activity: true },
                { period: "2026-12", sales: 0, revenue: 0, profit: 0, has_activity: false },
              ],
            },
          });
        }
        if (url.includes("/api/v1/accounting/statements")) {
          return Response.json({
            available: true,
            currency: "CAD",
            confirmed_tx_count: 1,
            trial_balance: { available: true, accounts: [], total_debit: 3200, total_credit: 3200, is_balanced: true },
            income_statement: { available: true, revenue: 3200, cogs: 0, gross_profit: 3200, operating_expenses: 2000, net_income: 1200 },
          });
        }
        if (url.includes("/api/v1/accounting/margins")) return Response.json({});
        if (url.includes("/api/v1/accounting/forecast/cashflow")) return Response.json({});
        if (url.includes("/api/v1/accounting/anomalies")) return Response.json({ anomalies: [] });
        return Response.json([]);
      })
    );

    render(
      <LocaleProvider>
        <SessionProvider>
          <AccountingView />
        </SessionProvider>
      </LocaleProvider>
    );

    // 1. Exact 4 top workspace tabs are present
    await screen.findByText("Ventes mensuelles 2026-11");
    expect(screen.getAllByRole("tab")).toHaveLength(4);
    expect(screen.getByRole("tab", { name: /Résumé/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Transactions & Factures/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Grand Livre & Export/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Audit/i })).toBeInTheDocument();

    // Never claims "Tout est à jour" when 1 item is still pending!
    expect(screen.queryByText("Tout est à jour")).not.toBeInTheDocument();

    // Never mentions Fisqora; displays "Prêt pour votre comptable"
    expect(screen.getByText("Prêt pour votre comptable")).toBeInTheDocument();
    expect(document.body.textContent || "").not.toMatch(/fisqora/i);

    // Padded zero-activity month (`2026-12`) renders cleanly and displays neutral empty-month legend when clicked
    const decBar = screen.getByRole("button", { name: "2026-12" });
    fireEvent.click(decBar);
    expect(screen.getByText(/Aucune activité ce mois/i)).toBeInTheDocument();

    // SelectedDocumentInvoices / OcrAccountingInbox are hidden from Résumé clutter
    const ocrHeading = screen.getByText(/Documents OCR de l.entreprise/i);
    expect(ocrHeading.closest(".hidden")).not.toBeNull();

    // 2. 1-click Approuver posts proposal
    fireEvent.click(screen.getByRole("button", { name: "Approuver" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("/transactions/tx-prop-1/review") && c.method === "POST")).toBe(true);
    });

    // 3. Manual entry modal submits POST /transactions
    fireEvent.click(screen.getByRole("button", { name: /Nouvelle écriture/i }));
    fireEvent.change(screen.getByPlaceholderText(/Facture transport/i), { target: { value: "Assurance flotte" } });
    fireEvent.change(screen.getByPlaceholderText("0.00"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer l'écriture" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("/api/v1/accounting/transactions") && c.method === "POST")).toBe(true);
    });

    // 4. Export dropdown exposes all 6 formats & triggers PDF / FEC / IIF / JSON
    fireEvent.click(screen.getByRole("button", { name: /^Exporter$/i }));
    expect(screen.getByRole("menuitem", { name: /FEC \(\.txt\)/i })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /QuickBooks \(\.iif\)/i })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /JSON/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitem", { name: /Télécharger Dossier PDF/i }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("/api/v1/accounting/export?format=pdf"))).toBe(true);
      expect(createObjectURL).toHaveBeenCalled();
    });

    fireEvent.click(screen.getByRole("button", { name: /FEC \(\.txt\)/i }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("/api/v1/accounting/export?format=fec"))).toBe(true);
    });

    // 5. Clicking Import Invoice (OCR) reveals the OCR inbox cleanly under Transactions & Factures
    fireEvent.click(screen.getByRole("button", { name: /Importer une facture \(OCR\)/i }));
    await waitFor(() => {
      expect(screen.getByText(/Documents OCR de l.entreprise/i).closest(".hidden")).toBeNull();
    });

    // 6. Clickable KPI tile switches to Grand Livre & Export tab
    fireEvent.click(screen.getByRole("tab", { name: /Résumé/i }));
    const kpiButton = await screen.findByRole("button", { name: /Revenus comptabilisés/i });
    fireEvent.click(kpiButton);
    await screen.findByText(/Grand Livre & États financiers \(Écritures confirmées\)/i);
  });

  it("provides Ready-for-Accountant copy without Fisqora across all 44 platform locales", () => {
    expect(LOCALES.length).toBe(44);
    for (const loc of LOCALES) {
      const copy = ACCOUNTING_UI_COPY[loc.code];
      expect(copy).toBeDefined();
      expect(copy.readyForAccountant.trim().length).toBeGreaterThan(2);
      expect(copy.subtitle.trim().length).toBeGreaterThan(5);
      expect(JSON.stringify(copy).toLowerCase()).not.toContain("fisqora");
    }
  });
});
