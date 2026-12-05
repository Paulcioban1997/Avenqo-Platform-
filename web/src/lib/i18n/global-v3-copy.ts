import { APPLICATION_CATALOGS } from "./generated-app-catalogs";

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
  if (locale.startsWith("fr")) return french;
  if (locale.startsWith("en")) return english;
  const normalizedLocale = locale in APPLICATION_CATALOGS ? locale : locale.split("-")[0];
  const catalog = APPLICATION_CATALOGS[
    normalizedLocale as keyof typeof APPLICATION_CATALOGS
  ];
  const explicit = catalog?.globalV3 as Record<string, string> | undefined;
  return explicit?.[english] ?? getTranslationMap(locale).get(english) ?? english;
}
