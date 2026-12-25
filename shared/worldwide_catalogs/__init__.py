"""Versioned, verifiable worldwide economic activity, country & occupation catalogs."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA_DIR = Path(__file__).resolve().parent / "data"


@lru_cache(maxsize=1)
def get_catalog_manifest() -> dict[str, Any]:
    path = _DATA_DIR / "catalog_manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_countries() -> tuple[dict[str, Any], ...]:
    path = _DATA_DIR / "un_m49_countries.json"
    return tuple(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def _countries_by_iso2() -> dict[str, dict[str, Any]]:
    return {c["iso2"]: c for c in load_countries()}


def get_country(iso2: str | None) -> dict[str, Any] | None:
    if not iso2:
        return None
    return _countries_by_iso2().get(iso2.strip().upper())


def search_countries(query: str = "", locale: str = "fr", limit: int = 250) -> list[dict[str, Any]]:
    lang = locale.split("-")[0].lower()
    q = (query or "").strip().lower()
    items = []
    for c in load_countries():
        names = c.get("names") or {}
        label = names.get(lang) or names.get("en") or c["iso2"]
        if q:
            haystack = " ".join([
                c["iso2"], c.get("iso3", ""), c.get("m49", ""),
                label, names.get("en", ""), names.get("fr", ""),
                c.get("classification_system", ""), c.get("classification_name", ""),
            ]).lower()
            if q not in haystack:
                continue
        items.append({**c, "label": label})
        if len(items) >= max(1, min(limit, 300)):
            break
    items.sort(key=lambda x: x["label"].lower())
    return items


@lru_cache(maxsize=1)
def load_economic_activities() -> tuple[dict[str, Any], ...]:
    path = _DATA_DIR / "economic_activities_catalog.json"
    return tuple(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def _activities_by_key() -> dict[tuple[str, str], dict[str, Any]]:
    return {(a["s"], a["c"]): a for a in load_economic_activities()}


def get_economic_activity(system: str, code: str) -> dict[str, Any] | None:
    return _activities_by_key().get((system.strip().upper(), code.strip()))


def preferred_systems_for_country(iso2: str | None) -> tuple[str, ...]:
    country = get_country(iso2)
    if not country:
        return ("ISIC_REV4", "SCIAN", "NAICS", "NACE_R2_1", "UK_SIC")
    cov = country.get("coverage_type")
    sys_code = country.get("classification_system", "")
    if cov == "official_imported" and sys_code in {"SCIAN", "NAICS", "UK_SIC"}:
        return (sys_code, "ISIC_REV4")
    if cov == "nace_eu_mapped":
        return ("NACE_R2_1", "ISIC_REV4")
    return ("ISIC_REV4",)


def search_economic_activities(
    query: str = "",
    *,
    country_code: str | None = None,
    system: str | None = None,
    locale: str = "fr",
    avenqo_sector: str | None = None,
    min_level: int | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    lang = "fr" if locale.lower().startswith("fr") else "en"
    q = (query or "").strip().lower()
    tokens = [tok for tok in q.split() if tok]
    if system:
        allowed_systems: tuple[str, ...] = (system.strip().upper(),)
    elif country_code:
        allowed_systems = preferred_systems_for_country(country_code)
    else:
        allowed_systems = ("SCIAN", "NAICS", "NACE_R2_1", "UK_SIC", "ISIC_REV4")

    sys_rank = {s: idx for idx, s in enumerate(allowed_systems)}
    scored: list[tuple[int, int, str, dict[str, Any]]] = []
    for a in load_economic_activities():
        if a["s"] not in sys_rank:
            continue
        if avenqo_sector and a.get("av") != avenqo_sector:
            continue
        if min_level is not None and int(a.get("l") or 0) < min_level:
            continue
        title = a.get(lang) or a.get("en") or ""
        if tokens:
            hay = f"{a['c']} {a.get('en', '')} {a.get('fr', '')} {a.get('av', '')}".lower()
            if not all(tok in hay for tok in tokens):
                continue
            exact_bonus = 0 if q in title.lower() else (1 if q in a["c"].lower() else 2)
        else:
            exact_bonus = 0 if int(a.get("l") or 0) <= 2 else 1
        scored.append((sys_rank[a["s"]], exact_bonus, a["c"], a))

    scored.sort(key=lambda item: (item[0], item[1], -int(item[3].get("l") or 0), item[2]))
    cap = max(1, min(limit, 200))
    return [
        {
            "system": a["s"],
            "code": a["c"],
            "level": a.get("l", 1),
            "section": a.get("sec", ""),
            "title": a.get(lang) or a.get("en") or a["c"],
            "title_en": a.get("en", ""),
            "title_fr": a.get("fr", ""),
            "avenqo_sector": a.get("av", "custom"),
        }
        for _, _, _, a in scored[:cap]
    ]


@lru_cache(maxsize=1)
def load_occupations() -> tuple[dict[str, Any], ...]:
    path = _DATA_DIR / "worldwide_occupations_catalog.json"
    return tuple(json.loads(path.read_text(encoding="utf-8")))


# Bilingual curated synonyms so French/multilingual searches match official ISCO-08/O*NET records immediately
_OCCUPATION_SYNONYM_MAP: dict[str, str] = {
    "chauffeur": "driver truck",
    "routier": "truck driver",
    "camionneur": "heavy tractor-trailer truck driver",
    "répartiteur": "dispatcher",
    "repartiteur": "dispatcher",
    "mécanicien": "mechanic",
    "mecanicien": "mechanic",
    "cariste": "forklift",
    "comptable": "accountant",
    "auditeur": "auditor",
    "contrôleur": "controller",
    "controleur": "controller",
    "pdg": "chief executive",
    "président": "chief executive",
    "directeur": "director manager",
    "drh": "human resources manager",
    "recruteur": "recruiter",
    "paie": "payroll",
    "vendeur": "sales",
    "caissier": "cashier",
    "acheteur": "buyer purchasing",
    "gérant": "manager",
    "gerant": "manager",
    "développeur": "developer software",
    "developpeur": "developer software",
    "ingénieur": "engineer",
    "ingenieur": "engineer",
    "cybersécurité": "information security",
    "cybersecurite": "information security",
    "contremaître": "supervisor construction",
    "électricien": "electrician",
    "electricien": "electrician",
    "plombier": "plumber",
    "menuisier": "carpenter",
    "soudeur": "welder",
    "réceptionniste": "receptionist",
    "gouvernante": "housekeeping",
    "cuisinier": "cook chef",
    "serveur": "waiter",
    "boulanger": "baker",
    "médecin": "physician",
    "medecin": "physician",
    "dentiste": "dentist",
    "infirmier": "nurse",
    "pharmacien": "pharmacist",
    "opérateur": "operator",
    "operateur": "operator",
    "avocat": "lawyer",
    "notaire": "notary paralegal",
    "agriculteur": "farmer",
    "agronome": "agricultural",
    "coiffeur": "hairdresser",
    "coiffeuse": "hairdresser",
    "esthéticienne": "skincare beautician",
    "enseignant": "teacher",
    "professeur": "teacher professor",
}


def search_occupations(
    query: str = "",
    *,
    department: str | None = None,
    system: str | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    raw_q = (query or "").strip().lower()
    expanded_q = raw_q
    for fr_term, en_term in _OCCUPATION_SYNONYM_MAP.items():
        if fr_term in raw_q:
            expanded_q = f"{expanded_q} {en_term}"
    tokens = [tok for tok in raw_q.split() if tok]
    exp_tokens = [tok for tok in expanded_q.split() if tok]
    dept_filter = (department or "").strip().lower() or None
    sys_filter = (system or "").strip().upper() or None

    scored: list[tuple[int, str, dict[str, Any]]] = []
    for o in load_occupations():
        if dept_filter and o.get("dept") != dept_filter:
            continue
        if sys_filter and o.get("s") != sys_filter:
            continue
        if tokens:
            alt_text = " ".join(o.get("alt") or ())
            hay = f"{o['c']} {o.get('en', '')} {alt_text} {o.get('dept', '')}".lower()
            if all(tok in hay for tok in tokens):
                rank = 0 if raw_q in o.get("en", "").lower() else 1
            elif any(tok in hay for tok in exp_tokens if tok not in tokens):
                rank = 2
            else:
                continue
        else:
            rank = 0 if o["s"] == "ISCO_08" and int(o.get("l") or 4) <= 2 else 1
        scored.append((rank, o.get("en", ""), o))

    scored.sort(key=lambda item: (item[0], item[1]))
    cap = max(1, min(limit, 200))
    return [
        {
            "system": o["s"],
            "code": o["c"],
            "level": o.get("l", 4),
            "title": o.get("en", o["c"]),
            "department": o.get("dept", "operations"),
            "alternate_titles": list(o.get("alt") or ()),
            # STRICT SECURITY INVARIANT: occupation catalog entries NEVER grant sensitive permissions.
            "grants_sensitive_permissions": False,
        }
        for _, _, o in scored[:cap]
    ]


__all__ = [
    "get_catalog_manifest",
    "get_country",
    "get_economic_activity",
    "load_countries",
    "load_economic_activities",
    "load_occupations",
    "preferred_systems_for_country",
    "search_countries",
    "search_economic_activities",
    "search_occupations",
]
