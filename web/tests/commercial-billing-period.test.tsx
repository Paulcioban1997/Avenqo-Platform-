import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within, waitFor } from "@testing-library/react";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialPlanCopy } from "@/lib/commercial-plan-copy";
import { COMMERCIAL_PREVIEW, formatBillingCad, formatCommercialCapacity } from "@/lib/commercial-preview";
import { PricingContent } from "@/components/pricing-content";
import { billingCountry, countryForLocale, formatLocalPrice, MASTER_PLAN_CODES } from "@/lib/master-local-prices";
import { localPriceUnavailable } from "@/lib/i18n/local-price-status";

const current = vi.hoisted(() => ({ locale: "fr", country: "CA" }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: current.locale, billingCountryCode: current.country, regionReady: true }) }));
vi.mock("@/components/header", () => ({ Header: () => null }));
vi.mock("@/components/site-footer", () => ({ SiteFooter: () => null }));
vi.mock("@/components/plan-comparison", () => ({ PlanComparison: () => null }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("commercial billing cards", () => {
  it.each(CANONICAL_LOCALES.map(x => x.code))("switches all cards and checkout links in %s", locale => {
    current.locale = locale;
    current.country = "CA";
    const copy = commercialBillingCopy(locale);
    const plans = commercialPlanCopy(locale);
    const prices = [COMMERCIAL_PREVIEW.base, COMMERCIAL_PREVIEW.professional, COMMERCIAL_PREVIEW.enterprise];
    const { container } = render(<PricingContent />);
    expect(screen.getByRole("heading", { name: copy.packHeading })).toBeVisible();
    expect(screen.getByRole("heading", { name: copy.faqTitle })).toBeVisible();
    const notice = copy.legacyNotice
      .replace("{base}", formatCommercialCapacity(COMMERCIAL_PREVIEW.base.storageQuotaBytes, locale))
      .replace("{pro}", formatCommercialCapacity(COMMERCIAL_PREVIEW.professional.storageQuotaBytes, locale))
      .replace("{enterprise}", formatCommercialCapacity(COMMERCIAL_PREVIEW.enterprise.storageQuotaBytes, locale));
    expect(screen.getByText((actual) => actual === notice.replace(/\s+/g, " ").trim())).toBeVisible();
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
        const params = new URL(link.getAttribute("href")!, "https://avenqo.test").searchParams;
        expect(params.get("country")).toBe("CA");
        expect(params.get("currency")).toBe("CAD");
        expect(params.get("lang")).toBe(locale);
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
  it.each(CANONICAL_LOCALES.filter(x => !["CAD", "RUB", "IRR"].includes(x.currency)).map(x => x.code))("uses exact verified foreign tariffs and checkout links in %s", async locale => {
    current.locale = locale;
    const country = countryForLocale(locale)!;
    current.country = country.code;
    const rows = MASTER_PLAN_CODES.map((code, index) => ({
      code, billing_country: country.code, currency: country.currency, local_price_available: true,
      monthly_price: (index + 1) * 100, annual_price: (index + 1) * 1100,
      monthly_price_cad: 69.99, annual_price_cad: 749.99,
    }));
    const request = vi.fn(async () => ({ ok: true, json: async () => rows }));
    vi.stubGlobal("fetch", request);
    const { container } = render(<PricingContent />);
    if (locale === "tr") {
      expect(screen.getByRole("heading", { name: "Şirketinizi ileriye taşıyan planı seçin." })).toBeVisible();
      expect(screen.queryByText("Choose the plan that moves your company forward.")).not.toBeInTheDocument();
      expect(screen.getByText(/7 günlük ücretsiz deneme/)).toBeVisible();
    }
    const cards = Array.from(container.querySelectorAll<HTMLElement>(".pricing-grid .price-card"));
    expect(cards).toHaveLength(3);
    await waitFor(() => expect(within(cards[0]).getByRole("link")).toBeVisible());
    expect(request.mock.calls.length).toBeGreaterThan(0);
    expect(request).toHaveBeenCalledWith(`/api/v1/billing/plans?country=${country.code}`, expect.any(Object));
    const copy = commercialBillingCopy(locale);
    const hero = container.querySelector(".pricing-page-hero");
    expect(hero).not.toBeNull();
    expect(hero).toHaveTextContent(copy.beforeTax.replace("CAD", country.currency));
    expect(hero).not.toHaveTextContent(/CAD|加元/);
    const toggle = screen.getByRole("group", { name: copy.period });
    const check = (annual: boolean) => cards.forEach((card, index) => {
      const scope = within(card);
      const row = rows[index];
      const normalized = (value: string) => value.replace(/\s+/g, " ").trim();
      expect(scope.getByText((actual) => actual === normalized(formatLocalPrice(annual ? row.annual_price : row.monthly_price, country.currency, locale)))).toBeVisible();
      expect(scope.queryByText((actual) => actual === normalized(formatLocalPrice(annual ? row.monthly_price : row.annual_price, country.currency, locale)))).not.toBeInTheDocument();
      expect(scope.getByText(`/ ${annual ? copy.year : copy.month}`)).toBeVisible();
      const params = new URL(scope.getByRole("link").getAttribute("href")!, "https://avenqo.test").searchParams;
      expect(params.get("plan")).toBe(row.code);
      expect(params.get("country")).toBe(country.code);
      expect(params.get("currency")).toBe(country.currency);
      expect(params.get("interval")).toBe(annual ? "year" : "month");
      expect(params.get("lang")).toBe(locale);
    });
    check(false);
    fireEvent.click(within(toggle).getByRole("button", { name: copy.annual }));
    check(true);
  });
  it.each(["RU", "IR", "NZ"])("cannot silently fall back to Canadian billing when %s is unconfigured", async code => {
    current.locale = "en";
    current.country = code;
    const country = billingCountry(code)!;
    vi.stubGlobal("fetch", vi.fn(async () => ({ok: true, json: async () => MASTER_PLAN_CODES.map(plan => ({
      code: plan, billing_country: code, currency: country.currency, local_price_available: false,
      monthly_price: null, annual_price: null, monthly_price_cad: 69.99,
    }))})));
    const { container } = render(<PricingContent />);
    const cards = Array.from(container.querySelectorAll<HTMLElement>(".pricing-grid .price-card"));
    expect(cards).toHaveLength(3);
    await waitFor(() => cards.forEach(card => expect(within(card).getByRole("button", {name:"Price unavailable"})).toBeDisabled()));
    cards.forEach(card => expect(within(card).queryByRole("link")).not.toBeInTheDocument());
  });
  it("covers all 44 locale definitions with explicit primary language copy", () => {
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) {
      const copy = commercialBillingCopy(code);
      if (!code.startsWith("en")) {
        expect(copy.monthly).not.toBe("Monthly");
        expect(localPriceUnavailable(code)).not.toBe("Price unavailable");
      }
      expect(localPriceUnavailable(code).trim()).not.toBe("");
      expect(copy.monthly).not.toBe(copy.annual);
      expect(copy.beforeTax.match(/CAD/g)).toHaveLength(1);
      for (const value of [copy.legacyNotice, copy.packHeading, copy.packTerms, copy.packCredits, copy.choosePack, copy.customizeSubscription, copy.faqTitle]) {
        expect(value.trim()).not.toBe("");
      }
      expect(copy.packTerms).toContain("{starter}");
      expect(copy.packCredits).toContain("{n}");
      expect(copy.benefits).toHaveLength(3);
    }
  });
});
