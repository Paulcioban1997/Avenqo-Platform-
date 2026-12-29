import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { AccountingView } from "@/components/accounting/accounting-view";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { SessionProvider } from "@/lib/session-context";

vi.mock("next/navigation", () => ({
  usePathname: () => "/accounting",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  window.localStorage.setItem("avenqo-locale", "fr");
  vi.restoreAllMocks();
});

it("shows ledger headline KPIs and an empty state instead of a sample figure", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return Response.json({
          user: { id: "u1", role: "owner", permissions: ["accounting:read"] },
          company: { id: "c1", name: "Transports Québec Inc.", currency_code: "CAD" },
        });
      }
      if (url.endsWith("/sources/context")) {
        return Response.json({
          state: "READY",
          source_type: "dataset",
          source_id: "ds-1",
          sources: [{ source_type: "dataset", source_id: "ds-1", dataset_id: "ds-1", display_name: "selected.csv", enabled: true, status: "READY" }],
        });
      }
      if (url.includes("/api/v1/accounting/overview")) {
        return Response.json({
          currency: "CAD",
          currency_confirmed: true,
          source_context: { state: "READY", selection: "dataset", name: "selected.csv" },
          ledger_status: { has_confirmed_entries: true, confirmed_tx_count: 2, is_balanced: true, currency: "CAD" },
          preferences: { preset: "small" },
          visible_kpis: [
            {
              key: "imported_sales",
              label_fr: "Ventes commerciales importées",
              label_en: "Imported Commercial Sales",
              calculable: true,
              visible: true,
              value: 9999.5,
              currency: "CAD",
              unit: "currency",
            },
          ],
          headline_kpis: [
            {
              key: "posted_revenue",
              label_fr: "Revenus comptabilisés",
              label_en: "Posted Revenue",
              calculable: true,
              visible: true,
              value: 1095,
              currency: "CAD",
              unit: "currency",
            },
            {
              key: "imported_profit",
              label_fr: "Profit commercial importé",
              label_en: "Imported Commercial Profit",
              calculable: false,
              visible: false,
              value: null,
              unit: "currency",
              unavailable_reason_fr: "Aucune écriture de profit importé confirmée au grand livre pour cette période.",
              unavailable_reason_en: "No confirmed imported-profit ledger entry for this period.",
            },
            {
              key: "net_profit",
              label_fr: "Bénéfice net comptable",
              label_en: "Confirmed Net Profit",
              calculable: true,
              visible: true,
              value: 845,
              currency: "CAD",
              unit: "currency",
            },
            {
              key: "cash_balance",
              label_fr: "Solde de trésorerie",
              label_en: "Available Cash Balance",
              calculable: false,
              visible: false,
              value: null,
              unit: "currency",
              unavailable_reason_fr: "Aucune écriture de trésorerie confirmée au grand livre pour cette période.",
              unavailable_reason_en: "No confirmed cash ledger entry for this period.",
            },
          ],
          kpi_library: [],
          epistemological_tiers: { accounting_proposals: { pending_items: [], total_pending_count: 0 } },
          chart: { available: false, series: [] },
        });
      }
      if (url.includes("/api/v1/accounting/transactions")) return Response.json([
        { id: "rev-1", transaction_date: "2026-12-04", transaction_type: "revenue", category: "sales", description: "Vente QA", amount: 48, currency: "CAD", status: "confirmed", is_confirmed: true },
        { id: "exp-1", transaction_date: "2026-12-04", transaction_type: "expense", category: "supplies", description: "Achat QA", amount: 12, currency: "CAD", status: "confirmed", is_confirmed: true },
      ]);
      if (url.includes("/api/v1/accounting/statements")) return Response.json({ available: false });
      return Response.json({});
    }),
  );

  render(
    <LocaleProvider>
      <SessionProvider>
        <AccountingView />
      </SessionProvider>
    </LocaleProvider>,
  );

  expect(await screen.findByText("Revenus comptabilisés")).toBeInTheDocument();
  expect(screen.getByText("Profit commercial importé")).toBeInTheDocument();
  expect(screen.getByText("Bénéfice net comptable")).toBeInTheDocument();
  expect(screen.getByText("Solde de trésorerie")).toBeInTheDocument();
  expect(screen.getByText(/Aucune écriture de profit importé confirmée/)).toBeInTheDocument();
  expect(screen.getByText(/Aucune écriture de trésorerie confirmée/)).toBeInTheDocument();
  expect(document.body.textContent || "").not.toMatch(/9[\s\u00a0\u202f]?999[,.]50/);
  expect(document.body.textContent || "").not.toMatch(/Ventes commerciales importées/);

  expect(screen.getAllByRole("tab").map(tab => tab.textContent)).toEqual(["Résumé", "Revenus", "Dépenses", "Documents"]);
  expect(screen.queryByText("Espace comptable avancé")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", {name: "Revenus"}));
  expect(within(screen.getByTestId("simple-finance-movements")).getByText("Vente QA")).toBeInTheDocument();
  expect(within(screen.getByTestId("simple-finance-movements")).queryByText("Achat QA")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", {name: "Dépenses"}));
  expect(within(screen.getByTestId("simple-finance-movements")).getByText("Achat QA")).toBeInTheDocument();
  expect(within(screen.getByTestId("simple-finance-movements")).queryByText("Vente QA")).not.toBeInTheDocument();
});
