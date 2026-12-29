/** Approved canonical CAD commercial catalog. */
import { MASTER_CATALOG } from './master-catalog.generated';

const MIB = 1024 ** 2;
const GIB = 1024 ** 3;
const TIB = 1024 ** 4;
const MB = 10 ** 6;
const GB = 10 ** 9;
const TB = 10 ** 12;

// Data-set ingestion has its own uniform ceiling (payments/plans.py).
export const DATA_IMPORT_MAX_FILE_BYTES = 250 * MIB;

export const COMMERCIAL_PREVIEW = {
  applied: true,
  currency: "CAD",
  base: {
    monthly: MASTER_CATALOG.base.monthlyCadCents / 100,
    annual: MASTER_CATALOG.base.annualCadCents / 100,
    savings: (MASTER_CATALOG.base.monthlyCadCents * 12 - MASTER_CATALOG.base.annualCadCents) / 100,
    monthlyEquivalent: Math.round(MASTER_CATALOG.base.annualCadCents / 12) / 100,
    modules: MASTER_CATALOG.base.modules,
    maxUsers: null,
    sites: MASTER_CATALOG.base.sites,
    monthlyCredits: MASTER_CATALOG.base.monthlyCredits,
    storageQuotaBytes: MASTER_CATALOG.base.storageQuotaBytes,
    maxFileBytes: MASTER_CATALOG.base.maxFileBytes,
    logicalDatabaseBytes: MASTER_CATALOG.base.logicalDatabaseBytes,
    maxImportBytes: MASTER_CATALOG.base.maxImportBytes,
    storageLabelFr: "100 Go · fichier max 250 Mo",
    storageLabelEn: "100 GB · 250 MB max file",
  },
  professional: {
    monthly: MASTER_CATALOG.professional.monthlyCadCents / 100,
    annual: MASTER_CATALOG.professional.annualCadCents / 100,
    savings: (MASTER_CATALOG.professional.monthlyCadCents * 12 - MASTER_CATALOG.professional.annualCadCents) / 100,
    monthlyEquivalent: Math.round(MASTER_CATALOG.professional.annualCadCents / 12) / 100,
    modules: MASTER_CATALOG.professional.modules,
    maxUsers: null,
    sites: MASTER_CATALOG.professional.sites,
    monthlyCredits: MASTER_CATALOG.professional.monthlyCredits,
    storageQuotaBytes: MASTER_CATALOG.professional.storageQuotaBytes,
    maxFileBytes: MASTER_CATALOG.professional.maxFileBytes,
    logicalDatabaseBytes: MASTER_CATALOG.professional.logicalDatabaseBytes,
    maxImportBytes: MASTER_CATALOG.professional.maxImportBytes,
    storageLabelFr: "300 Go · fichier max 1 Go",
    storageLabelEn: "300 GB · 1 GB max file",
  },
  enterprise: {
    monthly: MASTER_CATALOG.enterprise.monthlyCadCents / 100,
    annual: MASTER_CATALOG.enterprise.annualCadCents / 100,
    savings: (MASTER_CATALOG.enterprise.monthlyCadCents * 12 - MASTER_CATALOG.enterprise.annualCadCents) / 100,
    monthlyEquivalent: Math.round(MASTER_CATALOG.enterprise.annualCadCents / 12) / 100,
    modules: MASTER_CATALOG.enterprise.modules,
    sites: MASTER_CATALOG.enterprise.sites,
    monthlyCredits: MASTER_CATALOG.enterprise.monthlyCredits,
    maxUsers: null,
    storageQuotaBytes: MASTER_CATALOG.enterprise.storageQuotaBytes,
    maxFileBytes: MASTER_CATALOG.enterprise.maxFileBytes,
    logicalDatabaseBytes: MASTER_CATALOG.enterprise.logicalDatabaseBytes,
    maxImportBytes: MASTER_CATALOG.enterprise.maxImportBytes,
    storageLabelFr: "1 To · fichier max 2 Go",
    storageLabelEn: "1 TB · 2 GB max file",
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

/** Localized commercial labels for Master document quotas (decimal byte counts). */
export function formatCommercialCapacity(bytes: number, locale: string): string {
  const [unit, divisor] = bytes >= TB ? (["terabyte", TB] as const) : bytes >= GB ? (["gigabyte", GB] as const) : (["megabyte", MB] as const);
  return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "short" }).format(bytes / divisor);
}
