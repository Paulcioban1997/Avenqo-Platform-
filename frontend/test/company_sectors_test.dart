import 'dart:convert';
import 'dart:io';

import 'package:avenqo/sectors/company_sectors.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('Flutter taxonomy is the shared 54-sector catalog in 44 locales', () {
    expect(companySectors, hasLength(54));
    expect(companySectorLocales, hasLength(44));
    final web = jsonDecode(
      File('../web/src/lib/sectors/company-sector-taxonomy.generated.json').readAsStringSync(),
    ) as Map<String, dynamic>;
    final webCodes = (web['sectors'] as List<dynamic>).map((s) => (s as Map)['code']).toList();
    expect(companySectors.map((s) => s.code).toList(), webCodes);
    for (final sector in companySectors) {
      for (final locale in companySectorLocales) {
        expect(sector.labels[locale]?.trim(), isNotEmpty, reason: '${sector.code}/$locale');
      }
    }
  });

  test('app locales fall back to their catalog language', () {
    expect(companySectorLocale('fr-CA'), 'fr');
    expect(companySectorLocale('pt-BR'), 'pt');
    expect(companySectorLocale('es-LatAm'), 'es');
    expect(companySectorLocale('en-US'), 'en');
    expect(companySectorLocale('ar-EG'), 'ar-EG');
    expect(companySectorLocale('zz'), 'en');
    expect(companySectorLabel('auto', 'fr-CA'), companySectorLabel('auto', 'fr'));
    expect(companySectorCopy('he', 'primary'), isNot(companySectorCopy('en', 'primary')));
  });

  test('only canonical codes are accepted and custom stays last', () {
    expect(isCompanySectorCode('retail'), isTrue);
    expect(isCompanySectorCode('Retail'), isFalse);
    expect(isCompanySectorCode(null), isFalse);
    expect(companySectorsFor('ja').last.code, 'custom');
    expect(companySector('fitness_gym')?.engineSector, 'wellness_beauty');
  });

  test('every sector exposes a closed subsector list', () {
    expect(companySubsectors, isNotEmpty);
    for (final sector in companySectors) {
      final nested = companySubsectorsFor(sector.code, 'en');
      expect(nested, isNotEmpty, reason: sector.code);
      for (final item in nested) {
        expect(item.sectorCode, sector.code);
        expect(isCompanySubsectorCode(item.code, sector.code), isTrue);
      }
    }
    expect(isCompanySubsectorCode('retail.store', 'retail'), isTrue);
    expect(isCompanySubsectorCode('retail.store', 'auto'), isFalse);
    expect(isCompanySubsectorCode('unknown', 'retail'), isFalse);
  });
}

