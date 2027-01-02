import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { signupPaymentStepCopy } from "@/lib/i18n/signup-payment-step-copy";
import { CosmicSparkline, GeoExplorerBreadcrumb, GlobalTransactionsKpiStrip } from "@/components/global-intelligence/explorer-overlays";

afterEach(cleanup);
describe("commercial step 10 and honest geography", () => {
  it.each(CANONICAL_LOCALES.map(l => l.code))("provides explicit payment copy for %s", locale => {
    const copy = signupPaymentStepCopy(locale);
    expect(copy.title).toBeTruthy();
    expect(copy.notConfigured).toBeTruthy();
    expect(copy.verifyFirst).toContain("Stripe");
    if (!locale.startsWith("en")) expect(copy).not.toEqual(signupPaymentStepCopy("en"));
  });
  it("only displays a trend when real points are provided", () => {
    const { container, rerender } = render(<CosmicSparkline />);
    expect(container.querySelector("polyline")).toBeNull();
    rerender(<CosmicSparkline values={[2, 8, 6]} />);
    expect(container.querySelector("polyline")).not.toBeNull();
  });
  it("does not fabricate KPI sparklines", () => {
    const { container } = render(<GlobalTransactionsKpiStrip transactionsCount={5} activeCountries={2} revenueLabel="—" locale="fr" />);
    expect(container.querySelector("polyline")).toBeNull();
    expect(screen.getByText("5")).toBeInTheDocument();
  });
  it("exposes a supplied continent as a selectable geographic level", () => {
    const select = vi.fn();
    render(<GeoExplorerBreadcrumb continent="Europe" country="France" region="Île-de-France" city="Paris" onSelectLevel={select} />);
    fireEvent.click(screen.getByRole("button", { name: "Europe" }));
    expect(select).toHaveBeenCalledWith("continent");
  });
});

