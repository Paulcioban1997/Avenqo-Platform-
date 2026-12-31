import { Activity, useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountingView } from "@/components/accounting/accounting-view";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "en" }) }));
vi.mock("@/lib/session-context", () => ({
  useOptionalSession: () => ({
    identity: {
      user: { id: "u-acc", role: "accountant", permissions: ["accounting:read", "accounting:write"] },
      company: { id: "c-1" },
    },
    sourceRevision: 0,
  }),
}));
vi.mock("@/components/accounting/ocr-accounting-inbox", () => ({ OcrAccountingInbox: () => null }));
vi.mock("@/components/accounting/selected-document-invoices", () => ({ SelectedDocumentInvoices: () => null }));
vi.mock("@/components/accounting/tax-intelligence-panel", () => ({ TaxIntelligencePanel: () => {
  const [year, setYear] = useState("2026");
  return <input aria-label="Tax year" value={year} onChange={event => setYear(event.target.value)} />;
} }));

afterEach(() => vi.unstubAllGlobals());

it("retains company ledger scope and mounted tax filters when History resumes", async () => {
  const requests: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    requests.push(path);
    if (path.includes("/statements")) return Response.json({ source_dossier: { source_name: "Synthetic source" } });
    if (path.includes("/transactions") || path.includes("/invoices")) return Response.json([]);
    return Response.json({});
  }));
  const { rerender } = render(<Activity mode="visible"><AccountingView /></Activity>);
  expect(screen.queryByRole("button", { name: /Accountant mode|Entrepreneur mode/i })).not.toBeInTheDocument();
  fireEvent.click(await screen.findByRole("tab", { name: "Entries & Exports" }));
  fireEvent.click(screen.getByRole("button", { name: "Company Ledger" }));
  await waitFor(() => expect(requests).toContain("/api/v1/accounting/statements?scope=company"));
  fireEvent.click(screen.getByRole("tab", { name: "Cash & Taxes" }));
  fireEvent.change(screen.getByLabelText("Tax year"), { target: { value: "2025" } });
  requests.length = 0;
  rerender(<Activity mode="hidden"><AccountingView /></Activity>);
  rerender(<Activity mode="visible"><AccountingView /></Activity>);
  await waitFor(() => expect(requests).toContain("/api/v1/accounting/statements?scope=company"));
  expect(requests).not.toContain("/api/v1/accounting/statements?scope=selected");
  expect(screen.getByLabelText("Tax year")).toHaveValue("2025");
});
