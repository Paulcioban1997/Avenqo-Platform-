"""Company sector profile: declared sectors plus evidence detected in sources.

The declared sectors live in ``live_industry_profiles`` (one row per engine
sector, ``is_primary`` for the main one) with their canonical code in
``industry_code``. Sectors detected in imported sources are stored in
``company_sector_evidence`` and are only suggestions: they never change what
the company declared until a company admin accepts one.

Every function takes the company id from the caller's server-side tenant
context; nothing here accepts a company id from a request body.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.company import Company
from backend.app.models.live_intelligence import CompanySectorEvidence, LiveIndustryProfile
from backend.app.services.industry_intelligence_catalog import INDUSTRY_SECTOR_MAP, resolve_sector_from_text
from modules.registry import BUSINESS_MODULES_BY_KEY
from shared.company_sectors import (
    CUSTOM_SECTOR_CODE,
    ENGINE_SECTOR_DEFAULT_CODE,
    company_sector,
    company_sector_label,
    is_company_sector_code,
    load_taxonomy,
    resolve_company_sector_code,
)

_log = logging.getLogger(__name__)

DECLARED_SOURCES = frozenset({"signup", "onboarding", "settings", "live_settings", "suggestion_accepted", "backfill"})
EVIDENCE_SUGGESTED = "suggested"
EVIDENCE_ACCEPTED = "accepted"
EVIDENCE_DISMISSED = "dismissed"
MAX_SECONDARY_SECTORS = 4
# Source profiling only recognises these two engine sectors today.
_DETECTED_INDUSTRY = {"transport_logistics": "transport", "retail": "retail"}
# Engine sectors a canonical code may use when the declared wording is more specific.
_ENGINE_VARIANTS = {"beauty": frozenset({"hair_barbershop"}), "retail": frozenset({"ecommerce"})}


class CompanySectorError(ValueError):
    pass


def engine_sector_for(code: str, declared_text: str | None = None) -> str:
    """Engine sector of a canonical code, refined by the declared wording when allowed."""
    default = company_sector(code).engine_sector
    if declared_text:
        refined = resolve_sector_from_text(declared_text).sector_code
        if refined in _ENGINE_VARIANTS.get(company_sector(code).code, frozenset()):
            return refined
    return default


def _active_rows(session: Session, company_id: UUID) -> list[LiveIndustryProfile]:
    return list(
        session.scalars(
            select(LiveIndustryProfile)
            .where(LiveIndustryProfile.company_id == company_id, LiveIndustryProfile.is_active.is_(True))
            .order_by(LiveIndustryProfile.is_primary.desc(), LiveIndustryProfile.sector_code)
        ).all()
    )


def _row_industry_code(row: LiveIndustryProfile) -> str:
    if row.industry_code and is_company_sector_code(row.industry_code):
        return row.industry_code
    return ENGINE_SECTOR_DEFAULT_CODE.get(row.sector_code, CUSTOM_SECTOR_CODE)


def primary_company_sector_code(session: Session, company: Company | None) -> str:
    """Canonical primary sector of a company, without writing anything."""
    if company is None:
        return CUSTOM_SECTOR_CODE
    rows = _active_rows(session, company.id)
    if rows:
        return _row_industry_code(rows[0])
    if company.sector_code and is_company_sector_code(company.sector_code):
        return company.sector_code
    return resolve_company_sector_code(company.industry)[0]


def primary_engine_sector(session: Session, company: Company | None) -> str:
    if company is None:
        return "custom"
    rows = _active_rows(session, company.id)
    if rows:
        return rows[0].sector_code if rows[0].sector_code in INDUSTRY_SECTOR_MAP else "custom"
    return engine_sector_for(primary_company_sector_code(session, company), company.industry)


def declare_company_sectors(
    session: Session,
    company_id: UUID,
    *,
    primary_code: str,
    secondary_codes: Iterable[str] | None = None,
    source: str,
    custom_name: str | None = None,
    actor_user_id: UUID | None = None,
    subsector_code: str | None = None,
) -> None:
    """Persist the company's declared sectors. ``secondary_codes=None`` keeps the current ones."""
    if source not in DECLARED_SOURCES:
        raise CompanySectorError("unknown_declared_source")
    primary_code = str(primary_code or "").strip().lower()
    if not is_company_sector_code(primary_code):
        raise CompanySectorError("unknown_sector_code")
    company = session.get(Company, company_id)
    if company is None:
        raise CompanySectorError("company_not_found")

    rows = list(session.scalars(select(LiveIndustryProfile).where(LiveIndustryProfile.company_id == company_id)).all())
    by_engine = {row.sector_code: row for row in rows}
    previous = {row.sector_code: (row.is_active, row.is_primary, row.industry_code) for row in rows}
    if secondary_codes is None:
        secondaries = [_row_industry_code(row) for row in rows if row.is_active and not row.is_primary]
    else:
        secondaries = [str(code or "").strip().lower() for code in secondary_codes]
        if any(not is_company_sector_code(code) for code in secondaries):
            raise CompanySectorError("unknown_sector_code")

    current_engine = {_row_industry_code(row): row.sector_code for row in rows if row.is_active}
    declared_text = (custom_name or "").strip()
    primary_engine = engine_sector_for(primary_code, declared_text or current_engine.get(primary_code) or company.industry)
    desired: list[tuple[str, str, bool]] = [(primary_code, primary_engine, True)]
    seen_engines = {primary_engine}
    for code in secondaries:
        engine = current_engine.get(code) or company_sector(code).engine_sector
        if code == primary_code or engine in seen_engines:
            continue
        seen_engines.add(engine)
        desired.append((code, engine, False))
    if len(desired) - 1 > MAX_SECONDARY_SECTORS:
        raise CompanySectorError("too_many_secondary_sectors")

    for row in rows:
        row.is_active = False
        row.is_primary = False
    for code, engine, is_primary in desired:
        row = by_engine.get(engine)
        if row is None:
            row = LiveIndustryProfile(company_id=company_id, sector_code=engine)
            session.add(row)
            by_engine[engine] = row
        unchanged = previous.get(engine) == (True, is_primary, code)
        row.industry_code = code
        row.is_active = True
        row.is_primary = is_primary
        if is_primary:
            row.declared_source = source
            if code == CUSTOM_SECTOR_CODE:
                row.custom_name = (custom_name or "").strip()[:180] or row.custom_name
            else:
                row.custom_name = None
        elif not unchanged or not row.declared_source:
            row.declared_source = source

    company.sector_code = primary_code
    from shared.company_subsectors import is_company_subsector_code

    chosen_subsector = str(subsector_code or "").strip().lower() or None
    if chosen_subsector:
        if not is_company_subsector_code(chosen_subsector, primary_code):
            raise CompanySectorError("unknown_subsector_code")
        company.subsector_code = chosen_subsector
    elif source == "onboarding" or (company.subsector_code and not is_company_subsector_code(company.subsector_code, primary_code)):
        company.subsector_code = None
    if declared_text:
        company.industry = declared_text[:120]
    elif resolve_company_sector_code(company.industry)[0] != primary_code:
        company.industry = company_sector_label(primary_code, company.preferred_language or "en")[:120]

    # The sector chosen while the company is being created is its starting state, not a change.
    if source != "signup":
        session.add(AuditLogEntry(
            actor_user_id=actor_user_id,
            action="company.sector_profile_updated",
            target_type="company",
            target_id=str(company_id),
            company_id=company_id,
            safe_metadata={
                "primary": primary_code,
                "secondary": [code for code, _engine, primary in desired if not primary],
                "subsector": company.subsector_code,
                "source": source,
            },
        ))
    session.flush()


