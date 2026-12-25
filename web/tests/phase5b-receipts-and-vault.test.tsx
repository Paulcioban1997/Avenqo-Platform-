import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { TransactionsReceiptsWorkspace } from "@/components/transactions/transactions-receipts-workspace";
import { DocumentStorageCenter } from "@/components/documents/document-storage-center";
import { LocaleProvider } from "@/lib/i18n/locale-context";

const mockApiFetch = vi.fn();
vi.mock("@/lib/api-request", () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}));

describe("Phase 5B & 5B.1: White-label Receipts & Documents Vault", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders 3 side-by-side white-label receipt previews with split payments and zero hardcoded merchant", async () => {
    mockApiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        items: [
          {
            id: "sale-1",
            source_provider: "pos",
            external_sale_id: "EXT-100",
            invoice_number: "INV-9001",
            source_mode: "realtime",
            channel: "pos",
            establishment_name: "Succursale Nord",
            cashier_register: "Caisse 01",
            currency: "CAD",
            subtotal_minor: 700,
            discount_minor: 0,
            shipping_minor: 0,
            tax_total_minor: 0,
            tip_minor: 0,
            total_minor: 700,
            refunded_minor: 0,
            status: "paid",
            items: [{ name: "Billet Test", quantity: 1, total_minor: 700 }],
            taxes: [],
            payments: [
              { id: "p1", method: "interac", amount_minor: 500, currency: "CAD", payment_status: "received", card_last4: "4821" },
              { id: "p2", method: "cash", amount_minor: 200, currency: "CAD", payment_status: "received" },
            ],
            company_identity_snapshot: {
              trade_name: "Épicerie Boréale Test",
              city: "Sherbrooke",
              province_state: "Québec",
              country: "Canada",
            },
          },
        ],
      }),
    });

    render(
      <LocaleProvider>
        <TransactionsReceiptsWorkspace />
      </LocaleProvider>,
    );
    await waitFor(() => {
      expect(screen.getByTestId("receipt-preview-invoice_client")).toBeTruthy();
    });
    expect(screen.getByTestId("receipt-preview-invoice_merchant")).toBeTruthy();
    expect(screen.getByTestId("receipt-preview-payment_slip_client")).toBeTruthy();
    const clientPreview = screen.getByTestId("receipt-preview-invoice_client").textContent || "";
    expect(clientPreview).toContain("Épicerie Boréale Test");
    expect(clientPreview.toLowerCase()).not.toContain("avenqo");
    expect(clientPreview.toLowerCase()).not.toContain("marché boréal");
  });

  it("renders Documents & Stockage with quota bar and ZIP export button", async () => {
    mockApiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        items: [
          {
            id: "doc-1",
            source_module: "receipts",
            category: "invoice",
            document_kind: "invoice_client",
            title: "INV-9001 — Client",
            filename: "INV-9001_invoice_client.pdf",
            mime_type: "application/pdf",
            byte_size: 4096,
            version_number: 1,
            is_original: false,
            created_at: "2026-12-23T18:00:00Z",
          },
        ],
        quota: {
          plan_code: "professional",
          quota_bytes: 2 * 1024 ** 4,
          used_bytes: 4096,
          available_bytes: 2 * 1024 ** 4 - 4096,
          used_percent: 0.0001,
          documents_count: 1,
          storage_backend: "local_volume",
          environment_prefix: "sandbox",
        },
      }),
    });

    render(
      <LocaleProvider>
        <DocumentStorageCenter />
      </LocaleProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText(/INV-9001 — Client/i)).toBeTruthy();
    });
    expect(screen.getByText(/2 To/i)).toBeTruthy();
    expect(screen.getByText(/Télécharger ZIP/i)).toBeTruthy();
  });
});
