import 'package:avenqo/core/country_catalog.dart';
import 'package:avenqo/i18n/locale_info.dart';
import 'package:avenqo/i18n/commercial_billing_copy.generated.dart';
import 'package:intl/intl.dart';

const masterPlanCodes = ['base', 'professional', 'enterprise'];

class LocalPlanQuote {
  const LocalPlanQuote(this.country, this.currency, this.amounts);
  final String country;
  final String currency;
  final Map<String, ({num monthly, num annual})> amounts;

  static LocalPlanQuote? parse(dynamic payload, CountryDefinition country) {
    if (payload is! List) return null;
    final amounts = <String, ({num monthly, num annual})>{};
    for (final raw in payload) {
      if (raw is! Map || !masterPlanCodes.contains(raw['code'])) continue;
      final code = raw['code'] as String;
      final monthly = raw['monthly_price'];
      final annual = raw['annual_price'];
      if (amounts.containsKey(code) ||
          raw['billing_country'] != country.countryCode ||
          raw['currency'] != country.currencyCode ||
          raw['local_price_available'] != true ||
          monthly is! num || annual is! num ||
          !monthly.isFinite || !annual.isFinite ||
          monthly <= 0 || annual <= 0) return null;
      amounts[code] = (monthly: monthly, annual: annual);
    }
    if (amounts.length != masterPlanCodes.length) return null;
    return LocalPlanQuote(country.countryCode, country.currencyCode, Map.unmodifiable(amounts));
  }

  num? amount(String plan, {required bool annual}) {
    final row = amounts[plan];
    if (row == null) return null;
    return annual ? row.annual : row.monthly;
  }
}

String formatLocalPlanPrice(String locale, num amount, String currency, {required bool annual}) {
  final digits = const {'JPY', 'KRW', 'VND'}.contains(currency) ? 0 : 2;
  String value;
  try {
    value = NumberFormat.decimalPatternDigits(locale: intlLocaleCode(locale), decimalDigits: digits).format(amount);
  } catch (_) {
    value = amount.toStringAsFixed(digits);
  }
  return '$value $currency / ${commercialBillingLabel(locale, annual ? 'year' : 'month')}';
}

const _priceUnavailable = <String, String>{
  'fr': 'Tarif indisponible',
  'en': 'Price unavailable',
  'es': 'Precio no disponible',
  'pt': 'Preço indisponível',
  'ro': 'Preț indisponibil',
  'de': 'Preis nicht verfügbar',
  'it': 'Prezzo non disponibile',
  'nl': 'Prijs niet beschikbaar',
  'pl': 'Cena niedostępna',
  'ru': 'Цена недоступна',
  'uk': 'Ціна недоступна',
  'el': 'Η τιμή δεν είναι διαθέσιμη',
  'sv': 'Pris ej tillgängligt',
  'tr': 'Fiyat mevcut değil',
  'cs': 'Cena není k dispozici',
  'ka': 'ფასი მიუწვდომელია',
  'hy': 'Գինը հասանելի չէ',
  'ar': 'السعر غير متاح',
  'he': 'המחיר אינו זמין',
  'fa': 'قیمت در دسترس نیست',
  'sw': 'Bei haipatikani',
  'am': 'ዋጋ አይገኝም',
  'af': 'Prys nie beskikbaar nie',
  'ha': 'Ba a samun farashi',
  'zh': '价格暂不可用',
  'ja': '料金は現在利用できません',
  'ko': '요금을 확인할 수 없습니다',
  'hi': 'मूल्य उपलब्ध नहीं है',
  'bn': 'মূল্য উপলব্ধ নয়',
  'ur': 'قیمت دستیاب نہیں ہے',
  'ta': 'விலை கிடைக்கவில்லை',
  'pa': 'ਕੀਮਤ ਉਪਲਬਧ ਨਹੀਂ ਹੈ',
  'ne': 'मूल्य उपलब्ध छैन',
  'vi': 'Chưa có giá',
  'th': 'ไม่สามารถแสดงราคาได้',
  'id': 'Harga tidak tersedia',
  'ms': 'Harga tidak tersedia',
  'tl': 'Hindi available ang presyo',
  'my': 'စျေးနှုန်း မရရှိနိုင်ပါ',
  'km': 'មិនមានតម្លៃទេ',
  'mn': 'Үнэ боломжгүй',
};
String localPriceUnavailable(String locale) => _priceUnavailable[locale] ?? _priceUnavailable[locale.split('-').first] ?? _priceUnavailable['en']!;