def sync_from_engine_rows(session: Session, company_id: UUID, *, source: str) -> None:
    """Fill canonical codes after the legacy /live/sectors editor saved engine rows."""
    company = session.get(Company, company_id)
    rows = _active_rows(session, company_id)
    for row in rows:
        if not row.industry_code or company_sector(row.industry_code).engine_sector != row.sector_code:
            row.industry_code = ENGINE_SECTOR_DEFAULT_CODE.get(row.sector_code, CUSTOM_SECTOR_CODE)
            row.declared_source = source
    if company is not None and rows:
        company.sector_code = _row_industry_code(rows[0])


def source_sector_confidence(profile: Any) -> float:
    """Share of the sector's signals present in the source, scaled to 0.5–1.0."""
    roles = getattr(profile, "roles", {}) or {}
    indicators = set(getattr(profile, "business_indicators", ()) or ())
    if getattr(profile, "sector_code", "") == "transport_logistics":
        signals = ("driver", "vehicle", "delivery_id", "route", "delivery_status", "distance", "delivery_date")
        found = sum(1 for role in signals if role in roles)
    else:
        signals = ("revenue", "orders", "active_customers", "product")
        found = sum(1 for key in signals[:3] if key in indicators) + (1 if "product" in roles else 0)
    return round(0.5 + 0.5 * min(found, len(signals)) / len(signals), 2)


