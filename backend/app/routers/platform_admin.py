"""Allowlisted SaaS metadata. No tenant content models or arbitrary diagnostics."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import (
    CurrentIdentity,
    require_platform_admin,
    require_platform_role,
)
from backend.app.models import (
    Company,
    PlatformCompanyClassification,
    PlatformCompanyClassificationEvent,
    PlatformInfrastructureCost,
    PlatformNotification,
)
from backend.app.services.platform_command_view import project_platform_command
from backend.app.services.platform_overview_stats import (
    CompanyScope,
    build_platform_overview,
)
from backend.app.services.platform_profitability import build_platform_profitability
from backend.app.services.platform_reports import ReportKind, export_csv
from payments.plans import platform_catalog_view

router = APIRouter(prefix="/platform", tags=["platform-administration"])

CompanyClass = Literal["commercial", "test", "demo", "internal", "to_verify"]


class CompanyClassificationUpdate(BaseModel):
    classification: CompanyClass


_LABEL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9 ._&()/+-]{0,78}$"


class InfrastructureCostEntry(BaseModel):
    """Finance-typed cost. Never an estimate computed by the platform."""

    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    provider: str = Field(pattern=_LABEL_PATTERN)
    category: str = Field(pattern=_LABEL_PATTERN)
    currency: str = Field(pattern=r"^[A-Za-z]{3}$")
    amount_minor: int = Field(ge=0, le=10**12)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def note_is_plain_text(cls, value: str | None) -> str | None:
        if value is not None and any(ord(char) < 32 for char in value):
            raise ValueError("note must be plain text")
        return value


class CompanyDeletionRequest(BaseModel):
    company_ids: list[UUID] = Field(min_length=1, max_length=200)
    confirm: Literal[True]


@router.post("/companies/deletion-requests")
def refuse_company_deletion(
    body: CompanyDeletionRequest,
    response: Response,
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    """Refuse the request. This handler never deletes a company row."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    before = {str(company_id) for company_id in db.scalars(select(Company.id)).all()}
    after = {str(company_id) for company_id in db.scalars(select(Company.id)).all()}
    if before != after:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="company_rows_changed",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "company_deletion_refused",
            "requested_count": len(body.company_ids),
            "companies_remaining": len(after),
        },
    )


@router.get("/notifications")
def notifications(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(
        select(
            PlatformNotification.id,
            PlatformNotification.event_type,
            PlatformNotification.safe_metadata,
            PlatformNotification.created_at,
            Company.id.label("company_id"),
            Company.name.label("company_name"),
            Company.city,
            Company.country,
        )
        .join(Company, Company.id == PlatformNotification.company_id)
        .order_by(PlatformNotification.created_at.desc(), PlatformNotification.id.desc())
        .limit(50)
    ).all()
    return {
        "scope": "platform_metadata_only",
        "notifications": [
            {
                "id": str(row.id),
                "event_type": row.event_type,
                "company_id": str(row.company_id),
                "company_name": row.company_name,
                "city": row.city,
                "country": row.country,
                "status": row.safe_metadata.get("status"),
                "plan": row.safe_metadata.get("plan"),
                "reference": row.safe_metadata.get("reference"),
                "interval": row.safe_metadata.get("interval"),
                "amount_cents": row.safe_metadata.get("amount_cents"),
                "currency": row.safe_metadata.get("currency"),
                "livemode": row.safe_metadata.get("livemode"),
                "effective_at": row.safe_metadata.get("effective_at"),
                "ends_at": row.safe_metadata.get("ends_at"),
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }


@router.get("/overview")
def overview(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
    company_scope: CompanyScope = Query(
        default="all",
        pattern="^(all|commercial|test|demo|internal)$",
        description="KPI cohort filter. Commercial Live revenue never includes test/demo/internal money.",
    ),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    response.headers["X-Platform-Company-Scope"] = company_scope
    return build_platform_overview(db, company_scope=company_scope)


@router.get("/reports/export")
def export_report(
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
    view: Literal["commercial", "test", "consolidated"] = Query(default="commercial"),
    kind: ReportKind = Query(default="summary"),
) -> Response:
    """CSV of SaaS aggregates for one explicitly labelled view."""

    body = export_csv(build_platform_overview(db, company_scope="all"), view, kind)
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "X-Platform-Data-Scope": "saas-metadata-only",
            "X-Platform-Statistics-View": view,
            "Content-Disposition": f'attachment; filename="avenqo-{view}-{kind}.csv"',
        },
    )


@router.post("/infrastructure-costs", status_code=status.HTTP_201_CREATED)
def record_infrastructure_cost(
    entry: InfrastructureCostEntry,
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Append a finance-typed cost. Existing entries and prices are never edited."""

    response.headers["Cache-Control"] = "no-store"
    record = PlatformInfrastructureCost(
        id=uuid4(),
        period=entry.period,
        provider=entry.provider.strip(),
        category=entry.category.strip(),
        currency=entry.currency.upper(),
        amount_minor=entry.amount_minor,
        note=entry.note,
        recorded_by=identity.user.id,
        created_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.commit()
    return {"id": str(record.id), "period": record.period, "source": "manual_finance_entry"}


@router.patch("/companies/{company_id}/classification")
def update_company_classification(
    company_id: UUID,
    request: CompanyClassificationUpdate,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    company_exists = db.scalar(select(Company.id).where(Company.id == company_id))
    if company_exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable")

    record = db.get(PlatformCompanyClassification, company_id)
    previous = record.classification if record else "to_verify"
    if record is None:
        record = PlatformCompanyClassification(
            company_id=company_id,
            classification=request.classification,
        )
        db.add(record)
    elif previous != request.classification:
        record.classification = request.classification

    if previous != request.classification:
        db.add(
            PlatformCompanyClassificationEvent(
                id=uuid4(),
                company_id=company_id,
                actor_user_id=identity.user.id,
                previous_classification=previous,
                classification=request.classification,
            )
        )
    db.commit()
    return {
        "company_id": str(company_id),
        "classification": request.classification,
    }


@router.get("/catalog")
def commercial_catalog(
    response: Response,
    _identity: CurrentIdentity = Depends(require_platform_admin),
) -> dict:
    """Read-only canonical catalog. Does not change plans, modules, or credits."""

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return platform_catalog_view()


@router.get("/profitability")
def platform_profitability(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """SaaS profitability aggregates. Missing invoices stay unavailable."""

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return build_platform_profitability(db)


@router.get("/command")
def platform_command(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only PMC figures already present on the platform overview."""

    overview_payload = overview(response, identity, db, company_scope="commercial")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return project_platform_command(overview_payload)


@router.get("/companies/{company_id}/contracts")
def list_company_contracts_platform(
    company_id: UUID,
    response: Response,
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only contract metadata for Super Admin via narrow SECURITY DEFINER RPC."""
    from sqlalchemy import text as sa_text

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    dialect_name = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect_name == "postgresql":
        rows = db.execute(
            sa_text("SELECT public.avenqo_platform_list_company_contracts(:company_id)"),
            {"company_id": company_id},
        ).scalar_one()
        contracts = list(rows) if isinstance(rows, list) else []
    else:
        contracts = []
    return {"company_id": str(company_id), "contracts": contracts}
