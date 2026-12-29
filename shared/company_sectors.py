"""Canonical company sector taxonomy shared by the backend, web and Flutter.

The original catalog remains stable; additional activities are maintained separately. Each code maps to exactly one engine sector of
``industry_intelligence_catalog`` (KPI definitions are never invented here) and
lists the official business modules worth recommending first.

``scripts/build_company_sector_taxonomy.py`` writes the generated JSON consumed
by web and Flutter; tests keep the three copies identical. Nested subsectors
live in ``shared/company_subsectors.py`` and taxonomy version 2.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from shared.company_sector_extensions import EXTENDED_SECTORS

TAXONOMY_JSON_PATH = Path(__file__).resolve().parent / "company_sector_taxonomy.generated.json"
CUSTOM_SECTOR_CODE = "custom"


@dataclass(frozen=True, slots=True)
class CompanySector:
    code: str
    engine_sector: str
    recommended_modules: tuple[str, ...]
    # Normalized words/phrases. Entries of 4+ characters match word prefixes
    # ("logist" -> "logistique"); shorter ones, or ones ending in "$", must
    # match a whole word.
    aliases: tuple[str, ...] = ()


COMPANY_SECTORS: tuple[CompanySector, ...] = (
    CompanySector("auto", "retail", ("voice", "crm", "ocr", "accounting"),
                  ("automobile", "automotive", "garage", "mecani", "mechanic", "car", "cars", "pneu", "tire", "tyre", "concession", "dealership")),
    CompanySector("medical", "healthcare_services", ("crm", "voice", "ocr"),
                  ("medic", "clinic", "clinique", "sante", "health", "healthcare", "dentist", "dentaire", "physio", "hopital", "hospital", "doctor")),
    CompanySector("restaurant", "restaurant_hospitality", ("voice", "crm", "retail", "accounting"),
                  ("restaur", "traiteur", "catering", "cafe", "bar", "bistro", "food", "boulanger", "bakery", "pizzeria")),
    CompanySector("retail", "retail", ("retail", "marketing", "crm", "accounting"),
                  ("retail", "commerce", "ecommerce", "e commerce", "boutique", "magasin", "store$", "stores$", "shop", "shopify", "woocommerce", "detail", "online")),
    CompanySector("transport", "transport_logistics", ("crm", "voice", "ocr", "hr"),
                  ("transport", "logist", "fleet", "flotte", "camion", "truck", "freight", "fret", "trucking")),
    CompanySector("real_estate", "real_estate", ("crm", "voice", "ocr", "marketing"),
                  ("immobilier", "real estate", "realty", "courtier immobilier", "broker")),
    CompanySector("hospitality", "restaurant_hospitality", ("voice", "crm", "marketing", "accounting"),
                  ("hotel", "hotellerie", "hospitality", "tourism", "tourisme", "auberge", "lodge", "chalet", "travel", "voyage")),
    CompanySector("beauty", "wellness_beauty", ("voice", "crm", "marketing"),
                  ("beaute", "beauty", "coiff", "hair", "barber", "salon", "esthet", "spa", "wellness", "bien etre", "nail", "onglerie")),
    CompanySector("construction", "construction", ("voice", "crm", "ocr", "accounting"),
                  ("construct", "batiment", "chantier", "renov", "contractor", "entrepreneur general", "plomb", "plumb", "electricien", "electrician", "roofing", "toiture")),
    CompanySector("finance", "professional_services", ("accounting", "ocr", "crm", "voice"),
                  ("finance", "financ", "comptab", "accounting", "accountant", "bookkeep", "fiscal", "tax", "cpa", "banque$", "bank")),
    CompanySector("insurance", "professional_services", ("crm", "voice", "ocr"),
                  ("assuran", "insurance", "sinistre", "claims")),
    CompanySector("legal", "professional_services", ("ocr", "crm", "accounting", "voice"),
                  ("avocat", "lawyer", "notaire", "notary", "juridique", "legal", "law firm", "attorney")),
    CompanySector("education", "education", ("crm", "voice", "marketing", "ocr"),
                  ("educ", "formation", "ecole", "school", "training", "tutor", "academ", "universit", "college")),
    CompanySector("hr_recruitment", "professional_services", ("hr", "crm", "voice"),
                  ("recrut", "recruit", "staffing", "ressources humaines", "human resources", "placement")),
    CompanySector("it_services", "tech_saas", ("crm", "accounting", "marketing", "ocr"),
                  ("it", "ti", "informatique", "tech", "technolog", "saas", "software", "logiciel", "computer", "cloud", "cyber", "developpement web", "web agency")),
    CompanySector("manufacturing", "manufacturing_industry", ("retail", "ocr", "crm", "accounting"),
                  ("manufact", "industr", "usine", "factory", "fabrication", "production")),
    CompanySector("agriculture", "agriculture", ("retail", "accounting", "ocr", "hr"),
                  ("agric", "agro", "ferme$", "farm$", "farms$", "farming", "elevage", "livestock", "maraich", "vigne", "vineyard")),
    CompanySector("wholesale", "retail", ("retail", "crm", "ocr", "accounting"),
                  ("grossiste", "wholesale", "wholesaler", "negoce", "distribut", "b2b", "import", "export")),
    CompanySector("pharmacy", "retail", ("retail", "crm", "voice", "ocr"),
                  ("pharma", "pharmacie", "pharmacy", "parapharm", "drugstore", "apothecary")),
    CompanySector("veterinary", "healthcare_services", ("crm", "voice", "ocr"),
                  ("veterin", "vet", "animal", "animaux", "pet", "pets", "toilettage", "grooming")),
    CompanySector("consulting", "professional_services", ("crm", "voice", "ocr", "accounting"),
                  ("conseil", "consult", "cabinet", "profession", "agence", "agency", "services professionnels", "professional services", "architect", "ingenier", "engineering", "design", "marketing agency")),
    CompanySector("public_services", "custom", ("crm", "voice", "ocr"),
                  ("municip", "public services", "services publics", "secteur public", "public sector", "ville de", "city of", "gouvern", "government", "mairie")),
    CompanySector("telecom", "tech_saas", ("crm", "voice", "accounting"),
                  ("telecom", "telecommunic", "isp", "fai", "internet provider", "fournisseur internet", "network", "reseau")),
    CompanySector("commercial_real_estate", "real_estate", ("crm", "accounting", "ocr"),
                  ("immobilier commercial", "commercial real estate", "bureaux", "office space")),
    CompanySector("property_management", "real_estate", ("crm", "accounting", "voice", "ocr"),
                  ("gestion locative", "property management", "syndic", "landlord", "locatif", "rental")),
    CompanySector("fitness_gym", "wellness_beauty", ("crm", "voice", "marketing"),
                  ("fitness", "gym", "sport", "sportif", "yoga", "pilates", "crossfit", "entrainement")),
    CompanySector("events", "custom", ("crm", "marketing", "voice"),
                  ("evenement", "event", "events", "spectacle", "entertainment", "concert", "wedding", "mariage")),
    CompanySector("delivery_courier", "transport_logistics", ("crm", "voice", "ocr", "hr"),
                  ("livraison", "delivery", "courier", "coursier", "courrier", "messagerie", "colis", "parcel")),
    CompanySector("cleaning_services", "professional_services", ("crm", "voice", "accounting"),
                  ("nettoyage", "cleaning", "janitor", "entretien menager", "menage", "conciergerie")),
    *(CompanySector(code, engine, modules) for code, _en, _fr, engine, modules, _subs in EXTENDED_SECTORS),
    CompanySector(CUSTOM_SECTOR_CODE, "custom", ("crm", "accounting"),
                  ("autre", "other", "custom", "personnalise")),
)

COMPANY_SECTORS_BY_CODE: dict[str, CompanySector] = {sector.code: sector for sector in COMPANY_SECTORS}
COMPANY_SECTOR_CODES: tuple[str, ...] = tuple(sector.code for sector in COMPANY_SECTORS)

# Default canonical code for each engine sector, used to backfill rows that were
# stored before the canonical taxonomy existed.
ENGINE_SECTOR_DEFAULT_CODE: dict[str, str] = {
    "transport_logistics": "transport",
    "hair_barbershop": "beauty",
    "wellness_beauty": "beauty",
    "retail": "retail",
    "ecommerce": "retail",
    "restaurant_hospitality": "restaurant",
    "construction": "construction",
    "manufacturing_industry": "manufacturing",
    "healthcare_services": "medical",
    "tech_saas": "it_services",
    "professional_services": "consulting",
    "real_estate": "real_estate",
    "agriculture": "agriculture",
    "education": "education",
    "custom": CUSTOM_SECTOR_CODE,
}

# Values historically written by the web and Flutter signup forms.
_LEGACY_VALUES: dict[str, str] = {
    "commerce": "retail",
    "retail": "retail",
    "e commerce": "retail",
    "ecommerce": "retail",
    "services professionnels": "consulting",
    "professional services": "consulting",
    "technologie": "it_services",
    "technologies": "it_services",
    "technology": "it_services",
    "automobile": "auto",
    "sante": "medical",
    "healthcare": "medical",
    "finance": "finance",
    "immobilier": "real_estate",
    "manufacturing": "manufacturing",
    "autre": CUSTOM_SECTOR_CODE,
    "other": CUSTOM_SECTOR_CODE,
    "commerce detail": "retail",
}


def normalize_sector_text(value: Any) -> str:
    """Lowercase, strip accents and collapse punctuation to single spaces."""
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def alias_matches(alias: str, normalized_text: str) -> bool:
    """Word-boundary alias match: short aliases need a whole word, longer ones a word prefix."""
    if not alias or not normalized_text:
        return False
    words = normalized_text.split()
    alias_words = alias.split()
    alias_words[:-1] = [word.rstrip("$") for word in alias_words[:-1]]
    width = len(alias_words)
    for start in range(len(words) - width + 1):
        window = words[start:start + width]
        if window[:-1] != alias_words[:-1]:
            continue
        last, needle = window[-1], alias_words[-1]
        whole_word = needle.endswith("$")
        needle = needle.rstrip("$")
        if last == needle or (not whole_word and len(needle) >= 4 and last.startswith(needle)):
            return True
    return False


@lru_cache(maxsize=1)
def load_taxonomy() -> dict[str, Any]:
    with TAXONOMY_JSON_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def _label_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for entry in load_taxonomy()["sectors"]:
        for label in entry["labels"].values():
            full = normalize_sector_text(label)
            if full:
                index.setdefault(full, entry["code"])
            for part in str(label).split("/"):
                normalized = normalize_sector_text(part)
                if normalized:
                    index.setdefault(normalized, entry["code"])
    return index


def is_company_sector_code(value: Any) -> bool:
    return str(value or "").strip().lower() in COMPANY_SECTORS_BY_CODE


def resolve_company_sector_code(value: Any) -> tuple[str, str]:
    """Return ``(code, method)`` for any stored sector value.

    ``method`` is ``code``, ``label``, ``alias`` or ``fallback`` so callers can
    tell a reliable declaration from a guess.
    """
    raw = str(value or "").strip().lower()
    if raw in COMPANY_SECTORS_BY_CODE:
        return raw, "code"
    normalized = normalize_sector_text(value)
    if not normalized:
        return CUSTOM_SECTOR_CODE, "fallback"
    if normalized.replace(" ", "_") in COMPANY_SECTORS_BY_CODE:
        return normalized.replace(" ", "_"), "code"
    if normalized in _LEGACY_VALUES:
        return _LEGACY_VALUES[normalized], "label"
    labelled = _label_index().get(normalized)
    if labelled is not None:
        return labelled, "label"
    for sector in COMPANY_SECTORS:
        if sector.code == CUSTOM_SECTOR_CODE:
            continue
        if any(alias_matches(alias, normalized) for alias in sector.aliases):
            return sector.code, "alias"
    return CUSTOM_SECTOR_CODE, "fallback"


def company_sector(code: Any) -> CompanySector:
    return COMPANY_SECTORS_BY_CODE.get(str(code or "").strip().lower(), COMPANY_SECTORS_BY_CODE[CUSTOM_SECTOR_CODE])


def validate_custom_sector_name(value: object) -> str:
    """A custom choice must contain an actual activity, not the menu label."""
    name = str(value or "").strip()
    if not 2 <= len(name) <= 120:
        raise ValueError("Custom sector name must contain 2 to 120 characters")
    labels = next((entry["labels"] for entry in load_taxonomy()["sectors"] if entry["code"] == CUSTOM_SECTOR_CODE), {})
    def comparable(text: str) -> str:
        return " ".join("".join(ch if ch.isalnum() else " " for ch in unicodedata.normalize("NFKC", text).casefold()).split())

    placeholders = {comparable(label) for label in labels.values()}
    placeholders.update({"custom", "other", "autre", "autre secteur personnalise"})
    if comparable(name) in placeholders or not comparable(name):
        raise ValueError("Enter the actual custom business sector")
    return name


def company_sector_label(code: Any, locale: str = "en") -> str:
    target = company_sector(code).code
    for entry in load_taxonomy()["sectors"]:
        if entry["code"] == target:
            labels = entry["labels"]
            base = str(locale or "en").split("-")[0]
            return labels.get(locale) or labels.get(base) or labels["en"]
    return target

