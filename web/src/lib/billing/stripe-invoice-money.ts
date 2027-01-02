// Stripe invoice/charge units; do not use ISO accounting or payout units here.
// Keep aligned with backend/app/services/stripe_invoice_money.py.
// https://docs.stripe.com/currencies#zero-decimal
const zeroDecimal = new Set(["BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "VND", "VUV", "XAF", "XOF", "XPF"]);

export function formatStripeInvoiceAmount(minor: number | null | undefined, currency: string, locale: string): string {
  const code = currency.toUpperCase();
  const raw = minor ?? 0;
  if (!Number.isSafeInteger(raw)) return "—";
  const exponent = zeroDecimal.has(code) ? 0 : 2;
  const amount = raw / 10 ** exponent;
  const digits = (code === "ISK" || code === "UGX") && raw % 100 === 0 ? 0 : exponent;
  return new Intl.NumberFormat(locale, {
    style: "currency", currency: code, currencyDisplay: "code",
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(amount);
}
