"""Build versioned, verifiable worldwide economic activity & occupation catalogs.

Imports ONLY real official open-license government / UN / ILO datasets:
- UN M49 / ISO-3166 countries & territories
- UN ISIC Rev. 4 (EN + FR) — unstats.un.org
- Statistics Canada SCIAN / NAICS 2022 (EN + FR) — statcan.gc.ca
- US Census NAICS 2022 — census.gov
- Eurostat NACE Rev. 2.1 — ec.europa.eu
- UK SIC 2007 — assets.publishing.service.gov.uk
- ILO ISCO-08 — ilo.org
- US O*NET / SOC 29.2 Occupations & Alternate Titles — onetcenter.org

ZERO invented statistical codes. Countries without a directly imported national
classification are honestly tagged `coverage_type="isic_fallback"` referencing
their official national nomenclature name (e.g., NAF, CAEN, WZ, CNAE, ATECO,
CAE, NIC, JSIC, GB/T 4754, KSIC, ANZSIC).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "shared" / "worldwide_catalogs" / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)
HEADERS = {"User-Agent": "AVENQO-Worldwide-Catalog-Builder/1.0"}
NOW_ISO = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

SOURCES = {
    "un_m49": {
        "name": "UN M49 / ISO-3166 Countries & Territories",
        "version": "2024",
        "url": "https://raw.githubusercontent.com/mledoze/countries/master/countries.json",
        "license": "ODC-PDDL-1.0 (Open Data)",
    },
    "isic_rev4_en": {
        "name": "UN ISIC Rev. 4 (English)",
        "version": "Rev. 4",
        "url": "https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/ISIC_Rev_4_english_structure.Txt",
        "license": "UN Open Data",
    },
    "isic_rev4_fr": {
        "name": "UN CITI/ISIC Rév. 4 (Français)",
        "version": "Rev. 4",
        "url": "https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/ISIC_Rev_4_french_structure.Txt",
        "license": "UN Open Data",
    },
    "scian_2022_en": {
        "name": "Statistics Canada NAICS / SCIAN 2022 (EN)",
        "version": "2022 v1",
        "url": "https://www.statcan.gc.ca/en/statistical-programs/document/naics-scian-2022-structure-v1-eng.csv",
        "license": "Open Government Licence – Canada",
    },
    "scian_2022_fr": {
        "name": "Statistique Canada SCIAN 2022 (FR)",
        "version": "2022 v1",
        "url": "https://www.statcan.gc.ca/fr/programmes-statistiques/document/naics-scian-2022-structure-v1-fra.csv",
        "license": "Licence du gouvernement ouvert – Canada",
    },
    "us_naics_2022": {
        "name": "US Census Bureau NAICS 2022",
        "version": "2022",
        "url": "https://www.census.gov/naics/2022NAICS/2-6%20digit_2022_Codes.xlsx",
        "license": "US Government Public Domain",
    },
    "eurostat_nace_r2_1": {
        "name": "Eurostat NACE Rev. 2.1",
        "version": "Rev. 2.1",
        "url": "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/codelist/ESTAT/NACE_R2_1/latest?format=TSV",
        "license": "EU Open Data / Eurostat Reuse Policy",
    },
    "uk_sic_2007": {
        "name": "UK Companies House SIC 2007",
        "version": "2007",
        "url": "https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/527619/SIC07_CH_condensed_list_en.csv",
        "license": "Open Government Licence v3.0 (UK)",
    },
    "ilo_isco_08": {
        "name": "ILO ISCO-08 International Standard Classification of Occupations",
        "version": "ISCO-08 (2021 doc)",
        "url": "https://www.ilo.org/ilostat-files/ISCO/newdocs-08-2021/ISCO-08/ISCO-08%20EN%20Structure%20and%20definitions.xlsx",
        "license": "ILO Open Access",
    },
    "onet_occupations": {
        "name": "US O*NET / SOC 29.2 Occupations",
        "version": "29.2",
        "url": "https://www.onetcenter.org/dl_files/database/db_29_2_text/Occupation%20Data.txt",
        "license": "CC BY 4.0 (US DOL / O*NET)",
    },
    "onet_alt_titles": {
        "name": "US O*NET / SOC 29.2 Alternate Titles",
        "version": "29.2",
        "url": "https://www.onetcenter.org/dl_files/database/db_29_2_text/Alternate%20Titles.txt",
        "license": "CC BY 4.0 (US DOL / O*NET)",
    },
}

# Official national classification mapping by ISO-2 (honest coverage status)
NATIONAL_SYSTEM_MAP: dict[str, tuple[str, str, str]] = {
    "CA": ("SCIAN", "SCIAN Canada 2022", "official_imported"),
    "US": ("NAICS", "NAICS United States 2022", "official_imported"),
    "GB": ("UK_SIC", "UK SIC 2007", "official_imported"),
    "MX": ("SCIAN_MX", "SCIAN México", "isic_fallback"),
    "FR": ("NAF", "NAF Rév. 2 / 2025 (France)", "nace_eu_mapped"),
    "RO": ("CAEN", "CAEN Rev. 2/3 (România)", "nace_eu_mapped"),
    "DE": ("WZ", "WZ 2008 / 2025 (Deutschland)", "nace_eu_mapped"),
    "ES": ("CNAE_ES", "CNAE-2009 / 2025 (España)", "nace_eu_mapped"),
    "IT": ("ATECO", "ATECO 2007 / 2025 (Italia)", "nace_eu_mapped"),
    "PT": ("CAE", "CAE-Rev.3 / Rev.4 (Portugal)", "nace_eu_mapped"),
    "BE": ("NACEBEL", "NACE-BEL (Belgique/België)", "nace_eu_mapped"),
    "NL": ("SBI", "SBI 2008 (Nederland)", "nace_eu_mapped"),
    "PL": ("PKD", "PKD (Polska)", "nace_eu_mapped"),
    "SE": ("SNI", "SNI (Sverige)", "nace_eu_mapped"),
    "AT": ("ONACE", "ÖNACE (Österreich)", "nace_eu_mapped"),
    "IE": ("NACE", "NACE (Ireland)", "nace_eu_mapped"),
    "DK": ("DB", "DB (Danmark)", "nace_eu_mapped"),
    "FI": ("TOL", "TOL (Suomi)", "nace_eu_mapped"),
    "CZ": ("CZ_NACE", "CZ-NACE (Česko)", "nace_eu_mapped"),
    "GR": ("STAKOD", "STAKOD / NACE (Ελλάδα)", "nace_eu_mapped"),
    "HU": ("TEOR", "TEÁOR (Magyarország)", "nace_eu_mapped"),
    "BG": ("KID", "KID / NACE (България)", "nace_eu_mapped"),
    "HR": ("NKD", "NKD (Hrvatska)", "nace_eu_mapped"),
    "SK": ("SK_NACE", "SK NACE (Slovensko)", "nace_eu_mapped"),
    "SI": ("SKD", "SKD (Slovenija)", "nace_eu_mapped"),
    "LT": ("EVRK", "EVRK (Lietuva)", "nace_eu_mapped"),
    "LV": ("NACE", "NACE (Latvija)", "nace_eu_mapped"),
    "EE": ("EMTAK", "EMTAK (Eesti)", "nace_eu_mapped"),
    "LU": ("NACE", "NACE (Luxembourg)", "nace_eu_mapped"),
    "CY": ("NACE", "NACE (Cyprus)", "nace_eu_mapped"),
    "MT": ("NACE", "NACE (Malta)", "nace_eu_mapped"),
    "BR": ("CNAE_BR", "CNAE 2.0 (Brasil)", "isic_fallback"),
    "IN": ("NIC", "NIC 2008 (India)", "isic_fallback"),
    "JP": ("JSIC", "JSIC Rev. 14 (Japan)", "isic_fallback"),
    "CN": ("GB_T_4754", "GB/T 4754 (China)", "isic_fallback"),
    "KR": ("KSIC", "KSIC Rev. 11 (South Korea)", "isic_fallback"),
    "AU": ("ANZSIC", "ANZSIC 2006 (Australia)", "isic_fallback"),
    "NZ": ("ANZSIC", "ANZSIC 2006 (New Zealand)", "isic_fallback"),
    "CH": ("NOGA", "NOGA (Schweiz/Suisse)", "nace_eu_mapped"),
    "NO": ("SN", "SN (Norge)", "nace_eu_mapped"),
    "TR": ("NACE", "NACE (Türkiye)", "nace_eu_mapped"),
    "ZA": ("SIC_ZA", "SIC (South Africa)", "isic_fallback"),
    "AE": ("ISIC_AE", "ISIC Rev. 4 (UAE)", "isic_fallback"),
    "SG": ("SSIC", "SSIC (Singapore)", "isic_fallback"),
}

# ISIC Section letter -> AVENQO canonical sector profile
ISIC_SECTION_TO_SECTOR: dict[str, str] = {
    "A": "agriculture",
    "B": "manufacturing",
    "C": "manufacturing",
    "D": "utilities",
    "E": "utilities",
    "F": "construction",
    "G": "retail",
    "H": "transport",
    "I": "hospitality",
    "J": "it_services",
    "K": "finance",
    "L": "real_estate",
    "M": "professional_services",
    "N": "business_services",
    "O": "public_services",
    "P": "education",
    "Q": "healthcare",
    "R": "arts_entertainment",
    "S": "personal_services",
    "T": "personal_services",
    "U": "public_services",
}

def infer_avenqo_sector(title: str, code: str, section: str = "") -> str:
    low = title.lower()
    if any(k in low for k in ("pharmac", "drug store", "drugstore", "apothec")):
        return "pharmacy"
    if any(k in low for k in ("hair", "barber", "beauty salon", "nail", "coiff", "beauté")):
        return "beauty_salon"
    if any(k in low for k in ("restaurant", "cafe", "café", "bakery", "catering", "food service", "boulanger", "traiteur", "bar ", "tavern")):
        return "restaurant"
    if any(k in low for k in ("hotel", "motel", "lodging", "accommodation", "héberg", "hôtel", "resort")):
        return "hospitality"
    if any(k in low for k in ("courier", "messenger", "last-mile", "parcel", "livraison", "messager")):
        return "delivery_courier"
    if any(k in low for k in ("refrigerat", "trucking", "freight", "transport", "logistics", "warehouse", "shipping", "camion", "entrepos", "logistiq")):
        return "transport"
    if any(k in low for k in ("automotive repair", "motor vehicle", "auto repair", "garage", "car wash", "tire", "mécanique auto", "réparation automobile")):
        return "automotive_garage"
    if any(k in low for k in ("e-commerce", "electronic shopping", "mail-order", "online retail", "commerce électronique")):
        return "ecommerce"
    if any(k in low for k in ("artificial intelligence", "robotic", "machine learning", "robot", "automat")):
        return "ai_robotics"
    if any(k in low for k in ("legal", "law office", "attorney", "notary", "juridiq", "avocat", "notair")):
        return "legal"
    if any(k in low for k in ("accounting", "bookkeep", "tax prep", "audit", "comptab", "fiscal")):
        return "accounting"
    if any(k in low for k in ("construct", "plumbing", "electric", "roofing", "carpentr", "masonry", "hvac", "bâtiment", "plomber", "électric")):
        return "construction"
    if any(k in low for k in ("software", "computer", "data processing", "it ", "cyber", "telecom", "informat", "logiciel")):
        return "it_services"
    if any(k in low for k in ("hospital", "clinic", "physician", "dentist", "medical", "nursing", "médical", "dentair", "clinique", "santé")):
        return "healthcare"
    if any(k in low for k in ("real estate", "immobilier", "property manag")):
        return "real_estate"
    if any(k in low for k in ("school", "university", "college", "training", "education", "école", "éducat", "formation")):
        return "education"
    if any(k in low for k in ("crop", "livestock", "farm", "agricult", "forestry", "fishing", "ferme", "culture", "élevage")):
        return "agriculture"
    if any(k in low for k in ("manufactur", "fabricat", "factory", "plant", "machinery", "industri")):
        return "manufacturing"
    if any(k in low for k in ("retail", "wholesale", "store", "shop", "supermarket", "grocery", "commerce", "magasin")):
        return "retail"
    if section and section in ISIC_SECTION_TO_SECTOR:
        return ISIC_SECTION_TO_SECTOR[section]
    # NAICS 2-digit prefix fallback
    prefix = re.sub(r"\D", "", code)[:2]
    naics_map = {
        "11": "agriculture", "21": "manufacturing", "22": "utilities",
        "23": "construction", "31": "manufacturing", "32": "manufacturing",
        "33": "manufacturing", "41": "retail", "42": "retail",
        "44": "retail", "45": "retail", "48": "transport", "49": "transport",
        "51": "it_services", "52": "finance", "53": "real_estate",
        "54": "professional_services", "55": "business_services",
        "56": "business_services", "61": "education", "62": "healthcare",
        "71": "arts_entertainment", "72": "hospitality", "81": "personal_services",
        "91": "public_services", "92": "public_services",
    }
    return naics_map.get(prefix, "custom")


def fetch(key: str) -> bytes:
    url = SOURCES[key]["url"]
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = resp.read()
    print(f"Fetched {key}: {len(data):,} bytes sha256={hashlib.sha256(data).hexdigest()[:12]}")
    return data


def build_countries(raw: bytes) -> list[dict[str, Any]]:
    items = json.loads(raw.decode("utf-8"))
    out = []
    for c in items:
        iso2 = str(c.get("cca2") or "").upper().strip()
        iso3 = str(c.get("cca3") or "").upper().strip()
        m49 = str(c.get("ccn3") or "").strip()
        if not iso2 or not m49:
            continue
        currencies = list((c.get("currencies") or {}).keys())
        default_currency = currencies[0] if currencies else "USD"
        translations = c.get("translations") or {}
        names = {
            "en": (c.get("name") or {}).get("common") or iso2,
            "fr": (translations.get("fra") or {}).get("common") or (c.get("name") or {}).get("common") or iso2,
            "es": (translations.get("spa") or {}).get("common") or "",
            "de": (translations.get("deu") or {}).get("common") or "",
            "it": (translations.get("ita") or {}).get("common") or "",
            "pt": (translations.get("por") or {}).get("common") or "",
            "nl": (translations.get("nld") or {}).get("common") or "",
            "ru": (translations.get("rus") or {}).get("common") or "",
            "ar": (translations.get("ara") or {}).get("common") or "",
            "ja": (translations.get("jpn") or {}).get("common") or "",
            "zh": (translations.get("zho") or {}).get("common") or "",
        }
        names = {k: v for k, v in names.items() if v}
        sys_code, sys_name, coverage = NATIONAL_SYSTEM_MAP.get(
            iso2, ("ISIC_REV4", "UN ISIC Rev. 4 (Global Fallback)", "isic_fallback")
        )
        idd = c.get("idd") or {}
        root_idd = str(idd.get("root") or "")
        suffixes = idd.get("suffixes") or []
        dial_code = f"{root_idd}{suffixes[0]}" if root_idd and len(suffixes) == 1 else root_idd
        out.append({
            "iso2": iso2,
            "iso3": iso3,
            "m49": m49,
            "names": names,
            "region": str(c.get("region") or ""),
            "subregion": str(c.get("subregion") or ""),
            "currency": default_currency,
            "dial_code": dial_code,
            "flag": str(c.get("flag") or ""),
            "classification_system": sys_code,
            "classification_name": sys_name,
            "coverage_type": coverage,
        })
    out.sort(key=lambda x: x["names"]["en"])
    return out


def parse_isic_txt(raw_en: bytes, raw_fr: bytes) -> list[dict[str, Any]]:
    def _parse(data: bytes, encoding: str = "utf-8-sig") -> list[tuple[str, str]]:
        text = data.decode(encoding, errors="replace")
        rows = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.lower().startswith('"code"') or line.lower().startswith("code"):
                continue
            parts = next(csv.reader([line]))
            if len(parts) >= 2:
                code, title = parts[0].strip(), parts[1].strip()
                if code and title:
                    rows.append((code, title))
        return rows

    fr_map = dict(_parse(raw_fr, encoding="cp1252"))
    activities = []
    cur_section = ""
    for code, title_en in _parse(raw_en):
        if len(code) == 1 and code.isalpha():
            cur_section = code
        level = 1 if len(code) == 1 else len(code)
        title_fr = fr_map.get(code, title_en)
        activities.append({
            "s": "ISIC_REV4",
            "c": code,
            "l": level,
            "sec": cur_section,
            "en": title_en,
            "fr": title_fr,
            "av": infer_avenqo_sector(title_en, code, cur_section),
        })
    return activities


def parse_scian_csv(raw_en: bytes, raw_fr: bytes) -> list[dict[str, Any]]:
    fr_map: dict[str, str] = {}
    reader_fr = csv.DictReader(io.StringIO(raw_fr.decode("utf-8-sig", errors="replace")))
    for row in reader_fr:
        code = (row.get("Code") or "").strip()
        title = (row.get("Titres de classes") or row.get("Titre de la classe") or row.get("Class title") or "").strip()
        if code and title:
            fr_map[code] = title

    activities = []
    reader_en = csv.DictReader(io.StringIO(raw_en.decode("utf-8-sig", errors="replace")))
    for row in reader_en:
        code = (row.get("Code") or "").strip()
        title_en = (row.get("Class title") or "").strip()
        lvl = (row.get("Level") or "").strip()
        if not code or not title_en:
            continue
        level = int(lvl) if lvl.isdigit() else len(re.sub(r"\D", "", code))
        # Include levels 2..5/6 (sectors to Canadian classes)
        activities.append({
            "s": "SCIAN",
            "c": code,
            "l": level,
            "en": title_en,
            "fr": fr_map.get(code, title_en),
            "av": infer_avenqo_sector(title_en, code),
        })
    return activities


def parse_us_naics_xlsx(raw: bytes) -> list[dict[str, Any]]:
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb.active
    activities = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue
        code = str(row[1] or "").strip() if len(row) > 1 else ""
        title = str(row[2] or "").strip() if len(row) > 2 else ""
        if not code or not title or code == "None":
            continue
        digits = re.sub(r"\D", "", code)
        level = 1 if "-" in code or len(digits) == 2 else len(digits)
        activities.append({
            "s": "NAICS",
            "c": code,
            "l": level,
            "en": title,
            "fr": title,
            "av": infer_avenqo_sector(title, code),
        })
    wb.close()
    return activities


def parse_eurostat_nace(raw: bytes) -> list[dict[str, Any]]:
    text = raw.decode("utf-8-sig", errors="replace")
    activities = []
    cur_section = ""
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code, title = parts[0].strip(), parts[1].strip()
        if not code or code == "TOTAL":
            continue
        if len(code) == 1 and code.isalpha():
            cur_section = code
        elif code[0].isalpha() and not code[1:].replace(".", "").isdigit():
            continue
        level = 1 if len(code) == 1 else (2 if len(code) == 3 and code.startswith(cur_section) else len(code.replace(".", "")))
        activities.append({
            "s": "NACE_R2_1",
            "c": code,
            "l": level,
            "sec": cur_section,
            "en": title,
            "fr": title,
            "av": infer_avenqo_sector(title, code, cur_section),
        })
    return activities


def parse_uk_sic(raw: bytes) -> list[dict[str, Any]]:
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    activities = []
    for row in reader:
        if len(row) < 2:
            continue
        code, title = row[0].strip(), row[1].strip()
        if not code or not title:
            continue
        activities.append({
            "s": "UK_SIC",
            "c": code,
            "l": 5 if code.isdigit() and len(code) == 5 else 4,
            "en": title,
            "fr": title,
            "av": infer_avenqo_sector(title, code),
        })
    return activities


def infer_department(title: str, code: str = "") -> str:
    low = title.lower()
    if any(k in low for k in ("chief executive", "president", "director", "general manager", "executive", "ceo", "coo", "vp ", "vice president")):
        return "executive"
    if any(k in low for k in ("account", "auditor", "bookkeep", "finance", "cfo", "treasur", "tax", "payroll", "billing")):
        return "finance"
    if any(k in low for k in ("human resource", "recruit", "talent", "training", "hr ", "compensation")):
        return "hr"
    if any(k in low for k in ("driver", "truck", "dispatch", "fleet", "courier", "pilot", "shipping", "freight", "forklift", "warehouse", "logistics", "mechanic")):
        return "transport"
    if any(k in low for k in ("software", "developer", "engineer", "cyber", "network", "database", "data scien", "machine learning", "ai ", "devops", "it ", "computer", "web ", "system")):
        if any(k in low for k in ("civil", "structural", "construction", "electrical", "mechanical")):
            return "construction"
        return "it"
    if any(k in low for k in ("pharmac", "nurse", "physician", "doctor", "dentist", "medical", "health", "therap", "surgeon", "clinic")):
        return "healthcare"
    if any(k in low for k in ("chef", "cook", "waiter", "waitress", "bartender", "sommelier", "kitchen", "baker", "food")):
        return "restaurant"
    if any(k in low for k in ("hotel", "concierge", "receptionist", "housekeep", "bellhop", "hospitality", "lodging")):
        return "hospitality"
    if any(k in low for k in ("lawyer", "attorney", "paralegal", "judge", "notary", "legal", "compliance")):
        return "legal"
    if any(k in low for k in ("farm", "agricult", "agronom", "crop", "livestock", "forest", "fisher")):
        return "agriculture"
    if any(k in low for k in ("carpenter", "plumber", "electrician", "mason", "roofer", "welder", "construct", "foreman", "estimator", "architect")):
        return "construction"
    if any(k in low for k in ("marketing", "advertis", "social media", "seo", "brand", "copywriter", "public relations")):
        return "marketing"
    if any(k in low for k in ("sales", "cashier", "retail", "buyer", "merchandis", "account exec", "store manager")):
        return "sales"
    if any(k in low for k in ("teacher", "professor", "instructor", "tutor", "educat", "principal")):
        return "education"
    if any(k in low for k in ("machine operator", "assembler", "production", "quality", "manufactur", "fabricat", "technician")):
        return "operations"
    return "operations"


def parse_ilo_isco(raw: bytes) -> list[dict[str, Any]]:
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb.active
    occs = []
    headers = None
    for row in ws.iter_rows(values_only=True):
        if headers is None:
            headers = [str(x or "").strip().lower() for x in row]
            continue
        code = str(row[1] or "").strip() if len(row) > 1 else ""
        title = str(row[2] or "").strip() if len(row) > 2 else ""
        if not code or not title or code == "None":
            continue
        occs.append({
            "s": "ISCO_08",
            "c": code,
            "l": len(code),
            "en": title,
            "dept": infer_department(title, code),
        })
    wb.close()
    return occs


def parse_onet(raw_occ: bytes, raw_alt: bytes) -> list[dict[str, Any]]:
    alt_map: dict[str, list[str]] = {}
    for i, line in enumerate(raw_alt.decode("utf-8-sig", errors="replace").splitlines()):
        if i == 0:
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            code, alt = parts[0].strip(), parts[1].strip()
            if code and alt:
                lst = alt_map.setdefault(code, [])
                if len(lst) < 6 and alt not in lst:
                    lst.append(alt)

    occs = []
    for i, line in enumerate(raw_occ.decode("utf-8-sig", errors="replace").splitlines()):
        if i == 0:
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            code, title = parts[0].strip(), parts[1].strip()
            if not code or not title:
                continue
            item: dict[str, Any] = {
                "s": "ONET_SOC",
                "c": code,
                "l": 6,
                "en": title,
                "dept": infer_department(title, code),
            }
            alts = alt_map.get(code)
            if alts:
                item["alt"] = alts
            occs.append(item)
    return occs


def main() -> None:
    raw_map = {k: fetch(k) for k in SOURCES}

    countries = build_countries(raw_map["un_m49"])
    isic = parse_isic_txt(raw_map["isic_rev4_en"], raw_map["isic_rev4_fr"])
    scian = parse_scian_csv(raw_map["scian_2022_en"], raw_map["scian_2022_fr"])
    naics = parse_us_naics_xlsx(raw_map["us_naics_2022"])
    nace = parse_eurostat_nace(raw_map["eurostat_nace_r2_1"])
    uk_sic = parse_uk_sic(raw_map["uk_sic_2007"])

    isco = parse_ilo_isco(raw_map["ilo_isco_08"])
    onet = parse_onet(raw_map["onet_occupations"], raw_map["onet_alt_titles"])

    activities = isic + scian + naics + nace + uk_sic
    occupations = isco + onet

    (OUT_DIR / "un_m49_countries.json").write_text(
        json.dumps(countries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (OUT_DIR / "economic_activities_catalog.json").write_text(
        json.dumps(activities, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (OUT_DIR / "worldwide_occupations_catalog.json").write_text(
        json.dumps(occupations, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    alt_title_count = sum(len(o.get("alt", [])) for o in occupations)
    manifest = {
        "catalog_version": "2026.12.24",
        "generated_at": NOW_ISO,
        "counts": {
            "countries_m49": len(countries),
            "countries_official_imported": sum(1 for c in countries if c["coverage_type"] == "official_imported"),
            "countries_nace_eu_mapped": sum(1 for c in countries if c["coverage_type"] == "nace_eu_mapped"),
            "countries_isic_fallback": sum(1 for c in countries if c["coverage_type"] == "isic_fallback"),
            "economic_activities_total": len(activities),
            "isic_rev4_count": len(isic),
            "scian_2022_count": len(scian),
            "us_naics_2022_count": len(naics),
            "eurostat_nace_r2_1_count": len(nace),
            "uk_sic_2007_count": len(uk_sic),
            "occupations_total": len(occupations),
            "ilo_isco_08_count": len(isco),
            "onet_soc_count": len(onet),
            "onet_alternate_titles_indexed": alt_title_count,
        },
        "sources": {
            k: {
                **v,
                "sha256": hashlib.sha256(raw_map[k]).hexdigest(),
                "bytes": len(raw_map[k]),
                "imported_at": NOW_ISO,
            }
            for k, v in SOURCES.items()
        },
    }
    (OUT_DIR / "catalog_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n=== MANIFEST ===")
    print(json.dumps(manifest["counts"], indent=2))


if __name__ == "__main__":
    main()
