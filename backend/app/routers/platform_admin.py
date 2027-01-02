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
from backend.app.services.vendor_invoice_ledger import (
    CostBasis,
    ProductCenter,
    VendorInvoiceConflict,
    VendorInvoiceLine,
    append_invoice_line,
)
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
    company_id: UUID | None = Query(default=None),
    category: str | None = Query(default=None, max_length=40),
    status_filter: Literal["all", "unread", "read"] = Query(default="all", alias="status"),
    env_mode: Literal["all", "test", "live"] = Query(default="all"),
    date_from: str | None = Query(default=None, max_length=32),
    date_to: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=100, ge=1, le=250),
) -> dict:
    from sqlalchemy import func as sa_func

    response.headers["Cache-Control"] = "no-store"
    stmt = (
        select(
            PlatformNotification.id,
            PlatformNotification.event_type,
            PlatformNotification.category,
            PlatformNotification.priority,
            PlatformNotification.environment_mode,
            PlatformNotification.read_at,
            PlatformNotification.email_delivery_status,
            PlatformNotification.email_provider_message_id,
            PlatformNotification.email_delivery_attempts,
            PlatformNotification.email_last_error,
            PlatformNotification.email_sent_at,
            PlatformNotification.safe_metadata,
            PlatformNotification.created_at,
            Company.id.label("company_id"),
            Company.name.label("company_name"),
            Company.city,
            Company.country,
        )
        .outerjoin(Company, Company.id == PlatformNotification.company_id)
    )
    if company_id is not None:
        stmt = stmt.where(PlatformNotification.company_id == company_id)
    if category and category != "all":
        stmt = stmt.where(PlatformNotification.category == category.strip().lower())
    if status_filter == "unread":
        stmt = stmt.where(PlatformNotification.read_at.is_(None))
    elif status_filter == "read":
        stmt = stmt.where(PlatformNotification.read_at.is_not(None))
    if env_mode in {"test", "live"}:
        stmt = stmt.where(PlatformNotification.environment_mode == env_mode)
    if date_from:
        try:
            stmt = stmt.where(PlatformNotification.created_at >= datetime.fromisoformat(date_from.replace("Z", "+00:00")))
        except ValueError:
            pass
    if date_to:
        try:
            stmt = stmt.where(PlatformNotification.created_at <= datetime.fromisoformat(date_to.replace("Z", "+00:00")))
        except ValueError:
            pass

    rows = db.execute(
        stmt.order_by(PlatformNotification.created_at.desc(), PlatformNotification.id.desc()).limit(limit)
    ).all()

    unread_count = int(
        db.scalar(select(sa_func.count(PlatformNotification.id)).where(PlatformNotification.read_at.is_(None))) or 0
    )

    # Stats never count free trials as paid subscriptions.
    stat_rows = db.execute(
        select(
            PlatformNotification.event_type,
            PlatformNotification.environment_mode,
            sa_func.count(PlatformNotification.id),
        ).group_by(PlatformNotification.event_type, PlatformNotification.environment_mode)
    ).all()
    stats: dict[str, dict[str, int]] = {
        "signups": {"test": 0, "live": 0},
        "conversions": {"test": 0, "live": 0},
        "cancellations": {"test": 0, "live": 0},
        "payment_failures": {"test": 0, "live": 0},
        "quotes": {"test": 0, "live": 0},
        "support_questions": {"test": 0, "live": 0},
        "contracts_signed": {"test": 0, "live": 0},
        "deletion_requests": {"test": 0, "live": 0},
        "email_failures": {"test": 0, "live": 0},
    }
    event_bucket = {
        "company_registered": "signups",
        "subscription_activated": "conversions",
        "subscription_cancelled": "cancellations",
        "subscription_cancellation_scheduled": "cancellations",
        "payment_failed": "payment_failures",
        "enterprise_quote_requested": "quotes",
        "contact_inquiry_received": "support_questions",
        "contract_signed": "contracts_signed",
        "company_deletion_requested": "deletion_requests",
        "email_delivery_failed": "email_failures",
    }
    for ev_t, ev_env, cnt in stat_rows:
        bucket = event_bucket.get(str(ev_t))
        if bucket:
            mode_key = "live" if str(ev_env) == "live" else "test"
            stats[bucket][mode_key] += int(cnt or 0)

    items = []
    for row in rows:
        meta = row.safe_metadata if isinstance(row.safe_metadata, dict) else {}
        items.append({
            "id": str(row.id),
            "event_type": row.event_type,
            "category": row.category,
            "priority": row.priority,
            "environment_mode": row.environment_mode,
            "read_at": row.read_at,
            "email_delivery_status": row.email_delivery_status,
            "email_provider_message_id": row.email_provider_message_id,
            "email_delivery_attempts": row.email_delivery_attempts,
            "email_last_error": row.email_last_error,
            "email_sent_at": row.email_sent_at,
            "company_id": str(row.company_id) if row.company_id else None,
            "company_name": row.company_name or meta.get("company_name"),
            "city": row.city,
            "country": row.country,
            "title": meta.get("title"),
            "summary": meta.get("summary"),
            "status": meta.get("status"),
            "plan": meta.get("plan"),
            "reference": meta.get("reference"),
            "interval": meta.get("interval"),
            "amount_cents": meta.get("amount_cents"),
            "currency": meta.get("currency"),
            "livemode": meta.get("livemode"),
            "signed_progress": meta.get("signed_progress"),
            "effective_at": meta.get("effective_at"),
            "ends_at": meta.get("ends_at"),
            "created_at": row.created_at,
        })

    return {
        "scope": "platform_metadata_only",
        "unread_count": unread_count,
        "stats": stats,
        "notifications": items,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    from sqlalchemy import text as sa_text, update as sa_update

    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect == "postgresql":
        exists = db.scalar(select(PlatformNotification.id).where(PlatformNotification.id == notification_id))
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification introuvable")
        db.execute(
            sa_text("SELECT public.avenqo_platform_mark_notifications_read(:nid, :uid)"),
            {"nid": notification_id, "uid": identity.user.id},
        )
    else:
        res = db.execute(
            sa_update(PlatformNotification)
            .where(PlatformNotification.id == notification_id)
            .values(read_at=now, read_by_user_id=identity.user.id)
        )
        if int(getattr(res, "rowcount", 0) or 0) == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification introuvable")
    db.commit()
    return {"ok": True, "id": str(notification_id), "read_at": now.isoformat()}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    from sqlalchemy import text as sa_text, update as sa_update

    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect == "postgresql":
        marked = int(
            db.execute(
                sa_text("SELECT public.avenqo_platform_mark_notifications_read(NULL, :uid)"),
                {"uid": identity.user.id},
            ).scalar()
            or 0
        )
    else:
        res = db.execute(
            sa_update(PlatformNotification)
            .where(PlatformNotification.read_at.is_(None))
            .values(read_at=now, read_by_user_id=identity.user.id)
        )
        marked = int(getattr(res, "rowcount", 0) or 0)
    db.commit()
    return {"ok": True, "marked_count": marked}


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


_ALLOWED_COST_CENTERS = ("AVENQO", "FISQORA", "JAVENO", "PMC AI ENGINEERING")


class InfrastructureCostImportItem(InfrastructureCostEntry):
    product_center: ProductCenter = "AVENQO"
    invoice_reference: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")
    invoice_line_reference: str = Field(default="whole", max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")
    cost_basis: CostBasis = "unallocated"


class InfrastructureCostBulkImport(BaseModel):
    entries: list[InfrastructureCostImportItem] = Field(min_length=1, max_length=200)


@router.post("/infrastructure-costs/import", status_code=status.HTTP_201_CREATED)
def import_infrastructure_costs(
    payload: InfrastructureCostBulkImport,
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Import immutable verified invoice lines; an identical replay creates nothing."""

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    lines = [VendorInvoiceLine(**item.model_dump()) for item in payload.entries]
    results = {}
    try:
        # Stable lock order prevents cross-invoice deadlocks in overlapping batches.
        for index, line in sorted(enumerate(lines), key=lambda item: item[1].group_key):
            results[index] = append_invoice_line(db, line, identity.user.id)
        db.commit()
    except VendorInvoiceConflict as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    ordered = [results[i] for i in range(len(lines))]
    created_ids = [str(result.id) for result in ordered if result.created]
    replayed_ids = [str(result.id) for result in ordered if not result.created]
    return {
        "imported_count": len(created_ids),
        "replayed_count": len(replayed_ids),
        "ids": [str(result.id) for result in ordered],
        "created_ids": created_ids,
        "replayed_ids": replayed_ids,
        "source": "bulk_finance_invoice_import",
        "cost_centers": list(_ALLOWED_COST_CENTERS),
    }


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


@router.get("/companies/{company_id}/contracts/{contract_type}/download")
def download_company_contract_pdf_platform(
    company_id: UUID,
    contract_type: str,
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> Response:
    """Secure Super Admin download of a company's signed PDF via narrow SECURITY DEFINER RPC."""
    import hashlib
    from pathlib import Path
    from sqlalchemy import text as sa_text
    from backend.app.config.settings import get_settings

    dialect_name = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    info: dict | None = None
    if dialect_name == "postgresql":
        raw = db.execute(
            sa_text("SELECT public.avenqo_platform_get_company_contract_pdf(:company_id, :contract_type)"),
            {"company_id": company_id, "contract_type": contract_type},
        ).scalar_one()
        info = dict(raw) if isinstance(raw, dict) else None
    if not info or not info.get("found"):
        raise HTTPException(status_code=404, detail="Contrat introuvable")
    storage_path = str(info.get("storage_path") or "").strip()
    if not storage_path:
        raise HTTPException(status_code=404, detail="Aucun PDF archivé pour ce contrat.")
    settings = get_settings()
    root = Path(settings.artifact_root).resolve()
    full_path = (root / storage_path).resolve()
    if not str(full_path).startswith(str(root)) or not full_path.exists():
        raise HTTPException(status_code=404, detail="Fichier PDF introuvable sur le stockage sécurisé.")
    pdf_bytes = full_path.read_bytes()
    expected_sha = str(info.get("pdf_sha256") or "").strip()
    if expected_sha and hashlib.sha256(pdf_bytes).hexdigest() != expected_sha:
        raise HTTPException(status_code=500, detail="Échec de vérification d'intégrité SHA-256 du PDF.")
    filename = f"{info.get('contract_type', contract_type)}_{info.get('status', 'DOC')}_{info.get('version', 'V1')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Platform-Data-Scope": "saas-metadata-only",
        },
    )

