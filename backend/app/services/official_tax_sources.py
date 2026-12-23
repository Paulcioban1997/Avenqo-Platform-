"""Verified public government originals, separate from AVENQO preparations.

Each URL was opened from its authority's form page on 2026-12-04. This registry
does not certify tax calculations, select a filing method, or populate a PDF.
Never derive a PDF edition from an arbitrary fiscal year or interpolate tenant
data into an external URL. Unknown editions have no automatic fallback.
"""
from copy import deepcopy
from typing import Any


_CRA_EN = "https://www.canada.ca/en/revenue-agency/services/forms-publications/forms/"
_CRA_FR = "https://www.canada.ca/fr/agence-revenu/services/formulaires-publications/formulaires/"
_CRA_PDF = "https://www.canada.ca/content/dam/cra-arc/formspubs/pbg/"
_RQ = "https://www.revenuquebec.ca/"

_SOURCES: dict[str, dict[str, Any]] = {
    "T2": {
        "authority": "CRA", "edition": "2026-10", "pdf_languages": ["fr", "en"],
        "page_fr": _CRA_FR + "t2.html", "page_en": _CRA_EN + "t2.html",
        "pdf_fr": _CRA_PDF + "t2/t2-fill-10-26f.pdf",
        "pdf_en": _CRA_PDF + "t2/t2-fill-10-26e.pdf", "pdf_kind": "fillable",
    },
    "T4": {
        "authority": "CRA", "edition": "2026", "pdf_languages": ["fr", "en"],
        "page_fr": _CRA_FR + "t4.html", "page_en": _CRA_EN + "t4.html",
        "pdf_fr": _CRA_PDF + "t4/t4-26b.pdf", "pdf_en": _CRA_PDF + "t4/t4-26b.pdf",
        "pdf_kind": "print",
    },
    "T5018": {
        "authority": "CRA", "edition": "2026", "pdf_languages": ["fr", "en"],
        "page_fr": _CRA_FR + "t5018.html", "page_en": _CRA_EN + "t5018.html",
        "pdf_fr": _CRA_PDF + "t5018/t5018-26f.pdf", "pdf_en": _CRA_PDF + "t5018/t5018-26e.pdf",
        "pdf_kind": "print",
    },
    "CO-17": {
        "authority": "RQ", "edition": "2026-12", "pdf_languages": ["fr"],
        "page_fr": _RQ + "fr/services-en-ligne/formulaires-et-publications/details-courant/co-17/",
        "page_en": _RQ + "fr/services-en-ligne/formulaires-et-publications/details-courant/co-17/",
        "pdf_fr": _RQ + "documents/fr/formulaires/co/CO-17(2026-12).pdf",
        "pdf_en": _RQ + "documents/fr/formulaires/co/CO-17(2026-12).pdf", "pdf_kind": "print",
    },
    "RL-1": {
        "authority": "RQ", "edition": "2026-10", "pdf_languages": ["fr"],
        "page_fr": _RQ + "fr/services-en-ligne/formulaires-et-publications/details-courant/rl-1/",
        "page_en": _RQ + "fr/services-en-ligne/formulaires-et-publications/details-courant/rl-1/",
        "pdf_fr": _RQ + "documents/fr/formulaires/rl/RL-1(2026-10).pdf",
        "pdf_en": _RQ + "documents/fr/formulaires/rl/RL-1(2026-10).pdf", "pdf_kind": "print",
    },
}


def official_tax_source(country_code: str, form_code: str, fiscal_year: int) -> dict[str, Any] | None:
    """Return only an explicitly reviewed country/form/year match, without I/O."""
    if country_code != "CA" or fiscal_year != 2026 or form_code not in _SOURCES:
        return None
    return {
        **deepcopy(_SOURCES[form_code]),
        "form_code": form_code, "country_code": country_code, "fiscal_year": fiscal_year,
        "source_verified_on": "2026-12-04", "document_kind": "government_blank_original",
        "automatic_population_supported": False, "government_submission_supported": False,
    }
