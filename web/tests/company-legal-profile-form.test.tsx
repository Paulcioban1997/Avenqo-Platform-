import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CompanyLegalProfileForm } from "@/components/onboarding/company-legal-profile-form";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/session-context", () => ({ useOptionalSession: () => null }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api-request", () => ({ apiFetch: request }));

beforeEach(() => { vi.clearAllMocks(); });

it("edits the canonical legal profile and preserves existing identifiers and address fields", async () => {
  request.mockResolvedValueOnce(Response.json({ legal_name: "Synthetic Test Inc.", legal_entity_type: "Sole Proprietorship", business_number: "001234567", tax_id_qst: "TEST-ONLY", registered_address_city: "Test city", mailing_address_city: "Separate mailing city" }))
    .mockResolvedValueOnce(Response.json({ success: true }));
  const saved = vi.fn();
  const { container } = render(<CompanyLegalProfileForm onSaved={saved} />);
  const name = await screen.findByDisplayValue("Synthetic Test Inc.");
  fireEvent.change(name, { target: { value: "Updated Test Inc." } });
  fireEvent.submit(container.querySelector("form")!);
  await waitFor(() => expect(saved).toHaveBeenCalled());
  const [url, options] = request.mock.calls[1];
  expect(url).toBe("/api/v1/contracts/legal-profile");
  expect(JSON.parse(options.body)).toMatchObject({ legal_name: "Updated Test Inc.", legal_entity_type: "Sole Proprietorship", business_number: "001234567", tax_id_qst: "TEST-ONLY", registered_address_city: "Test city", mailing_address_city: "Separate mailing city" });
});

it("shows a rejected save without claiming the legal profile was saved", async () => {
  request.mockResolvedValueOnce(Response.json({ legal_entity_type: "Partnership" })).mockResolvedValueOnce(Response.json({ detail: [{ field: "registration_number", message: "Invalid registration" }] }, { status: 422 }));
  const saved = vi.fn();
  const { container } = render(<CompanyLegalProfileForm onSaved={saved} />);
  await screen.findByRole("button", { name: /Enregistrer/ });
  fireEvent.submit(container.querySelector("form")!);
  expect(await screen.findByRole("alert")).toHaveTextContent("Invalid registration");
  expect(saved).not.toHaveBeenCalled();
});

it("keeps a failed profile read non-editable until a successful retry", async () => {
  request.mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ legal_name: "Recovered company", legal_entity_type: "LLP", business_number: "001234567" }));
  const { container } = render(<CompanyLegalProfileForm />);
  const retry = await screen.findByRole("button", { name: "Réessayer" });
  expect(container.querySelector("form")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(retry);
  await screen.findByDisplayValue("Recovered company");
  expect(screen.getByLabelText(/Forme juridique/)).toHaveValue("LLP");
  expect(screen.getByDisplayValue("001234567")).toBeVisible();
});

it("requires an explicit legal entity for a new profile and submits the selected type", async () => {
  request.mockResolvedValueOnce(Response.json({ is_persisted: false })).mockResolvedValueOnce(Response.json({ success: true }));
  const saved = vi.fn();
  const { container } = render(<CompanyLegalProfileForm onSaved={saved} />);
  const entity = await screen.findByLabelText(/Forme juridique/);
  expect(entity).toHaveValue("");
  fireEvent.submit(container.querySelector("form")!);
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(entity, { target: { value: "Partnership" } });
  fireEvent.submit(container.querySelector("form")!);
  await waitFor(() => expect(saved).toHaveBeenCalled());
  expect(JSON.parse(request.mock.calls[1][1].body).legal_entity_type).toBe("Partnership");
});
