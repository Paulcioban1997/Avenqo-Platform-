"""Registry of all 48 International Tax Packs (covering all non-Canadian countries in AVENQO)."""

from __future__ import annotations

from backend.app.services.tax_packs.americas import AMERICAS_PACKS
from backend.app.services.tax_packs.asia_pacific import ASIA_PACIFIC_PACKS
from backend.app.services.tax_packs.base import InternationalTaxPackSpec, evaluate_international_tax_pack
from backend.app.services.tax_packs.europe_east import EUROPE_EAST_PACKS
from backend.app.services.tax_packs.europe_west import EUROPE_WEST_PACKS
from backend.app.services.tax_packs.mena_africa import MENA_AFRICA_PACKS

INTERNATIONAL_TAX_PACKS: dict[str, InternationalTaxPackSpec] = {
    **AMERICAS_PACKS,
    **EUROPE_WEST_PACKS,
    **EUROPE_EAST_PACKS,
    **ASIA_PACIFIC_PACKS,
    **MENA_AFRICA_PACKS,
}


def get_international_tax_pack(country_code: str | None) -> InternationalTaxPackSpec | None:
    if not country_code:
        return None
    return INTERNATIONAL_TAX_PACKS.get(country_code.upper().strip())


def get_international_form_meta(country_code: str | None, form_code: str) -> dict[str, str]:
    pack = get_international_tax_pack(country_code)
    if pack is None:
        return {}
    for form in pack.forms:
        if form.form_code == form_code:
            return {
                "authority": form.authority,
                "category": form.domain,
                "title_fr": form.title_fr,
                "title_en": form.title_en,
                "deadline": form.deadline,
                "official_url": pack.official_url,
            }
    return {}


def list_validated_pack_countries() -> frozenset[str]:
    return frozenset({"CA", *INTERNATIONAL_TAX_PACKS.keys()})


__all__ = [
    "INTERNATIONAL_TAX_PACKS",
    "InternationalTaxPackSpec",
    "evaluate_international_tax_pack",
    "get_international_tax_pack",
    "get_international_form_meta",
    "list_validated_pack_countries",
]
