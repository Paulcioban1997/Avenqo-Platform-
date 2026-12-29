/// Generated country catalog from shared/locales/worldwide_countries.json.
library;

part 'country_catalog.generated.dart';

/// Miroir de backend/app/core/locale_catalog.py (même mapping, même logique).
///
/// Ce mapping fournit uniquement les DEFAULTS suggérés à la création
/// d'organisation : pays → devise officielle ISO-4217.
/// Après création, la devise réellement utilisée est Company.currency_code
/// (jamais déduite de la langue).
///
/// NE JAMAIS utiliser ce catalogue pour convertir des montants (aucun FX inventé).

class CountryDefinition {
  const CountryDefinition({
    required this.countryCode,
    required this.countryName,
    required this.currencyCode,
  });

  final String countryCode; // ISO-3166-1 alpha-2
  final String countryName;
  final String currencyCode; // ISO-4217
}

/// Tous les pays sélectionnables dans l'onboarding Avenqo, avec leur devise
/// officielle ISO-4217. Aligné sur backend/app/core/locale_catalog.py.


/// Fallback technique uniquement quand le pays n'est pas reconnu.
const fallbackCurrencyCode = 'USD';

final _byCode = {for (final c in countryCatalog) c.countryCode.toLowerCase(): c};
final _byName = {for (final c in countryCatalog) c.countryName.toLowerCase(): c};

/// Retourne la devise officielle ISO-4217 pour un pays (code ou nom).
/// Fallback USD si pays inconnu (technique uniquement, jamais un choix métier).
String currencyForCountry(String country) {
  final key = country.trim().toLowerCase();
  return _byCode[key]?.currencyCode ?? _byName[key]?.currencyCode ?? fallbackCurrencyCode;
}

/// Retourne la définition complète d'un pays, ou null si inconnu.
CountryDefinition? countryDefinitionFor(String country) {
  final key = country.trim().toLowerCase();
  return _byCode[key] ?? _byName[key];
}
