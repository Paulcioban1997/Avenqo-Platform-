import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { TaxIntelligencePanel } from "@/components/accounting/tax-intelligence-panel";

vi.mock("@/lib/session-context", () => ({
  useOptionalSession: () => ({ identity: { user: { is_platform_admin: true, permissions: ["tax:read"] } } }),
}));

it("does not load fiscal documents for a PMC platform identity", () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  render(<TaxIntelligencePanel locale="fr" />);
  expect(screen.getByRole("status").textContent).toMatch(/refus/i);
  expect(screen.queryByText(/FORM-A/)).not.toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});
