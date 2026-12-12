import type { LocaleCode } from "@/lib/i18n/types";
import { resolveEiLocale } from "./copy";
import { EI_FINISH_DATA } from "./finish-data";

/** Additional Enterprise Intelligence strings (breakdowns, conversion, benchmark card). Order matches the data tuples. */
export const EI_FINISH_KEYS = [
  "regionsTitle",
  "categoriesTitle",
  "breakdownEmpty",
  "breakdownScope",
  "conversionTitle",
  "conversionRepeat",
  "conversionSessions",
  "benchmarkTitle",
  "benchmarkSelfCompare",
  "ordersCount",
  "revenueLabel",
  "ordersLabel",
  "conversionEmpty",
] as const;

export type EiFinishKey = (typeof EI_FINISH_KEYS)[number];
export type EiFinishCopy = Record<EiFinishKey, string>;

export function eiFinishCopy(locale: LocaleCode): EiFinishCopy {
  const tuple = EI_FINISH_DATA[resolveEiLocale(locale)]?.copy ?? EI_FINISH_DATA.en.copy;
  const out = {} as EiFinishCopy;
  EI_FINISH_KEYS.forEach((key, index) => {
    out[key] = tuple[index] ?? EI_FINISH_DATA.en.copy[index];
  });
  return out;
}

/**
 * Sector KPI labels. The backend catalogue (`industry_intelligence_catalog.py`) only ships `label_fr` / `label_en`;
 * every other language is resolved here from the stable English label. A label that is not in the catalogue
 * (for example a custom KPI created by a tenant) keeps the text the server sent.
 */
export const EI_KPI_LABELS_EN: readonly string[] = EI_FINISH_DATA.en.kpi;

const KPI_INDEX = new Map(EI_KPI_LABELS_EN.map((label, index) => [label, index] as const));

export function eiKpiLabel(kpi: { label_fr: string; label_en: string }, locale: LocaleCode | string): string {
  const base = resolveEiLocale(locale as LocaleCode);
  if (base === "fr") return kpi.label_fr;
  if (base === "en") return kpi.label_en;
  const index = KPI_INDEX.get(kpi.label_en);
  const translated = index === undefined ? undefined : EI_FINISH_DATA[base]?.kpi[index];
  return translated || kpi.label_en;
}
