"""Routes de facturation Stripe du tenant courant."""

import logging
from typing import Any, Sequence
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from fastapi.responses import RedirectResponse as HTTPRedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.core.error_localization import localized_api_message
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_account_notifier, get_current_identity, require_permission
from backend.app.dependencies.subscription import require_signed_mandatory_contracts
from backend.app.services.account_notifications import AccountNotifier
from backend.app.dependencies.billing import (
    get_billing_provider,
    get_billing_provider_optional,
    get_billing_service,
    get_credit_balance_service,
    get_invoice_fiscal_service,
)
from backend.app.core.rate_limit import rate_limit
from backend.app.schemas.billing import (
    AICreditBalanceResponse,
    AICreditBreakdownItem,
    AICreditBreakdownResponse,
    AICreditHistoryItem,
    AICreditHistoryResponse,
    ChangePlanRequest,
    CheckoutRequest,
    CreditPackCheckoutRequest,
    CreditPackResponse,
    EnterpriseQuoteRequest,
    EnterpriseQuoteResponse,
    InvoiceResponse,
    InvoiceFiscalSummaryResponse,
    InvoiceHistoryResponse,
    TestInvoiceDocumentResponse,
    PaymentMethodSummary,
    PlanResponse,
    RedirectResponse,
    SubscriptionResponse,
)
from backend.app.services.billing_service import (
    BillingConfigurationError,
    BillingOperationError,
    BillingService,
)
from backend.app.services.invoice_fiscal_service import (
    InvoiceExportFormatError,
    InvoiceFiscalService,
    InvoiceNotFoundError,
)
from backend.app.services.stripe_gateway import BillingProvider, StripeCustomerNotFoundError, StripePriceNotFoundError, StripeTaxConfigurationError, StripeWebhookSignatureError
from backend.app.services.stripe_invoice_sync import sync_customer_invoices
from backend.app.models import BillingAccount, BillingInvoice, BillingTestDocument, Company, TenantAICreditBalance, TenantAICreditLedgerEntry, TenantAIProviderAttempt
from payments import PLANS
from modules.registry import BUSINESS_MODULE_REGISTRY, ModuleAvailability

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])
manage_billing = require_permission("billing:manage")


def _stripe_paid_invoice_ids(provider: BillingProvider | None, customer_id: str | None) -> set[str] | None:
    """Ids Stripe still reports as paid. None means Stripe could not be asked."""
    if provider is None or not customer_id:
        return None
    try:
        invoices = provider.list_customer_invoices(customer_id, limit=100)
    except Exception as exc:
        text = str(exc).lower()
        if getattr(exc, "code", None) == "resource_missing" or "no such customer" in text or "no such invoice" in text:
            return set()
        return None
    return {str(invoice.get("id")) for invoice in invoices if str(invoice.get("status") or "") == "paid"}


def _credit_usage_period_start(period: str, identity: CurrentIdentity, db: Session) -> datetime:
    now = datetime.now(timezone.utc)
    try:
        tenant_timezone = ZoneInfo(identity.user.company.timezone or "UTC")
    except ZoneInfoNotFoundError:
        tenant_timezone = timezone.utc

    if period == "today":
        local_now = now.astimezone(tenant_timezone)
        return local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    if period == "7d":
        return now - timedelta(days=7)
    if period == "30d":
        return now - timedelta(days=30)

    balance = db.get(TenantAICreditBalance, identity.user.company_id)
    billing_period = balance.monthly_period if balance is not None else now.strftime("%Y-%m")
    try:
        return datetime.strptime(billing_period, "%Y-%m").replace(tzinfo=timezone.utc)
    except ValueError:
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _central_entrypoints(db: Session, company_id: UUID, attempts: Sequence[TenantAIProviderAttempt]) -> dict[UUID, str]:
    """Spoken Avenqo IA sessions stay Copilot. Phone calls stay Voice AI."""
    from backend.app.models import VoiceCentralSession

    conversation_ids = list({attempt.conversation_id for attempt in attempts if attempt.conversation_id})
    entrypoints: dict[UUID, str] = {}
    for start in range(0, len(conversation_ids), 500):
        rows = db.scalars(
            select(VoiceCentralSession).where(
                VoiceCentralSession.company_id == company_id,
                VoiceCentralSession.conversation_id.in_(conversation_ids[start:start + 500]),
            )
        ).all()
        for row in rows:
            entrypoint = str((row.source_context or {}).get("entrypoint") or "")
            if entrypoint:
                entrypoints[row.conversation_id] = entrypoint
    return entrypoints


def _ai_usage_module(
    operation: str | None,
    *,
    module_id: str | None = None,
    entrypoint: str | None = None,
) -> str:
    if entrypoint == "central" or module_id in {"central", "copilot"}:
        return "Copilot"
    known_modules = {
        "retail": "Retail AI",
        "crm": "CRM AI",
        "ocr": "OCR AI",
        "marketing": "Marketing AI",
        "voice": "Voice AI",
    }
    known_modules.update({
        "accounting": "Accounting AI",
        "trading": "Trading AI",
        "global": "Global Intelligence",
        "global_intelligence": "Global Intelligence",
        "enterprise": "My Business",
        "enterprise_intelligence": "My Business",
    })
    if module_id in known_modules:
        return known_modules[module_id]
    normalized = (operation or "").lower()
    if "voice" in normalized:
        return "Voice AI"
    if "retail" in normalized or "sales" in normalized:
        return "Retail AI"
    if "crm" in normalized or "appointment" in normalized:
        return "CRM AI"
    if "ocr" in normalized or "document" in normalized:
        return "OCR AI"
    if "marketing" in normalized:
        return "Marketing AI"
    if "copilot" in normalized or "chat" in normalized or normalized in {
        "generate", "generate_with_tools", "stream"
    }:
        return "Copilot"
    return "Autre"


def _debited_attempt_credits(
    db: Session, company_id: UUID, attempts: Sequence[TenantAIProviderAttempt]
) -> dict[UUID, int]:
    """Display wallet debits, excluding provider costs absorbed by Avenqo."""
    request_ids = list({attempt.avenqo_request_id for attempt in attempts})
    debits = {}
    for start in range(0, len(request_ids), 500):
        rows = db.execute(select(
            TenantAICreditLedgerEntry.reference_id,
            func.sum(-TenantAICreditLedgerEntry.included_delta - TenantAICreditLedgerEntry.purchased_delta),
        ).where(
            TenantAICreditLedgerEntry.company_id == company_id,
            TenantAICreditLedgerEntry.reference_id.in_(request_ids[start:start + 500]),
            TenantAICreditLedgerEntry.transaction_type.in_(["ai_usage", "ai_settlement"]),
        ).group_by(TenantAICreditLedgerEntry.reference_id)).all()
        debits.update({reference: max(int(credits or 0), 0) for reference, credits in rows})
    return {
        attempt.id: debits.get(attempt.avenqo_request_id, attempt.avenqo_credits or 0)
        if attempt.avenqo_credits else 0
        for attempt in attempts
    }


def _plan_display_price(plan_obj: Any, currency: str) -> tuple[float | None, float | None]:
    usd = getattr(plan_obj, "monthly_price_usd", None) if plan_obj is not None else None
    cad = getattr(plan_obj, "monthly_price_cad", None) if plan_obj is not None else None
    code = (currency or "CAD").upper()
    if code == "CAD":
        display = cad if cad is not None else usd
    else:
        display = usd if usd is not None else cad
    return usd, display


