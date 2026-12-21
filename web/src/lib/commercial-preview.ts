/** Approved CAD catalog. Stripe charges this grid only when the configured price matches. */

export const COMMERCIAL_PREVIEW = {
  applied: true,
  currency: "CAD",
  base: { monthly: 39.99, annual: 399.99, savings: 79.89, monthlyEquivalent: 33.33 },
  professional: { monthly: 89.99, annual: 899.99, savings: 179.89, monthlyEquivalent: 75 },
  enterprise: { monthly: 249.99, annual: 2499.99, savings: 499.89, monthlyEquivalent: 208.33 },
} as const;

export type BillingInterval = "month" | "year";

export function formatCad(amount: number, locale: string): string {
  return new Intl.NumberFormat(locale === "fr" ? "fr-CA" : locale === "en" ? "en-CA" : locale, {
    style: "currency",
    currency: "CAD",
  }).format(amount);
}
