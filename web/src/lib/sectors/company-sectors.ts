import taxonomy from "./company-sector-taxonomy.generated.json";

export type CompanySectorCode = string;

export interface CompanySubsectorDefinition {
  code: string;
  sector_code: string;
  labels: Record<string, string>;
}

export interface CompanySectorDefinition {
  code: CompanySectorCode;
  engine_sector: string;
  icon: string;
  category: string;
  recommended_modules: string[];
  labels: Record<string, string>;
  subsectors: CompanySubsectorDefinition[];
}

export type CompanySectorUiKey = keyof (typeof taxonomy.ui)["en"];

export const COMPANY_SECTORS: CompanySectorDefinition[] = taxonomy.sectors as CompanySectorDefinition[];
export const COMPANY_SECTOR_LOCALES: string[] = taxonomy.locales;
export const MAX_SECONDARY_SECTORS = 4;

const BY_CODE = new Map(COMPANY_SECTORS.map((sector) => [sector.code, sector]));
const UI = taxonomy.ui as Record<string, Record<CompanySectorUiKey, string>>;

function catalogLocale(locale: string | null | undefined): string {
  if (!locale) return "en";
  if (COMPANY_SECTOR_LOCALES.includes(locale)) return locale;
  const base = locale.split("-")[0];
  return COMPANY_SECTOR_LOCALES.includes(base) ? base : "en";
}

export function isCompanySectorCode(value: unknown): value is CompanySectorCode {
  return typeof value === "string" && BY_CODE.has(value);
}

export function getCompanySector(code: string | null | undefined): CompanySectorDefinition | undefined {
  return code ? BY_CODE.get(code) : undefined;
}

export function companySectorLabel(code: string | null | undefined, locale: string): string {
  const sector = getCompanySector(code);
  if (!sector) return code ?? "";
  return sector.labels[catalogLocale(locale)] ?? sector.labels.en;
}

export function isCompanySubsectorCode(value: unknown, sectorCode?: string | null): boolean {
  if (typeof value !== "string") return false;
  for (const sector of COMPANY_SECTORS) {
    if (sectorCode && sector.code !== sectorCode) continue;
    if (sector.subsectors.some((item) => item.code === value)) return true;
  }
  return false;
}

export function companySubsectorOptions(sectorCode: string | null | undefined, locale: string): { code: string; label: string }[] {
  const sector = getCompanySector(sectorCode);
  if (!sector) return [];
  const lang = catalogLocale(locale);
  return sector.subsectors.map((item) => ({
    code: item.code,
    label: item.labels[lang] ?? item.labels.en,
  }));
}

export function companySubsectorLabel(code: string | null | undefined, locale: string): string {
  if (!code) return "";
  for (const sector of COMPANY_SECTORS) {
    const item = sector.subsectors.find((entry) => entry.code === code);
    if (item) return item.labels[catalogLocale(locale)] ?? item.labels.en;
  }
  return code;
}

export function companySectorOptions(locale: string): { code: string; label: string; icon: string }[] {
  const lang = catalogLocale(locale);
  return COMPANY_SECTORS
    .map((sector) => ({ code: sector.code, label: sector.labels[lang] ?? sector.labels.en, icon: sector.icon }))
    .sort((a, b) => {
      if (a.code === "custom") return 1;
      if (b.code === "custom") return -1;
      return a.label.localeCompare(b.label, lang);
    });
}

export function companySectorCopy(locale: string): Record<CompanySectorUiKey, string> {
  return UI[catalogLocale(locale)] ?? UI.en;
}

/** Modules recommended for the declared sectors, limited to modules the plan can offer. */
export function recommendedModulesForSectors(
  codes: Array<string | null | undefined>,
  selectable?: Iterable<string>,
): string[] {
  const allowed = selectable ? new Set(selectable) : null;
  const result: string[] = [];
  for (const code of codes) {
    for (const module of getCompanySector(code)?.recommended_modules ?? []) {
      if ((!allowed || allowed.has(module)) && !result.includes(module)) result.push(module);
    }
  }
  return result;
}

/** Recommendations are a pre-selection only; the plan maximum is never exceeded. */
export function preselectRecommendedModules(recommended: string[], planLimit: number | null | undefined): string[] {
  return planLimit == null ? [...recommended] : recommended.slice(0, Math.max(0, planLimit));
}
