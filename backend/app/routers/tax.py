"""Routes API pour AVENQO Global Tax Intelligence & Preparatory Tax Filing."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.services.fiscal_document_access import (
    list_company_fiscal_documents,
    refuse_voice_fiscal_documents,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.tax_export_service import TaxExportService
from backend.app.services.tax_intelligence_engine import TaxIntelligenceEngine
from backend.app.services.tax_jurisdiction_catalog import list_countries
from shared.ai_engine.contracts import TenantContext


def _require_tax_perm(perm: str):
    def _dep(
        request: Request,
        identity: CurrentIdentity = Depends(get_current_identity),
        db: Session = Depends(get_db),
    ) -> CurrentIdentity:
        refuse_voice_fiscal_documents(request)
        held = set(effective_permissions(identity.user))
        if perm not in held:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission fiscale requise : {perm}",
            )
        tenant = TenantContext(company_id=identity.user.company_id, user_id=identity.user.id)
        if not ModuleEntitlementService(db).can_use_module(tenant, "accounting"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "module_inactive", "module": "accounting"},
            )
        return identity

    return _dep


router = APIRouter(prefix="/tax", tags=["tax"])


class EstablishmentUpsertRequest(BaseModel):
    id: UUID | None = None
    label: str = Field(..., min_length=1, max_length=180)
    country_code: str = Field("CA", min_length=2, max_length=8)
    subdivision_code: str | None = Field(None, max_length=24)
    is_primary: bool | None = None
    business_number: str | None = Field(None, max_length=64)
    provincial_id: str | None = Field(None, max_length=64)
    gst_hst_registered: bool | None = None
    qst_registered: bool | None = None
    employer_account_active: bool | None = None
    fiscal_year_end_month: int | None = Field(None, ge=1, le=12)
    fiscal_year_end_day: int | None = Field(None, ge=1, le=31)
    legal_form: str | None = Field(None, max_length=80)


class GeneratePreparationsRequest(BaseModel):
    fiscal_year: int = Field(2026, ge=2010, le=2035)
    country_code: str | None = Field(None, max_length=8)
    subdivision_code: str | None = Field(None, max_length=24)
    form_codes: list[str] | None = None


class ReviewPreparationRequest(BaseModel):
    action: Literal["approve", "amend", "cancel"]
    reason: str | None = Field(None, max_length=500)


@router.get("/documents")
def list_fiscal_documents(
    _identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    """Company fiscal filings only. Voice is refused in `_require_tax_perm`."""
    return {
        "documents": list_company_fiscal_documents(db, tenant.company_id),
        "human_validation_required": True,
    }


@router.get("/jurisdictions")
def list_tax_jurisdictions(
    search: str | None = Query(None),
    include_subdivisions: bool = Query(True),
    _identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
) -> dict:
    items = list_countries(search=search, include_subdivisions=include_subdivisions)
    return {"total": len(items), "countries": items}


@router.get("/overview")
def get_tax_overview(
    fiscal_year: int = Query(2026, ge=2024, le=2026),
    country_code: str | None = Query(None),
    subdivision_code: str | None = Query(None),
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return TaxIntelligenceEngine(db).get_overview(
            tenant,
            identity.user,
            fiscal_year=fiscal_year,
            country_code=country_code,
            subdivision_code=subdivision_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/establishments")
def list_tax_establishments(
    _identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    return {"establishments": TaxIntelligenceEngine(db).list_establishments(tenant.company_id)}


@router.post("/establishments", status_code=status.HTTP_201_CREATED)
def upsert_tax_establishment(
    payload: EstablishmentUpsertRequest,
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:prepare")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    est = TaxIntelligenceEngine(db).upsert_establishment(
        tenant, identity.user, payload.model_dump()
    )
    return {"establishment": est}


@router.post("/preparations/generate", status_code=status.HTTP_201_CREATED)
def generate_tax_preparations(
    payload: GeneratePreparationsRequest,
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:prepare")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return TaxIntelligenceEngine(db).generate_preparations(
            tenant,
            identity.user,
            fiscal_year=payload.fiscal_year,
            country_code=payload.country_code,
            subdivision_code=payload.subdivision_code,
            form_codes=payload.form_codes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/preparations/{preparation_id}")
def get_tax_preparation_detail(
    preparation_id: UUID,
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return TaxIntelligenceEngine(db).get_preparation_detail(
            tenant, identity.user, preparation_id
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/preparations/{preparation_id}/refresh")
def refresh_tax_preparation(
    preparation_id: UUID,
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:prepare")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return TaxIntelligenceEngine(db).refresh_preparation(tenant, identity.user, preparation_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/preparations/{preparation_id}/review")
def review_tax_preparation(
    preparation_id: UUID,
    payload: ReviewPreparationRequest,
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:approve")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return TaxIntelligenceEngine(db).review_preparation(
            tenant,
            identity.user,
            preparation_id,
            action=payload.action,
            reason=payload.reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/preparations/{preparation_id}/export")
def export_tax_preparation(
    preparation_id: UUID,
    format: Literal["pdf", "summary_pdf", "docx", "txt", "html", "xlsx", "csv", "json", "xml"] = Query("pdf"),
    locale: str = Query("fr"),
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:export")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> Response:
    try:
        data, media_type, filename = TaxExportService(db).export_preparation(
            tenant, identity.user, preparation_id, fmt=format, locale=locale
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Robots-Tag": "noindex",
        },
    )


@router.get("/export/pack")
def export_tax_accountant_pack(
    fiscal_year: int = Query(2026, ge=2024, le=2026),
    country_code: str | None = Query(None),
    subdivision_code: str | None = Query(None),
    locale: str = Query("fr"),
    identity: CurrentIdentity = Depends(_require_tax_perm("tax:export")),
    _prepare_guard: CurrentIdentity = Depends(_require_tax_perm("tax:prepare")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> Response:
    try:
        data, media_type, filename = TaxExportService(db).export_accountant_pack_zip(
            tenant,
            identity.user,
            fiscal_year=fiscal_year,
            country_code=country_code,
            subdivision_code=subdivision_code,
            locale=locale,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Robots-Tag": "noindex",
        },
    )


@router.get("/audit")
def list_tax_audit_events(
    limit: int = Query(100, ge=1, le=500),
    _identity: CurrentIdentity = Depends(_require_tax_perm("tax:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    return {"events": TaxIntelligenceEngine(db).list_audit_events(tenant.company_id, limit=limit)}
