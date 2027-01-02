import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { PricingContent } from "@/components/pricing-content";
import { formatLocalPrice } from "@/lib/master-local-prices";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { pricingFaqNotes } from "@/lib/i18n/pricing-faq-capacity-copy";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { publicCommercialCopy } from "@/lib/i18n/public-commercial-copy";

vi.mock("@/components/header", () => ({ Header: () => null }));
vi.mock("@/components/site-footer", () => ({ SiteFooter: () => null }));

function Page() {
  return <LocaleProvider><PricingContent /></LocaleProvider>;
}

function testStorage() {
  const values = new Map<string, string>();
  return { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => values.set(key, String(value)), removeItem: (key: string) => values.delete(key), clear: () => values.clear() };
}
beforeEach(() => {
  Object.defineProperty(window, "localStorage", { configurable: true, value: testStorage() });
  Object.defineProperty(window, "sessionStorage", { configurable: true, value: testStorage() });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.sessionStorage.clear();
  window.history.replaceState({}, "", "/");
});

describe("pricing region initialization", () => {
  it("server HTML does not expose misleading default CAD prices or signup links", () => {
    const html = renderToString(<Page />);
    expect(html).toContain('aria-busy="true"');
    expect(html).not.toMatch(/CAD|\/signup\?|69[.,]99/);
  });
  it("explicit country and language are resolved before creating purchase links", async () => {
    window.history.replaceState({}, "", "/pricing?lang=tr&country=TR&currency=TRY");
    window.localStorage.setItem("avenqo_billing_country", "CA");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 503 })));
    render(<Page />);
    expect(await screen.findByRole("heading", { level: 1, name: /Şirketinizi ileriye taşıyan planı seçin/ })).toBeTruthy();
    expect(screen.getByText(/Vergi öncesi TRY/)).toBeTruthy();
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/v1/billing/plans?country=TR", expect.anything()));
    expect(document.querySelector('a[href*="country=CA"]')).toBeNull();
    expect(document.querySelector('a[href*="/signup?"]')).toBeNull();
  });
  it.each([{ lang: "tr", country: "TR", currency: "TRY" }, { lang: "ro", country: "FR", currency: "EUR" }])("only renders the six quoted prices and correct signup intents: $lang / $country", async ({ lang, country, currency }) => {
    const amounts = [{ code: "base", monthly_price: 11.12, annual_price: 101.13 }, { code: "professional", monthly_price: 22.23, annual_price: 202.24 }, { code: "enterprise", monthly_price: 33.34, annual_price: 303.35 }];
    const response = amounts.map(row => ({ ...row, billing_country: country, currency, local_price_available: true }));
    window.history.replaceState({}, "", `/pricing?lang=${lang}&country=${country}&currency=${currency}`);
    window.localStorage.setItem("avenqo_billing_country", "CA");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(response), { status: 200 })));
    render(<Page />);
    const links = () => Array.from(document.querySelectorAll<HTMLAnchorElement>('a[href*="/signup?"]')).map(link => new URL(link.href).searchParams);
    await waitFor(() => expect(links().length).toBeGreaterThanOrEqual(3));
    for (const note of pricingFaqNotes(lang)) expect(document.querySelector(".faq-list")?.textContent).toContain(note);
    for (const row of amounts) expect(screen.getAllByText(formatLocalPrice(row.monthly_price, currency, lang), { normalizer: value => value }).length).toBeGreaterThan(0);
    for (const interval of ["month", "year"]) {
      if (interval === "year") {
        fireEvent.click(screen.getByRole("button", { name: commercialBillingCopy(lang).annual }));
        for (const row of amounts) expect(screen.getAllByText(formatLocalPrice(row.annual_price, currency, lang), { normalizer: value => value }).length).toBeGreaterThan(0);
      }
      expect(new Set(links().map(link => link.get("plan")))).toEqual(new Set(amounts.map(row => row.code)));
      for (const link of links()) {
        expect(link.get("country")).toBe(country);
        expect(link.get("currency")).toBe(currency);
        expect(link.get("lang")).toBe(lang);
        expect(link.get("interval")).toBe(interval);
      }
    }
  });
  it.each(CANONICAL_LOCALES.map(entry => ({ code: entry.code }))) ("has explicit localized capacity notes and billing labels for $code", ({ code }) => {
    const notes = pricingFaqNotes(code);
    const billing = commercialBillingCopy(code);
    // Chinese and other compact writing systems need fewer code points than English.
    expect(notes.every(note => note.trim().length > 0 && !note.includes("\uFFFD"))).toBe(true);
    expect(notes[0]).not.toBe(notes[1]);
    expect(billing.credits).toContain("{n}");
    expect(billing.comparison.maxFile.length).toBeGreaterThan(0);
    if (!code.startsWith("en")) notes.forEach((note, index) => expect(note).not.toBe(pricingFaqNotes("en")[index]));
  });
  it.each(CANONICAL_LOCALES.map(({ code, direction }) => ({ code, direction }))) ("renders the selected pricing language, EUR quote and direction for $code", async ({ code, direction }) => {
    window.history.replaceState({}, "", `/pricing?lang=${encodeURIComponent(code)}&country=FR&currency=EUR`);
    const rows = ["base", "professional", "enterprise"].map((plan, index) => ({code:plan,billing_country:"FR",currency:"EUR",local_price_available:true,monthly_price:10+index,annual_price:100+index}));
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(rows), { status: 200 })));
    render(<Page />);
    expect(await screen.findByRole("heading", { level: 1, name: publicCommercialCopy(code).pricingHero })).toBeTruthy();
    await waitFor(() => expect(document.querySelectorAll('a[href*="/signup?"]').length).toBe(3));
    expect(document.documentElement.lang).toBe(code);
    expect(document.documentElement.dir).toBe(direction);
    expect(screen.getAllByText(formatLocalPrice(10,"EUR",code), { normalizer: value => value }).length).toBeGreaterThan(0);
    for (const anchor of Array.from(document.querySelectorAll<HTMLAnchorElement>('a[href*="/signup?"]'))) {
      const params=new URL(anchor.href).searchParams;
      expect(params.get("lang")).toBe(code);
      expect(params.get("country")).toBe("FR");
      expect(params.get("currency")).toBe("EUR");
    }
  });
});
