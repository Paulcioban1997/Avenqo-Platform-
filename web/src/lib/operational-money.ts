import { LOCALES } from "./i18n/locales";
import { SUPPORTED_COUNTRIES } from "./worldwide-countries.generated";

const operationalCurrencies = new Set(SUPPORTED_COUNTRIES.map(country => country.currency));
const labels = {
  "fr": [
    "Devise non confirmée",
    "Rapprochement multidevise requis"
  ],
  "en": [
    "Currency unconfirmed",
    "Multi-currency reconciliation required"
  ],
  "es": [
    "Moneda sin confirmar",
    "Se requiere conciliación multimoneda"
  ],
  "pt": [
    "Moeda não confirmada",
    "Conciliação multimoeda necessária"
  ],
  "ro": [
    "Monedă neconfirmată",
    "Este necesară reconcilierea multivalutară"
  ],
  "de": [
    "Währung nicht bestätigt",
    "Mehrwährungsabgleich erforderlich"
  ],
  "it": [
    "Valuta non confermata",
    "Riconciliazione multivaluta necessaria"
  ],
  "nl": [
    "Valuta niet bevestigd",
    "Afstemming van meerdere valuta vereist"
  ],
  "pl": [
    "Niepotwierdzona waluta",
    "Wymagane uzgodnienie wielowalutowe"
  ],
  "ru": [
    "Валюта не подтверждена",
    "Требуется мультивалютная сверка"
  ],
  "uk": [
    "Валюту не підтверджено",
    "Потрібна мультивалютна звірка"
  ],
  "el": [
    "Μη επιβεβαιωμένο νόμισμα",
    "Απαιτείται συμφωνία πολλαπλών νομισμάτων"
  ],
  "sv": [
    "Valuta ej bekräftad",
    "Avstämning av flera valutor krävs"
  ],
  "tr": [
    "Para birimi doğrulanmadı",
    "Çok para birimli mutabakat gerekli"
  ],
  "cs": [
    "Měna nepotvrzena",
    "Vyžadováno odsouhlasení více měn"
  ],
  "ka": [
    "ვალუტა არ არის დადასტურებული",
    "საჭიროა მრავალვალუტიანი შეჯერება"
  ],
  "hy": [
    "Արժույթը հաստատված չէ",
    "Պահանջվում է բազմարժութային համադրում"
  ],
  "ar": [
    "العملة غير مؤكدة",
    "يلزم إجراء تسوية متعددة العملات"
  ],
  "he": [
    "המטבע לא אומת",
    "נדרשת התאמה מרובת מטבעות"
  ],
  "fa": [
    "ارز تأیید نشده",
    "تطبیق چندارزی لازم است"
  ],
  "sw": [
    "Sarafu haijathibitishwa",
    "Upatanisho wa sarafu nyingi unahitajika"
  ],
  "am": [
    "ምንዛሬው አልተረጋገጠም",
    "የብዙ ምንዛሬዎች ማስታረቅ ያስፈልጋል"
  ],
  "af": [
    "Geldeenheid onbevestig",
    "Multigeldeenheidrekonsiliasie vereis"
  ],
  "ha": [
    "Ba a tabbatar da kuɗin ba",
    "Ana buƙatar daidaita kuɗaɗe daban-daban"
  ],
  "zh": [
    "货币未确认",
    "需要进行多币种对账"
  ],
  "ja": [
    "通貨未確認",
    "複数通貨の照合が必要です"
  ],
  "ko": [
    "통화 미확인",
    "다중 통화 대사가 필요합니다"
  ],
  "hi": [
    "मुद्रा की पुष्टि नहीं हुई",
    "बहु-मुद्रा मिलान आवश्यक है"
  ],
  "bn": [
    "মুদ্রা নিশ্চিত নয়",
    "একাধিক মুদ্রার সমন্বয় প্রয়োজন"
  ],
  "ur": [
    "کرنسی کی تصدیق نہیں ہوئی",
    "متعدد کرنسیوں کی مفاہمت ضروری ہے"
  ],
  "ta": [
    "நாணயம் உறுதிப்படுத்தப்படவில்லை",
    "பல நாணயக் கணக்குச் சரிபார்ப்பு தேவை"
  ],
  "pa": [
    "ਮੁਦਰਾ ਦੀ ਪੁਸ਼ਟੀ ਨਹੀਂ ਹੋਈ",
    "ਬਹੁ-ਮੁਦਰਾ ਮਿਲਾਨ ਲੋੜੀਂਦਾ ਹੈ"
  ],
  "ne": [
    "मुद्रा पुष्टि भएको छैन",
    "बहुमुद्रा मिलान आवश्यक छ"
  ],
  "vi": [
    "Chưa xác nhận tiền tệ",
    "Cần đối soát đa tiền tệ"
  ],
  "th": [
    "ยังไม่ยืนยันสกุลเงิน",
    "ต้องกระทบยอดหลายสกุลเงิน"
  ],
  "id": [
    "Mata uang belum dikonfirmasi",
    "Rekonsiliasi multi-mata uang diperlukan"
  ],
  "ms": [
    "Mata wang belum disahkan",
    "Penyelarasan pelbagai mata wang diperlukan"
  ],
  "tl": [
    "Hindi kumpirmado ang salapi",
    "Kailangan ang pagtutugma ng maraming salapi"
  ],
  "my": [
    "ငွေကြေးအမျိုးအစား မအတည်ပြုရသေးပါ",
    "ငွေကြေးအမျိုးမျိုး စာရင်းတိုက်ဆိုင်စစ်ဆေးရန် လိုအပ်သည်"
  ],
  "km": [
    "មិនទាន់បញ្ជាក់រូបិយប័ណ្ណ",
    "ត្រូវការផ្ទៀងផ្ទាត់រូបិយប័ណ្ណច្រើន"
  ],
  "mn": [
    "Валют баталгаажаагүй",
    "Олон валютын тулгалт шаардлагатай"
  ]
} as const;
function copy(locale: string) {
  const language = locale.toLowerCase().split("-")[0] as keyof typeof labels;
  return labels[language] ?? labels.en;
}
export function operationalLocale(locale: string) {
  return LOCALES.find(entry => entry.code === locale)?.bcp47 ?? locale;
}
export function normalizeOperationalCurrency(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const code = raw.trim().toUpperCase();
  return code !== "XXX" && operationalCurrencies.has(code) ? code : null;
}
export function reconciliationRequiredLabel(locale: string): string {
  return copy(locale)[1];
}
export function formatOperationalAmount(value: number, currency: unknown, locale: string): string {
  if (!Number.isFinite(value)) return "—";
  const code = normalizeOperationalCurrency(currency);
  if (!code) return `${new Intl.NumberFormat(operationalLocale(locale), { maximumFractionDigits: 6 }).format(value)} · ${copy(locale)[0]}`;
  return new Intl.NumberFormat(operationalLocale(locale), {
    style: "currency", currency: code, currencyDisplay: "code",
  }).format(value);
}

