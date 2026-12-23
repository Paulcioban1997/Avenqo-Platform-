"""Global 42+ country & ISO 3166-2 tax jurisdiction catalog for AVENQO Tax Intelligence.

Dynamically merges:
1. All 42 onboarding countries in `frontend/lib/core/country_catalog.dart`
2. Any additional countries present in `backend.app.core.locale_catalog.LOCALES`

Honesty invariant:
- Canada (`CA`) and its 13 provinces/territories (`CA-*`, including `CA-QC` with
  Revenu Québec dual-filing rules) hold `coverage_status = "full_rules_validated"`.
- Every other country holds `coverage_status = "catalog_registered_pending_rules"`
  with its real tax authority, indirect tax label, accounting standard, currency,
  ISO 3166-2 subdivisions, and an explicit disclaimer stating local tax rules
  are not yet certified.

`coverage_status` is the existing preparatory-engine gate. It is not a
regulatory or legal validation. `configured` means the country is in this
catalog and keeps its currency. `regulatory_validated` is true only when
`docs/AVENQO_GLOBAL_FISCAL_COVERAGE.json` records an explicit positive
`official_template_validation` for that ISO 3166-1 alpha-2 country. A
preparatory pack, a subdivision row, or a pending audit is not that record.
This catalog does not claim international tax or legal compliance.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from backend.app.core.locale_catalog import LOCALES
from backend.app.services.tax_packs import list_validated_pack_countries

_FISCAL_COVERAGE_PATH = Path(__file__).resolve().parents[3] / "docs" / "AVENQO_GLOBAL_FISCAL_COVERAGE.json"
_EXPLICIT_REGULATORY_VALIDATION_STATUSES = frozenset({
    "validated",
    "regulatory_validated",
})


def regulatory_validated_codes_from_rows(rows: Any) -> frozenset[str]:
    """ISO country codes with an explicit positive regulatory validation record.

    Subdivision codes such as ``CA-QC`` are ignored. ``pending`` and any other
    non-positive status do not validate a country.
    """

    if not isinstance(rows, list):
        return frozenset()
    found: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("jurisdiction") or "").strip().upper()
        if len(code) != 2 or not code.isalpha():
            continue
        status = str(row.get("official_template_validation") or "").strip().casefold()
        status = status.replace("-", "_").replace(" ", "_")
        if status in _EXPLICIT_REGULATORY_VALIDATION_STATUSES:
            found.add(code)
    return frozenset(found)


@lru_cache(maxsize=1)
def explicit_regulatory_validated_countries() -> frozenset[str]:
    """Countries the repository already records as regulatory-validated."""

    try:
        payload = json.loads(_FISCAL_COVERAGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    if not isinstance(payload, dict):
        return frozenset()
    return regulatory_validated_codes_from_rows(payload.get("coverage"))


@dataclass(frozen=True)
class SubdivisionSpec:
    code: str
    name_en: str
    name_fr: str
    local_authority: str
    subdivision_tax_system: str = "standard"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class CountryTaxSpec:
    country_code: str
    name_en: str
    name_fr: str
    currency_code: str
    tax_authority: str
    indirect_tax_label: str
    accounting_standard: str
    coverage_status: str  # preparatory engine gate, not regulatory validation
    supports_fiscal_engine: bool
    subdivision_label_en: str
    subdivision_label_fr: str
    fiscal_year_default: str
    supported_languages_hint: tuple[str, ...]
    official_reference_url: str
    configured: bool = True
    regulatory_validated: bool = False

    def to_dict(self, include_subdivisions: bool = True) -> dict[str, Any]:
        subdivisions = list_subdivisions(self.country_code) if include_subdivisions else []
        is_full = self.coverage_status == "full_rules_validated"
        return {
            "country_code": self.country_code,
            "name_en": self.name_en,
            "name_fr": self.name_fr,
            "currency_code": self.currency_code,
            "tax_authority": self.tax_authority,
            "indirect_tax_label": self.indirect_tax_label,
            "accounting_standard": self.accounting_standard,
            "coverage_status": self.coverage_status,
            "configured": self.configured,
            "regulatory_validated": self.regulatory_validated,
            "supports_fiscal_engine": self.supports_fiscal_engine,
            "subdivision_label_en": self.subdivision_label_en,
            "subdivision_label_fr": self.subdivision_label_fr,
            "fiscal_year_default": self.fiscal_year_default,
            "supported_languages_hint": list(self.supported_languages_hint),
            "official_reference_url": self.official_reference_url,
            "subdivisions": subdivisions,
            "subdivision_count": len(SUBDIVISIONS_BY_COUNTRY.get(self.country_code, ())),
            "rules_disclaimer_fr": (
                f"Règles fiscales versionnées 2024–2026 pour {self.name_fr} ({self.tax_authority}). Dossier préparatoire soumis à validation par un comptable/CPA local — aucune télétransmission automatique."
                if is_full
                else f"Juridiction enregistrée au catalogue mondial AVENQO ({self.tax_authority}). Les formulaires fiscaux locaux ({self.indirect_tax_label}) ne sont pas encore certifiés dans le moteur fiscal ; aucun document fiscal local non vérifié n'est généré automatiquement."
            ),
            "rules_disclaimer_en": (
                f"Tax rules versioned 2024–2026 for {self.name_en} ({self.tax_authority}). Preparatory draft subject to local CPA/accountant review — no automatic government transmission."
                if is_full
                else f"Jurisdiction registered in the global AVENQO catalog ({self.tax_authority}). Local tax forms ({self.indirect_tax_label}) are not yet certified in the tax engine; no unverified local tax filing is fabricated automatically."
            ),
        }


def _sub_list(
    country_code: str,
    rows: list[tuple[str, str, str]],
    default_authority: str,
    system: str = "standard",
) -> tuple[SubdivisionSpec, ...]:
    return tuple(
        SubdivisionSpec(
            code=f"{country_code}-{suffix}",
            name_en=name_en,
            name_fr=name_fr,
            local_authority=default_authority,
            subdivision_tax_system=system,
        )
        for suffix, name_en, name_fr in rows
    )


# ---------------------------------------------------------------------------
# Complete ISO 3166-2 Subdivisions across all 49 registered countries
# ---------------------------------------------------------------------------

SUBDIVISIONS_BY_COUNTRY: dict[str, tuple[SubdivisionSpec, ...]] = {
    "CA": (
        SubdivisionSpec("CA-QC", "Quebec", "Québec", "Revenu Québec & CRA", "dual_fed_prov"),
        SubdivisionSpec("CA-ON", "Ontario", "Ontario", "CRA & Ontario Ministry of Finance", "hst_13"),
        SubdivisionSpec("CA-BC", "British Columbia", "Colombie-Britannique", "CRA & BC Ministry of Finance", "gst_pst_bc"),
        SubdivisionSpec("CA-AB", "Alberta", "Alberta", "CRA & Alberta Treasury Board", "gst_only"),
        SubdivisionSpec("CA-MB", "Manitoba", "Manitoba", "CRA & Manitoba Finance", "gst_rst_mb"),
        SubdivisionSpec("CA-SK", "Saskatchewan", "Saskatchewan", "CRA & Saskatchewan Finance", "gst_pst_sk"),
        SubdivisionSpec("CA-NS", "Nova Scotia", "Nouvelle-Écosse", "CRA", "hst_ns"),
        SubdivisionSpec("CA-NB", "New Brunswick", "Nouveau-Brunswick", "CRA", "hst_15"),
        SubdivisionSpec("CA-NL", "Newfoundland and Labrador", "Terre-Neuve-et-Labrador", "CRA", "hst_15"),
        SubdivisionSpec("CA-PE", "Prince Edward Island", "Île-du-Prince-Édouard", "CRA", "hst_15"),
        SubdivisionSpec("CA-NT", "Northwest Territories", "Territoires du Nord-Ouest", "CRA", "gst_only"),
        SubdivisionSpec("CA-NU", "Nunavut", "Nunavut", "CRA", "gst_only"),
        SubdivisionSpec("CA-YT", "Yukon", "Yukon", "CRA", "gst_only"),
    ),
    "US": _sub_list(
        "US",
        [
            ("AL", "Alabama", "Alabama"), ("AK", "Alaska", "Alaska"), ("AZ", "Arizona", "Arizona"),
            ("AR", "Arkansas", "Arkansas"), ("CA", "California", "Californie"), ("CO", "Colorado", "Colorado"),
            ("CT", "Connecticut", "Connecticut"), ("DE", "Delaware", "Delaware"), ("DC", "District of Columbia", "District de Columbia"),
            ("FL", "Florida", "Floride"), ("GA", "Georgia", "Géorgie"), ("HI", "Hawaii", "Hawaï"),
            ("ID", "Idaho", "Idaho"), ("IL", "Illinois", "Illinois"), ("IN", "Indiana", "Indiana"),
            ("IA", "Iowa", "Iowa"), ("KS", "Kansas", "Kansas"), ("KY", "Kentucky", "Kentucky"),
            ("LA", "Louisiana", "Louisiane"), ("ME", "Maine", "Maine"), ("MD", "Maryland", "Maryland"),
            ("MA", "Massachusetts", "Massachusetts"), ("MI", "Michigan", "Michigan"), ("MN", "Minnesota", "Minnesota"),
            ("MS", "Mississippi", "Mississippi"), ("MO", "Missouri", "Missouri"), ("MT", "Montana", "Montana"),
            ("NE", "Nebraska", "Nebraska"), ("NV", "Nevada", "Nevada"), ("NH", "New Hampshire", "New Hampshire"),
            ("NJ", "New Jersey", "New Jersey"), ("NM", "New Mexico", "Nouveau-Mexique"), ("NY", "New York", "New York"),
            ("NC", "North Carolina", "Caroline du Nord"), ("ND", "North Dakota", "Dakota du Nord"), ("OH", "Ohio", "Ohio"),
            ("OK", "Oklahoma", "Oklahoma"), ("OR", "Oregon", "Oregon"), ("PA", "Pennsylvania", "Pennsylvanie"),
            ("RI", "Rhode Island", "Rhode Island"), ("SC", "South Carolina", "Caroline du Sud"), ("SD", "South Dakota", "Dakota du Sud"),
            ("TN", "Tennessee", "Tennessee"), ("TX", "Texas", "Texas"), ("UT", "Utah", "Utah"),
            ("VT", "Vermont", "Vermont"), ("VA", "Virginia", "Virginie"), ("WA", "Washington", "Washington"),
            ("WV", "West Virginia", "Virginie-Occidentale"), ("WI", "Wisconsin", "Wisconsin"), ("WY", "Wyoming", "Wyoming"),
        ],
        "IRS & State Department of Revenue",
        "federal_plus_state",
    ),
    "MX": _sub_list(
        "MX",
        [
            ("AGU", "Aguascalientes", "Aguascalientes"), ("BCN", "Baja California", "Basse-Californie"),
            ("BCS", "Baja California Sur", "Basse-Californie du Sud"), ("CAM", "Campeche", "Campeche"),
            ("CHP", "Chiapas", "Chiapas"), ("CHH", "Chihuahua", "Chihuahua"), ("CMX", "Ciudad de México", "Mexico"),
            ("COA", "Coahuila", "Coahuila"), ("COL", "Colima", "Colima"), ("DUR", "Durango", "Durango"),
            ("GUA", "Guanajuato", "Guanajuato"), ("GRO", "Guerrero", "Guerrero"), ("HID", "Hidalgo", "Hidalgo"),
            ("JAL", "Jalisco", "Jalisco"), ("MEX", "Estado de México", "État de Mexico"), ("MIC", "Michoacán", "Michoacán"),
            ("MOR", "Morelos", "Morelos"), ("NAY", "Nayarit", "Nayarit"), ("NLE", "Nuevo León", "Nuevo León"),
            ("OAX", "Oaxaca", "Oaxaca"), ("PUE", "Puebla", "Puebla"), ("QUE", "Querétaro", "Querétaro"),
            ("ROO", "Quintana Roo", "Quintana Roo"), ("SLP", "San Luis Potosí", "San Luis Potosí"),
            ("SIN", "Sinaloa", "Sinaloa"), ("SON", "Sonora", "Sonora"), ("TAB", "Tabasco", "Tabasco"),
            ("TAM", "Tamaulipas", "Tamaulipas"), ("TLA", "Tlaxcala", "Tlaxcala"), ("VER", "Veracruz", "Veracruz"),
            ("YUC", "Yucatán", "Yucatán"), ("ZAC", "Zacatecas", "Zacatecas"),
        ],
        "SAT (Servicio de Administración Tributaria)",
    ),
    "FR": _sub_list(
        "FR",
        [
            ("ARA", "Auvergne-Rhône-Alpes", "Auvergne-Rhône-Alpes"), ("BFC", "Bourgogne-Franche-Comté", "Bourgogne-Franche-Comté"),
            ("BRE", "Brittany", "Bretagne"), ("CVL", "Centre-Val de Loire", "Centre-Val de Loire"),
            ("COR", "Corsica", "Corse"), ("GES", "Grand Est", "Grand Est"),
            ("HDF", "Hauts-de-France", "Hauts-de-France"), ("IDF", "Île-de-France", "Île-de-France"),
            ("NOR", "Normandy", "Normandie"), ("NAQ", "Nouvelle-Aquitaine", "Nouvelle-Aquitaine"),
            ("OCC", "Occitanie", "Occitanie"), ("PDL", "Pays de la Loire", "Pays de la Loire"),
            ("PAC", "Provence-Alpes-Côte d'Azur", "Provence-Alpes-Côte d'Azur"),
            ("GP", "Guadeloupe", "Guadeloupe"), ("MQ", "Martinique", "Martinique"),
            ("GF", "French Guiana", "Guyane"), ("RE", "Réunion", "La Réunion"), ("YT", "Mayotte", "Mayotte"),
        ],
        "DGFiP (Direction générale des Finances publiques)",
    ),
    "DE": _sub_list(
        "DE",
        [
            ("BW", "Baden-Württemberg", "Bade-Wurtemberg"), ("BY", "Bavaria", "Bavière"), ("BE", "Berlin", "Berlin"),
            ("BB", "Brandenburg", "Brandebourg"), ("HB", "Bremen", "Brême"), ("HH", "Hamburg", "Hambourg"),
            ("HE", "Hesse", "Hesse"), ("MV", "Mecklenburg-Vorpommern", "Mecklembourg-Poméranie-Occidentale"),
            ("NI", "Lower Saxony", "Basse-Saxe"), ("NW", "North Rhine-Westphalia", "Rhénanie-du-Nord-Westphalie"),
            ("RP", "Rhineland-Palatinate", "Rhénanie-Palatinat"), ("SL", "Saarland", "Sarre"),
            ("SN", "Saxony", "Saxe"), ("ST", "Saxony-Anhalt", "Saxe-Anhalt"),
            ("SH", "Schleswig-Holstein", "Schleswig-Holstein"), ("TH", "Thuringia", "Thuringe"),
        ],
        "BZSt & Landesfinanzbehörden",
    ),
    "GB": _sub_list(
        "GB",
        [
            ("ENG", "England", "Angleterre"), ("SCT", "Scotland", "Écosse"),
            ("WLS", "Wales", "Pays de Galles"), ("NIR", "Northern Ireland", "Irlande du Nord"),
        ],
        "HMRC (HM Revenue & Customs)",
    ),
    "ES": _sub_list(
        "ES",
        [
            ("AN", "Andalusia", "Andalousie"), ("AR", "Aragon", "Aragon"), ("AS", "Asturias", "Asturies"),
            ("CN", "Canary Islands", "Îles Canaries"), ("CB", "Cantabria", "Cantabrie"),
            ("CL", "Castile and León", "Castille-et-León"), ("CM", "Castilla-La Mancha", "Castille-La Manche"),
            ("CT", "Catalonia", "Catalogne"), ("VC", "Valencian Community", "Communauté valencienne"),
            ("EX", "Extremadura", "Estrémadure"), ("GA", "Galicia", "Galice"),
            ("IB", "Balearic Islands", "Îles Baléares"), ("RI", "La Rioja", "La Rioja"),
            ("MD", "Madrid", "Communauté de Madrid"), ("MC", "Murcia", "Région de Murcie"),
            ("NC", "Navarre", "Navarre"), ("PV", "Basque Country", "Pays basque"),
        ],
        "AEAT (Agencia Tributaria)",
    ),
    "PT": _sub_list(
        "PT",
        [
            ("01", "Aveiro", "Aveiro"), ("03", "Braga", "Braga"), ("06", "Coimbra", "Coimbra"),
            ("08", "Faro", "Faro"), ("11", "Lisbon", "Lisbonne"), ("13", "Porto", "Porto"),
            ("20", "Azores", "Açores"), ("30", "Madeira", "Madère"),
        ],
        "Autoridade Tributária e Aduaneira (AT)",
    ),
    "IT": _sub_list(
        "IT",
        [
            ("21", "Piedmont", "Piémont"), ("25", "Lombardy", "Lombardie"), ("32", "Trentino-South Tyrol", "Trentin-Haut-Adige"),
            ("34", "Veneto", "Vénétie"), ("42", "Liguria", "Ligurie"), ("45", "Emilia-Romagna", "Émilie-Romagne"),
            ("52", "Tuscany", "Toscane"), ("62", "Lazio", "Latium"), ("72", "Campania", "Campanie"),
            ("75", "Apulia", "Pouilles"), ("82", "Sicily", "Sicile"), ("88", "Sardinia", "Sardaigne"),
        ],
        "Agenzia delle Entrate",
    ),
    "NL": _sub_list(
        "NL",
        [
            ("DR", "Drenthe", "Drenthe"), ("FL", "Flevoland", "Flevoland"), ("FR", "Friesland", "Frise"),
            ("GE", "Gelderland", "Gueldre"), ("GR", "Groningen", "Groningue"), ("LI", "Limburg", "Limbourg"),
            ("NB", "North Brabant", "Brabant-Septentrional"), ("NH", "North Holland", "Hollande-Septentrionale"),
            ("OV", "Overijssel", "Overijssel"), ("UT", "Utrecht", "Utrecht"),
            ("ZE", "Zeeland", "Zélande"), ("ZH", "South Holland", "Hollande-Méridionale"),
        ],
        "Belastingdienst",
    ),
    "GR": _sub_list(
        "GR",
        [
            ("I", "Attica", "Attique"), ("B", "Central Macedonia", "Macédoine-Centrale"),
            ("M", "Crete", "Crète"), ("G", "Western Greece", "Grèce-Occidentale"), ("E", "Thessaly", "Thessalie"),
        ],
        "AADE (Independent Authority for Public Revenue)",
    ),
    "RO": _sub_list(
        "RO",
        [
            ("B", "Bucharest", "Bucarest"), ("CJ", "Cluj", "Cluj"), ("TM", "Timiș", "Timiș"),
            ("IS", "Iași", "Iași"), ("BV", "Brașov", "Brașov"), ("CT", "Constanța", "Constanța"),
        ],
        "ANAF (Agenția Națională de Administrare Fiscală)",
    ),
    "PL": _sub_list(
        "PL",
        [
            ("14", "Masovian", "Mazovie"), ("12", "Lesser Poland", "Petite-Pologne"),
            ("30", "Greater Poland", "Grande-Pologne"), ("24", "Silesian", "Silésie"),
            ("22", "Pomeranian", "Poméranie"), ("02", "Lower Silesian", "Basse-Silésie"),
        ],
        "KAS (Krajowa Administracja Skarbowa)",
    ),
    "CZ": _sub_list(
        "CZ",
        [
            ("10", "Prague", "Prague"), ("20", "Central Bohemian", "Bohême-Centrale"),
            ("64", "South Moravian", "Moravie-du-Sud"), ("80", "Moravian-Silesian", "Moravie-Silésie"),
        ],
        "Finanční správa ČR",
    ),
    "SE": _sub_list(
        "SE",
        [
            ("AB", "Stockholm", "Stockholm"), ("O", "Västra Götaland", "Västra Götaland"),
            ("M", "Skåne", "Scanie"), ("C", "Uppsala", "Uppsala"), ("E", "Östergötland", "Östergötland"),
        ],
        "Skatteverket",
    ),
    "CH": _sub_list(
        "CH",
        [
            ("ZH", "Zurich", "Zurich"), ("BE", "Bern", "Berne"), ("GE", "Geneva", "Genève"),
            ("VD", "Vaud", "Vaud"), ("BS", "Basel-Stadt", "Bâle-Ville"), ("ZG", "Zug", "Zoug"),
            ("TI", "Ticino", "Tessin"), ("LU", "Lucerne", "Lucerne"), ("VS", "Valais", "Valais"),
        ],
        "ESTV / AFC (Swiss Federal & Cantonal Tax Administrations)",
    ),
    "UA": _sub_list(
        "UA",
        [
            ("30", "Kyiv", "Kyiv"), ("46", "Lviv", "Lviv"), ("12", "Dnipropetrovsk", "Dnipropetrovsk"),
            ("51", "Odesa", "Odessa"), ("63", "Kharkiv", "Kharkiv"),
        ],
        "State Tax Service of Ukraine (DPS)",
    ),
    "GE": _sub_list(
        "GE",
        [
            ("TB", "Tbilisi", "Tbilissi"), ("AJ", "Adjara", "Adjarie"), ("IM", "Imereti", "Iméréthie"), ("KA", "Kakheti", "Kakhétie"),
        ],
        "Revenue Service of Georgia (rs.ge)",
    ),
    "AM": _sub_list(
        "AM",
        [
            ("ER", "Yerevan", "Erevan"), ("KT", "Kotayk", "Kotayk"), ("SH", "Shirak", "Shirak"),
        ],
        "State Revenue Committee of Armenia (SRC)",
    ),
    "TR": _sub_list(
        "TR",
        [
            ("34", "Istanbul", "Istanbul"), ("06", "Ankara", "Ankara"), ("35", "Izmir", "Izmir"),
            ("16", "Bursa", "Bursa"), ("07", "Antalya", "Antalya"),
        ],
        "GİB (Gelir İdaresi Başkanlığı)",
    ),
    "JP": _sub_list(
        "JP",
        [
            ("13", "Tokyo", "Tokyo"), ("27", "Osaka", "Osaka"), ("14", "Kanagawa", "Kanagawa"),
            ("23", "Aichi", "Aichi"), ("01", "Hokkaido", "Hokkaidō"), ("40", "Fukuoka", "Fukuoka"),
        ],
        "NTA (National Tax Agency Japan)",
    ),
    "CN": _sub_list(
        "CN",
        [
            ("BJ", "Beijing", "Pékin"), ("SH", "Shanghai", "Shanghai"), ("GD", "Guangdong", "Guangdong"),
            ("ZJ", "Zhejiang", "Zhejiang"), ("JS", "Jiangsu", "Jiangsu"), ("SC", "Sichuan", "Sichuan"),
        ],
        "STA (State Taxation Administration of China)",
    ),
    "KR": _sub_list(
        "KR",
        [
            ("11", "Seoul", "Séoul"), ("26", "Busan", "Busan"), ("41", "Gyeonggi-do", "Gyeonggi"), ("28", "Incheon", "Incheon"),
        ],
        "NTS (National Tax Service Korea)",
    ),
    "IN": _sub_list(
        "IN",
        [
            ("MH", "Maharashtra", "Maharashtra"), ("DL", "Delhi", "Delhi"), ("KA", "Karnataka", "Karnataka"),
            ("TN", "Tamil Nadu", "Tamil Nadu"), ("GJ", "Gujarat", "Gujarat"), ("WB", "West Bengal", "Bengale-Occidental"),
            ("TG", "Telangana", "Telangana"), ("UP", "Uttar Pradesh", "Uttar Pradesh"),
        ],
        "CBDT & CBIC (Income Tax & GST Council)",
    ),
    "BD": _sub_list("BD", [("C", "Dhaka", "Dacca"), ("B", "Chattogram", "Chittagong"), ("G", "Sylhet", "Sylhet")], "NBR (National Board of Revenue)"),
    "PK": _sub_list("PK", [("PB", "Punjab", "Pendjab"), ("SD", "Sindh", "Sind"), ("IS", "Islamabad", "Islamabad"), ("KP", "Khyber Pakhtunkhwa", "Khyber Pakhtunkhwa")], "FBR (Federal Board of Revenue)"),
    "NP": _sub_list("NP", [("P3", "Bagmati", "Bagmati"), ("P1", "Koshi", "Koshi"), ("P4", "Gandaki", "Gandaki")], "IRD (Inland Revenue Department Nepal)"),
    "VN": _sub_list("VN", [("HN", "Hanoi", "Hanoï"), ("SG", "Ho Chi Minh City", "Hô Chi Minh-Ville"), ("DN", "Da Nang", "Da Nang")], "General Department of Taxation Vietnam"),
    "TH": _sub_list("TH", [("10", "Bangkok", "Bangkok"), ("50", "Chiang Mai", "Chiang Mai"), ("20", "Chonburi", "Chonburi"), ("83", "Phuket", "Phuket")], "Revenue Department of Thailand"),
    "ID": _sub_list("ID", [("JK", "Jakarta", "Jakarta"), ("JB", "West Java", "Java occidental"), ("JI", "East Java", "Java oriental"), ("BA", "Bali", "Bali")], "DJP (Direktorat Jenderal Pajak)"),
    "MY": _sub_list("MY", [("14", "Kuala Lumpur", "Kuala Lumpur"), ("10", "Selangor", "Selangor"), ("07", "Penang", "Penang"), ("01", "Johor", "Johor")], "LHDN (Inland Revenue Board Malaysia)"),
    "PH": _sub_list("PH", [("00", "Metro Manila", "Grand Manille"), ("07", "Central Visayas", "Visayas centrales"), ("11", "Davao Region", "Région de Davao")], "BIR (Bureau of Internal Revenue)"),
    "KH": _sub_list("KH", [("12", "Phnom Penh", "Phnom Penh"), ("17", "Siem Reap", "Siem Reap"), ("18", "Preah Sihanouk", "Sihanoukville")], "GDT (General Department of Taxation Cambodia)"),
    "MN": _sub_list("MN", [("1", "Ulaanbaatar", "Oulan-Bator"), ("035", "Orkhon", "Orkhon")], "MTA (Mongolian Tax Administration)"),
    "AU": _sub_list(
        "AU",
        [
            ("NSW", "New South Wales", "Nouvelle-Galles du Sud"), ("VIC", "Victoria", "Victoria"),
            ("QLD", "Queensland", "Queensland"), ("WA", "Western Australia", "Australie-Occidentale"),
            ("SA", "South Australia", "Australie-Méridionale"), ("TAS", "Tasmania", "Tasmanie"),
            ("ACT", "Australian Capital Territory", "Territoire de la capitale australienne"),
            ("NT", "Northern Territory", "Territoire du Nord"),
        ],
        "ATO (Australian Taxation Office)",
    ),
    "NZ": _sub_list(
        "NZ",
        [
            ("AUK", "Auckland", "Auckland"), ("WGN", "Wellington", "Wellington"),
            ("CAN", "Canterbury", "Canterbury"), ("OTA", "Otago", "Otago"),
        ],
        "IRD (Inland Revenue New Zealand)",
    ),
    "EG": _sub_list("EG", [("C", "Cairo", "Le Caire"), ("ALX", "Alexandria", "Alexandrie"), ("GZ", "Giza", "Gizeh")], "ETA (Egyptian Tax Authority)"),
    "IL": _sub_list("IL", [("TA", "Tel Aviv", "Tel-Aviv"), ("JM", "Jerusalem", "Jérusalem"), ("M", "Central District", "District centre"), ("HA", "Haifa", "Haïfa")], "Israel Tax Authority"),
    "MA": _sub_list("MA", [("06", "Casablanca-Settat", "Casablanca-Settat"), ("04", "Rabat-Salé-Kénitra", "Rabat-Salé-Kénitra"), ("07", "Marrakech-Safi", "Marrakech-Safi"), ("01", "Tanger-Tétouan-Al Hoceïma", "Tanger-Tétouan-Al Hoceïma")], "DGI (Direction Générale des Impôts Maroc)"),
    "ZA": _sub_list("ZA", [("GP", "Gauteng", "Gauteng"), ("WC", "Western Cape", "Cap-Occidental"), ("KZN", "KwaZulu-Natal", "KwaZulu-Natal")], "SARS (South African Revenue Service)"),
    "KE": _sub_list("KE", [("30", "Nairobi", "Nairobi"), ("28", "Mombasa", "Mombasa"), ("22", "Kiambu", "Kiambu")], "KRA (Kenya Revenue Authority)"),
    "ET": _sub_list("ET", [("AA", "Addis Ababa", "Addis-Abeba"), ("OR", "Oromia", "Oromia"), ("AM", "Amhara", "Amhara")], "Ministry of Revenues Ethiopia"),
    # Additional countries from canonical locales catalog
    "BR": _sub_list("BR", [("SP", "São Paulo", "São Paulo"), ("RJ", "Rio de Janeiro", "Rio de Janeiro"), ("MG", "Minas Gerais", "Minas Gerais"), ("DF", "Distrito Federal", "District fédéral")], "Receita Federal do Brasil"),
    "RU": _sub_list("RU", [("MOW", "Moscow", "Moscou"), ("SPE", "Saint Petersburg", "Saint-Pétersbourg"), ("MOS", "Moscow Oblast", "Oblast de Moscou")], "FNS (Federal Tax Service)"),
    "SA": _sub_list("SA", [("01", "Riyadh", "Riyad"), ("02", "Makkah", "La Mecque"), ("04", "Eastern Province", "Province de l'Est")], "ZATCA"),
    "IR": _sub_list("IR", [("23", "Tehran", "Téhéran"), ("10", "Isfahan", "Ispahan"), ("07", "Fars", "Fars")], "INTA (Iranian National Tax Administration)"),
    "LK": _sub_list("LK", [("1", "Western Province", "Province de l'Ouest"), ("2", "Central Province", "Province du Centre")], "IRD Sri Lanka"),
    "MM": _sub_list("MM", [("06", "Yangon", "Rangoun"), ("04", "Mandalay", "Mandalay"), ("18", "Naypyidaw", "Naypyidaw")], "IRD Myanmar"),
    "NG": _sub_list("NG", [("LA", "Lagos", "Lagos"), ("FC", "Abuja FCT", "Abuja"), ("RI", "Rivers", "Rivers")], "FIRS (Federal Inland Revenue Service)"),
}


# ---------------------------------------------------------------------------
# Country Specifications (all 42 onboarding countries + locale catalog union)
# ---------------------------------------------------------------------------

def _spec(
    code: str,
    name_en: str,
    name_fr: str,
    currency: str,
    authority: str,
    indirect: str,
    std: str,
    sub_en: str,
    sub_fr: str,
    url: str,
    langs: tuple[str, ...],
    *,
    coverage: str = "catalog_registered_pending_rules",
    fy_default: str = "Jan 1 - Dec 31",
    configured: bool = True,
    regulatory_validated: bool | None = None,
) -> CountryTaxSpec:
    is_regulatory_validated = (
        code.upper() in explicit_regulatory_validated_countries()
        if regulatory_validated is None
        else regulatory_validated
    )
    return CountryTaxSpec(
        country_code=code,
        name_en=name_en,
        name_fr=name_fr,
        currency_code=currency,
        tax_authority=authority,
        indirect_tax_label=indirect,
        accounting_standard=std,
        coverage_status=coverage,
        supports_fiscal_engine=coverage == "full_rules_validated",
        subdivision_label_en=sub_en,
        subdivision_label_fr=sub_fr,
        fiscal_year_default=fy_default,
        supported_languages_hint=langs,
        official_reference_url=url,
        configured=configured,
        regulatory_validated=is_regulatory_validated,
    )


_BASE_COUNTRIES: list[CountryTaxSpec] = [
    _spec("CA", "Canada", "Canada", "CAD", "CRA & Revenu Québec", "GST / HST / QST (TPS/TVH/TVQ)", "ASPE / IFRS", "Province / Territory", "Province / Territoire", "https://www.canada.ca/en/revenue-agency.html", ("fr", "en"), coverage="full_rules_validated"),
    _spec("US", "United States", "États-Unis", "USD", "IRS & State Tax Agencies", "Sales & Use Tax", "US GAAP", "State / District", "État / District", "https://www.irs.gov", ("en", "es")),
    _spec("MX", "Mexico", "Mexique", "MXN", "SAT", "IVA (16%)", "NIF México / IFRS", "State", "État", "https://www.sat.gob.mx", ("es",)),
    _spec("ES", "Spain", "Espagne", "EUR", "AEAT", "IVA (21%)", "PGC España", "Autonomous Community", "Communauté autonome", "https://sede.agenciatributaria.gob.es", ("es",)),
    _spec("PT", "Portugal", "Portugal", "EUR", "Autoridade Tributária", "IVA (23%)", "SNC Portugal", "District / Region", "District / Région", "https://www.portaldasfinancas.gov.pt", ("pt",)),
    _spec("FR", "France", "France", "EUR", "DGFiP", "TVA (20%)", "PCG France", "Region / Territory", "Région / Territoire", "https://www.impots.gouv.fr", ("fr-FR", "fr")),
    _spec("DE", "Germany", "Allemagne", "EUR", "BZSt & Finanzamt", "USt / MwSt (19%)", "HGB / IFRS", "Federal State (Land)", "Land / État fédéré", "https://www.bzst.de", ("de",)),
    _spec("IT", "Italy", "Italie", "EUR", "Agenzia delle Entrate", "IVA (22%)", "OIC / IFRS", "Region", "Région", "https://www.agenziaentrate.gov.it", ("it",)),
    _spec("NL", "Netherlands", "Pays-Bas", "EUR", "Belastingdienst", "BTW (21%)", "Dutch GAAP / IFRS", "Province", "Province", "https://www.belastingdienst.nl", ("nl",)),
    _spec("GR", "Greece", "Grèce", "EUR", "AADE", "FPA / VAT (24%)", "Greek GAAP / IFRS", "Region", "Région", "https://www.aade.gr", ("el",)),
    _spec("RO", "Romania", "Roumanie", "RON", "ANAF", "TVA (19%)", "OMFP / IFRS", "County / Municipality", "Județ / Municipalité", "https://www.anaf.ro", ("ro",)),
    _spec("PL", "Poland", "Pologne", "PLN", "KAS", "VAT (23%)", "UoR Poland / IFRS", "Voivodeship", "Voïvodie", "https://www.podatki.gov.pl", ("pl",)),
    _spec("CZ", "Czechia", "Tchéquie", "CZK", "Finanční správa", "DPH (21%)", "CAS / IFRS", "Region", "Région", "https://www.financnisprava.cz", ("cs",)),
    _spec("SE", "Sweden", "Suède", "SEK", "Skatteverket", "Moms (25%)", "K3 / IFRS", "County (Län)", "Comté (Län)", "https://www.skatteverket.se", ("sv",)),
    _spec("GB", "United Kingdom", "Royaume-Uni", "GBP", "HMRC", "VAT (20%)", "UK GAAP (FRS 102)", "Nation", "Nation constitutive", "https://www.gov.uk/government/organisations/hm-revenue-customs", ("en-GB", "en"), fy_default="Apr 6 - Apr 5"),
    _spec("CH", "Switzerland", "Suisse", "CHF", "ESTV / AFC", "TVA / MWST (8.1%)", "Swiss CO / FER", "Canton", "Canton", "https://www.estv.admin.ch", ("de", "fr", "it")),
    _spec("UA", "Ukraine", "Ukraine", "UAH", "DPS Ukraine", "PDV / VAT (20%)", "UAS / IFRS", "Oblast / City", "Oblast / Ville", "https://tax.gov.ua", ("uk",)),
    _spec("GE", "Georgia", "Géorgie", "GEL", "Revenue Service (rs.ge)", "VAT / დღგ (18%)", "IFRS", "Region / Republic", "Région / République", "https://www.rs.ge", ("ka",)),
    _spec("AM", "Armenia", "Arménie", "AMD", "SRC Armenia", "VAT / ԱԱՀ (20%)", "IFRS", "Province (Marz)", "Province (Marz)", "https://www.petekamutner.am", ("hy",)),
    _spec("TR", "Turkey", "Turquie", "TRY", "GİB", "KDV (20%)", "TMS / TFRS", "Province", "Province", "https://www.gib.gov.tr", ("tr",)),
    _spec("JP", "Japan", "Japon", "JPY", "NTA Japan", "Consumption Tax (10%)", "J-GAAP / IFRS", "Prefecture", "Préfecture", "https://www.nta.go.jp", ("ja",), fy_default="Apr 1 - Mar 31"),
    _spec("CN", "China", "Chine", "CNY", "STA China", "VAT (13%)", "CAS China", "Province / Municipality", "Province / Municipalité", "https://www.chinatax.gov.cn", ("zh-CN", "zh-TW")),
    _spec("KR", "South Korea", "Corée du Sud", "KRW", "NTS Korea", "VAT (10%)", "K-IFRS", "Province / Special City", "Province / Ville spéciale", "https://www.nts.go.kr", ("ko",)),
    _spec("IN", "India", "Inde", "INR", "CBDT / CBIC", "GST (5%–28%)", "Ind AS", "State / Union Territory", "État / Territoire", "https://www.incometax.gov.in", ("hi", "en"), fy_default="Apr 1 - Mar 31"),
    _spec("BD", "Bangladesh", "Bangladesh", "BDT", "NBR Bangladesh", "VAT / Mushak (15%)", "IFRS / IAS", "Division", "Division", "https://nbr.gov.bd", ("bn",), fy_default="Jul 1 - Jun 30"),
    _spec("PK", "Pakistan", "Pakistan", "PKR", "FBR Pakistan", "Sales Tax (18%)", "IFRS", "Province / Territory", "Province / Territoire", "https://www.fbr.gov.pk", ("ur",), fy_default="Jul 1 - Jun 30"),
    _spec("NP", "Nepal", "Népal", "NPR", "IRD Nepal", "VAT (13%)", "NFRS", "Province", "Province", "https://ird.gov.np", ("ne",), fy_default="Jul 16 - Jul 15"),
    _spec("VN", "Vietnam", "Viêt Nam", "VND", "GDT Vietnam", "VAT / GTGT (10%)", "VAS", "Municipality / Province", "Municipalité / Province", "https://www.gdt.gov.vn", ("vi",)),
    _spec("TH", "Thailand", "Thaïlande", "THB", "Revenue Dept Thailand", "VAT (7%)", "TFRS", "Province", "Province", "https://www.rd.go.th", ("th",)),
    _spec("ID", "Indonesia", "Indonésie", "IDR", "DJP Indonesia", "PPN / VAT (11%)", "SAK / PSAK", "Province", "Province", "https://www.pajak.go.id", ("id",)),
    _spec("MY", "Malaysia", "Malaisie", "MYR", "LHDN Malaysia", "SST (6%–8%)", "MFRS", "State / Territory", "État / Territoire", "https://www.hasil.gov.my", ("ms",)),
    _spec("PH", "Philippines", "Philippines", "PHP", "BIR Philippines", "VAT (12%)", "PFRS", "Region", "Région", "https://www.bir.gov.ph", ("tl",)),
    _spec("KH", "Cambodia", "Cambodge", "KHR", "GDT Cambodia", "VAT (10%)", "CIFRS", "Province / Municipality", "Province / Municipalité", "https://www.tax.gov.kh", ("km",)),
    _spec("MN", "Mongolia", "Mongolie", "MNT", "MTA Mongolia", "VAT (10%)", "IFRS", "Province / Capital", "Province / Capitale", "https://www.mta.mn", ("mn",)),
    _spec("AU", "Australia", "Australie", "AUD", "ATO", "GST (10%)", "AASB / IFRS", "State / Territory", "État / Territoire", "https://www.ato.gov.au", ("en",), fy_default="Jul 1 - Jun 30"),
    _spec("NZ", "New Zealand", "Nouvelle-Zélande", "NZD", "Inland Revenue (IRD)", "GST (15%)", "NZ IFRS", "Region", "Région", "https://www.ird.govt.nz", ("en",), fy_default="Apr 1 - Mar 31"),
    _spec("EG", "Egypt", "Égypte", "EGP", "ETA Egypt", "VAT (14%)", "EAS", "Governorate", "Gouvernorat", "https://www.eta.gov.eg", ("ar",), fy_default="Jul 1 - Jun 30"),
    _spec("IL", "Israel", "Israël", "ILS", "Israel Tax Authority", "Ma'am / VAT (18%)", "IFRS / Israeli GAAP", "District", "District", "https://www.gov.il/en/departments/israel_tax_authority", ("he",)),
    _spec("MA", "Morocco", "Maroc", "MAD", "DGI Maroc", "TVA (20%)", "CGNC Maroc", "Region", "Région", "https://www.tax.gov.ma", ("fr", "ar")),
    _spec("ZA", "South Africa", "Afrique du Sud", "ZAR", "SARS", "VAT (15%)", "IFRS / IFRS for SMEs", "Province", "Province", "https://www.sars.gov.za", ("en", "sw")),
    _spec("KE", "Kenya", "Kenya", "KES", "KRA", "VAT (16%)", "IFRS", "County", "Comté", "https://www.kra.go.ke", ("sw", "en")),
    _spec("ET", "Ethiopia", "Éthiopie", "ETB", "Ministry of Revenues", "VAT (15%)", "IFRS", "Region / City", "Région / Ville", "https://www.mor.gov.et", ("am",)),
    _spec("BR", "Brazil", "Brésil", "BRL", "Receita Federal", "IBS / CBS / ICMS", "CPC / IFRS", "State (UF)", "État (UF)", "https://www.gov.br/receitafederal", ("pt",)),
    _spec("RU", "Russia", "Russie", "RUB", "FNS Russia", "NDS / VAT (20%)", "RAS", "Federal Subject", "Sujet fédéral", "https://www.nalog.gov.ru", ("ru",)),
    _spec("SA", "Saudi Arabia", "Arabie saoudite", "SAR", "ZATCA", "VAT (15%)", "SOCPA / IFRS", "Region", "Région", "https://zatca.gov.sa", ("ar",)),
    _spec("IR", "Iran", "Iran", "IRR", "INTA Iran", "VAT (10%)", "Iranian Accounting Standards", "Province", "Province", "https://www.intamedia.ir", ("fa",)),
    _spec("LK", "Sri Lanka", "Sri Lanka", "LKR", "IRD Sri Lanka", "VAT (18%)", "SLFRS", "Province", "Province", "https://www.ird.gov.lk", ("si", "ta"), fy_default="Apr 1 - Mar 31"),
    _spec("MM", "Myanmar", "Myanmar", "MMK", "IRD Myanmar", "Commercial Tax (5%)", "MFRS", "Region / State", "Région / État", "https://www.ird.gov.mm", ("my",), fy_default="Apr 1 - Mar 31"),
    _spec("NG", "Nigeria", "Nigeria", "NGN", "FIRS Nigeria", "VAT (7.5%)", "IFRS", "State / FCT", "État / FCT", "https://www.firs.gov.ng", ("ha", "yo", "en")),
]


def _build_registry() -> dict[str, CountryTaxSpec]:
    validated = list_validated_pack_countries()
    regulatory_codes = explicit_regulatory_validated_countries()
    registry: dict[str, CountryTaxSpec] = {}
    for item in _BASE_COUNTRIES:
        cov = "full_rules_validated" if item.country_code in validated else "catalog_registered_pending_rules"
        registry[item.country_code] = CountryTaxSpec(
            country_code=item.country_code,
            name_en=item.name_en,
            name_fr=item.name_fr,
            currency_code=item.currency_code,
            tax_authority=item.tax_authority,
            indirect_tax_label=item.indirect_tax_label,
            accounting_standard=item.accounting_standard,
            coverage_status=cov,
            supports_fiscal_engine=(cov == "full_rules_validated"),
            subdivision_label_en=item.subdivision_label_en,
            subdivision_label_fr=item.subdivision_label_fr,
            fiscal_year_default=item.fiscal_year_default,
            supported_languages_hint=item.supported_languages_hint,
            official_reference_url=item.official_reference_url,
            configured=True,
            regulatory_validated=item.country_code in regulatory_codes,
        )
    # Automatically absorb any country added later in backend/app/core/locale_catalog.py
    for loc in LOCALES:
        code = (loc.country_code or "").upper().strip()
        if code and code not in registry:
            cov = "full_rules_validated" if code in validated else "catalog_registered_pending_rules"
            registry[code] = _spec(
                code,
                loc.country or code,
                loc.country or code,
                loc.currency_code or "USD",
                f"National Tax Authority ({loc.country or code})",
                "VAT / Indirect Tax",
                "IFRS",
                "Region / State",
                "Région / État",
                "",
                (loc.locale,),
                coverage=cov,
            )
    return registry


COUNTRY_TAX_REGISTRY: dict[str, CountryTaxSpec] = _build_registry()


_CA_PROV_ALIASES: dict[str, str] = {
    "qc": "CA-QC", "quebec": "CA-QC", "québec": "CA-QC",
    "on": "CA-ON", "ontario": "CA-ON",
    "bc": "CA-BC", "british columbia": "CA-BC", "colombie-britannique": "CA-BC",
    "ab": "CA-AB", "alberta": "CA-AB",
    "mb": "CA-MB", "manitoba": "CA-MB",
    "sk": "CA-SK", "saskatchewan": "CA-SK",
    "ns": "CA-NS", "nova scotia": "CA-NS", "nouvelle-écosse": "CA-NS",
    "nb": "CA-NB", "new brunswick": "CA-NB", "nouveau-brunswick": "CA-NB",
    "nl": "CA-NL", "newfoundland": "CA-NL", "terre-neuve": "CA-NL",
    "pe": "CA-PE", "pei": "CA-PE", "prince edward island": "CA-PE",
    "nt": "CA-NT", "northwest territories": "CA-NT",
    "nu": "CA-NU", "nunavut": "CA-NU",
    "yt": "CA-YT", "yukon": "CA-YT",
}


def normalize_country_code(raw: str | None) -> str:
    val = (raw or "").strip()
    if not val:
        return "CA"
    up = val.upper()
    if up in COUNTRY_TAX_REGISTRY:
        return up
    low = val.casefold()
    for code, spec in COUNTRY_TAX_REGISTRY.items():
        if spec.name_en.casefold() == low or spec.name_fr.casefold() == low:
            return code
    if any(tok in low for tok in ("canada", "québec", "quebec")):
        return "CA"
    if any(tok in low for tok in ("united states", "usa", "états-unis", "etats-unis")):
        return "US"
    if any(tok in low for tok in ("united kingdom", "royaume-uni", "uk")):
        return "GB"
    return up if len(up) == 2 else "XX"


def normalize_subdivision_code(country_code: str, raw: str | None) -> str | None:
    subs = SUBDIVISIONS_BY_COUNTRY.get(country_code, ())
    if not subs:
        return None
    val = (raw or "").strip()
    if not val:
        return None
    up = val.upper()
    for s in subs:
        if s.code.upper() == up or s.code.upper().endswith(f"-{up}"):
            return s.code
    low = val.casefold()
    if country_code == "CA" and low in _CA_PROV_ALIASES:
        return _CA_PROV_ALIASES[low]
    for s in subs:
        if s.name_en.casefold() == low or s.name_fr.casefold() == low:
            return s.code
    return None


def list_countries(search: str | None = None, include_subdivisions: bool = True) -> list[dict[str, Any]]:
    q = (search or "").strip().casefold()
    items = sorted(
        COUNTRY_TAX_REGISTRY.values(),
        key=lambda c: (0 if c.supports_fiscal_engine else 1, c.name_en),
    )
    results: list[dict[str, Any]] = []
    for item in items:
        if q:
            hay = " ".join(
                [item.country_code, item.name_en, item.name_fr, item.tax_authority, item.currency_code]
            ).casefold()
            if q not in hay:
                continue
        results.append(item.to_dict(include_subdivisions=include_subdivisions))
    return results


def get_country(country_code: str) -> CountryTaxSpec | None:
    return COUNTRY_TAX_REGISTRY.get((country_code or "").upper().strip())


def list_subdivisions(country_code: str) -> list[dict[str, str]]:
    code = normalize_country_code(country_code)
    return [s.to_dict() for s in SUBDIVISIONS_BY_COUNTRY.get(code, ())]


def resolve_company_jurisdiction(
    company: Any,
    legal_profile: Any = None,
    *,
    override_country: str | None = None,
    override_subdivision: str | None = None,
) -> dict[str, Any]:
    raw_country = (
        override_country
        or (getattr(legal_profile, "country", None) if legal_profile else None)
        or getattr(company, "country", None)
        or "CA"
    )
    country_code = normalize_country_code(raw_country)
    spec = COUNTRY_TAX_REGISTRY.get(country_code) or _spec(
        country_code,
        str(raw_country),
        str(raw_country),
        getattr(company, "currency_code", None) or "USD",
        "National Tax Authority (Unregistered)",
        "Indirect Tax / VAT",
        "IFRS",
        "Subdivision / Region",
        "Subdivision / Région",
        "",
        (),
        configured=False,
    )

    raw_sub = (
        override_subdivision
        or (getattr(legal_profile, "province_state", None) if legal_profile else None)
        or (getattr(legal_profile, "registered_address_state_province", None) if legal_profile else None)
    )
    sub_code = normalize_subdivision_code(spec.country_code, raw_sub)
    sub_obj = next((s for s in SUBDIVISIONS_BY_COUNTRY.get(spec.country_code, ()) if s.code == sub_code), None)

    return {
        **spec.to_dict(include_subdivisions=False),
        "subdivision_code": sub_code,
        "subdivision_name_en": sub_obj.name_en if sub_obj else None,
        "subdivision_name_fr": sub_obj.name_fr if sub_obj else None,
        "local_authority": sub_obj.local_authority if sub_obj else spec.tax_authority,
        "subdivision_tax_system": sub_obj.subdivision_tax_system if sub_obj else "standard",
        "available_subdivisions": list_subdivisions(spec.country_code),
    }
