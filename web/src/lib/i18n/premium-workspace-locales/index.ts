import { PREMIUM_SOURCE, type PremiumKey } from "../premium-workspace-source";

function fromSource(lang: "fr" | "en"): Record<PremiumKey, string> {
  return Object.fromEntries((Object.keys(PREMIUM_SOURCE) as PremiumKey[]).map((key) => [key, PREMIUM_SOURCE[key][lang]])) as Record<PremiumKey, string>;
}

const fr = fromSource("fr");
const en = fromSource("en");

/** Locale code -> full catalog. fr-FR and en-GB reuse their language catalog; every other locale has its own file. */
export const PREMIUM_LOCALES: Record<string, Record<PremiumKey, string>> = {
  fr, "fr-FR": fr, en, "en-GB": en,
  //LOCALES
};
