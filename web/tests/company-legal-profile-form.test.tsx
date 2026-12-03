import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CompanyLegalProfileForm } from "@/components/onboarding/company-legal-profile-form";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/session-context", () => ({ useOptionalSession: () => null }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api-request", () => ({ apiFetch: request }));

beforeEach(() => { vi.clearAllMocks(); });

it("edits the canonical legal profile and preserves existing identifiers and address fields", async () => {
  request.mockResolvedValueOnce(Response.json({ legal_name: "Synthetic Test Inc.", business_number: "001234567", tax_id_qst: "TEST-ONLY", registered_address_city: "Test city" }))
    .mockResolvedValueOnce(Response.json({ success: true }));
  const saved = vi.fn();
  const { container } = render(<CompanyLegalProfileForm onSaved={saved} />);
  const name = await screen.findByDisplayValue("Synthetic Test Inc.");
  fireEvent.change(name, { target: { value: "Updated Test Inc." } });
  fireEvent.submit(container.querySelector("form")!);
  await waitFor(() => expect(saved).toHaveBeenCalled());
  const [url, options] = request.mock.calls[1];
  expect(url).toBe("/api/v1/contracts/legal-profile");
  expect(JSON.parse(options.body)).toMatchObject({ legal_name: "Updated Test Inc.", business_number: "001234567", tax_id_qst: "TEST-ONLY", registered_address_city: "Test city" });
});

it("shows a rejected save without claiming the legal profile was saved", async () => {
  request.mockResolvedValueOnce(Response.json({})).mockResolvedValueOnce(Response.json({ detail: [{ field: "registration_number", message: "Invalid registration" }] }, { status: 422 }));
  const saved = vi.fn();
  const { container } = render(<CompanyLegalProfileForm onSaved={saved} />);
  await screen.findByRole("button", { name: /Enregistrer/ });
  fireEvent.submit(container.querySelector("form")!);
  expect(await screen.findByRole("alert")).toHaveTextContent("Invalid registration");
  expect(saved).not.toHaveBeenCalled();
});
