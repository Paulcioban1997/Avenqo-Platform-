import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TransactionsReceiptsWorkspace } from "@/components/transactions/transactions-receipts-workspace";
import { serializeReceiptSelection } from "@/lib/receipt-selection-csv";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api-request", () => ({ apiFetch }));
vi.mock("@/lib/session-context", () => ({ useOptionalSession: () => null }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("next/navigation", () => ({ useSearchParams: () => null }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const sale = (invoice_number: string) => ({
  id: invoice_number, invoice_number, source_provider: "pos", external_sale_id: invoice_number,
  source_mode: "realtime", channel: "pos", currency: "CAD", subtotal_minor: 100,
  discount_minor: 0, shipping_minor: 0, tax_total_minor: 0, tip_minor: 0,
  total_minor: 100, refunded_minor: 0, status: "paid", items: [], taxes: [], payments: [],
  company_identity_snapshot: {}, document_kind_default: "order_summary",
});
const response = (invoice: string) => ({ ok: true, json: async () => ({ items: [sale(invoice)], total: 1 }) });

describe("receipt selection integrity", () => {
  it("escapes quotes and CSV formula injection, preserving numeric minor units", () => {
    const result = serializeReceiptSelection([{ ...sale("=1+1"), customer_name: 'Name, "quoted"\nsecond line', channel: " @SUM(1,2)", total_minor: -50 }]);
    expect(result).toContain('"\'=1+1"');
    expect(result).toContain('"Name, ""quoted""\nsecond line"');
    expect(result).toContain('"\' @SUM(1,2)"');
    expect(result).toContain(",100,0,-50,0,");
  });
  it("does not replace a realtime result with a delayed historical response", async () => {
    let finish: (value: unknown) => void = () => {};
    apiFetch.mockImplementation((url: string) => url.includes("source_mode=historical")
      ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(response("LIVE-ONLY")));
    render(<TransactionsReceiptsWorkspace initialMode="historical" />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("receipts-mode-realtime"));
    await waitFor(() => expect(screen.getAllByText("LIVE-ONLY").length).toBeGreaterThan(0));
    await act(async () => finish(response("HISTORICAL-STALE")));
    expect(screen.queryByText("HISTORICAL-STALE")).not.toBeInTheDocument();
    expect(screen.getAllByText("LIVE-ONLY").length).toBeGreaterThan(0);
  });
});