def record_source_evidence(session: Session, company_id: UUID, profiles: Iterable[Any]) -> bool:
    """Upsert one evidence row per profiled source. Returns True when something changed."""
    changed = False
    for profile in profiles:
        engine = getattr(profile, "sector_code", "")
        industry = _DETECTED_INDUSTRY.get(engine)
        source_key = str(getattr(profile, "dataset_id", "") or "")[:128]
        if industry is None or not source_key:
            continue
        roles = dict(getattr(profile, "roles", {}) or {})
        provenance = {
            "adapter": "source_business_profile",
            "roles": sorted(roles),
            "columns": sorted({str(column) for column in roles.values()})[:20],
            "indicators": list(getattr(profile, "business_indicators", ()) or ()),
            "row_count": int(getattr(profile, "row_count", 0) or 0),
        }
        confidence = source_sector_confidence(profile)
        source_name = str(getattr(profile, "source_name", "") or "")[:255]
        row = session.scalar(
            select(CompanySectorEvidence).where(
                CompanySectorEvidence.company_id == company_id,
                CompanySectorEvidence.source_key == source_key,
                CompanySectorEvidence.sector_code == engine,
            )
        )
        if row is None:
            session.add(CompanySectorEvidence(
                company_id=company_id,
                source_key=source_key,
                source_name=source_name,
                sector_code=engine,
                industry_code=industry,
                confidence=confidence,
                provenance_json=provenance,
                status=EVIDENCE_SUGGESTED,
            ))
            changed = True
        elif row.confidence != confidence or row.provenance_json != provenance or row.source_name != source_name:
            row.confidence = confidence
            row.provenance_json = provenance
            row.source_name = source_name
            changed = True
    if changed:
        session.flush()
    return changed


def _evidence_rows(session: Session, company_id: UUID) -> list[CompanySectorEvidence]:
    return list(
        session.scalars(
            select(CompanySectorEvidence)
            .where(CompanySectorEvidence.company_id == company_id)
            .order_by(CompanySectorEvidence.confidence.desc(), CompanySectorEvidence.detected_at)
        ).all()
    )


def resolve_suggestion(
    session: Session,
    company_id: UUID,
    evidence_id: UUID,
    *,
    accept: bool,
    actor_user_id: UUID | None,
) -> None:
    row = session.scalar(
        select(CompanySectorEvidence).where(
            CompanySectorEvidence.company_id == company_id,
            CompanySectorEvidence.id == evidence_id,
        )
    )
    if row is None:
        raise CompanySectorError("suggestion_not_found")
    status = EVIDENCE_ACCEPTED if accept else EVIDENCE_DISMISSED
    for item in _evidence_rows(session, company_id):
        if item.sector_code == row.sector_code:
            item.status = status
    if accept:
        rows = _active_rows(session, company_id)
        company = session.get(Company, company_id)
        primary = _row_industry_code(rows[0]) if rows else primary_company_sector_code(session, company)
        secondaries = [_row_industry_code(item) for item in rows[1:]] + [row.industry_code]
        declare_company_sectors(
            session,
            company_id,
            primary_code=primary,
            secondary_codes=secondaries,
            source="suggestion_accepted",
            actor_user_id=actor_user_id,
        )
    session.flush()


