"""Tenant-derived booking metadata; these fields are not capacity reservations."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.models.company import Company
from backend.app.services.company_sector_profile import primary_company_sector_code
from backend.app.services.crm_availability_service import CRMAvailabilityService

_FIELDS: dict[str, tuple[dict[str, Any], ...]] = {
    "auto": (
        {"key": "vehicle_reference", "kind": "text", "fr": "Référence du véhicule", "en": "Vehicle reference"},
        {"key": "work_order", "kind": "text", "fr": "Bon de travail", "en": "Work order"},
    ),
    "restaurant": (
        {"key": "party_size", "kind": "integer", "fr": "Nombre de personnes", "en": "Number of guests"},
    ),
    "construction": (
        {"key": "site_reference", "kind": "text", "fr": "Référence du chantier", "en": "Site reference"},
    ),
}


def booking_context(db: Session, company_id: UUID) -> dict[str, Any]:
    company = db.get(Company, company_id)
    sector = primary_company_sector_code(db, company)
    return {
        "sector_code": sector,
        "timezone": CRMAvailabilityService(db).timezone_name(company_id),
        "fields": [dict(field) for field in _FIELDS.get(sector, ())],
    }


def booking_metadata_error(db: Session, company_id: UUID, metadata: object) -> str | None:
    # Existing arbitrary metadata remains compatible. Validate new canonical
    # booking values when they are relevant to this company's declared sector.
    if not isinstance(metadata, dict):
        return None
    for field in booking_context(db, company_id)["fields"]:
        key = field["key"]
        if key not in metadata or metadata[key] is None:
            continue
        value = metadata[key]
        if field["kind"] == "integer":
            if type(value) is not int or not 1 <= value <= 1000:
                return "INVALID_BOOKING_METADATA"
        elif not isinstance(value, str) or len(value) > 160:
            return "INVALID_BOOKING_METADATA"
    return None
