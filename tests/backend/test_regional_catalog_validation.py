"""Configured countries stay distinct from regulatory-validated countries.

A preparatory tax pack and `coverage_status` do not make a country
regulatory-validated. Only an explicit positive record in
`docs/AVENQO_GLOBAL_FISCAL_COVERAGE.json` does. Currency, locale, and
timezone defaults stay the ones already stored for that country.
"""

from __future__ import annotations

from backend.app.core.locale_catalog import defaults_for_country
from backend.app.services.tax_jurisdiction_catalog import (
    COUNTRY_TAX_REGISTRY,
    explicit_regulatory_validated_countries,
    get_country,
    regulatory_validated_codes_from_rows,
)


def test_configured_country_is_not_regulatory_validated() -> None:
    france = get_country("FR")
    assert france is not None
    assert france.configured is True
    assert france.currency_code == "EUR"
    assert france.regulatory_validated is False

    reported = france.to_dict(include_subdivisions=False)
    assert reported["configured"] is True
    assert reported["regulatory_validated"] is False
    assert reported["currency_code"] == "EUR"

    locale = defaults_for_country("France")
    assert locale is not None
    assert locale.currency_code == "EUR"
    assert locale.default_timezone == "Europe/Paris"
    assert locale.bcp47 == "fr-FR"

    explicit = explicit_regulatory_validated_countries()
    assert "FR" not in explicit
    assert explicit == frozenset()
    configured = [country for country in COUNTRY_TAX_REGISTRY.values() if country.configured]
    validated = [country for country in COUNTRY_TAX_REGISTRY.values() if country.regulatory_validated]
    assert len(configured) == len(COUNTRY_TAX_REGISTRY)
    assert validated == []
    assert all(country.regulatory_validated is (country.country_code in explicit) for country in configured)


def test_pending_and_subdivision_records_do_not_validate_a_country() -> None:
    codes = regulatory_validated_codes_from_rows([
        {"jurisdiction": "FR", "official_template_validation": "pending"},
        {"jurisdiction": "CA-QC", "official_template_validation": "validated"},
        {"jurisdiction": "JP", "official_template_validation": "validated"},
        {"jurisdiction": "us", "official_template_validation": "regulatory-validated"},
        {"jurisdiction": "DE", "official_template_validation": "catalog_registered"},
        {"jurisdiction": "", "official_template_validation": "validated"},
    ])
    assert codes == frozenset({"JP", "US"})
