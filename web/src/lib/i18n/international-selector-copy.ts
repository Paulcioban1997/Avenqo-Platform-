/** Localized international selector UI. Regional variants share base-language strings. */
type SelectorCopy = readonly [string, string, string, string, string, string];

const copy = {
  fr: ["Pays", "Langues", "Rechercher pays, code ou devise…", "Rechercher une langue…", "Aucun pays trouvé.", "Aucune langue trouvée."],
  en: ["Countries", "Languages", "Search country, code or currency…", "Search a language…", "No country found.", "No language found."],
  es: ["Países y territorios", "Idiomas", "Buscar país, código o moneda…", "Buscar un idioma…", "No se encontró ningún país.", "No se encontró ningún idioma."],
  pt: ["Países e territórios", "Idiomas", "Buscar país, código ou moeda…", "Buscar um idioma…", "Nenhum país encontrado.", "Nenhum idioma encontrado."],
  ro: ["Țări și teritorii", "Limbi", "Caută țară, cod sau monedă…", "Caută o limbă…", "Nu s-a găsit nicio țară.", "Nu s-a găsit nicio limbă."],
  de: ["Länder und Gebiete", "Sprachen", "Land, Code oder Währung suchen…", "Sprache suchen…", "Kein Land gefunden.", "Keine Sprache gefunden."],
  it: ["Paesi e territori", "Lingue", "Cerca paese, codice o valuta…", "Cerca una lingua…", "Nessun paese trovato.", "Nessuna lingua trovata."],
  nl: ["Landen en gebieden", "Talen", "Zoek land, code of valuta…", "Zoek een taal…", "Geen land gevonden.", "Geen taal gevonden."],
  pl: ["Kraje i terytoria", "Języki", "Szukaj kraju, kodu lub waluty…", "Szukaj języka…", "Nie znaleziono kraju.", "Nie znaleziono języka."],
  ru: ["Страны и территории", "Языки", "Поиск страны, кода или валюты…", "Поиск языка…", "Страна не найдена.", "Язык не найден."],
  uk: ["Країни й території", "Мови", "Пошук країни, коду або валюти…", "Пошук мови…", "Країну не знайдено.", "Мову не знайдено."],
  el: ["Χώρες και εδάφη", "Γλώσσες", "Αναζήτηση χώρας, κωδικού ή νομίσματος…", "Αναζήτηση γλώσσας…", "Δεν βρέθηκε χώρα.", "Δεν βρέθηκε γλώσσα."],
  sv: ["Länder och territorier", "Språk", "Sök land, kod eller valuta…", "Sök ett språk…", "Inget land hittades.", "Inget språk hittades."],
  tr: ["Ülkeler ve bölgeler", "Diller", "Ülke, kod veya para birimi ara…", "Dil ara…", "Ülke bulunamadı.", "Dil bulunamadı."],
  cs: ["Země a území", "Jazyky", "Hledat zemi, kód nebo měnu…", "Hledat jazyk…", "Země nenalezena.", "Jazyk nenalezen."],
  ka: ["ქვეყნები და ტერიტორიები", "ენები", "მოძებნეთ ქვეყანა, კოდი ან ვალუტა…", "მოძებნეთ ენა…", "ქვეყანა ვერ მოიძებნა.", "ენა ვერ მოიძებნა."],
  hy: ["Երկրներ և տարածքներ", "Լեզուներ", "Որոնել երկիր, կոդ կամ արժույթ…", "Որոնել լեզու…", "Երկիր չի գտնվել։", "Լեզու չի գտնվել։"],
  ar: ["الدول والأقاليم", "اللغات", "ابحث عن دولة أو رمز أو عملة…", "ابحث عن لغة…", "لم يتم العثور على دولة.", "لم يتم العثور على لغة."],
  he: ["מדינות וטריטוריות", "שפות", "חיפוש מדינה, קוד או מטבע…", "חיפוש שפה…", "לא נמצאה מדינה.", "לא נמצאה שפה."],
  fa: ["کشورها و قلمروها", "زبان‌ها", "جستجوی کشور، کد یا ارز…", "جستجوی زبان…", "کشوری یافت نشد.", "زبانی یافت نشد."],
  sw: ["Nchi na maeneo", "Lugha", "Tafuta nchi, msimbo au sarafu…", "Tafuta lugha…", "Hakuna nchi iliyopatikana.", "Hakuna lugha iliyopatikana."],
  am: ["አገራት እና ግዛቶች", "ቋንቋዎች", "አገር፣ ኮድ ወይም ምንዛሬ ይፈልጉ…", "ቋንቋ ይፈልጉ…", "አገር አልተገኘም።", "ቋንቋ አልተገኘም።"],
  af: ["Lande en gebiede", "Tale", "Soek land, kode of geldeenheid…", "Soek 'n taal…", "Geen land gevind nie.", "Geen taal gevind nie."],
  ha: ["Ƙasashe da yankuna", "Harsuna", "Nemo ƙasa, lamba ko kuɗi…", "Nemo harshe…", "Ba a sami ƙasa ba.", "Ba a sami harshe ba."],
  zh: ["国家和地区", "语言", "搜索国家、代码或货币…", "搜索语言…", "未找到国家或地区。", "未找到语言。"],
  ja: ["国・地域", "言語", "国、コード、通貨を検索…", "言語を検索…", "国・地域が見つかりません。", "言語が見つかりません。"],
  ko: ["국가 및 지역", "언어", "국가, 코드 또는 통화 검색…", "언어 검색…", "국가를 찾을 수 없습니다.", "언어를 찾을 수 없습니다."],
  hi: ["देश और क्षेत्र", "भाषाएँ", "देश, कोड या मुद्रा खोजें…", "भाषा खोजें…", "कोई देश नहीं मिला।", "कोई भाषा नहीं मिली।"],
  bn: ["দেশ ও অঞ্চল", "ভাষা", "দেশ, কোড বা মুদ্রা খুঁজুন…", "ভাষা খুঁজুন…", "কোনো দেশ পাওয়া যায়নি।", "কোনো ভাষা পাওয়া যায়নি।"],
  ur: ["ممالک اور علاقے", "زبانیں", "ملک، کوڈ یا کرنسی تلاش کریں…", "زبان تلاش کریں…", "کوئی ملک نہیں ملا۔", "کوئی زبان نہیں ملی۔"],
  ta: ["நாடுகள் மற்றும் பிரதேசங்கள்", "மொழிகள்", "நாடு, குறியீடு அல்லது நாணயத்தைத் தேடுங்கள்…", "மொழியைத் தேடுங்கள்…", "நாடு கிடைக்கவில்லை.", "மொழி கிடைக்கவில்லை."],
  pa: ["ਦੇਸ਼ ਅਤੇ ਖੇਤਰ", "ਭਾਸ਼ਾਵਾਂ", "ਦੇਸ਼, ਕੋਡ ਜਾਂ ਮੁਦਰਾ ਖੋਜੋ…", "ਭਾਸ਼ਾ ਖੋਜੋ…", "ਕੋਈ ਦੇਸ਼ ਨਹੀਂ ਮਿਲਿਆ।", "ਕੋਈ ਭਾਸ਼ਾ ਨਹੀਂ ਮਿਲੀ।"],
  ne: ["देश र क्षेत्रहरू", "भाषाहरू", "देश, कोड वा मुद्रा खोज्नुहोस्…", "भाषा खोज्नुहोस्…", "देश फेला परेन।", "भाषा फेला परेन।"],
  vi: ["Quốc gia và vùng lãnh thổ", "Ngôn ngữ", "Tìm quốc gia, mã hoặc tiền tệ…", "Tìm ngôn ngữ…", "Không tìm thấy quốc gia.", "Không tìm thấy ngôn ngữ."],
  th: ["ประเทศและดินแดน", "ภาษา", "ค้นหาประเทศ รหัส หรือสกุลเงิน…", "ค้นหาภาษา…", "ไม่พบประเทศ", "ไม่พบภาษา"],
  id: ["Negara dan wilayah", "Bahasa", "Cari negara, kode, atau mata uang…", "Cari bahasa…", "Negara tidak ditemukan.", "Bahasa tidak ditemukan."],
  ms: ["Negara dan wilayah", "Bahasa", "Cari negara, kod atau mata wang…", "Cari bahasa…", "Negara tidak ditemui.", "Bahasa tidak ditemui."],
  tl: ["Mga bansa at teritoryo", "Mga wika", "Maghanap ng bansa, code o salapi…", "Maghanap ng wika…", "Walang nahanap na bansa.", "Walang nahanap na wika."],
  my: ["နိုင်ငံများနှင့် နယ်မြေများ", "ဘာသာစကားများ", "နိုင်ငံ၊ ကုဒ် သို့မဟုတ် ငွေကြေးကို ရှာဖွေပါ…", "ဘာသာစကား ရှာဖွေပါ…", "နိုင်ငံ မတွေ့ပါ။", "ဘာသာစကား မတွေ့ပါ။"],
  km: ["ប្រទេស និងដែនដី", "ភាសា", "ស្វែងរកប្រទេស កូដ ឬរូបិយប័ណ្ណ…", "ស្វែងរកភាសា…", "រកមិនឃើញប្រទេស។", "រកមិនឃើញភាសា។"],
  mn: ["Улс ба нутаг дэвсгэр", "Хэлнүүд", "Улс, код эсвэл валют хайх…", "Хэл хайх…", "Улс олдсонгүй.", "Хэл олдсонгүй."],
} as const satisfies Record<string, SelectorCopy>;

export function internationalSelectorCopy(locale: string): SelectorCopy {
  const lang = locale.toLowerCase().split("-")[0] as keyof typeof copy;
  return copy[lang] ?? copy.en;
}