def _sector_entry(code: str, engine: str, locale: str, **extra: Any) -> dict[str, Any]:
    return {
        "code": code,
        "engine_sector": engine,
        "label": company_sector_label(code, locale),
        "label_fr": company_sector_label(code, "fr"),
        "label_en": company_sector_label(code, "en"),
        **extra,
    }


def company_sector_profile(session: Session, company_id: UUID, *, locale: str | None = None) -> dict[str, Any]:
    company = session.get(Company, company_id)
    locale = locale or (company.preferred_language if company is not None else None) or "en"
    rows = _active_rows(session, company_id)
    declared: list[dict[str, Any]] = []
    if rows:
        for row in rows:
            engine = row.sector_code if row.sector_code in INDUSTRY_SECTOR_MAP else "custom"
            declared.append(_sector_entry(
                _row_industry_code(row), engine, locale,
                declared_source=row.declared_source or "backfill",
                custom_name=row.custom_name,
                is_primary=bool(row.is_primary),
            ))
        if not any(item["is_primary"] for item in declared):
            declared[0]["is_primary"] = True
    else:
        code = primary_company_sector_code(session, company)
        declared.append(_sector_entry(
            code, company_sector(code).engine_sector, locale,
            declared_source="inferred",
            custom_name=(company.industry if company is not None and code == CUSTOM_SECTOR_CODE else None),
            is_primary=True,
        ))
    primary = next(item for item in declared if item["is_primary"])
    secondary = [item for item in declared if item is not primary]
    declared_engines = {item["engine_sector"] for item in declared}

    suggestions: dict[str, dict[str, Any]] = {}
    for row in _evidence_rows(session, company_id):
        if row.status != EVIDENCE_SUGGESTED or row.sector_code in declared_engines:
            continue
        entry = suggestions.get(row.sector_code)
        if entry is None:
            suggestions[row.sector_code] = _sector_entry(
                row.industry_code, row.sector_code, locale,
                id=str(row.id),
                confidence=row.confidence,
                sources=[{"name": row.source_name, "confidence": row.confidence, "provenance": row.provenance_json}],
            )
        else:
            entry["sources"].append({"name": row.source_name, "confidence": row.confidence, "provenance": row.provenance_json})

    modules: list[str] = []
    for item in declared:
        for module in company_sector(item["code"]).recommended_modules:
            definition = BUSINESS_MODULES_BY_KEY.get(module)
            if definition is not None and definition.is_available and module not in modules:
                modules.append(module)

    kpis: list[dict[str, Any]] = []
    seen_kpis: set[str] = set()
    for item in declared:
        for definition in INDUSTRY_SECTOR_MAP[item["engine_sector"]].kpi_definitions:
            if definition["key"] in seen_kpis:
                continue
            seen_kpis.add(definition["key"])
            kpis.append({**definition, "sector_code": item["engine_sector"]})

    taxonomy_version = int(load_taxonomy().get("version") or 1)
    from shared.company_subsectors import company_subsector_label, is_company_subsector_code

    stored_subsector = (company.subsector_code if company is not None else None) or None
    if stored_subsector and not is_company_subsector_code(stored_subsector, primary["code"]):
        stored_subsector = None
    return {
        "primary": primary,
        "subsector": None if not stored_subsector else {
            "code": stored_subsector,
            "sector_code": primary["code"],
            "label": company_subsector_label(stored_subsector, locale),
        },
        "secondary": secondary,
        "suggestions": list(suggestions.values()),
        "recommended_modules": modules,
        "suggested_kpis": kpis,
        "needs_confirmation": primary["declared_source"] in {"backfill", "inferred"},
        "max_secondary_sectors": MAX_SECONDARY_SECTORS,
        "taxonomy_version": taxonomy_version,
        "config_pack": {
            "taxonomy_version": taxonomy_version,
            "recommended_modules": modules,
            "suggested_kpis": kpis,
            "activates_unsubscribed_modules": False,
        },
    }