def subscription_response(
    account: Any,
    company: Any = None,
    *,
    payment_method: Any = None,
) -> SubscriptionResponse:
    plan_obj = next((p for p in PLANS if p.code.value == account.plan_code), None)
    plan_name = plan_obj.name if plan_obj else account.plan_code.capitalize()
    currency = (company.currency_code or "CAD").upper() if company else "CAD"
    usd, price = _plan_display_price(plan_obj, currency)
    from payments.master_catalog import CATALOG_VERSION
    from payments.plans import contractual_monthly_cad, plan_for_account
    schedule = getattr(account, "price_schedule", "current")
    if schedule == CATALOG_VERSION:
        currency = str((getattr(account, "trial_notifications_json", None) or {}).get("master_billing_currency") or "CAD")
    historical_plan = None
    if plan_obj is not None:
        historical_plan = plan_for_account(account.plan_code, schedule)
        usd, price = _plan_display_price(historical_plan, currency)
        if currency == "CAD":
            price = contractual_monthly_cad(account.plan_code, schedule)
        elif schedule == CATALOG_VERSION:
            price = None
    comp_name = company.name if company else None
    stripe_linked = bool(account.stripe_subscription_id)
    notes = getattr(account, "trial_notifications_json", None) or {}
    verified_interval = notes.get("verified_billing_interval")
    interval = verified_interval or notes.get("card_first_interval", "month")
    amount_cents = notes.get("verified_billing_amount_cents")
    verified_amount = stripe_linked and verified_interval in {"month", "year"} and isinstance(amount_cents, int)
    if verified_amount and isinstance(amount_cents, int):
        currency = str(notes.get("verified_billing_currency") or currency).upper()
        from payments.master_local_catalog import ZERO_DECIMAL
        billing_amount = amount_cents / (1 if currency in ZERO_DECIMAL else 100)
    elif schedule == CATALOG_VERSION and historical_plan is not None and interval == "year" and currency == "CAD":
        billing_amount = historical_plan.annual_price_cad
    else:
        billing_amount = price if interval == "month" else None
    entitlement_status = str(account.status or "inactive")
    stripe_payment_status = (
        "canceling_at_period_end"
        if stripe_linked and account.cancel_at_period_end and account.status in {"active", "trialing"}
        else (account.status if stripe_linked else "unlinked")
    )
    # Never present Stripe Active / Paid / renewal without a linked Stripe subscription id.
    display_status = (
        "inactive"
        if not stripe_linked
        else stripe_payment_status
    )
    return SubscriptionResponse(
        plan_code=account.plan_code,
        status=display_status,
        current_period_end=account.current_period_end if stripe_linked else None,
        cancel_at_period_end=account.cancel_at_period_end,
        plan_name=plan_name,
        monthly_price_usd=usd,
        monthly_price=price,
        billing_frequency="annual" if interval == "year" else "monthly",
        billing_amount=billing_amount,
        billing_amount_verified=verified_amount,
        requires_sales_contact=bool(historical_plan and historical_plan.requires_sales_contact),
        currency=currency,
        stripe_subscription_linked=stripe_linked,
        entitlement_status=entitlement_status,
        stripe_payment_status=stripe_payment_status,
        company_name=comp_name,
        payment_method=payment_method,
    )


def _backfill_stripe_invoices(
    db: Session,
    provider: BillingProvider | None,
    settings: Settings,
    company_id: UUID,
) -> bool:
    if provider is None:
        return False
    try:
        sync_customer_invoices(db, provider, settings, company_id)
        return True
    except Exception:
        # L'historique local reste disponible même si Stripe est momentanément indisponible.
        logger.exception("Stripe invoice backfill failed for tenant %s", company_id)
        db.rollback()
        return False


_limit_local_quotes = rate_limit("billing_local_quotes", "rate_limit_billing_per_minute")


