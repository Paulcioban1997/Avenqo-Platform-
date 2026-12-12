import type { LocaleCode } from "@/lib/i18n/types";
import { resolveEiLocale } from "./copy";
import { EI_SHARED_FALLBACK_ASIA } from "./shared-fallback-asia";
import { EI_SHARED_FALLBACK_EUROPE } from "./shared-fallback-europe";
import { EI_SHARED_FALLBACK_MEA } from "./shared-fallback-mea";

export const EI_SHARED_FALLBACK_KEYS = [
  "forecasts",
  "anomalies",
  "forecastUnavailable",
  "forecastNeedHistory",
  "forecastMethodModel",
  "forecastMethodHistorical",
  "recommendationsUnavailable",
  "recommendationsNeedOrders",
  "recommendationsEmpty",
  "evidence",
  "businessImpact",
  "priority",
  "severityCritical",
  "severityHigh",
  "severityMedium",
  "severityLow",
] as const;

export type EiSharedFallbackKey = (typeof EI_SHARED_FALLBACK_KEYS)[number];

const TABLE: Partial<Record<LocaleCode, readonly string[]>> = {
  ...EI_SHARED_FALLBACK_EUROPE,
  ...EI_SHARED_FALLBACK_MEA,
  ...EI_SHARED_FALLBACK_ASIA,
};

export function sharedFallbackLocales(): LocaleCode[] {
  return Object.keys(TABLE) as LocaleCode[];
}

/**
 * The shared application catalog leaves some strings in English for non-French locales.
 * Wherever a value is still identical to its English source, use the module's own translation instead.
 */
export function applySharedFallback<T extends Record<string, string>>(locale: LocaleCode, shared: T, english: Record<string, string>): T {
  const base = resolveEiLocale(locale);
  const row = TABLE[base];
  if (!row || base === "en") return shared;
  const next: Record<string, string> = { ...shared };
  EI_SHARED_FALLBACK_KEYS.forEach((key, index) => {
    if (next[key] === english[key] && row[index]) next[key] = row[index];
  });
  return next as T;
}
