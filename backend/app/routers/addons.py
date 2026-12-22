"""Tenant add-on catalog, quote, and confirmed capacity changes."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, require_permission
from backend.app.dependencies.billing import get_billing_provider_optional
from backend.app.services.addon_service import AddonError, capacity_snapshot, confirm_addons, quote_addons
from backend.app.services.stripe_gateway import BillingProvider
from backend.app.config.settings import get_settings

manage_billing = require_permission("billing:manage")
from payments.addons import addon_catalog_view

router = APIRouter(prefix="/billing/addons", tags=["billing-addons"])


class AddonQuoteRequest(BaseModel):
    quantities: dict[str, int] = Field(default_factory=dict)
    interval: str = Field(default="month", pattern="^(month|year)$")


class AddonConfirmRequest(AddonQuoteRequest):
    confirmed: bool = False
    payment_confirmed: bool = False


@router.get("")
def list_addons() -> dict[str, object]:
    return addon_catalog_view()


@router.post("/quote")
def quote(
    request: AddonQuoteRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return quote_addons(db, identity.user.company_id, request.quantities, request.interval)
    except AddonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/capacity")
def capacity(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return capacity_snapshot(db, identity.user.company_id)


@router.post("/confirm")
def confirm(
    request: AddonConfirmRequest,
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
    provider: BillingProvider | None = Depends(get_billing_provider_optional),
) -> dict[str, object]:
    settings = get_settings()
    try:
        return confirm_addons(
            db,
            identity.user.company_id,
            request.quantities,
            interval=request.interval,
            confirmed=request.confirmed,
            payment_confirmed=request.payment_confirmed,
            provider=provider,
            price_id_for=settings.stripe_addon_price_id,
        )
    except AddonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
