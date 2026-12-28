"""Phase 5B: White-Label Commercial Receipts & Invoices API."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.base import UserRole
from backend.app.services.commercial_receipts_service import CommercialReceiptsService
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/commercial-receipts", tags=["commercial-receipts"])
_WRITERS = frozenset({UserRole.OWNER, UserRole.ADMIN, UserRole.MANAGER})


class SalePaymentIn(BaseModel):
    method: str = Field(min_length=2, max_length=48)
    amount_minor: int
    currency: str | None = Field(default=None, max_length=8)
    payment_status: str = Field(default="received", pattern="^(approved|received|refunded|bank_settled)$")
    card_last4: str | None = Field(default=None, max_length=4)
    card_brand: str | None = Field(default=None, max_length=32)
    auth_code: str | None = Field(default=None, max_length=64)
    terminal_ref: str | None = Field(default=None, max_length=80)
    receipt_reference: str | None = Field(default=None, max_length=120)


class SaleIngestRequest(BaseModel):
    source_provider: str = Field(min_length=2, max_length=64)
    external_sale_id: str = Field(min_length=1, max_length=160)
    invoice_number: str = Field(min_length=1, max_length=80)
    source_mode: str = Field(default="realtime", pattern="^(realtime|historical|demo)$")
    channel: str = Field(default="pos", pattern="^(pos|ecommerce|invoice)$")
    establishment_name: str | None = Field(default=None, max_length=160)
    cashier_register: str | None = Field(default=None, max_length=80)
    customer_name: str | None = Field(default=None, max_length=160)
    customer_email: str | None = Field(default=None, max_length=255)
    currency: str = Field(min_length=3, max_length=8)
    subtotal_minor: int = 0
    discount_minor: int = 0
    shipping_minor: int = 0
    tax_total_minor: int = 0
    tip_minor: int = 0
    total_minor: int = 0
    items: list[dict[str, Any]] = Field(default_factory=list)
    taxes: list[dict[str, Any]] = Field(default_factory=list)
    payments: list[SalePaymentIn] = Field(default_factory=list)
    occurred_at: datetime | None = None
    original_document_ref: str | None = Field(default=None, max_length=255)


class RefundRequest(BaseModel):
    refund_minor: int = Field(gt=0)
    method: str = Field(default="refund", max_length=48)


@router.get("/sales")
def list_sales(
    source_mode: str | None = Query(default=None),
    source_provider: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    tx_type: str | None = Query(default=None, pattern="^(all|sale|refund|exchange)$"),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return CommercialReceiptsService(db).list_sales(
        company_id=identity.user.company_id,
        user_id=identity.user.id,
        source_mode=source_mode,
        source_provider=source_provider,
        search=search,
        status=status_filter,
        tx_type=tx_type,
        limit=limit,
        offset=offset,
    )


@router.post("/sales", status_code=status.HTTP_201_CREATED)
def ingest_sale(
    payload: SaleIngestRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _WRITERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    svc = CommercialReceiptsService(db)
    try:
        sale, created = svc.ingest_sale(
            company_id=identity.user.company_id,
            source_provider=payload.source_provider,
            external_sale_id=payload.external_sale_id,
            invoice_number=payload.invoice_number,
            currency=payload.currency,
            items=payload.items,
            payments=[p.model_dump() for p in payload.payments],
            source_mode=payload.source_mode,
            channel=payload.channel,
            establishment_name=payload.establishment_name,
            cashier_register=payload.cashier_register,
            customer_name=payload.customer_name,
            customer_email=payload.customer_email,
            subtotal_minor=payload.subtotal_minor,
            discount_minor=payload.discount_minor,
            shipping_minor=payload.shipping_minor,
            tax_total_minor=payload.tax_total_minor,
            tip_minor=payload.tip_minor,
            total_minor=payload.total_minor,
            taxes=payload.taxes,
            occurred_at=payload.occurred_at,
            original_document_ref=payload.original_document_ref,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    out = svc.serialize_sale(sale)
    out["idempotent_created"] = created
    return out


@router.post("/sales/{sale_id}/refund")
def refund_sale(
    sale_id: UUID,
    payload: RefundRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _WRITERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return CommercialReceiptsService(db).apply_refund(
            company_id=identity.user.company_id,
            sale_id=sale_id,
            refund_minor=payload.refund_minor,
            method=payload.method,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/sales/{sale_id}/pdf")
def download_sale_pdf(
    sale_id: str,
    kind: str = Query(default="invoice_client", pattern="^(invoice_client|invoice_merchant|payment_slip_client|payment_slip_merchant|order_summary)$"),
    format: str = Query(default="thermal_80mm", pattern="^(thermal_58mm|thermal_80mm|58mm|80mm|a4|letter)$"),
    payment_id: UUID | None = Query(default=None),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Response:
    apply_tenant_rls(db, identity.user.company_id)
    normalized_format = {"80mm": "thermal_80mm", "58mm": "thermal_58mm"}.get(format, format)
    try:
        pdf_bytes, filename, _ = CommercialReceiptsService(db).render_and_archive_pdf_by_ref(
            company_id=identity.user.company_id,
            sale_ref=sale_id,
            document_kind=kind,
            page_format=normalized_format,
            payment_id=payment_id,
            archive_to_vault=not sale_id.startswith(("ds:", "tx:")),
            actor_user_id=identity.user.id,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "X-AI-Credits-Consumed": "0",
        },
    )
