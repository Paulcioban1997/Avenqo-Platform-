import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import OnboardingCheckoutPage from "@/app/onboarding/checkout/page";
import { LOCALES } from "@/lib/i18n/locales";
import { CHECKOUT_CONSENT_LABELS, REQUIRED_CHECKOUT_CONSENTS, OPTIONAL_CHECKOUT_CONSENTS } from "@/lib/i18n/checkout-consents-copy";
import { trialConsentCopy } from "@/lib/i18n/trial-consent-copy";

const stubs = vi.hoisted(() => ({ locale: "fr", apiFetch: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), back: vi.fn() }) }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: stubs.locale }) }));
vi.mock("@/lib/api-headers", () => ({ getAuthHeaders: () => ({}) }));
vi.mock("@/lib/api-request", () => ({ apiFetch: stubs.apiFetch }));
vi.mock("@/components/onboarding/onboarding-wizard-layout", () => ({
  OnboardingWizardLayout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));

describe("card-first checkout shows localized non-renewal terms", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });
  it.each(LOCALES.map(l => l.code))("renders billing terms and six independent consents in %s", async locale => {
    stubs.locale = locale;
    stubs.apiFetch.mockImplementation(async (url: string) => ({
      ok: true,
      json: async () => url.endsWith("/state")
        ? { subscription: { status: "pending_card", selected_plan: "base", currency: "CAD", billing_cycle: "monthly", plans: [{ code: "base", monthly_price_cad: 39.99 }] } }
        : { stripe_confirmed: false },
    }));
    render(<OnboardingCheckoutPage />);
    const copy = trialConsentCopy(locale);
    expect(await screen.findByText(copy.firstCharge)).toBeInTheDocument();
    expect(screen.getByText(copy.renewal)).toBeInTheDocument();
    expect(screen.getByText(copy.notice)).toBeInTheDocument();
    const keys = [...REQUIRED_CHECKOUT_CONSENTS, ...OPTIONAL_CHECKOUT_CONSENTS];
    const labels = CHECKOUT_CONSENT_LABELS[locale];
    expect(labels).toHaveLength(6);
    for (const [index, key] of keys.entries()) {
      expect(screen.getByTestId(`checkout-consent-${key}`)).not.toBeChecked();
      expect(screen.getByText(labels[index], { exact: false })).toBeInTheDocument();
      if (!locale.startsWith("en")) expect(labels[index]).not.toBe(CHECKOUT_CONSENT_LABELS.en[index]);
    }
    const checkout = screen.getByTestId("card-first-checkout-btn");
    expect(checkout).toBeDisabled();
    expect(screen.getByTestId("skip-card-start-trial-btn")).toBeDisabled();
    for (const key of REQUIRED_CHECKOUT_CONSENTS) {
      fireEvent.click(screen.getByTestId(`checkout-consent-${key}`));
    }
    expect(checkout).not.toBeDisabled();
    expect(screen.getByTestId("skip-card-start-trial-btn")).not.toBeDisabled();
    expect(stubs.apiFetch).not.toHaveBeenCalledWith("/api/v1/billing/checkout", expect.anything());
    fireEvent.click(checkout);
    await waitFor(() => expect(stubs.apiFetch).toHaveBeenCalledWith("/api/v1/billing/checkout", expect.objectContaining({
      body: JSON.stringify({
        plan_code: "base", interval: "month",
        consents: { revision: "2026-12-27-v1", terms: true, privacy: true, trial: true, payment_authority: true, marketing_email: false, marketing_sms: false },
      }),
    })));
  });
});

describe("commercial payment verification", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });
  it("renders a masked method from authenticated billing evidence, not a payment number", async () => {
    stubs.locale = "fr";
    stubs.apiFetch.mockImplementation(async (url: string) => ({
      ok: true,
      json: async () => url.endsWith("/state")
        ? { subscription: { status: "trialing", selected_plan: "base", currency: "TRY", billing_cycle: "monthly" } }
        : url.endsWith("/workspace-access") ? { stripe_confirmed: true }
        : url.endsWith("/subscription") ? { payment_method: { brand: "visa", last4: "4242", exp_month: 12, exp_year: 2030 } }
        : { eligible_methods: [] },
    }));
    render(<OnboardingCheckoutPage />);
    expect(await screen.findByTestId("commercial-payment-step")).toHaveTextContent("Étape 10 sur 10");
    expect(screen.getByTestId("payment-method-status")).toHaveTextContent("visa •••• 4242");
    expect(screen.queryByTestId("card-first-checkout-btn")).not.toBeInTheDocument();
  });
  it("fails closed if account status cannot be verified and permits a retry", async () => {
    stubs.locale = "fr";
    stubs.apiFetch.mockResolvedValue({ ok: false, json: async () => ({}) });
    render(<OnboardingCheckoutPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByTestId("card-first-checkout-btn")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await waitFor(() => expect(stubs.apiFetch.mock.calls.filter(([url]) => url.endsWith("/state"))).toHaveLength(2));
  });
});


