import 'package:avenqo/core/country_catalog.dart';
import 'package:avenqo/core/master_local_quote.dart';
import 'package:flutter_test/flutter_test.dart';

List<Map<String, dynamic>> quote(String country, String currency) => [
  for (final code in masterPlanCodes)
    {'code': code, 'billing_country': country, 'currency': currency,
     'local_price_available': true, 'monthly_price': 49, 'annual_price': 500}
];

void main() {
  test('an exact complete quote retains the country and all six amounts', () {
    final result = LocalPlanQuote.parse(quote('FR', 'EUR'), countryDefinitionFor('FR')!);
    expect(result?.country, 'FR');
    expect(result?.currency, 'EUR');
    for (final plan in masterPlanCodes) {
      expect(result?.amount(plan, annual: false), 49);
      expect(result?.amount(plan, annual: true), 500);
    }
  });
  test('mismatched currency, country, missing plan or unavailable price fail closed', () {
    final france = countryDefinitionFor('FR')!;
    expect(LocalPlanQuote.parse(quote('FR', 'CAD'), france), isNull);
    expect(LocalPlanQuote.parse(quote('BE', 'EUR'), france), isNull);
    expect(LocalPlanQuote.parse(quote('FR', 'EUR')..removeLast(), france), isNull);
    final unavailable = quote('FR', 'EUR');
    unavailable.first['local_price_available'] = false;
    expect(LocalPlanQuote.parse(unavailable, france), isNull);
    final duplicate = quote('FR', 'EUR');
    duplicate.add(duplicate.first);
    expect(LocalPlanQuote.parse(duplicate, france), isNull);
  });
  test('zero-decimal currency never displays fractional yen', () {
    final label = formatLocalPlanPrice('en', 1000, 'JPY', annual: false);
    expect(label, contains('1,000 JPY'));
    expect(label, isNot(contains('.00')));
  });
}
