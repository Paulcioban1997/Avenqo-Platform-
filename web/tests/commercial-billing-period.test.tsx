import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialPlanCopy } from "@/lib/commercial-plan-copy";
import { COMMERCIAL_PREVIEW, formatBillingCad } from "@/lib/commercial-preview";
import { PricingContent } from "@/components/pricing-content";

const current = vi.hoisted(() => ({ locale: "fr" }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: current.locale }) }));
vi.mock("@/components/header", () => ({ Header: () => null }));
vi.mock("@/components/site-footer", () => ({ SiteFooter: () => null }));
vi.mock("@/components/plan-comparison", () => ({ PlanComparison: () => null }));
afterEach(cleanup);

describe("commercial billing cards", () => {
  it.each(CANONICAL_LOCALES.map(x => x.code))("switches all cards and checkout links in %s", locale => {
    current.locale = locale;
    const copy = commercialBillingCopy(locale);
    const plans = commercialPlanCopy(locale);
    const prices = [COMMERCIAL_PREVIEW.base, COMMERCIAL_PREVIEW.professional, COMMERCIAL_PREVIEW.enterprise];
    const { container } = render(<PricingContent />);
    const cards = Array.from(container.querySelectorAll<HTMLElement>(".pricing-grid .price-card"));
    expect(cards).toHaveLength(3);
    const toggle = screen.getByRole("group", { name: copy.period });
    expect(within(toggle).getByRole("button", {name: copy.monthly})).toHaveAttribute("aria-pressed", "true");
    function check(annual: boolean) {
      cards.forEach((card, index) => {
        const scope = within(card);
        const exact = (value: string) => (actual: string) => actual === value.replace(/\s+/g, " ").trim();
        expect(scope.getByText(exact(formatBillingCad(annual ? prices[index].annual : prices[index].monthly, locale)))).toBeVisible();
        expect(scope.queryByText(exact(formatBillingCad(annual ? prices[index].monthly : prices[index].annual, locale)))).not.toBeInTheDocument();
        expect(scope.getByText(`/ ${annual ? copy.year : copy.month}`)).toBeVisible();
        expect(scope.getByText(exact(plans[index].title))).toBeVisible();
        expect(scope.getByText(exact(plans[index].moduleCount))).toBeVisible();
        const link = scope.getByRole("link");
        expect(link).toHaveTextContent(copy.trial);
        expect(link.getAttribute("href")).toContain(`interval=${annual ? "year" : "month"}`);
        expect(link.getAttribute("href")).toContain(`/signup?plan=${["base", "professional", "enterprise"][index]}`);
        // The seat-limit marketing row was intentionally removed. Assert the exact
        // localized benefits instead of a stale minimum count.
        const renderedItems = Array.from(card.querySelectorAll("li")).map(li => li.textContent?.replace(/\s+/g, " ").trim());
        expect(renderedItems).toEqual(plans[index].items.map(item => item.replace(/\s+/g, " ").trim()));
        expect(renderedItems).not.toContain(copy.unlimitedUsers.replace(/\s+/g, " ").trim());
      });
    }
    check(false);
    fireEvent.click(within(toggle).getByRole("button", {name: copy.annual}));
    expect(within(toggle).getByRole("button", {name: copy.annual})).toHaveAttribute("aria-pressed", "true");
    check(true);
    fireEvent.click(within(toggle).getByRole("button", {name: copy.monthly}));
    check(false);
  });
  it("covers all 44 locale definitions with explicit primary language copy", () => {
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) {
      const copy = commercialBillingCopy(code);
      if (!code.startsWith("en")) expect(copy.monthly).not.toBe("Monthly");
      expect(copy.monthly).not.toBe(copy.annual);
      expect(copy.benefits).toHaveLength(3);
    }
  });
});
