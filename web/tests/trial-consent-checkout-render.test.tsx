import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import OnboardingCheckoutPage from "@/app/onboarding/checkout/page";
import { LOCALES } from "@/lib/i18n/locales";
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
  it.each(LOCALES.map(l => l.code))("renders all three billing terms in %s", async locale => {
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
    expect(stubs.apiFetch).not.toHaveBeenCalledWith("/api/v1/billing/checkout", expect.anything());
  });
});
