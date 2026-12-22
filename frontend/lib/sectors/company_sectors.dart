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

class CompanySubsector {
  const CompanySubsector({
    required this.code,
    required this.sectorCode,
    required this.labels,
  });

  final String code;
  final String sectorCode;
  final Map<String, String> labels;

  String label(String locale) =>
      labels[companySectorLocale(locale)] ?? labels['en'] ?? code;
}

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

final List<CompanySubsector> companySubsectors = [
  for (final raw in (_taxonomy['sectors'] as List<dynamic>).cast<Map<String, dynamic>>())
    for (final item in ((raw['subsectors'] as List<dynamic>?) ?? const <dynamic>[]).cast<Map<String, dynamic>>())
      CompanySubsector(
        code: item['code'] as String,
        sectorCode: item['sector_code'] as String,
        labels: (item['labels'] as Map<String, dynamic>).cast<String, String>(),
      ),
];

final Map<String, CompanySubsector> _subByCode = {
  for (final item in companySubsectors) item.code: item,
};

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

bool isCompanySubsectorCode(String? code, [String? sectorCode]) {
  final item = code == null ? null : _subByCode[code];
  if (item == null) return false;
  if (sectorCode == null || sectorCode.isEmpty) return true;
  return item.sectorCode == sectorCode;
}

String companySubsectorLabel(String? code, String locale) =>
    (code == null ? null : _subByCode[code])?.label(locale) ?? (code ?? '');

List<CompanySubsector> companySubsectorsFor(String? sectorCode, String locale) {
  final items = companySubsectors.where((item) => item.sectorCode == sectorCode).toList();
  items.sort((a, b) => a.label(locale).toLowerCase().compareTo(b.label(locale).toLowerCase()));
  return items;
}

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
