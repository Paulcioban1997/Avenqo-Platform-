import { countryOptions } from "../worldwide-location";
import type { RegionCode } from "./types";

// Geographic presentation only: this does not change legal domicile, payment
// eligibility, tax policy, or price. Remote southern territories are grouped
// with Antarctica for navigation (not as a claim about sovereignty).
const continents = {
  "americas": "AG AI AR AW BB BL BM BO BQ BR BS BZ CA CL CO CR CU CW DM DO EC FK GD GF GL GP GT GY HN HT JM KN KY LC MF MQ MS MX NI PA PE PM PR PY SR SV SX TC TT US UY VC VE VG VI",
  "europe": "AD AL AT AX BA BE BG BY CH CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA",
  "africa": "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW IO KE KM LR LS LY MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA ZM ZW",
  "asia": "AE AF AM AZ BD BH BN BT CN CY GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE",
  "oceania": "AS AU CC CK CX FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS",
  "antarctica": "AQ BV GS HM TF"
} as const;
type Continent = keyof typeof continents;
const continentForCountry = new Map<string, Continent>(
  (Object.keys(continents) as Continent[]).flatMap(key =>
    continents[key].split(" ").map(code => [code, key] as const)),
);
const copy = {
  "fr": [
    "Pays / devise",
    "Amériques",
    "Europe",
    "Afrique",
    "Asie",
    "Océanie",
    "Antarctique",
    "Moyen-Orient et Afrique",
    "Asie-Pacifique"
  ],
  "en": [
    "Country / currency",
    "Americas",
    "Europe",
    "Africa",
    "Asia",
    "Oceania",
    "Antarctica",
    "Middle East & Africa",
    "Asia-Pacific"
  ],
  "es": [
    "País / moneda",
    "Américas",
    "Europa",
    "África",
    "Asia",
    "Oceanía",
    "Antártida",
    "Oriente Medio y África",
    "Asia-Pacífico"
  ],
  "pt": [
    "País / moeda",
    "Américas",
    "Europa",
    "África",
    "Ásia",
    "Oceania",
    "Antártida",
    "Oriente Médio e África",
    "Ásia-Pacífico"
  ],
  "ro": [
    "Țară / monedă",
    "Americi",
    "Europa",
    "Africa",
    "Asia",
    "Oceania",
    "Antarctica",
    "Orientul Mijlociu și Africa",
    "Asia-Pacific"
  ],
  "de": [
    "Land / Währung",
    "Amerika",
    "Europa",
    "Afrika",
    "Asien",
    "Ozeanien",
    "Antarktika",
    "Nahost und Afrika",
    "Asien-Pazifik"
  ],
  "it": [
    "Paese / valuta",
    "Americhe",
    "Europa",
    "Africa",
    "Asia",
    "Oceania",
    "Antartide",
    "Medio Oriente e Africa",
    "Asia-Pacifico"
  ],
  "nl": [
    "Land / valuta",
    "Amerika",
    "Europa",
    "Afrika",
    "Azië",
    "Oceanië",
    "Antarctica",
    "Midden-Oosten en Afrika",
    "Azië-Pacific"
  ],
  "pl": [
    "Kraj / waluta",
    "Ameryka",
    "Europa",
    "Afryka",
    "Azja",
    "Oceania",
    "Antarktyda",
    "Bliski Wschód i Afryka",
    "Azja i Pacyfik"
  ],
  "ru": [
    "Страна / валюта",
    "Америка",
    "Европа",
    "Африка",
    "Азия",
    "Океания",
    "Антарктида",
    "Ближний Восток и Африка",
    "Азиатско-Тихоокеанский регион"
  ],
  "uk": [
    "Країна / валюта",
    "Америка",
    "Європа",
    "Африка",
    "Азія",
    "Океанія",
    "Антарктида",
    "Близький Схід і Африка",
    "Азійсько-Тихоокеанський регіон"
  ],
  "el": [
    "Χώρα / νόμισμα",
    "Αμερική",
    "Ευρώπη",
    "Αφρική",
    "Ασία",
    "Ωκεανία",
    "Ανταρκτική",
    "Μέση Ανατολή και Αφρική",
    "Ασία-Ειρηνικός"
  ],
  "sv": [
    "Land / valuta",
    "Amerika",
    "Europa",
    "Afrika",
    "Asien",
    "Oceanien",
    "Antarktis",
    "Mellanöstern och Afrika",
    "Asien-Stillahavsområdet"
  ],
  "tr": [
    "Ülke / para birimi",
    "Amerika",
    "Avrupa",
    "Afrika",
    "Asya",
    "Okyanusya",
    "Antarktika",
    "Orta Doğu ve Afrika",
    "Asya-Pasifik"
  ],
  "cs": [
    "Země / měna",
    "Amerika",
    "Evropa",
    "Afrika",
    "Asie",
    "Oceánie",
    "Antarktida",
    "Blízký východ a Afrika",
    "Asie a Tichomoří"
  ],
  "ka": [
    "ქვეყანა / ვალუტა",
    "ამერიკა",
    "ევროპა",
    "აფრიკა",
    "აზია",
    "ოკეანეთი",
    "ანტარქტიდა",
    "ახლო აღმოსავლეთი და აფრიკა",
    "აზია-წყნარი ოკეანის რეგიონი"
  ],
  "hy": [
    "Երկիր / արժույթ",
    "Ամերիկա",
    "Եվրոպա",
    "Աֆրիկա",
    "Ասիա",
    "Օվկիանիա",
    "Անտարկտիդա",
    "Մերձավոր Արևելք և Աֆրիկա",
    "Ասիա-Խաղաղօվկիանոսյան տարածաշրջան"
  ],
  "ar": [
    "الدولة / العملة",
    "الأمريكتان",
    "أوروبا",
    "أفريقيا",
    "آسيا",
    "أوقيانوسيا",
    "أنتاركتيكا",
    "الشرق الأوسط وأفريقيا",
    "آسيا والمحيط الهادئ"
  ],
  "he": [
    "מדינה / מטבע",
    "אמריקה",
    "אירופה",
    "אפריקה",
    "אסיה",
    "אוקיאניה",
    "אנטארקטיקה",
    "המזרח התיכון ואפריקה",
    "אסיה והאוקיינוס השקט"
  ],
  "fa": [
    "کشور / ارز",
    "آمریکا",
    "اروپا",
    "آفریقا",
    "آسیا",
    "اقیانوسیه",
    "جنوبگان",
    "خاورمیانه و آفریقا",
    "آسیا و اقیانوسیه"
  ],
  "sw": [
    "Nchi / sarafu",
    "Amerika",
    "Ulaya",
    "Afrika",
    "Asia",
    "Oceania",
    "Antaktiki",
    "Mashariki ya Kati na Afrika",
    "Asia-Pasifiki"
  ],
  "am": [
    "አገር / ምንዛሬ",
    "አሜሪካ",
    "አውሮፓ",
    "አፍሪካ",
    "እስያ",
    "ኦሽንያ",
    "አንታርክቲካ",
    "መካከለኛው ምስራቅ እና አፍሪካ",
    "እስያ-ፓስፊክ"
  ],
  "af": [
    "Land / geldeenheid",
    "Amerikas",
    "Europa",
    "Afrika",
    "Asië",
    "Oseanië",
    "Antarktika",
    "Midde-Ooste en Afrika",
    "Asië-Stille Oseaan"
  ],
  "ha": [
    "Ƙasa / kuɗi",
    "Amurka",
    "Turai",
    "Afirka",
    "Asiya",
    "Osheniya",
    "Antatika",
    "Gabas ta Tsakiya da Afirka",
    "Asiya da Pasifik"
  ],
  "zh": [
    "国家或地区 / 货币",
    "美洲",
    "欧洲",
    "非洲",
    "亚洲",
    "大洋洲",
    "南极洲",
    "中东和非洲",
    "亚太地区"
  ],
  "ja": [
    "国・地域 / 通貨",
    "アメリカ大陸",
    "ヨーロッパ",
    "アフリカ",
    "アジア",
    "オセアニア",
    "南極",
    "中東・アフリカ",
    "アジア太平洋"
  ],
  "ko": [
    "국가·지역 / 통화",
    "아메리카",
    "유럽",
    "아프리카",
    "아시아",
    "오세아니아",
    "남극",
    "중동 및 아프리카",
    "아시아 태평양"
  ],
  "hi": [
    "देश / मुद्रा",
    "अमेरिका",
    "यूरोप",
    "अफ़्रीका",
    "एशिया",
    "ओशिनिया",
    "अंटार्कटिका",
    "मध्य पूर्व और अफ़्रीका",
    "एशिया-प्रशांत"
  ],
  "bn": [
    "দেশ / মুদ্রা",
    "আমেরিকা",
    "ইউরোপ",
    "আফ্রিকা",
    "এশিয়া",
    "ওশেনিয়া",
    "অ্যান্টার্কটিকা",
    "মধ্যপ্রাচ্য ও আফ্রিকা",
    "এশিয়া-প্রশান্ত মহাসাগরীয় অঞ্চল"
  ],
  "ur": [
    "ملک / کرنسی",
    "امریکہ",
    "یورپ",
    "افریقہ",
    "ایشیا",
    "اوشیانا",
    "انٹارکٹیکا",
    "مشرق وسطیٰ اور افریقہ",
    "ایشیا بحرالکاہل"
  ],
  "ta": [
    "நாடு / நாணயம்",
    "அமெரிக்கா",
    "ஐரோப்பா",
    "ஆப்பிரிக்கா",
    "ஆசியா",
    "ஓசியானியா",
    "அண்டார்டிகா",
    "மத்திய கிழக்கு மற்றும் ஆப்பிரிக்கா",
    "ஆசியா-பசிபிக்"
  ],
  "pa": [
    "ਦੇਸ਼ / ਮੁਦਰਾ",
    "ਅਮਰੀਕਾ",
    "ਯੂਰਪ",
    "ਅਫ਼ਰੀਕਾ",
    "ਏਸ਼ੀਆ",
    "ਓਸ਼ੇਨੀਆ",
    "ਅੰਟਾਰਕਟਿਕਾ",
    "ਮੱਧ ਪੂਰਬ ਅਤੇ ਅਫ਼ਰੀਕਾ",
    "ਏਸ਼ੀਆ-ਪ੍ਰਸ਼ਾਂਤ"
  ],
  "ne": [
    "देश / मुद्रा",
    "अमेरिका",
    "युरोप",
    "अफ्रिका",
    "एसिया",
    "ओसिनिया",
    "अन्टार्कटिका",
    "मध्यपूर्व र अफ्रिका",
    "एसिया-प्रशान्त"
  ],
  "vi": [
    "Quốc gia / tiền tệ",
    "Châu Mỹ",
    "Châu Âu",
    "Châu Phi",
    "Châu Á",
    "Châu Đại Dương",
    "Châu Nam Cực",
    "Trung Đông và Châu Phi",
    "Châu Á-Thái Bình Dương"
  ],
  "th": [
    "ประเทศ / สกุลเงิน",
    "อเมริกา",
    "ยุโรป",
    "แอฟริกา",
    "เอเชีย",
    "โอเชียเนีย",
    "แอนตาร์กติกา",
    "ตะวันออกกลางและแอฟริกา",
    "เอเชียแปซิฟิก"
  ],
  "id": [
    "Negara / mata uang",
    "Amerika",
    "Eropa",
    "Afrika",
    "Asia",
    "Oseania",
    "Antarktika",
    "Timur Tengah dan Afrika",
    "Asia-Pasifik"
  ],
  "ms": [
    "Negara / mata wang",
    "Amerika",
    "Eropah",
    "Afrika",
    "Asia",
    "Oceania",
    "Antartika",
    "Timur Tengah dan Afrika",
    "Asia-Pasifik"
  ],
  "tl": [
    "Bansa / salapi",
    "Amerika",
    "Europa",
    "Aprika",
    "Asya",
    "Oseaniya",
    "Antartika",
    "Gitnang Silangan at Aprika",
    "Asya-Pasipiko"
  ],
  "my": [
    "နိုင်ငံ / ငွေကြေး",
    "အမေရိက",
    "ဥရောပ",
    "အာဖရိက",
    "အာရှ",
    "အိုရှန်းနီးယား",
    "အန္တာတိက",
    "အရှေ့အလယ်ပိုင်းနှင့် အာဖရိက",
    "အာရှပစိဖိတ်"
  ],
  "km": [
    "ប្រទេស / រូបិយប័ណ្ណ",
    "អាមេរិក",
    "អឺរ៉ុប",
    "អាហ្វ្រិក",
    "អាស៊ី",
    "អូសេអានី",
    "អង់តាក់ទិក",
    "មជ្ឈិមបូព៌ា និងអាហ្វ្រិក",
    "អាស៊ីប៉ាស៊ីហ្វិក"
  ],
  "mn": [
    "Улс / валют",
    "Америк",
    "Европ",
    "Африк",
    "Ази",
    "Номхон далайн орнууд",
    "Антарктид",
    "Ойрх Дорнод ба Африк",
    "Ази-Номхон далай"
  ]
} as const;

function labels(locale: string) {
  const language = locale.toLowerCase().split("-")[0] as keyof typeof copy;
  return copy[language] ?? copy.en;
}

export function countryCurrencyLabel(locale: string): string {
  return labels(locale)[0];
}

export function regionMenuLabel(region: RegionCode, locale: string): string {
  const index: Record<RegionCode, number> = {
    americas: 1, europe: 2, "middle-east-africa": 7, "asia-pacific": 8,
  };
  return labels(locale)[index[region]];
}

export function groupedCountryOptions(locale: string) {
  const ordered = Object.keys(continents) as Continent[];
  const choices = countryOptions(locale, "");
  // Every ISO territory has exactly one geographic group. Do not silently drop
  // a future country that has no mapping: keep it selectable in a labelled list.
  return [
    ...ordered.map((continent, index) => ({
      key: continent,
      label: labels(locale)[index + 1],
      options: choices.filter(option => continentForCountry.get(option.code) === continent),
    })),
    {
      key: "other",
      label: countryCurrencyLabel(locale),
      options: choices.filter(option => !continentForCountry.has(option.code)),
    },
  ].filter(group => group.options.length > 0);
}
