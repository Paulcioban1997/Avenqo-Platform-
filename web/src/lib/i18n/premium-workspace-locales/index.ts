import l_af from "./af";
import l_am from "./am";
import l_ar_EG from "./ar-EG";
import l_ar from "./ar";
import l_bn from "./bn";
import l_cs from "./cs";
import l_de from "./de";
import l_el from "./el";
import l_es from "./es";
import l_fa from "./fa";
import l_ha from "./ha";
import l_he from "./he";
import l_hi from "./hi";
import l_hy from "./hy";
import l_id from "./id";
import l_it from "./it";
import l_ja from "./ja";
import l_ka from "./ka";
import l_km from "./km";
import l_ko from "./ko";
import l_mn from "./mn";
import l_ms from "./ms";
import l_my from "./my";
import l_ne from "./ne";
import l_nl from "./nl";
import l_pa from "./pa";
import l_pl from "./pl";
import l_pt from "./pt";
import l_ro from "./ro";
import l_ru from "./ru";
import l_sv from "./sv";
import l_sw from "./sw";
import l_ta from "./ta";
import l_th from "./th";
import l_tl from "./tl";
import l_tr from "./tr";
import l_uk from "./uk";
import l_ur from "./ur";
import l_vi from "./vi";
import l_zh from "./zh";
import { PREMIUM_SOURCE, type PremiumKey } from "../premium-workspace-source";

function fromSource(lang: "fr" | "en"): Record<PremiumKey, string> {
  return Object.fromEntries((Object.keys(PREMIUM_SOURCE) as PremiumKey[]).map((key) => [key, PREMIUM_SOURCE[key][lang]])) as Record<PremiumKey, string>;
}

const fr = fromSource("fr");
const en = fromSource("en");

/** Locale code -> full catalog. fr-FR and en-GB reuse their language catalog; every other locale has its own file. */
export const PREMIUM_LOCALES: Record<string, Record<PremiumKey, string>> = {
  fr, "fr-FR": fr, en, "en-GB": en,
  "af": l_af,
  "am": l_am,
  "ar-EG": l_ar_EG,
  "ar": l_ar,
  "bn": l_bn,
  "cs": l_cs,
  "de": l_de,
  "el": l_el,
  "es": l_es,
  "fa": l_fa,
  "ha": l_ha,
  "he": l_he,
  "hi": l_hi,
  "hy": l_hy,
  "id": l_id,
  "it": l_it,
  "ja": l_ja,
  "ka": l_ka,
  "km": l_km,
  "ko": l_ko,
  "mn": l_mn,
  "ms": l_ms,
  "my": l_my,
  "ne": l_ne,
  "nl": l_nl,
  "pa": l_pa,
  "pl": l_pl,
  "pt": l_pt,
  "ro": l_ro,
  "ru": l_ru,
  "sv": l_sv,
  "sw": l_sw,
  "ta": l_ta,
  "th": l_th,
  "tl": l_tl,
  "tr": l_tr,
  "uk": l_uk,
  "ur": l_ur,
  "vi": l_vi,
  "zh": l_zh,
};
