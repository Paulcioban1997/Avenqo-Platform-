import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RegionLanguageSelector } from "@/components/region-language-selector";
import { LocaleProvider, useLocale, regionQueryUrl } from "@/lib/i18n/locale-context";

vi.mock("@/lib/session-context", () => ({ useOptionalSession: () => null }));

function Probe() {
  const { locale, billingCountryCode, regionReady } = useLocale();
  return regionReady ? <output>{locale}:{billingCountryCode}</output> : null;
}

function storage() {
  const values = new Map<string, string>();
  return { getItem: (k: string) => values.get(k) ?? null, setItem: (k: string, v: string) => values.set(k, String(v)), removeItem: (k: string) => values.delete(k), clear: () => values.clear() };
}
beforeEach(() => {
  Object.defineProperty(window, "localStorage", { configurable: true, value: storage() });
  Object.defineProperty(window, "sessionStorage", { configurable: true, value: storage() });
});
afterEach(() => { cleanup(); window.history.replaceState({}, "", "/"); });

it("shows actual UAE country independently from Arabic language and changes country and currency together", async () => {
  window.history.replaceState({}, "", "/signup?plan=enterprise&lang=ar&country=AE&currency=AED");
  const onChange = vi.fn();
  render(<LocaleProvider><Probe/><RegionLanguageSelector appearance="app" onBillingCountryChange={onChange}/></LocaleProvider>);
  expect(await screen.findByText("ar:AE")).toBeTruthy();
  const trigger = screen.getByTestId("international-selector-trigger");
  expect(trigger.textContent).toContain("AE");
  expect(trigger.textContent).not.toContain("SA");
  fireEvent.click(trigger);
  fireEvent.click(screen.getByTestId("selector-tab-countries"));
  fireEvent.change(screen.getByTestId("international-selector-search"), { target: { value: "JPY" } });
  fireEvent.click(screen.getByRole("menuitem", { name: /JPY/ }));
  await waitFor(() => expect(screen.getByText("ar:JP")).toBeTruthy());
  expect(onChange).toHaveBeenCalledWith("JP");
  expect(trigger.textContent).toContain("JP");
  const params = new URLSearchParams(window.location.search);
  expect(params.get("country")).toBe("JP");
  expect(params.get("currency")).toBe("JPY");
  expect(params.get("lang")).toBe("ar");
  expect(params.get("plan")).toBe("enterprise");
});

it("removes stale currency when a country lacks an applicable currency", () => {
  const url = regionQueryUrl("https://example.test/signup?lang=fr&country=TR&currency=TRY", { country: "AQ" });
  expect(url.searchParams.get("country")).toBe("AQ");
  expect(url.searchParams.get("currency")).not.toBe("TRY");
});
