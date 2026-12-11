import 'dart:convert';

import 'package:avenqo/sectors/company_sector_taxonomy.g.dart';

class CompanySector {
  const CompanySector({
    required this.code,
    required this.engineSector,
    required this.icon,
    required this.recommendedModules,
    required this.labels,
  });

  final String code;
  final String engineSector;
  final String icon;
  final List<String> recommendedModules;
  final Map<String, String> labels;

  String label(String locale) =>
      labels[companySectorLocale(locale)] ?? labels['en'] ?? code;
}

const String defaultCompanySectorCode = 'retail';

final Map<String, dynamic> _taxonomy =
    jsonDecode(companySectorTaxonomyJson) as Map<String, dynamic>;

final List<String> companySectorLocales =
    (_taxonomy['locales'] as List<dynamic>).cast<String>();

final List<CompanySector> companySectors = [
  for (final raw in (_taxonomy['sectors'] as List<dynamic>).cast<Map<String, dynamic>>())
    CompanySector(
      code: raw['code'] as String,
      engineSector: raw['engine_sector'] as String,
      icon: raw['icon'] as String,
      recommendedModules: (raw['recommended_modules'] as List<dynamic>).cast<String>(),
      labels: (raw['labels'] as Map<String, dynamic>).cast<String, String>(),
    ),
];

final Map<String, CompanySector> _byCode = {
  for (final sector in companySectors) sector.code: sector,
};

/// Maps an app locale (e.g. `fr-CA`, `pt-BR`, `es-LatAm`) to a catalog locale.
String companySectorLocale(String locale) {
  if (companySectorLocales.contains(locale)) return locale;
  final base = locale.split(RegExp('[-_]')).first;
  return companySectorLocales.contains(base) ? base : 'en';
}

bool isCompanySectorCode(String? code) => code != null && _byCode.containsKey(code);

CompanySector? companySector(String? code) => code == null ? null : _byCode[code];

String companySectorLabel(String? code, String locale) =>
    companySector(code)?.label(locale) ?? (code ?? '');

String companySectorCopy(String locale, String key) {
  final ui = _taxonomy['ui'] as Map<String, dynamic>;
  final strings = (ui[companySectorLocale(locale)] ?? ui['en']) as Map<String, dynamic>;
  return strings[key] as String? ?? (ui['en'] as Map<String, dynamic>)[key] as String;
}

/// Sorted by localized label, with the custom sector last.
List<CompanySector> companySectorsFor(String locale) {
  final sorted = [...companySectors];
  sorted.sort((a, b) {
    if (a.code == 'custom') return 1;
    if (b.code == 'custom') return -1;
    return a.label(locale).toLowerCase().compareTo(b.label(locale).toLowerCase());
  });
  return sorted;
}
