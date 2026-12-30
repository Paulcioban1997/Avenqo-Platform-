import { LOCALES } from "./i18n/locales";
import { SUPPORTED_COUNTRIES } from "./worldwide-countries.generated";

const operationalCurrencies = new Set(SUPPORTED_COUNTRIES.map((country) => country.currency));

const MULTI_CURRENCY_RECONCILIATION_LABELS: Record<string, string> = {
  fr: "Conversion multidevise requise",
  en: "Multi-currency conversion required",
  es: "Conversión multimoneda requerida",
  pt: "Conversão multimoeda necessária",
  ro: "Conversie multivalutară necesară",
  de: "Mehrwährungsumrechnung erforderlich",
  it: "Conversione multivaluta necessaria",
  nl: "Meerdere valuta's omrekenen",
  pl: "Wymagane przeliczenie walut",
  ru: "Требуется конвертация валют",
  uk: "Потрібна конвертація валют",
  tr: "Çok para birimli dönüştürme gerekli",
  ar: "يتطلب تحويل العملات المتعددة",
  he: "נדרשת המרת מטבעות מרובים",
  ja: "複数通貨の換算が必要です",
  zh: "需要多币种换算",
  ko: "다중 통화 환산 필요",
};

const ZERO_DECIMAL_CURRENCIES = new Set([
  "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW",
  "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
]);

export function operationalLocale(locale: string): string {
  return LOCALES.find((entry) => entry.code === locale)?.bcp47 ?? locale;
}

export function normalizeOperationalCurrency(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const code = raw.trim().toUpperCase();
  return code !== "XXX" && operationalCurrencies.has(code) ? code : null;
}

export function reconciliationRequiredLabel(locale: string): string {
  const language = locale.toLowerCase().split("-")[0];
  return MULTI_CURRENCY_RECONCILIATION_LABELS[language] ?? MULTI_CURRENCY_RECONCILIATION_LABELS.en;
}

function formatWithUnambiguousSymbol(value: number, code: string, locale: string, digits: number): string {
  const bcp47 = operationalLocale(locale);
  const lang = bcp47.toLowerCase().split("-")[0];

  // Unambiguous localized formatting matching AVENQO international standards:
  // CA (fr): 2 297 200,86 $ CA | US (fr): 2 297 200,86 $ US | FR: 2 297 200,86 €
  // RO: 2 297 200,86 lei | TR: 2.297.200,86 ₺ | JP: ¥2,297,201
  if (lang === "fr" && (code === "CAD" || code === "USD")) {
    const num = new Intl.NumberFormat(bcp47, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
    return `${num} $ ${code === "CAD" ? "CA" : "US"}`;
  }
  if (lang === "en" && code === "CAD") {
    const num = new Intl.NumberFormat(bcp47, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
    return `CA$${num}`;
  }
  if (lang === "en" && code === "USD") {
    const num = new Intl.NumberFormat(bcp47, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
    return `US$${num}`;
  }
  if (code === "RON") {
    const num = new Intl.NumberFormat(bcp47, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
    return `${num} lei`;
  }
  if (code === "TRY") {
    const num = new Intl.NumberFormat(bcp47, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
    return `${num} ₺`;
  }
  if (code === "JPY") {
    const num = new Intl.NumberFormat(lang === "fr" ? "en-US" : bcp47, {
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    }).format(value);
    return `¥${num}`;
  }

  try {
    return new Intl.NumberFormat(bcp47, {
      style: "currency",
      currency: code,
      currencyDisplay: "narrowSymbol",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  } catch {
    return new Intl.NumberFormat(bcp47, {
      style: "currency",
      currency: code,
      currencyDisplay: "code",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  }
}

/**
 * Format an operational amount with its authoritative ISO currency symbol.
 * When currency is missing/unconfirmed, returns ONLY the clean formatted number —
 * never appends noisy technical suffixes ("Devise non confirmée") and never invents CAD/$.
 */
export function formatOperationalAmount(value: number, currency: unknown, locale: string): string {
  if (!Number.isFinite(value)) return "—";
  const code = normalizeOperationalCurrency(currency);
  if (!code) {
    return new Intl.NumberFormat(operationalLocale(locale), {
      minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
      maximumFractionDigits: 2,
    }).format(value);
  }
  const digits = ZERO_DECIMAL_CURRENCIES.has(code) ? 0 : 2;
  return formatWithUnambiguousSymbol(value, code, locale, digits);
}

// The existing commercial receipts persistence contract uses these five
// zero-decimal currencies, two decimals otherwise (also in its PDF service).
// Do not reinterpret stored historical integers without a versioned migration.
const legacyReceiptZeroDecimal = new Set(["JPY", "KRW", "VND", "CLP", "ISK"]);
export function formatReceiptMinor(minor: number, currency: unknown, locale: string): string {
  const code = normalizeOperationalCurrency(currency);
  if (!code || !Number.isSafeInteger(minor)) return "—";
  const digits = legacyReceiptZeroDecimal.has(code) ? 0 : 2;
  return formatWithUnambiguousSymbol(minor / 10 ** digits, code, locale, digits);
}

type Payment = { payment_status: string; amount_minor: number; currency: string };
export function summarizeReceiptPayments(total: number, refunded: number, currency: unknown, payments: Payment[]) {
  const code = normalizeOperationalCurrency(currency);
  if (!code || !Number.isSafeInteger(total) || !Number.isSafeInteger(refunded)) return null;
  const approved = payments.filter(
    (payment) => payment.amount_minor > 0 && ["approved", "received", "bank_settled"].includes(payment.payment_status),
  );
  if (
    approved.some(
      (payment) => normalizeOperationalCurrency(payment.currency) !== code || !Number.isSafeInteger(payment.amount_minor),
    )
  ) {
    return null;
  }
  const received = approved.reduce((sum, payment) => sum + payment.amount_minor, 0);
  if (!Number.isSafeInteger(received)) return null;
  return { received, balance: Math.max(0, total - refunded - received) };
}

/** Use an event's own timezone. Unknown zones are explicitly shown in UTC.
 * A source date without an offset is kept verbatim, rather than guessing its timezone. */
export function formatOperationDate(value: string, timezone: string | null | undefined, locale: string): string {
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return value;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  const options: Intl.DateTimeFormatOptions = { dateStyle: "medium", timeStyle: "short" };
  try {
    if (timezone) return new Intl.DateTimeFormat(operationalLocale(locale), { ...options, timeZone: timezone }).format(date);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
  }
  return `${new Intl.DateTimeFormat(operationalLocale(locale), { ...options, timeZone: "UTC" }).format(date)} UTC`;
}
