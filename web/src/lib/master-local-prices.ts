/** Commercial country and currency policy. No exchange-rate estimation on the client. */
import { CANONICAL_LOCALES } from "./i18n/canonical-locales.generated";
import { SUPPORTED_COUNTRIES, countryCode } from "./worldwide-location";

export const MASTER_PLAN_CODES = ["base", "professional", "enterprise"] as const;
export type MasterPlanCode = typeof MASTER_PLAN_CODES[number];
export type BillingCountry = typeof SUPPORTED_COUNTRIES[number];

export function billingCountry(value: string): BillingCountry | undefined {
  const code = countryCode(value);
  return SUPPORTED_COUNTRIES.find(country => country.code === code);
}

export function countryForLocale(locale: string): BillingCountry | undefined {
  const definition = CANONICAL_LOCALES.find(entry =>
    entry.code.toLowerCase() === locale.toLowerCase() ||
    entry.bcp47.toLowerCase() === locale.toLowerCase());
  const region = definition?.bcp47.split("-").find(part => /^[A-Z]{2}$/.test(part));
  return region ? billingCountry(region) : undefined;
}

export type VerifiedPlanQuote = {
  code: MasterPlanCode;
  monthly: number;
  annual: number;
};
export type VerifiedCountryQuote = {
  country: string;
  currency: string;
  plans: Record<MasterPlanCode, VerifiedPlanQuote>;
};

/** All six explicit verified prices must match the requested country and currency.
 * Legacy CAD reference fields are intentionally never used as local quotes.
 */
export function parseCountryQuote(payload: unknown, country: BillingCountry): VerifiedCountryQuote | null {
  if (!Array.isArray(payload)) return null;
  const plans = new Map<MasterPlanCode, VerifiedPlanQuote>();
  for (const row of payload) {
    if (!row || typeof row !== "object" || !MASTER_PLAN_CODES.includes(row.code)) continue;
    if (plans.has(row.code) || row.billing_country !== country.code || row.currency !== country.currency ||
        row.local_price_available !== true || typeof row.monthly_price !== "number" ||
        typeof row.annual_price !== "number" || !Number.isFinite(row.monthly_price) ||
        !Number.isFinite(row.annual_price) || row.monthly_price <= 0 || row.annual_price <= 0) return null;
    plans.set(row.code, { code: row.code, monthly: row.monthly_price, annual: row.annual_price });
  }
  if (plans.size !== MASTER_PLAN_CODES.length) return null;
  return { country: country.code, currency: country.currency,
    plans: Object.fromEntries(plans) as Record<MasterPlanCode, VerifiedPlanQuote> };
}

export function formatLocalPrice(amount: number, currency: string, locale: string): string {
  const bcp47 = CANONICAL_LOCALES.find(entry => entry.code === locale)?.bcp47 ?? locale;
  return new Intl.NumberFormat(bcp47, { style: "currency", currency, currencyDisplay: "code" }).format(amount);
}
