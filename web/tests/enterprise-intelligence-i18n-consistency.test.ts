import { readFileSync } from "fs";
import { resolve } from "path";
import { describe, expect, it } from "vitest";
import { eiFinishCopy, eiKpiLabel, EI_KPI_LABELS_EN } from "@/lib/enterprise-intelligence/finish-copy";
import { eiOwnCopy, eiSharedCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { resolveEiLocale } from "@/lib/enterprise-intelligence/copy";
import { LOCALES } from "@/lib/i18n/locales";
import { dataModeLabel } from "@/lib/i18n/global-v3-copy";
import { COMPANY_SECTORS, companySectorLabel } from "@/lib/sectors/company-sectors";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import type { LocaleCode } from "@/lib/i18n/types";

const ALL = LOCALES.map((locale) => locale.code as LocaleCode);

/** Unicode script a locale's own text must contain. Latin-script locales are checked against English instead. */
const SCRIPT: Partial<Record<string, RegExp>> = {
  ru: /\p{Script=Cyrillic}/u, uk: /\p{Script=Cyrillic}/u, mn: /\p{Script=Cyrillic}/u,
  el: /\p{Script=Greek}/u, ka: /\p{Script=Georgian}/u, hy: /\p{Script=Armenian}/u,
  ar: /\p{Script=Arabic}/u, fa: /\p{Script=Arabic}/u, ur: /\p{Script=Arabic}/u, he: /\p{Script=Hebrew}/u,
  am: /\p{Script=Ethiopic}/u, zh: /\p{Script=Han}/u, ja: /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u,
  ko: /\p{Script=Hangul}/u, hi: /\p{Script=Devanagari}/u, ne: /\p{Script=Devanagari}/u, bn: /\p{Script=Bengali}/u,
  ta: /\p{Script=Tamil}/u, pa: /\p{Script=Gurmukhi}/u, th: /\p{Script=Thai}/u, my: /\p{Script=Myanmar}/u, km: /\p{Script=Khmer}/u,
};

/** Strings with no translatable word (units, acronyms, symbols, brand names) may legitimately match English or lack native script. */
const NEUTRAL = /^[\p{N}\p{P}\p{S}\s]*$|^[A-Z0-9][A-Z0-9 &/+.-]{1,12}$|^Avenqo AI$/u;
const PLACEHOLDER = /\b(todo|tbd|lorem|ipsum|undefined|null|translate me|xxx)\b|\{\{|\}\}|\[object|\?\?|\uFFFD/i;

/** Words that are identical to English in the language itself (cognates and loanwords), reviewed one by one. */
const COGNATES: Record<string, string[]> = {
  fr: [], en: [],
  es: ["Contextual", "Total", "Región", "Sector", "Original", "Normal", "Digital", "Local"],
  pt: ["Contextual", "Total", "Normal", "Digital", "Local", "Original"],
  de: ["Name", "Total", "Status", "Digital", "Region", "Sektor", "Information", "Normal", "Original", "Konversion"],
  nl: ["Status", "Totaal", "Normaal", "Sector", "Regio", "Digitaal"],
  sv: ["Period", "Sektor", "Total", "Status", "Konvertering", "Region", "Original", "Normal"],
  it: ["Totale", "Normale", "Settore", "Regione", "Originale"],
  ro: ["Contextual", "Total", "Normal", "Sector", "Regiune"],
  pl: ["Sektor", "Status", "Region", "Normalny"],
  tr: ["Sektör", "Normal", "Orijinal", "Dijital", "Toplam"],
  cs: ["Sektor", "Status", "Region", "Normální"],
  af: ["Medium", "Sektor", "Status", "Totaal", "Normaal", "Streek", "Digitaal"],
  sw: ["Sekta", "Hali", "Jumla", "Kawaida"],
  ha: [], vi: [], id: ["Total", "Normal", "Status", "Sektor", "Regional", "Digital", "Original", "Prioritas"], ms: ["Normal", "Status", "Sektor", "Digital", "Total", "Original"], tl: ["Total", "Normal", "Status", "Sektor", "Digital", "Rehiyon"],
};

const isNeutral = (value: string) => NEUTRAL.test(value.trim());

function gather(locale: LocaleCode, kind: "own" | "finish" | "shared") {
  const source = kind === "own" ? eiOwnCopy(locale) : kind === "finish" ? eiFinishCopy(locale) : eiSharedCopy(locale);
  return Object.entries(source as Record<string, string>);
}

describe("Enterprise Intelligence i18n consistency (44 locales)", () => {
  it("covers exactly the 44 canonical locales", () => {
    expect(ALL).toHaveLength(44);
    expect(new Set(ALL).size).toBe(44);
  });

  for (const kind of ["own", "finish", "shared"] as const) {
    describe(`${kind} copy`, () => {
      const english = Object.fromEntries(gather("en", kind));
      for (const locale of ALL) {
        it(`${locale}: complete, placeholder-free, no silent English fallback`, () => {
          const entries = gather(locale, kind);
          expect(entries.map(([key]) => key).sort()).toEqual(Object.keys(english).sort());
          const base = resolveEiLocale(locale);
          const script = SCRIPT[base];
          const leaks: string[] = [];
          for (const [key, value] of entries) {
            expect(typeof value, `${locale}.${key}`).toBe("string");
            expect(value.trim().length, `${locale}.${key} is empty`).toBeGreaterThan(0);
            if (PLACEHOLDER.test(value)) leaks.push(`${locale}.${key}: placeholder or corrupted text "${value}"`);
            if (english[key].includes("{n}")) expect(value, `${locale}.${key} lost {n}`).toContain("{n}");
            if (base === "en" || base === "fr" || isNeutral(value)) continue;
            if (script) {
              if (!script.test(value)) leaks.push(`${locale}.${key}: "${value}" has no ${base} script`);
            } else if (value === english[key] && !(COGNATES[base] ?? []).includes(value)) {
              const stripBrand = (text: string) => text.replace(/ · .*/, "").replace(/My Business|Enterprise Intelligence/g, "").trim();
              if (stripBrand(value).length && !isNeutral(stripBrand(value)) && (COGNATES[base] ?? []).includes(stripBrand(value))) continue;
              leaks.push(`${locale}.${key}: "${value}" is identical to English`);
            }
          }
          expect(leaks, leaks.join("\n")).toEqual([]);
        });
      }
    });
  }

  it("reads the assistant credit message, refresh and sector labels from the shared catalogues without corruption", () => {
    const broken: string[] = [];
    for (const locale of ALL) {
      const credits = getApplicationCatalog(locale).assistant.creditsExhausted;
      const shared = eiSharedCopy(locale);
      for (const [key, value] of [["creditsExhausted", credits], ["refresh", shared.refresh], ["sector", shared.sector]] as const) {
        if (!value.trim() || PLACEHOLDER.test(value)) broken.push(`${locale} ${key}: ${value}`);
        const script = SCRIPT[resolveEiLocale(locale)];
        if (script && !script.test(value) && key !== "creditsExhausted") broken.push(`${locale} ${key}: ${value} (script)`);
        if (script && key === "creditsExhausted" && !script.test(value)) broken.push(`${locale} ${key}: ${value} (script)`);
      }
    }
    expect(broken, broken.join("\n")).toEqual([]);
  });

  it("translates the data-mode and sector labels for every locale", () => {
    const leaks: string[] = [];
    for (const locale of ALL) {
      const base = resolveEiLocale(locale);
      if (base === "en" || base === "fr") continue;
      const script = SCRIPT[base];
      for (const mode of ["global", "live", "history"] as const) {
        const value = dataModeLabel(locale, mode);
        if (script && !script.test(value)) leaks.push(`${locale} mode ${mode}: ${value}`);
        if (!script && value === dataModeLabel("en", mode)) leaks.push(`${locale} mode ${mode}: ${value}`);
      }
      for (const sector of COMPANY_SECTORS) {
        const value = companySectorLabel(sector.code, locale);
        expect(value.trim().length).toBeGreaterThan(0);
        if (script && !script.test(value) && !isNeutral(value)) leaks.push(`${locale} sector ${sector.code}: ${value}`);
        if (!script && value === companySectorLabel(sector.code, "en") && !(COGNATES[base] ?? []).includes(value)) leaks.push(`${locale} sector ${sector.code}: ${value} (English)`);
      }
    }
    expect(leaks, leaks.join("\n")).toEqual([]);
  });
});

describe("Sector KPI labels (the backend catalogue only ships fr and en)", () => {
  const catalogue = readFileSync(resolve(__dirname, "../../backend/app/services/industry_intelligence_catalog.py"), "utf8");
  const pairs = [...catalogue.matchAll(/"label_fr":\s*"([^"]+)",\s*"label_en":\s*"([^"]+)",\s*"unit"/g)].map((match) => ({ label_fr: match[1], label_en: match[2] }));

  it("finds the backend catalogue labels and covers every one of them", () => {
    expect(pairs.length).toBeGreaterThan(30);
    const known = new Set(EI_KPI_LABELS_EN);
    const missing = [...new Set(pairs.map((pair) => pair.label_en))].filter((label) => !known.has(label));
    expect(missing, `labels missing from the frontend table: ${missing.join(", ")}`).toEqual([]);
  });

  it("resolves a translated label in every locale, never the English fallback", () => {
    const leaks: string[] = [];
    for (const locale of ALL) {
      const base = resolveEiLocale(locale);
      const script = SCRIPT[base];
      for (const pair of pairs) {
        const label = eiKpiLabel(pair, locale);
        expect(label.trim().length).toBeGreaterThan(0);
        if (base === "fr") expect(label).toBe(pair.label_fr);
        else if (base === "en") expect(label).toBe(pair.label_en);
        else if (script) {
          if (!script.test(label) && !isNeutral(label)) leaks.push(`${locale}: ${pair.label_en} -> ${label}`);
        } else if (label === pair.label_en && !isNeutral(label) && !(COGNATES[base] ?? []).includes(label)) {
          leaks.push(`${locale}: ${pair.label_en} -> ${label}`);
        }
      }
    }
    expect(leaks.slice(0, 60), `${leaks.length} English leaks:\n${leaks.slice(0, 60).join("\n")}`).toEqual([]);
  });

  it("keeps the server text for a custom KPI that is not in the catalogue", () => {
    expect(eiKpiLabel({ label_fr: "Mon indicateur", label_en: "My custom metric" }, "de")).toBe("My custom metric");
  });
});
