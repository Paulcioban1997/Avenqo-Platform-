import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import SignupPage from "@/app/signup/page";
import { LocaleProvider, useLocale } from "@/lib/i18n/locale-context";

let observed: string[] = [];
function WizardProbe() {
  const { locale, billingCountryCode } = useLocale();
  const region = `${locale}:${billingCountryCode}`;
  observed.push(region);
  return <form><label>Region<input value={region} readOnly /></label></form>;
}
vi.mock("@/components/onboarding/cosmic-signup-wizard", () => ({ CosmicSignupWizard: WizardProbe }));
function App() {
  return <LocaleProvider><SignupPage /></LocaleProvider>;
}
function testStorage() { const m = new Map<string, string>(); return {getItem:(k:string)=>m.get(k)??null,setItem:(k:string,v:string)=>m.set(k,String(v)),removeItem:(k:string)=>m.delete(k),clear:()=>m.clear()}; }
beforeEach(() => { observed=[]; Object.defineProperty(window,"localStorage",{configurable:true,value:testStorage()}); Object.defineProperty(window,"sessionStorage",{configurable:true,value:testStorage()}); });
afterEach(() => { cleanup(); window.localStorage.clear(); window.sessionStorage.clear(); window.history.replaceState({}, "", "/"); });
it("SSR shows no localized signup form and does not initialize a default CAD draft", () => {
  const html=renderToString(<App/>);
  expect(html).toContain('aria-busy="true"');
  expect(html).not.toContain("<form");
  expect(observed).toEqual([]);
});
it.each([["tr","TR"],["ro","RO"],["ro","FR"],["ja","JP"],["en-US","US"],["ar","AE"]])("first signup mount uses %s with country %s, not the stale Canadian default", async (lang,country) => {
  window.localStorage.setItem("avenqo_billing_country","CA");
  window.history.replaceState({},"",`/signup?lang=${lang}&country=${country}&plan=enterprise&interval=year`);
  render(<App/>);
  const input=await screen.findByRole("textbox",{name:"Region"}) as HTMLInputElement;
  expect(input.value.split(":")[1]).toEqual(country);
  expect(observed.length).toBeGreaterThan(0);
  expect(observed.every(value=>value===input.value)).toBe(true);
  expect(input.value.startsWith(lang.split("-")[0])).toBe(true);
  expect(window.location.search).toContain("plan=enterprise");
});