// The existing commercial receipts persistence contract uses these five
// zero-decimal currencies, two decimals otherwise (also in its PDF service).
// Do not reinterpret stored historical integers without a versioned migration.
const legacyReceiptZeroDecimal = new Set(["JPY", "KRW", "VND", "CLP", "ISK"]);
export function formatReceiptMinor(minor: number, currency: unknown, locale: string): string {
  const code = normalizeOperationalCurrency(currency);
  if (!code || !Number.isSafeInteger(minor)) return copy(locale)[0];
  const digits = legacyReceiptZeroDecimal.has(code) ? 0 : 2;
  return new Intl.NumberFormat(operationalLocale(locale), {
    style: "currency", currency: code, currencyDisplay: "code",
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(minor / 10 ** digits);
}

type Payment = { payment_status: string; amount_minor: number; currency: string };
export function summarizeReceiptPayments(total: number, refunded: number, currency: unknown, payments: Payment[]) {
  const code = normalizeOperationalCurrency(currency);
  if (!code || !Number.isSafeInteger(total) || !Number.isSafeInteger(refunded)) return null;
  const approved = payments.filter(payment => payment.amount_minor > 0
    && ["approved", "received", "bank_settled"].includes(payment.payment_status));
  if (approved.some(payment => normalizeOperationalCurrency(payment.currency) !== code
    || !Number.isSafeInteger(payment.amount_minor))) return null;
  const received = approved.reduce((sum, payment) => sum + payment.amount_minor, 0);
  if (!Number.isSafeInteger(received)) return null;
  return { received, balance: Math.max(0, total - refunded - received) };
}

/** Use an event's own timezone. Unknown zones are explicitly shown in UTC.
 * A source date without an offset is kept verbatim, rather than guessing its timezone. */
export function formatOperationDate(value: string, timezone: string | null | undefined, locale: string): string {
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return value;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  const options: Intl.DateTimeFormatOptions = { dateStyle: "medium", timeStyle: "short" };
  try {
    if (timezone) return new Intl.DateTimeFormat(operationalLocale(locale), { ...options, timeZone: timezone }).format(date);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
  }
  return `${new Intl.DateTimeFormat(operationalLocale(locale), { ...options, timeZone: "UTC" }).format(date)} UTC`;
}
