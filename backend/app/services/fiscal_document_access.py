"""Fiscal documents inside Accounting stay with the company that owns them.

PMC Super Admin and Voice are refused before any row is read. Identifiers
such as SIN, BN and provincial tax numbers are masked. A row can be marked
ready to post only after a person has approved it.
"""

from __future__ import annotations

import re
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.tax_intelligence import TaxPreparation
from backend.app.services.tax_rules_canada import mask_sensitive_id

FISCAL_DOCUMENTS_FORBIDDEN = "fiscal_documents_forbidden"

# Voice has no fiscal-document grant. These names stay refused even if a
# later catalog entry tries to map them.
_FISCAL_TOOL_NAMES = frozenset({
    "list_fiscal_documents",
    "get_fiscal_documents",
    "get_tax_overview",
    "get_tax_preparation",
    "export_tax_preparation",
    "export_tax_pack",
})


def is_fiscal_document_tool(tool_name: str) -> bool:
    name = (tool_name or "").strip().lower()
    if not name:
        return False
    if name in _FISCAL_TOOL_NAMES or "fiscal_document" in name or name.startswith("tax_"):
        return True
    return False


def request_is_voice_channel(request: Request) -> bool:
    channel = (request.headers.get("x-avenqo-channel") or "").strip().lower()
    client = (request.headers.get("x-avenqo-client") or "").strip().lower()
    return channel == "voice" or client == "voice"


def refuse_voice_fiscal_documents(request: Request) -> None:
    """Voice is refused before the caller is allowed to read fiscal rows."""
    if request_is_voice_channel(request):
        raise HTTPException(status_code=403, detail=FISCAL_DOCUMENTS_FORBIDDEN)


def fiscal_posting_allowed(status: str | None, approved_by_user_id: UUID | None) -> bool:
    """Posting requires a recorded human approval. Drafts stay unposted."""
    return status == "approved" and approved_by_user_id is not None


def _key_is_sensitive(key: str) -> bool:
    lowered = key.lower()
    if lowered.endswith("_masked"):
        return False
    if any(token in lowered for token in ("id_raw", "business_number", "provincial_id", "tax_id")):
        return True
    parts = set(re.split(r"[^a-z0-9]+", lowered))
    return bool(parts & {"sin", "nas", "ssn", "tin", "neq", "nif", "gst", "qst"})


def mask_fiscal_payload(value: object) -> object:
    if isinstance(value, dict):
        masked: dict[str, object] = {}
        for key, item in value.items():
            key_text = str(key)
            if _key_is_sensitive(key_text) and isinstance(item, str):
                masked[key_text] = mask_sensitive_id(item)
            else:
                masked[key_text] = mask_fiscal_payload(item)
        return masked
    if isinstance(value, list):
        return [mask_fiscal_payload(item) for item in value]
    return value


def list_company_fiscal_documents(db: Session, company_id: UUID) -> list[dict]:
    """Persisted fiscal filings for one company. No encrypted payload, no raw identifiers."""
    rows = list(
        db.scalars(
            select(TaxPreparation)
            .where(TaxPreparation.company_id == company_id)
            .order_by(TaxPreparation.form_code, TaxPreparation.version)
        ).all()
    )
    documents: list[dict] = []
    for row in rows:
        approved_by = row.approved_by_user_id
        documents.append({
            "id": str(row.id),
            "form_code": row.form_code,
            "fiscal_year": row.fiscal_year,
            "country_code": row.country_code,
            "subdivision_code": row.subdivision_code,
            "status": row.status,
            "version": row.version,
            "summary": mask_fiscal_payload(row.summary_json or {}),
            "human_validation_required": approved_by is None,
            "posting_allowed": fiscal_posting_allowed(row.status, approved_by),
        })
    return documents
