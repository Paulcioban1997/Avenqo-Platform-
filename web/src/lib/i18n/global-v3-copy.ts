import { APPLICATION_CATALOGS } from "./generated-app-catalogs";
import { GLOBAL_V3_TRANSLATIONS } from "./global-v3-translations.generated";
import { COMMERCIAL_EVENT_TRANSLATIONS } from "./commercial-event-translations";

type CatalogNode = string | CatalogNode[] | { [key: string]: CatalogNode };

const translationMaps = new Map<string, Map<string, string>>();

function collectTranslations(
  english: CatalogNode,
  localized: CatalogNode,
  translations: Map<string, string>,
) {
  if (typeof english === "string" && typeof localized === "string") {
    if (english.trim() && localized.trim()) translations.set(english, localized);
    return;
  }
  if (Array.isArray(english) && Array.isArray(localized)) {
    english.forEach((value, index) => {
      if (localized[index] !== undefined) collectTranslations(value, localized[index], translations);
    });
    return;
  }
  if (
    english
    && localized
    && typeof english === "object"
    && typeof localized === "object"
    && !Array.isArray(english)
    && !Array.isArray(localized)
  ) {
    for (const [key, value] of Object.entries(english)) {
      if (localized[key] !== undefined) collectTranslations(value, localized[key], translations);
    }
  }
}

function getTranslationMap(locale: string) {
  const normalizedLocale = locale in APPLICATION_CATALOGS ? locale : locale.split("-")[0];
  const cached = translationMaps.get(normalizedLocale);
  if (cached) return cached;

  const translations = new Map<string, string>();
  const english = APPLICATION_CATALOGS.en as CatalogNode;
  const localized = APPLICATION_CATALOGS[
    normalizedLocale as keyof typeof APPLICATION_CATALOGS
  ] as CatalogNode | undefined;
  if (localized) collectTranslations(english, localized, translations);
  translationMaps.set(normalizedLocale, translations);
  return translations;
}

export function globalV3Text(locale: string, french: string, english: string) {
  if (locale === "fr" || locale.startsWith("fr-")) return french;
  if (locale === "en" || locale.startsWith("en-")) return english;
  const normalizedLocale = locale in APPLICATION_CATALOGS ? locale : locale.split("-")[0];
  const catalog = APPLICATION_CATALOGS[
    normalizedLocale as keyof typeof APPLICATION_CATALOGS
  ];
  const explicit = catalog?.globalV3 as Record<string, string> | undefined;
  const baseLocale = locale.split("-")[0];
  const generated = GLOBAL_V3_TRANSLATIONS[locale];
  const baseGenerated = GLOBAL_V3_TRANSLATIONS[baseLocale];
  const commercialEvent = COMMERCIAL_EVENT_TRANSLATIONS[locale] ?? COMMERCIAL_EVENT_TRANSLATIONS[baseLocale];
  return commercialEvent?.[english] ?? explicit?.[english] ?? getTranslationMap(locale).get(english) ?? generated?.[english] ?? baseGenerated?.[english] ?? english;
}

/** Visible names for the three data modes. Technical ids stay global, live, and history. */
export type DataModeName = "global" | "live" | "history";

const DATA_MODE_COPY: Record<DataModeName, readonly [string, string]> = {
  global: ["Données globales", "Global Data"],
  live: ["Données en temps réel", "Real-Time Data"],
  history: ["Données historiques", "Historical Data"],
};

export function dataModeLabel(locale: string, mode: DataModeName): string {
  const [french, english] = DATA_MODE_COPY[mode];
  return globalV3Text(locale, french, english);
}

/** Official transversal space names. Technical routes stay unchanged. */
export type OfficialSpaceName = "enterprise" | "predictive" | "comparative";

const OFFICIAL_SPACE_COPY: Record<OfficialSpaceName, readonly [string, string]> = {
  enterprise: ["Mon activité", "My Business"],
  predictive: ["Analyses prédictives", "Predictive Analytics"],
  comparative: ["Analyses comparatives", "Comparative Analytics"],
};

export function officialSpaceLabel(locale: string, space: OfficialSpaceName): string {
  const [french, english] = OFFICIAL_SPACE_COPY[space];
  return globalV3Text(locale, french, english);
}
