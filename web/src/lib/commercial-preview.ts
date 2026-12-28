/** Approved canonical CAD commercial catalog (single frontend source of truth). */

const MIB = 1024 ** 2;
const GIB = 1024 ** 3;
const TIB = 1024 ** 4;

// Data-set ingestion has its own uniform ceiling (payments/plans.py).
export const DATA_IMPORT_MAX_FILE_BYTES = 250 * MIB;

export const COMMERCIAL_PREVIEW = {
  applied: true,
  currency: "CAD",
  base: {
    monthly: 39.99,
    annual: 399.99,
    savings: 79.89,
    monthlyEquivalent: 33.33,
    modules: 2,
    maxUsers: null,
    sites: 1,
    monthlyCredits: 6_500,
    storageQuotaBytes: 500 * GIB,
    maxFileBytes: 250 * MIB,
    storageLabelFr: "500 Go · fichier max 250 Mo",
    storageLabelEn: "500 GB · 250 MB max file",
  },
  professional: {
    monthly: 89.99,
    annual: 899.99,
    savings: 179.89,
    monthlyEquivalent: 75,
    modules: 5,
    maxUsers: null,
    sites: 3,
    monthlyCredits: 25_000,
    storageQuotaBytes: 2 * TIB,
    maxFileBytes: 1 * GIB,
    storageLabelFr: "2 To · fichier max 1 Go",
    storageLabelEn: "2 TB · 1 GB max file",
  },
  enterprise: {
    monthly: 249.99,
    annual: 2499.99,
    savings: 499.89,
    monthlyEquivalent: 208.33,
    maxUsers: null,
    storageQuotaBytes: 100 * TIB,
    maxFileBytes: 5 * GIB,
    storageLabelFr: "Jusqu'à 100 To (contrat) · fichier max 5 Go",
    storageLabelEn: "Up to 100 TB (contract) · 5 GB max file",
  },
  creditPacks: [
    { code: "credits_6500", name: "Starter", credits: 6_500, priceCad: 19.99 },
    { code: "credits_25000", name: "Growth", credits: 25_000, priceCad: 69.99 },
    { code: "credits_65000", name: "Scale", credits: 65_000, priceCad: 129.99 },
  ],
} as const;

export type BillingInterval = "month" | "year";

export function formatCad(amount: number, locale: string): string {
  return new Intl.NumberFormat(locale.startsWith("fr") ? "fr-CA" : "en-CA", {
    style: "currency",
    currency: "CAD",
  }).format(amount);
}

/** Commercial card price, with the active locale and explicit CAD currency. */
export function formatBillingCad(amount: number, locale: string): string {
  return new Intl.NumberFormat(locale === "fr" ? "fr-CA" : locale, {
    style: "currency", currency: "CAD", currencyDisplay: "code",
  }).format(amount);
}

/** Formats exact server byte counts into commercial units (Mo/Go/To in FR, MB/GB/TB in EN). */
export function formatCommercialStorageBytes(bytes: number, locale: string): string {
  const isFr = locale.startsWith("fr");
  const units = isFr ? ["o", "Ko", "Mo", "Go", "To"] : ["B", "KB", "MB", "GB", "TB"];
  if (!Number.isFinite(bytes) || bytes <= 0) return `0 ${units[0]}`;
  if (bytes >= TIB) return `${(bytes / TIB).toFixed(bytes % TIB === 0 ? 0 : 2).replace(".", isFr ? "," : ".")} ${units[4]}`;
  if (bytes >= GIB) return `${(bytes / GIB).toFixed(bytes % GIB === 0 ? 0 : 2).replace(".", isFr ? "," : ".")} ${units[3]}`;
  if (bytes >= MIB) return `${(bytes / MIB).toFixed(bytes % MIB === 0 ? 0 : 2).replace(".", isFr ? "," : ".")} ${units[2]}`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1).replace(".", isFr ? "," : ".")} ${units[1]}`;
  return `${Math.round(bytes)} ${units[0]}`;
}

/** Localized commercial labels for exact backend document quotas (binary byte counts). */
export function formatCommercialCapacity(bytes: number, locale: string): string {
  const [unit, divisor] = bytes >= TIB ? (["terabyte", TIB] as const) : bytes >= GIB ? (["gigabyte", GIB] as const) : (["megabyte", MIB] as const);
  return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "short" }).format(bytes / divisor);
}
