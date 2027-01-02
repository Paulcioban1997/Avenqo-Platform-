import { afterEach, beforeEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { LocaleProvider, useLocale } from "@/lib/i18n/locale-context";
import { billingCountry, parseCountryQuote, MASTER_PLAN_CODES } from "@/lib/master-local-prices";
import { SUPPORTED_COUNTRIES } from "@/lib/worldwide-location";
function Probe() {
 const {locale,billingCountryCode,regionReady}=useLocale();
 return <main>{regionReady ? <span>{locale}:{billingCountryCode}:{billingCountry(billingCountryCode)?.currency}</span> : <span>pending</span>}</main>;
}
function testStorage() {const values=new Map<string,string>(); return {getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>values.set(k,String(v)),removeItem:(k:string)=>values.delete(k),clear:()=>values.clear()};}
beforeEach(()=>{Object.defineProperty(window,"localStorage",{configurable:true,value:testStorage()});Object.defineProperty(window,"sessionStorage",{configurable:true,value:testStorage()});});
afterEach(()=>{cleanup();window.localStorage.clear();window.sessionStorage.clear();window.history.replaceState({}, "", "/");});
it("SSR does not expose a default billing region before hydration",()=>{
 expect(renderToString(<LocaleProvider><Probe/></LocaleProvider>)).toContain("pending");
 expect(renderToString(<LocaleProvider><Probe/></LocaleProvider>)).not.toContain("CAD");
});
it("explicit Turkey overrides stale Canadian storage before enabling regional prices",async()=>{
 window.localStorage.setItem("avenqo_billing_country","CA");
 window.history.replaceState({}, "", "/pricing?lang=tr&country=TR&currency=TRY");
 render(<LocaleProvider><Probe/></LocaleProvider>);
 expect(await screen.findByText("tr:TR:TRY")).toBeTruthy();
});
it("Romanian language and France billing country stay independent",async()=>{
 window.history.replaceState({}, "", "/pricing?lang=ro&country=FR");
 render(<LocaleProvider><Probe/></LocaleProvider>);
 expect(await screen.findByText("ro:FR:EUR")).toBeTruthy();
});
it("exact 249 supported country codes are unique",()=>{
 expect(new Set(SUPPORTED_COUNTRIES.map(c=>c.code)).size).toBe(249);
 expect(SUPPORTED_COUNTRIES.length).toBe(249);
});

it("accepts only three complete verified local plan pairs, never CAD fallback",()=>{
 for (const [code,expected] of [["TR","TRY"],["RO","RON"],["FR","EUR"],["US","USD"],["NZ","NZD"],["JP","JPY"]]) {
  const country=billingCountry(code)!;
  expect(country.currency).toBe(expected);
  const rows=MASTER_PLAN_CODES.map((plan,i)=>({code:plan,billing_country:code,currency:expected,local_price_available:true,monthly_price:(i+1)*100,annual_price:(i+1)*1000}));
  expect(parseCountryQuote(rows,country)?.currency).toBe(expected);
  expect(parseCountryQuote(rows.slice(0,2),country)).toBeNull();
  expect(parseCountryQuote(rows.map((r,i)=>i===0?{...r,currency:"CAD"}:r),country)).toBeNull();
  expect(parseCountryQuote(rows.map((r,i)=>i===0?{...r,local_price_available:false}:r),country)).toBeNull();
 }
});

it("explicit region still resolves when browser storage is restricted",async()=>{
 Object.defineProperty(window,"localStorage",{configurable:true,value:{getItem:()=>{throw Error("restricted");},setItem:()=>{throw Error("restricted");},clear:()=>{}}});
 window.history.replaceState({}, "", "/pricing?lang=ro&country=RO");
 render(<LocaleProvider><Probe/></LocaleProvider>);
 expect(await screen.findByText("ro:RO:RON")).toBeTruthy();
});