async def _rate_limit_local_quotes(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if request.query_params.get("country") is not None:
        await _limit_local_quotes(request, settings)


@router.get("/plans", response_model=list[PlanResponse], dependencies=[Depends(_rate_limit_local_quotes)])
def plans(country: str | None = None, settings: Settings = Depends(get_settings),
          provider: BillingProvider | None = Depends(get_billing_provider_optional)) -> list[PlanResponse]:
    result = [PlanResponse(
        code=plan.code.value,
        name=plan.name,
        requires_sales_contact=plan.requires_sales_contact,
        monthly_price_cad=plan.monthly_price_cad,
        annual_price_cad=plan.annual_price_cad,
        monthly_price_usd=plan.monthly_price_usd,
        monthly_price=plan.monthly_price_cad if plan.monthly_price_cad is not None else plan.monthly_price_usd,
        currency="CAD",
        module_limit=plan.max_selectable_modules,
        max_users=plan.max_users,
        monthly_ai_credits=plan.monthly_ai_credits,
        max_sites=plan.max_sites,
        modules=[{"key": module.key, "display_name": module.display_name,
            "description": module.description, "availability": module.availability.value,
            "selectable": module.is_available and module.availability == ModuleAvailability.AVAILABLE}
            for module in BUSINESS_MODULE_REGISTRY if plan.allows_module(module.key)],
    ) for plan in PLANS]
    if country is None:
        return result
    from payments.master_local_catalog import (
        COUNTRY_CURRENCY, LocalTariff, LocalTariffError, CAD_AMOUNTS,
        billing_country, local_tariff, verify_tariff,
    )
    requested = country.strip().upper()
    currency = COUNTRY_CURRENCY.get(requested)
    if currency is None:
        raise HTTPException(status_code=422, detail="Unknown billing country")
    quotes: dict[tuple[str, str], LocalTariff] = {}
    try:
        _, currency = billing_country(requested)
        if provider is None:
            raise LocalTariffError("Stripe unavailable")
        for plan in result:
            for interval in ("month", "year"):
                if currency == "CAD":
                    price_id = settings.stripe_master_price_id(plan.code, interval)
                    if not price_id:
                        raise LocalTariffError("CAD tariff unconfigured")
                    tariff = LocalTariff(price_id, currency, CAD_AMOUNTS[plan.code, interval], plan.code, interval)
                else:
                    tariff = local_tariff(settings.stripe_master_local_plan_prices, currency, plan.code, interval)
                quotes[plan.code, interval] = verify_tariff(
                    tariff, provider.retrieve_price(tariff.price_id),
                    test_mode=(settings.stripe_secret_key or "").startswith(("sk_test_", "rk_test_")),
                )
    except Exception:
        # No fallback to CAD or an estimated exchange rate on a foreign selection.
        # Only ordinary /plans remains the preexisting CAD reference catalog.
        quotes = {}
    for plan in result:
        plan.billing_country = requested
        plan.currency = currency
        plan.local_price_available = bool(quotes)
        plan.monthly_price = float(quotes[plan.code, "month"].major_amount) if quotes else None
        plan.annual_price = float(quotes[plan.code, "year"].major_amount) if quotes else None
    return result


@router.get("/subscription", response_model=SubscriptionResponse)
def subscription(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    service: BillingService = Depends(get_billing_service),
) -> SubscriptionResponse:
    account = db.scalar(
        select(BillingAccount).where(
            BillingAccount.company_id == identity.user.company_id,
        )
    )
    if account is None:
        plan_obj = next((p for p in PLANS if p.code.value == identity.user.company.subscription_plan), None)
        currency = (identity.user.company.currency_code or "CAD").upper()
        usd, price = _plan_display_price(plan_obj, currency)
        return SubscriptionResponse(
            plan_code=identity.user.company.subscription_plan,
            status="inactive",
            current_period_end=None,
            cancel_at_period_end=False,
            plan_name=plan_obj.name if plan_obj else identity.user.company.subscription_plan.capitalize(),
            monthly_price_usd=usd,
            monthly_price=price,
            billing_frequency="monthly",
            currency=currency,
            stripe_subscription_linked=False,
            entitlement_status="inactive",
            stripe_payment_status="unlinked",
            company_name=identity.user.company.name,
            payment_method=None,
        )
    try:
        account = service.refresh_stripe_payment_evidence(identity.user.company)
    except (BillingConfigurationError, StripeCustomerNotFoundError, StripePriceNotFoundError):
        pass
    except Exception:
        logger.exception("Sandbox Stripe evidence refresh failed for tenant %s", identity.user.company_id)
    payment_method = None
    if account.stripe_subscription_id and account.stripe_customer_id:
        card_lookup = getattr(service.provider, "get_customer_card_payment_method", None)
        if callable(card_lookup):
            try:
                payment_method = card_lookup(account.stripe_customer_id)
            except Exception:
                logger.exception(
                    "Stripe payment method lookup failed for tenant %s",
                    identity.user.company_id,
                )
    return subscription_response(
        account,
        company=identity.user.company,
        payment_method=payment_method,
    )


@router.get("/provider-status")
def provider_status(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    account = db.scalar(
        select(BillingAccount).where(BillingAccount.company_id == identity.user.company_id)
    )
    subscription_linked = bool(account and account.stripe_subscription_id)
    configured = bool(settings.stripe_secret_key and settings.stripe_webhook_secret)
    return {
        "provider": "stripe",
        "configured": configured,
        "customer_linked": bool(account and account.stripe_customer_id),
        "subscription_linked": subscription_linked,
        "subscription_status": account.status if (account and subscription_linked) else "inactive",
        "portal_available": bool(configured and account and account.stripe_customer_id),
    }


@router.post(
    "/checkout",
    response_model=RedirectResponse,
    dependencies=[Depends(rate_limit("billing_checkout", "rate_limit_billing_per_minute")),
                  Depends(require_signed_mandatory_contracts)],
)
def checkout(
    request: CheckoutRequest,
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> RedirectResponse:
    try:
        return RedirectResponse(url=service.create_checkout(
            identity.user.company, request.plan_code, interval=request.interval,
            consents=request.consents, actor_user_id=identity.user_id,
        ))
    except (StripeCustomerNotFoundError, StripePriceNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (BillingConfigurationError, StripeTaxConfigurationError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (BillingOperationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/change-plan", response_model=SubscriptionResponse,
             dependencies=[Depends(require_signed_mandatory_contracts)])
def change_plan(
    request: ChangePlanRequest,
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> SubscriptionResponse:
    try:
        return subscription_response(service.change_plan(identity.user.company_id, request.plan_code))
    except BillingConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (BillingOperationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/cancel", response_model=SubscriptionResponse)
def cancel(
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> SubscriptionResponse:
    try:
        return subscription_response(service.cancel(identity.user.company_id, actor_user_id=identity.user.id))
    except StripeCustomerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (BillingOperationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/reactivate", response_model=SubscriptionResponse)
def reactivate(
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> SubscriptionResponse:
    try:
        return subscription_response(service.reactivate(identity.user.company_id, actor_user_id=identity.user.id))
    except StripeCustomerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (BillingOperationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/portal", response_model=RedirectResponse)
def portal(
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> RedirectResponse:
    try:
        return RedirectResponse(url=service.create_portal(identity.user.company))
    except (StripeCustomerNotFoundError, StripePriceNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (BillingOperationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/invoices", response_model=list[InvoiceResponse])
def invoices(
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
    provider: BillingProvider | None = Depends(get_billing_provider_optional),
    settings: Settings = Depends(get_settings),
    skip: int = 0,
    limit: int = 50,
) -> list[InvoiceResponse]:
    limit = min(max(limit, 1), 200)
    skip = max(skip, 0)
    _backfill_stripe_invoices(db, provider, settings, identity.user.company_id)
    invoices_list = db.scalars(
        select(BillingInvoice)
        .where(
            BillingInvoice.company_id == identity.user.company_id,
            BillingInvoice.stripe_invoice_id.not_like("in_seed_%"),
        )
        .order_by(BillingInvoice.issued_at.desc())
    ).all()
    items = [InvoiceResponse.model_validate(invoice) for invoice in invoices_list]
    return items[skip : skip + limit]


@router.get("/invoices/history", response_model=InvoiceHistoryResponse)
def invoice_history(
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
    db: Session = Depends(get_db),
    provider: BillingProvider | None = Depends(get_billing_provider_optional),
    settings: Settings = Depends(get_settings),
    offset: int = 0,
    limit: int = 20,
    start: datetime | None = None,
    end: datetime | None = None,
    fiscal_year: int | None = Query(default=None, ge=2000, le=2200),
) -> InvoiceHistoryResponse:
    # Le frontend Avenqo charge cet endpoint, donc le backfill doit être fait ici aussi.
    synchronized = _backfill_stripe_invoices(db, provider, settings, identity.user.company_id)
    items, total = service.get_company_invoices(
        identity.user.company_id,
        start=start,
        end=end,
        fiscal_year=fiscal_year,
        offset=offset,
        limit=limit,
    )
    if total == 0 and offset == 0:
        items = service.ensure_company_invoices(identity.user.company_id)
        total = len(items)

    bounded_limit = min(max(limit, 1), 200)
    account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == identity.user.company_id))
    confirmed_ids = _stripe_paid_invoice_ids(provider, account.stripe_customer_id if account is not None else None)
    visible = []
    for invoice in items:
        payload = InvoiceResponse.model_validate(invoice)
        confirmed = None if confirmed_ids is None else invoice.stripe_invoice_id in confirmed_ids
        visible.append(payload.model_copy(update={"stripe_confirmed": confirmed}))
    return InvoiceHistoryResponse(
        environment="test" if (settings.stripe_secret_key or "").startswith("sk_test_") else "live",
        synchronization_status="ready" if synchronized else "unavailable",
        items=visible,
        total=total,
        offset=max(offset, 0),
        limit=bounded_limit,
        test_documents=[TestInvoiceDocumentResponse.model_validate(document) for document in db.scalars(
            select(BillingTestDocument).where(BillingTestDocument.company_id == identity.user.company_id)
            .order_by(BillingTestDocument.issued_at.desc()).limit(50)
        )],
    )


@router.get("/invoices/export/{export_format}")
def invoice_history_export(
    export_format: str,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
    start: datetime | None = None,
    end: datetime | None = None,
    fiscal_year: int | None = Query(default=None, ge=2000, le=2200),
) -> Response:
    try:
        content, media_type, file_name = service.get_invoice_export(
            identity.user.company_id,
            export_format.lower(),
            start=start,
            end=end,
            fiscal_year=fiscal_year,
        )
    except InvoiceExportFormatError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )


@router.get("/invoices/fiscal/{fiscal_year}", response_model=InvoiceFiscalSummaryResponse)
def invoice_fiscal_summary(
    fiscal_year: int,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> InvoiceFiscalSummaryResponse:
    if fiscal_year < 2000 or fiscal_year > 2200:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid fiscal year")
    return InvoiceFiscalSummaryResponse.model_validate(
        service.get_paid_subscription_totals(identity.user.company_id, fiscal_year)
    )


@router.get("/invoices/fiscal/{fiscal_year}/pdf")
def invoice_fiscal_pdf(
    fiscal_year: int,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> Response:
    if fiscal_year < 2000 or fiscal_year > 2200:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid fiscal year")
    content, media_type, file_name = service.get_fiscal_summary_pdf(
        identity.user.company_id,
        fiscal_year,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )


@router.get("/test-invoice-documents/{document_id}/pdf")
def test_invoice_document_pdf(
    document_id: UUID,
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
) -> Response:
    document = db.scalar(select(BillingTestDocument).where(
        BillingTestDocument.id == document_id,
        BillingTestDocument.company_id == identity.user.company_id,
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    # Only an explicitly imported, tenant-scoped test PDF; no Stripe redirect or ledger write.
    return Response(content=document.pdf_content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="facture-avenqo-test-{document.id}.pdf"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
def invoice_detail(
    invoice_id: UUID,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> InvoiceResponse:
    try:
        return InvoiceResponse.model_validate(
            service.get_invoice(identity.user.company_id, invoice_id)
        )
    except InvoiceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/invoices/{invoice_id}/avenqo-pdf")
def avenqo_invoice_pdf(
    invoice_id: UUID,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> Response:
    try:
        invoice = service.get_invoice(identity.user.company_id, invoice_id)
    except InvoiceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    content, media_type, file_name = service.generate_invoice_pdf(invoice)
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{file_name}"',
        "Cache-Control": "private, no-store",
    })


@router.get("/invoices/{invoice_id}/pdf")
def official_invoice_pdf(
    invoice_id: UUID,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> Response:
    try:
        invoice = service.get_invoice(identity.user.company_id, invoice_id)
    except InvoiceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if invoice.invoice_pdf and invoice.invoice_pdf.startswith("http"):
        return HTTPRedirectResponse(invoice.invoice_pdf, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Stripe original PDF unavailable. Download the AVENQO copy from /avenqo-pdf.",
    )


@router.get("/invoices/{invoice_id}/export/{export_format}")
def single_invoice_export(
    invoice_id: UUID,
    export_format: str,
    identity: CurrentIdentity = Depends(manage_billing),
    service: InvoiceFiscalService = Depends(get_invoice_fiscal_service),
) -> Response:
    try:
        content, media_type, file_name = service.get_invoice_export(
            identity.user.company_id,
            export_format.lower(),
            invoice_id=invoice_id,
        )
    except InvoiceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvoiceExportFormatError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )


@router.get("/ai-credits", response_model=AICreditBalanceResponse)
@router.get("/ai-credits/balance", response_model=AICreditBalanceResponse)
def ai_credit_balance(
    identity: CurrentIdentity = Depends(get_current_identity),
    service: BillingService = Depends(get_credit_balance_service),
) -> AICreditBalanceResponse:
    return AICreditBalanceResponse.model_validate(
        service.get_credit_balance(
            identity.user.company_id,
            identity.user.company.subscription_plan,
        )
    )


@router.get("/ai-credits/breakdown", response_model=AICreditBreakdownResponse)
def ai_credits_breakdown(
    period: str = Query(default="billing_period"),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> AICreditBreakdownResponse:
    period_start = _credit_usage_period_start(period, identity, db)
    attempts = db.scalars(
        select(TenantAIProviderAttempt)
        .where(
            TenantAIProviderAttempt.company_id == identity.user.company_id,
            TenantAIProviderAttempt.created_at >= period_start,
        )
    ).all()

    module_counts: dict[str, int] = {
        "Retail AI": 0,
        "CRM AI": 0,
        "Copilot": 0,
        "OCR AI": 0,
        "Marketing AI": 0,
        "Voice AI": 0,
        "Autre": 0,
    }

    total = 0
    debited = _debited_attempt_credits(db, identity.user.company_id, attempts)
    entrypoints = _central_entrypoints(db, identity.user.company_id, attempts)
    for att in attempts:
        creds = debited[att.id]
        module_counts[_ai_usage_module(
            att.operation,
            module_id=att.module_id,
            entrypoint=entrypoints.get(att.conversation_id) if att.conversation_id is not None else None,
        )] += creds
        total += creds

    items = []
    for mod, count in module_counts.items():
        pct = round((count / total * 100), 1) if total > 0 else 0.0
        items.append(AICreditBreakdownItem(module=mod, credits_used=count, percentage=pct))

    return AICreditBreakdownResponse(
        period=period,
        total_used=total,
        items=items,
    )


@router.get("/ai-credits/history", response_model=AICreditHistoryResponse)
def ai_credits_history(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    period: str = Query(default="billing_period"),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> AICreditHistoryResponse:
    period_start = _credit_usage_period_start(period, identity, db)
    filters = (
        TenantAIProviderAttempt.company_id == identity.user.company_id,
        TenantAIProviderAttempt.created_at >= period_start,
    )
    query = (
        select(TenantAIProviderAttempt)
        .where(*filters)
        .order_by(TenantAIProviderAttempt.created_at.desc(), TenantAIProviderAttempt.id.desc())
    )
    total = (
        db.scalar(
            select(func.count())
            .select_from(TenantAIProviderAttempt)
            .where(*filters)
        )
        or 0
    )

    attempts = db.scalars(query).all()
    from backend.app.models import User
    actor_ids = {att.user_id for att in attempts if att.user_id is not None}
    actors = {user.id: f"{user.first_name} {user.last_name}".strip() for user in db.scalars(
        select(User).where(User.company_id == identity.user.company_id, User.id.in_(actor_ids))
    )} if actor_ids else {}
    items = []
    debited = _debited_attempt_credits(db, identity.user.company_id, attempts)
    entrypoints = _central_entrypoints(db, identity.user.company_id, attempts)
    represented = {att.avenqo_request_id for att in attempts}
    for att in attempts:
        op = (att.operation or "Requête IA").replace("_", " ").title()
        timestamp = att.created_at
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        items.append(
            AICreditHistoryItem(
                id=str(att.id),
                date=timestamp.isoformat(),
                module=_ai_usage_module(
                    att.operation,
                    module_id=att.module_id,
                    entrypoint=entrypoints.get(att.conversation_id) if att.conversation_id is not None else None,
                ),
                operation=op,
                credits_used=debited[att.id],
                user=actors.get(att.user_id, "—") if att.user_id is not None else "—",
            )
        )
    settlements = db.scalars(
        select(TenantAICreditLedgerEntry)
        .where(
            TenantAICreditLedgerEntry.company_id == identity.user.company_id,
            TenantAICreditLedgerEntry.transaction_type == "ai_settlement",
            TenantAICreditLedgerEntry.created_at >= period_start,
        )
        .order_by(TenantAICreditLedgerEntry.created_at.desc(), TenantAICreditLedgerEntry.id.desc())
    ).all()
    for entry in settlements:
        if entry.reference_id and entry.reference_id in represented:
            continue
        credits_used = max(-(entry.included_delta + entry.purchased_delta), 0)
        if credits_used <= 0:
            continue
        timestamp = entry.created_at
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        items.append(
            AICreditHistoryItem(
                id=str(entry.id),
                date=timestamp.isoformat(),
                module="Registre",
                operation="Règlement de crédits",
                credits_used=credits_used,
                user="—",
            )
        )
    items.sort(key=lambda item: item.date, reverse=True)
    total = len(items)
    page = items[offset:offset + limit]
    return AICreditHistoryResponse(
        items=page,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/ai-credits/usage")
def ai_credits_usage(
    period: str = Query(default="billing_period"),
    user_id: UUID | None = Query(default=None),
    module: str | None = Query(default=None),
    operation: str | None = Query(default=None),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    from backend.app.core.permission_grants import effective_permissions
    granted = set(effective_permissions(identity.user))
    company_wide = "billing:manage" in granted or "users:manage" in granted
    scoped_user = user_id if company_wide else identity.user.id
    if not company_wide and user_id is not None and user_id != identity.user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    period_start = _credit_usage_period_start(period, identity, db)
    filters = [
        TenantAIProviderAttempt.company_id == identity.user.company_id,
        TenantAIProviderAttempt.created_at >= period_start,
    ]
    if scoped_user is not None:
        filters.append(TenantAIProviderAttempt.user_id == scoped_user)
    if operation:
        filters.append(TenantAIProviderAttempt.operation == operation)
    attempts = db.scalars(select(TenantAIProviderAttempt).where(*filters)).all()
    debited = _debited_attempt_credits(db, identity.user.company_id, attempts)
    entrypoints = _central_entrypoints(db, identity.user.company_id, attempts)
    by_module: dict[str, int] = {}
    by_employee: dict[str, int] = {}
    by_agent: dict[str, int] = {}
    by_operation: dict[str, int] = {}
    by_day: dict[str, int] = {}
    by_week: dict[str, int] = {}
    total = 0
    from backend.app.models import User
    employee_labels = {
        str(user.id): f"{user.first_name} {user.last_name}".strip() or str(user.id)
        for user in db.scalars(select(User).where(User.company_id == identity.user.company_id)).all()
    }
    for attempt in attempts:
        label = _ai_usage_module(
            attempt.operation,
            module_id=attempt.module_id,
            entrypoint=entrypoints.get(attempt.conversation_id) if attempt.conversation_id is not None else None,
        )
        if module and label != module and attempt.module_id != module:
            continue
        credits = debited[attempt.id]
        total += credits
        by_module[label] = by_module.get(label, 0) + credits
        employee_id = str(attempt.user_id) if attempt.user_id is not None else "unassigned"
        employee = employee_labels.get(employee_id, employee_id)
        by_employee[employee] = by_employee.get(employee, 0) + credits
        agent = attempt.agent_id or "unassigned"
        by_agent[agent] = by_agent.get(agent, 0) + credits
        op_name = attempt.operation or "unknown"
        by_operation[op_name] = by_operation.get(op_name, 0) + credits
        stamp = attempt.created_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        day = stamp.date().isoformat()
        by_day[day] = by_day.get(day, 0) + credits
        iso = stamp.isocalendar()
        week = f"{iso.year}-W{iso.week:02d}"
        by_week[week] = by_week.get(week, 0) + credits
    if company_wide and scoped_user is None and not module and not operation:
        represented = {attempt.avenqo_request_id for attempt in attempts}
        settlements = db.scalars(
            select(TenantAICreditLedgerEntry).where(
                TenantAICreditLedgerEntry.company_id == identity.user.company_id,
                TenantAICreditLedgerEntry.transaction_type == "ai_settlement",
                TenantAICreditLedgerEntry.created_at >= period_start,
            )
        ).all()
        for entry in settlements:
            if entry.reference_id and entry.reference_id in represented:
                continue
            credits = max(-(entry.included_delta + entry.purchased_delta), 0)
            if credits <= 0:
                continue
            stamp = entry.created_at
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            total += credits
            by_module["Registre"] = by_module.get("Registre", 0) + credits
            by_operation["ledger_settlement"] = by_operation.get("ledger_settlement", 0) + credits
            by_employee["—"] = by_employee.get("—", 0) + credits
            by_agent["unassigned"] = by_agent.get("unassigned", 0) + credits
            by_day[stamp.date().isoformat()] = by_day.get(stamp.date().isoformat(), 0) + credits
            iso = stamp.isocalendar()
            week = f"{iso.year}-W{iso.week:02d}"
            by_week[week] = by_week.get(week, 0) + credits
    return {
        "company_id": str(identity.user.company_id),
        "period": period,
        "company_wide": company_wide,
        "total_used": total,
        "by_module": by_module,
        "by_employee": by_employee,
        "by_agent": by_agent,
        "by_operation": by_operation,
        "by_day": by_day,
        "by_week": by_week,
    }


@router.get("/ai-credits/internal-limits")
def list_internal_credit_limits(
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    from backend.app.models import TenantAICreditInternalLimit
    rows = db.scalars(
        select(TenantAICreditInternalLimit).where(
            TenantAICreditInternalLimit.company_id == identity.user.company_id
        )
    ).all()
    return [
        {"scope_type": row.scope_type, "scope_key": row.scope_key, "monthly_cap": row.monthly_cap}
        for row in rows
    ]


@router.put("/ai-credits/internal-limits")
def upsert_internal_credit_limit(
    payload: dict[str, object],
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    from backend.app.models import TenantAICreditInternalLimit
    from backend.app.ai.usage.service import AIUsageService
    from backend.app.ai.usage.policy import AIQuotaPolicy, MONTHLY_AI_REQUESTS

    scope_type = str(payload.get("scope_type") or "")
    scope_key = str(payload.get("scope_key") or "")
    raw_cap = payload.get("monthly_cap")
    monthly_cap = int(raw_cap) if isinstance(raw_cap, (int, float, str)) and str(raw_cap).strip() else 0
    if scope_type not in {"employee", "department"} or not scope_key or monthly_cap < 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Limite interne invalide")
    usage = AIUsageService(db, AIQuotaPolicy(get_settings()))
    company_limit = usage.limit_for(identity.user.company_id, identity.user.company.subscription_plan, MONTHLY_AI_REQUESTS)
    if company_limit is not None and monthly_cap > company_limit:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="La limite interne ne peut pas dépasser les droits de l'entreprise")
    row = db.scalar(
        select(TenantAICreditInternalLimit).where(
            TenantAICreditInternalLimit.company_id == identity.user.company_id,
            TenantAICreditInternalLimit.scope_type == scope_type,
            TenantAICreditInternalLimit.scope_key == scope_key,
        )
    )
    if row is None:
        row = TenantAICreditInternalLimit(
            company_id=identity.user.company_id,
            scope_type=scope_type,
            scope_key=scope_key,
            monthly_cap=monthly_cap,
        )
        db.add(row)
    else:
        row.monthly_cap = monthly_cap
    db.commit()
    return {"scope_type": row.scope_type, "scope_key": row.scope_key, "monthly_cap": row.monthly_cap}


@router.get("/ai-credits/alert-settings")
def get_credit_alert_settings(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    from backend.app.ai.usage.policy import AIQuotaPolicy
    from backend.app.ai.usage.service import AIUsageService

    usage = AIUsageService(db, AIQuotaPolicy(get_settings()))
    return {"thresholds": usage.alert_thresholds_for(identity.user.company_id)}


@router.put("/ai-credits/alert-settings")
def upsert_credit_alert_settings(
    payload: dict[str, object],
    identity: CurrentIdentity = Depends(manage_billing),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    from backend.app.models import TenantAICreditAlertSettings

    raw = payload.get("thresholds")
    if not isinstance(raw, list) or not raw:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Seuils d'alerte invalides")
    try:
        thresholds = sorted({int(value) for value in raw})
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Seuils d'alerte invalides") from exc
    if any(value <= 0 or value > 100 for value in thresholds):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Seuils d'alerte invalides")
    row = db.get(TenantAICreditAlertSettings, identity.user.company_id)
    if row is None:
        row = TenantAICreditAlertSettings(company_id=identity.user.company_id, thresholds=thresholds)
        db.add(row)
    else:
        row.thresholds = thresholds
    db.commit()
    return {"thresholds": thresholds}


class AICreditEstimateRequest(BaseModel):
    estimated_input_tokens: int = Field(default=1000, ge=0, le=2_000_000)
    estimated_output_tokens: int = Field(default=500, ge=0, le=200_000)
    provider: str = Field(default="openai", max_length=40)
    model: str = Field(default="gpt-5.4-mini", max_length=120)
    confirmation_threshold_credits: int = Field(default=100, ge=1, le=100_000)


@router.post("/ai-credits/estimate")
def estimate_ai_credits(
    payload: AICreditEstimateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    settings: Settings = Depends(get_settings),
    service: BillingService = Depends(get_credit_balance_service),
) -> dict[str, Any]:
    """Estimate credit cost before executing an expensive AI request."""
    from decimal import Decimal
    from backend.app.ai.llm.model_registry import model_spec
    from backend.app.ai.llm.schemas import LLMUsage
    from backend.app.ai.usage.service import credits_from_provider_cost

    balance = service.get_credit_balance(
        identity.user.company_id,
        identity.user.company.subscription_plan,
    )
    cost_usd: Decimal | None = None
    try:
        spec = model_spec(payload.provider, payload.model)
        est_usage = LLMUsage(
            provider=spec.provider,
            model=spec.model_id,
            input_tokens=payload.estimated_input_tokens,
            output_tokens=payload.estimated_output_tokens,
        )
        cost_usd = spec.cost_for(est_usage)
    except Exception:
        cost_usd = None
    if cost_usd is None or cost_usd <= 0:
        cost_usd = Decimal("0.00030") * Decimal(
            max(1, (payload.estimated_input_tokens + payload.estimated_output_tokens * 4 + 999) // 1000)
        )
    cost_per_credit = Decimal(str(settings.avenqo_provider_cost_per_credit_usd or "0.00030"))
    est_credits = max(1, credits_from_provider_cost(cost_usd, cost_per_credit))
    available = balance.get("available_credits")
    allowed = available is None or int(available) >= est_credits
    return {
        "provider": payload.provider,
        "model": payload.model,
        "estimated_input_tokens": payload.estimated_input_tokens,
        "estimated_output_tokens": payload.estimated_output_tokens,
        "estimated_provider_cost_usd": f"{cost_usd:.6f}",
        "estimated_credits": est_credits,
        "available_credits": available,
        "allowed": allowed,
        "threshold_credits": payload.confirmation_threshold_credits,
        "requires_confirmation": est_credits >= payload.confirmation_threshold_credits,
    }


@router.get("/payment-methods/eligibility")
def payment_method_eligibility(
    identity: CurrentIdentity = Depends(get_current_identity),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return ONLY payment methods verified eligible for SetupIntent + recurring billing."""
    from backend.app.services.stripe_gateway import StripeGateway

    if not settings.stripe_secret_key:
        return {
            "pmc_id": None,
            "mode": "unconfigured",
            "eligible_methods": [],
            "excluded_methods": [],
            "source": "stripe_not_configured",
        }
    gw = StripeGateway(settings.stripe_secret_key, automatic_tax_enabled=False)
    return gw.list_setup_eligible_payment_methods()


class StartTrialWithoutCardPayload(BaseModel):
    consents: dict[str, Any] = Field(default_factory=dict)
    interval: str = Field(default="month", pattern="^(month|year)$")


@router.post("/trial/start-without-card")
def start_trial_without_card(
    payload: StartTrialWithoutCardPayload,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Allow Step 10 optional skip: start the 7-day trial with $0 charge and no card saved."""
    from backend.app.models.billing import BillingAccount
    from backend.app.models.company import Company

    role_val = str(getattr(identity.user.role, "value", identity.user.role) or "").lower()
    if role_val not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul le propriétaire ou administrateur peut démarrer l'essai.",
        )
    required = ("terms", "privacy", "trial_terms", "data_processing")
    missing = [k for k in required if not bool(payload.consents.get(k))]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Tous les consentements obligatoires doivent être acceptés.",
        )
    company = db.get(Company, identity.user.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable.")
    account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compte de facturation introuvable.")
    if str(account.status or "").lower() not in {"pending_card", "inactive", "trialing"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="L'essai ne peut pas être démarré dans l'état actuel du compte.",
        )
    notifs = dict(account.trial_notifications_json or {})
    notifs["card_optional_skipped"] = True
    notifs["card_first_interval"] = payload.interval
    notifs["trial_consents"] = {k: True for k in required}
    notifs["trial_consents_revision"] = str(payload.consents.get("revision") or "2027-01")
    notifs["trial_consents_at"] = datetime.now(timezone.utc).isoformat()
    account.trial_notifications_json = notifs
    account.cancel_at_period_end = True
    db.flush()
    trial_account = TrialLifecycleService(db).activate_trial_idempotent(
        company.id,
        plan_code=account.plan_code,
        tz_name=company.timezone or "UTC",
    )
    return {
        "ok": True,
        "status": trial_account.status,
        "lifecycle_state": trial_account.lifecycle_state,
        "card_saved": False,
        "charged_amount": 0,
        "cancel_at_period_end": True,
        "trial_ends_at": trial_account.trial_ends_at.isoformat() if trial_account.trial_ends_at else None,
    }


@router.get("/credit-packs", response_model=list[CreditPackResponse], response_model_exclude_unset=True)
def credit_packs(
    identity: CurrentIdentity = Depends(get_current_identity),
    service: BillingService = Depends(get_billing_service),
) -> list[CreditPackResponse]:
    return [
        CreditPackResponse.model_validate(pack)
        for pack in service.list_credit_packs(
            identity.user.company_id,
            identity.user.company.subscription_plan,
        )
    ]


@router.post("/credit-packs/checkout", response_model=RedirectResponse)
def credit_pack_checkout(
    request: CreditPackCheckoutRequest,
    identity: CurrentIdentity = Depends(manage_billing),
    service: BillingService = Depends(get_billing_service),
) -> RedirectResponse:
    try:
        return RedirectResponse(
            url=service.create_credit_checkout(identity.user.company, request.pack_code)
        )
    except (StripeCustomerNotFoundError, StripePriceNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (BillingConfigurationError, StripeTaxConfigurationError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except BillingOperationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/enterprise-quote", response_model=EnterpriseQuoteResponse)
def request_enterprise_quote(
    http_request: Request,
    request: EnterpriseQuoteRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    notifier: AccountNotifier = Depends(get_account_notifier),
) -> EnterpriseQuoteResponse:
    from backend.app.models.audit_log import AuditLogEntry
    from backend.app.models.billing import EnterpriseQuote

    reference_id = f"EQ-{uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc)

    quote = EnterpriseQuote(
        reference_id=reference_id,
        company_id=identity.user.company_id,
        user_id=identity.user.id,
        contact_name=request.contact_name or f"{identity.user.first_name} {identity.user.last_name}",
        contact_email=request.contact_email or identity.user.email,
        contact_phone=request.contact_phone,
        requested_modules=request.requested_modules or [],
        estimated_users=request.estimated_users,
        monthly_volume=request.monthly_volume,
        required_integrations=request.required_integrations or [],
        notes=request.notes,
        status="received",
    )
    db.add(quote)

    safe_lead_metadata = {
        "reference_id": reference_id,
        "company_name": identity.user.company.name,
        "company_id": str(identity.user.company_id),
        "requester_name": quote.contact_name,
        "requester_email": quote.contact_email,
        "contact_phone": request.contact_phone,
        "requested_modules": request.requested_modules,
        "estimated_users": request.estimated_users,
        "monthly_volume": request.monthly_volume,
        "required_integrations": request.required_integrations,
        "notes": request.notes,
        "submitted_at": now.isoformat(),
    }

    entry = AuditLogEntry(
        actor_user_id=identity.user.id,
        action="billing.enterprise_quote_requested",
        target_type="company",
        target_id=str(identity.user.company_id),
        company_id=identity.user.company_id,
        safe_metadata=safe_lead_metadata,
        created_at=now,
    )
    db.add(entry)
    db.commit()

    logger.info(
        "Enterprise quote request %s recorded for tenant %s",
        reference_id,
        identity.user.company_id,
    )

    # Deliver branded corporate notification via centralized Super Admin Notification Center
    from backend.app.config.settings import get_settings
    from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

    dispatch_admin_commercial_notification(
        db,
        get_settings(),
        notifier,
        event_type="enterprise_quote_requested",
        event_key=f"quote:{reference_id}",
        category="quote",
        priority="opportunity",
        title=f"Demande de devis Enterprise — {identity.user.company.name}",
        summary="Une entreprise a soumis une demande de devis Enterprise personnalisée.",
        company_id=identity.user.company_id,
        company_name=identity.user.company.name,
        details=(
            ("Référence", reference_id),
            ("Contact", quote.contact_name or "Non renseigné"),
            ("Courriel", quote.contact_email or "Non renseigné"),
            ("Téléphone", quote.contact_phone or "Non renseigné"),
            ("Modules demandés", ", ".join(quote.requested_modules or []) or "Tous les modules Enterprise"),
            ("Utilisateurs estimés", str(quote.estimated_users or "Non spécifié")),
            ("Volume mensuel attendu", str(quote.monthly_volume or "Non spécifié")),
            ("Intégrations requises", ", ".join(quote.required_integrations or []) or "Standard"),
            ("Message", (quote.notes or "Aucun message supplémentaire")[:800]),
        ),
        callout_title="Opportunité commerciale",
        callout_body="Consultez le dossier de l'entreprise dans le Super Admin pour répondre sous 1 jour ouvrable.",
        callout_tone="info",
        safe_metadata={
            "reference": reference_id,
            "status": "received",
            "plan": "enterprise",
            "contact_name": (quote.contact_name or "")[:120],
        },
        commit=True,
    )

    return EnterpriseQuoteResponse(
        reference_id=reference_id,
        status="received",
        message=localized_api_message(
            http_request.headers.get("accept-language"), "enterprise_quote_received"
        ),
        created_at=now,
    )


@router.get("/enterprise-quote", response_model=list[EnterpriseQuoteResponse])
def list_enterprise_quotes(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> list[EnterpriseQuoteResponse]:
    from backend.app.models.billing import EnterpriseQuote

    quotes = db.scalars(
        select(EnterpriseQuote)
        .where(EnterpriseQuote.company_id == identity.user.company_id)
        .order_by(EnterpriseQuote.created_at.desc())
    ).all()
    return [
        EnterpriseQuoteResponse(
            reference_id=q.reference_id,
            status=q.status,
            message=f"Demande {q.reference_id} ({q.status}).",
            created_at=q.created_at,
        )
        for q in quotes
    ]



from backend.app.services.trial_lifecycle_service import TrialLifecycleService


@router.get("/trial-lifecycle")
def get_trial_lifecycle(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return exact second-accurate trial/grace/subscription lifecycle timestamps."""
    return TrialLifecycleService(db).sync_state(identity.user.company_id)


@router.post("/trial-lifecycle/ack")
def acknowledge_trial_popup(
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    popup_type = str(payload.get("popup_type") or "").strip()
    if popup_type not in {"reminder_96h", "last_day", "grace_period"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Type de rappel invalide")
    return TrialLifecycleService(db).acknowledge_popup(identity.user.company_id, popup_type)


class TrialConfirmActivationPayload(BaseModel):
    consent_confirmed: bool = False
    idempotency_key: str | None = Field(default=None, max_length=120)


@router.post("/trial/confirm-activation")
def confirm_trial_activation(
    payload: TrialConfirmActivationPayload,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    service: BillingService = Depends(get_billing_service),
) -> dict[str, Any]:
    """Explicit customer confirmation to continue into a paid subscription after the 7-day trial."""
    from datetime import datetime, timezone
    from backend.app.models.billing import BillingAccount
    from backend.app.models.company import Company
    from backend.app.services.account_notifications import AccountNotificationService, deliver_trial_lifecycle_email
    from backend.app.services.commercial_event_service import record_commercial_event
    import stripe

    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Le consentement explicite est obligatoire pour activer l'abonnement payant.",
        )
    role_val = str(getattr(identity.user.role, "value", identity.user.role) or "").lower()
    if role_val not in {"owner", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seul le propriétaire ou administrateur peut confirmer l'abonnement.")
    account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == identity.user.company_id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compte de facturation introuvable.")
    notifs = dict(account.trial_notifications_json or {})
    if payload.idempotency_key and notifs.get("last_confirm_key") == payload.idempotency_key:
        return {"ok": True, "already_confirmed": True, "cancel_at_period_end": bool(account.cancel_at_period_end), "status": account.status}

    sub_id = account.stripe_subscription_id
    if not sub_id:
        # Never activate a paid subscription without a server-verified Stripe subscription / payment method.
        try:
            comp = db.get(Company, identity.user.company_id)
            interval = str(notifs.get("card_first_interval") or "month")
            checkout_url = service.create_checkout(
                comp,
                account.plan_code,
                interval=interval,
            ) if comp is not None else None
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Un moyen de paiement vérifié via Stripe est requis avant d'activer l'abonnement payant.",
            ) from exc
        if not checkout_url:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Un moyen de paiement vérifié via Stripe est requis avant d'activer l'abonnement payant.",
            )
        return {
            "ok": False,
            "requires_checkout": True,
            "checkout_url": checkout_url,
            "status": account.status,
            "cancel_at_period_end": bool(account.cancel_at_period_end),
        }
    if sub_id and settings.stripe_secret_key:
        stripe.api_key = settings.stripe_secret_key
        stripe.Subscription.modify(sub_id, cancel_at_period_end=False)
    account.cancel_at_period_end = False
    notifs["customer_confirmed_continuation_at"] = datetime.now(timezone.utc).isoformat()
    if payload.idempotency_key:
        notifs["last_confirm_key"] = payload.idempotency_key
    account.trial_notifications_json = notifs
    record_commercial_event(
        db,
        company_id=identity.user.company_id,
        event_type="trial_continuation_confirmed",
        reference=sub_id or str(account.id),
        plan=account.plan_code,
        status=account.status,
    )
    db.commit()
    try:
        from backend.app.dependencies.auth import get_account_notifier
        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

        comp = db.get(Company, identity.user.company_id)
        notifier = get_account_notifier()
        deliver_trial_lifecycle_email(
            notifier=notifier,
            settings=settings,
            recipient=identity.user.email,
            stage="activated",
            first_name=getattr(identity.user, "first_name", "") or "",
            company_name=comp.name if comp else "votre entreprise",
            plan_label=account.plan_code,
            sector_label=getattr(comp, "industry", None) or "entreprise",
            start_date=account.trial_started_at.date().isoformat() if account.trial_started_at else "",
            end_date=account.trial_ends_at.date().isoformat() if account.trial_ends_at else "",
            price_label=f"{account.plan_code} ({getattr(comp, 'currency_code', 'CAD') or 'CAD'})",
            recipient_verified=(getattr(identity.user, "email_verified_at", None) is not None),
        )
        dispatch_admin_commercial_notification(
            db,
            settings,
            notifier,
            event_type="trial_continuation_confirmed",
            event_key=f"trial_confirm:{account.id}:{sub_id or 'local'}",
            category="trial",
            priority="commercial",
            title="Fin d'essai 7 j — Client a choisi de CONTINUER",
            summary=f"{comp.name if comp else 'Une entreprise'} a confirmé explicitement vouloir poursuivre après son essai gratuit.",
            company_id=identity.user.company_id,
            company_name=comp.name if comp else None,
            details=(
                ("Décision", "Continuer l'abonnement (consentement explicite)"),
                ("Forfait choisi", str(account.plan_code)),
                ("Statut de paiement", "En attente de confirmation définitive Stripe"),
                ("Fin d'essai prévue", account.trial_ends_at.date().isoformat() if account.trial_ends_at else "N/A"),
            ),
            callout_title="Distinction décision vs paiement",
            callout_body="Cet événement enregistre le consentement client. Une seconde notification confirmera l'encaissement réel dès réception de invoice.paid.",
            callout_tone="info",
            safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "reference": str(sub_id or account.id)},
            commit=True,
        )
    except Exception:
        logger.warning("trial_confirmed_email_skipped", exc_info=False)
    return {
        "ok": True,
        "already_confirmed": False,
        "cancel_at_period_end": False,
        "status": account.status,
        "trial_ends_at": account.trial_ends_at.isoformat() if account.trial_ends_at else None,
        "stripe_subscription_id": sub_id,
    }


@router.post("/trial/decline")
def decline_trial_continuation(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Explicitly decline paid continuation after the 7-day trial ($0 charge; data export stays available)."""
    from datetime import datetime, timezone
    from backend.app.models.billing import BillingAccount
    from backend.app.models.company import Company
    from backend.app.services.account_notifications import deliver_trial_lifecycle_email
    from backend.app.services.commercial_event_service import record_commercial_event
    import stripe

    role_val = str(getattr(identity.user.role, "value", identity.user.role) or "").lower()
    if role_val not in {"owner", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seul le propriétaire ou administrateur peut clôturer l'essai.")
    account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == identity.user.company_id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compte de facturation introuvable.")
    sub_id = account.stripe_subscription_id
    notifs = dict(account.trial_notifications_json or {})
    if sub_id and settings.stripe_secret_key and account.status in {"trialing", "active"}:
        if account.status == "trialing":
            stripe.api_key = settings.stripe_secret_key
            stripe.Subscription.cancel(sub_id)
            account.status = "canceled"
            account.lifecycle_state = "SUBSCRIPTION_CANCELLED"
            account.subscription_cancelled_at = datetime.now(timezone.utc)
        else:
            stripe.api_key = settings.stripe_secret_key
            stripe.Subscription.modify(sub_id, cancel_at_period_end=True)
    else:
        account.status = "canceled"
        account.lifecycle_state = "SUBSCRIPTION_CANCELLED"
        account.subscription_cancelled_at = datetime.now(timezone.utc)
    # Safely detach trial-specific PaymentMethod on decline without touching other active subscriptions.
    detached_info: dict[str, Any] = {"detached": False, "reason": "no_trial_pm"}
    trial_pm_id = str(notifs.get("trial_setup_payment_method_id") or "")
    if trial_pm_id and account.stripe_customer_id and settings.stripe_secret_key and not notifs.get("trial_pm_detached_at"):
        from backend.app.services.stripe_gateway import StripeGateway

        gw = StripeGateway(settings.stripe_secret_key, automatic_tax_enabled=False)
        detached_info = gw.detach_trial_payment_method_safely(
            account.stripe_customer_id,
            trial_pm_id,
            exclude_subscription_id=sub_id,
        )
        if detached_info.get("detached"):
            notifs["trial_pm_detached_at"] = datetime.now(timezone.utc).isoformat()
            notifs["trial_pm_detach_reason"] = "customer_declined"
    account.cancel_at_period_end = True
    notifs["customer_declined_at"] = datetime.now(timezone.utc).isoformat()
    account.trial_notifications_json = notifs
    record_commercial_event(
        db,
        company_id=identity.user.company_id,
        event_type="trial_declined",
        reference=sub_id or str(account.id),
        plan=account.plan_code,
        status=account.status,
    )
    db.commit()
    try:
        from backend.app.dependencies.auth import get_account_notifier
        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

        comp = db.get(Company, identity.user.company_id)
        notifier = get_account_notifier()
        deliver_trial_lifecycle_email(
            notifier=notifier,
            settings=settings,
            recipient=identity.user.email,
            stage="declined",
            first_name=getattr(identity.user, "first_name", "") or "",
            company_name=comp.name if comp else "votre entreprise",
            plan_label=account.plan_code,
            sector_label=getattr(comp, "industry", None) or "entreprise",
            start_date=account.trial_started_at.date().isoformat() if account.trial_started_at else "",
            end_date=account.trial_ends_at.date().isoformat() if account.trial_ends_at else "",
            price_label="",
            recipient_verified=(getattr(identity.user, "email_verified_at", None) is not None),
        )
        dispatch_admin_commercial_notification(
            db,
            settings,
            notifier,
            event_type="trial_declined",
            event_key=f"trial_decline:{account.id}:{sub_id or 'local'}",
            category="trial",
            priority="followup",
            title="Fin d'essai 7 j — Client a choisi de NE PAS continuer",
            summary=f"{comp.name if comp else 'Une entreprise'} a clôturé son essai gratuit de 7 jours sans poursuivre.",
            company_id=identity.user.company_id,
            company_name=comp.name if comp else None,
            details=(
                ("Décision", "Ne pas poursuivre l'abonnement"),
                ("Forfait essayé", str(account.plan_code)),
                ("Montant prélevé", "0,00 $ (aucun prélèvement)"),
                ("Export de données", "Conservé disponible pour le client"),
            ),
            callout_title="Suivi commercial recommandé",
            callout_body="Aucun frais n'a été prélevé. Vous pouvez consulter le dossier dans le Super Admin.",
            callout_tone="warning",
            safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "reference": str(sub_id or account.id)},
            commit=True,
        )
        if detached_info.get("detached"):
            dispatch_admin_commercial_notification(
                db,
                settings,
                notifier,
                event_type="payment_method_detached",
                event_key=f"pm_detached_decline:{account.id}:{trial_pm_id}",
                category="payment",
                priority="commercial",
                title=f"Moyen de paiement retiré — {comp.name if comp else ''}",
                summary="Le moyen de paiement d'essai a été retiré automatiquement suite au refus du client.",
                company_id=identity.user.company_id,
                company_name=comp.name if comp else None,
                details=(
                    ("Motif", "Refus explicite en fin d'essai"),
                    ("Montant prélevé", "0,00 $"),
                    ("Autres abonnements", "Préservés intact"),
                ),
                safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "detached": True},
                commit=True,
            )
    except Exception:
        logger.warning("trial_declined_email_skipped", exc_info=False)
    return {
        "ok": True,
        "status": account.status,
        "cancel_at_period_end": True,
        "charged_amount": 0,
        "data_export_available": True,
        "payment_method_detached": bool(detached_info.get("detached")),
    }


@router.post("/webhook", include_in_schema=False)
async def webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    service: BillingService = Depends(get_billing_service),
) -> dict[str, bool]:
    if not stripe_signature:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Signature Stripe manquante")
    try:
        processed = service.process_webhook(await request.body(), stripe_signature)
    except (StripeWebhookSignatureError, ValueError, BillingOperationError) as exc:
        logger.warning("Stripe webhook rejected: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Webhook Stripe invalide") from exc
    except BillingConfigurationError as exc:
        logger.error("Stripe webhook configuration error: %s", exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Configuration webhook Stripe indisponible") from exc
    except Exception as exc:
        logger.exception("Stripe webhook internal processing error")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Erreur interne lors du traitement du webhook Stripe") from exc
    return {"processed": processed}


@router.post("/webhook/test", include_in_schema=False)
async def webhook_test(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Isolated signed Stripe TEST webhook handler.

    Strictly verifies signature with STRIPE_TEST_WEBHOOK_SECRET (or STRIPE_WEBHOOK_SECRET
    only when the environment itself is Sandbox sk_test_) and NEVER mutates any
    billing_mode='live' commercial account.
    """
    from datetime import datetime, timezone
    from sqlalchemy import select
    from backend.app.models.billing import BillingAccount, StripeWebhookEvent
    from backend.app.models.company import Company
    from backend.app.services.stripe_gateway import StripeGateway

    if not stripe_signature:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Signature Stripe TEST manquante")

    env_is_sandbox_test = (
        str(settings.environment or "").lower() == "sandbox"
        and str(settings.stripe_secret_key or "").startswith("sk_test_")
    )
    test_secret = (settings.stripe_test_webhook_secret or (settings.stripe_webhook_secret if env_is_sandbox_test else "") or "").strip()
    test_api_key = (settings.stripe_test_secret_key or (settings.stripe_secret_key if env_is_sandbox_test else "") or "").strip()
    if not test_secret or not test_api_key.startswith("sk_test_"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Stripe TEST webhook non configuré")

    payload = await request.body()
    gw = StripeGateway(test_api_key, automatic_tax_enabled=False)
    try:
        event = gw.construct_event(payload, stripe_signature, test_secret)
    except (StripeWebhookSignatureError, ValueError) as exc:
        logger.warning("Stripe TEST webhook signature rejected: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Signature Stripe TEST invalide") from exc

    if event.get("livemode") is True:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Événement Stripe LIVE refusé sur /webhook/test")

    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    if not event_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="event.id manquant")

    existing_evt = db.scalar(select(StripeWebhookEvent).where(StripeWebhookEvent.stripe_event_id == event_id))
    if existing_evt is not None:
        return {"processed": False, "duplicate": True, "mode": "test"}

    obj = (event.get("data") or {}).get("object") or {}
    customer_id = str(obj.get("customer") or "").strip()
    sub_id = str(obj.get("id") or "").strip() if event_type.startswith("customer.subscription.") else str(obj.get("subscription") or "").strip()
    meta_company = str((obj.get("metadata") or {}).get("company_id") or "").strip()

    from uuid import UUID as _UUID
    from sqlalchemy import text as sa_text
    from backend.app.services.tenant_rls import apply_tenant_rls

    resolved_company_id: _UUID | None = None
    if db.get_bind().dialect.name == "postgresql":
        found_cid = db.execute(
            sa_text("SELECT public.avenqo_resolve_test_billing_company_id(:sub_id, :cus_id)"),
            {"sub_id": sub_id or None, "cus_id": customer_id or None},
        ).scalar()
        if found_cid is not None:
            resolved_company_id = found_cid if isinstance(found_cid, _UUID) else _UUID(str(found_cid))

    if resolved_company_id is None and meta_company:
        try:
            resolved_company_id = _UUID(meta_company)
        except ValueError:
            resolved_company_id = None

    account: BillingAccount | None = None
    if resolved_company_id is not None:
        # Apply strict tenant RLS context before reading/updating billing_accounts (matches /webhook).
        apply_tenant_rls(db, resolved_company_id)
        account = db.scalar(
            select(BillingAccount).where(
                BillingAccount.company_id == resolved_company_id,
                BillingAccount.billing_mode == "test",
            )
        )
    if account is None and db.get_bind().dialect.name != "postgresql":
        if sub_id:
            account = db.scalar(select(BillingAccount).where(BillingAccount.stripe_test_subscription_id == sub_id))
        if account is None and customer_id:
            account = db.scalar(select(BillingAccount).where(BillingAccount.stripe_test_customer_id == customer_id))

    # Record idempotency event strictly
    db.add(
        StripeWebhookEvent(
            stripe_event_id=event_id,
            event_type=f"test:{event_type}",
            processed_at=datetime.now(timezone.utc),
        )
    )

    if account is None or account.billing_mode != "test":
        db.commit()
        return {"processed": False, "ignored": "not_test_account", "mode": "test"}

    if event_type in {"customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"}:
        new_status = "canceled" if event_type.endswith("deleted") else str(obj.get("status") or account.status)
        account.status = new_status
        account.billing_mode = "test"
        if customer_id:
            account.stripe_test_customer_id = customer_id
        if sub_id:
            account.stripe_test_subscription_id = sub_id
        account.cancel_at_period_end = bool(obj.get("cancel_at_period_end", False))
        cpe = obj.get("current_period_end")
        if isinstance(cpe, (int, float)):
            account.current_period_end = datetime.fromtimestamp(cpe, tz=timezone.utc)
        if new_status == "active":
            account.lifecycle_state = "SUBSCRIPTION_ACTIVE"
            # Keep acquired price/credit rights. Core Stripe webhook reconciliation
            # adopts a new catalog only on a verified Master price ID.
            comp = db.get(Company, account.company_id)
            if comp is not None and not comp.subscription_plan:
                comp.subscription_plan = account.plan_code

    db.commit()
    return {"processed": True, "mode": "test", "event_type": event_type}
