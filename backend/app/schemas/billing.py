"""SchÃ©mas HTTP de la facturation Avenqo."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


class PlanResponse(BaseModel):
    code: str
    name: str
    requires_sales_contact: bool
    monthly_price_cad: float | int | None = None
    annual_price_cad: float | int | None = None
    monthly_price_usd: float | int | None
    monthly_price: float | int | None = None
    annual_price: float | int | None = None
    billing_country: str | None = None
    local_price_available: bool | None = None
    currency: str = "CAD"
    module_limit: int | None = None
    max_users: int | None = None
    monthly_ai_credits: int | None = None
    max_sites: int | None = None
    modules: list[dict[str, str | bool]] = Field(default_factory=list)


CHECKOUT_CONSENT_REVISION = "2026-12-27-v1"


class CheckoutConsents(BaseModel):
    """Explicit consent for the Test card-first checkout; no inferred acceptance."""

    model_config = ConfigDict(extra="forbid")
    revision: str
    terms: StrictBool
    privacy: StrictBool
    trial: StrictBool
    payment_authority: StrictBool
    marketing_email: StrictBool = False
    marketing_sms: StrictBool = False

    @model_validator(mode="after")
    def validate_required(self):
        if self.revision != CHECKOUT_CONSENT_REVISION:
            raise ValueError("Checkout consent revision is outdated")
        if not all((self.terms, self.privacy, self.trial, self.payment_authority)):
            raise ValueError("All four required checkout consents must be explicitly accepted")
        return self


class CheckoutRequest(BaseModel):
    plan_code: str = Field(min_length=2, max_length=64)
    interval: str = Field(default="month", pattern="^(month|year)$")
    consents: CheckoutConsents | None = None


class ChangePlanRequest(CheckoutRequest):
    pass


class RedirectResponse(BaseModel):
    url: str


class CreditPackResponse(BaseModel):
    name: str | None = None
    enabled: bool = True
    tax_exclusive: bool = True
    code: str
    credits: int
    price_usd: float | int
    price_cad: float | int
    price_cents: int
    currency: str


class CreditPackCheckoutRequest(BaseModel):
    pack_code: str = Field(min_length=1, max_length=64)


class AICreditBalanceResponse(BaseModel):
    billing_period: str
    billing_period_start: datetime
    billing_period_end: datetime
    monthly_allocation: int | None
    monthly_included: int | None
    monthly_used: int
    monthly_remaining: int | None
    purchased_total_available: int
    purchased_remaining: int
    total_available: int | None
    total_remaining: int | None
    reserved_credits: int = 0
    included_reserved: int = 0
    purchased_reserved: int = 0
    available_credits: int | None = None
    consumed_percent: float | None = None
    remaining_percent: float | None = None
    alert_level: int | None = None
    alert_thresholds: list[int] = [70, 85, 95, 100]


class PaymentMethodSummary(BaseModel):
    brand: str | None = None
    last4: str | None = None
    exp_month: int | None = None
    exp_year: int | None = None


class SubscriptionResponse(BaseModel):
    plan_code: str
    status: str
    current_period_end: datetime | None
    cancel_at_period_end: bool
    plan_name: str | None = None
    monthly_price_usd: float | int | None = None
    monthly_price: float | int | None = None
    billing_frequency: str | None = "monthly"
    billing_amount: float | int | None = None
    billing_amount_verified: bool = False
    requires_sales_contact: bool = False
    currency: str | None = "USD"
    stripe_subscription_linked: bool = False
    entitlement_status: str | None = None
    stripe_payment_status: str | None = None
    company_name: str | None = None
    payment_method: PaymentMethodSummary | None = None


class AICreditBreakdownItem(BaseModel):
    module: str
    credits_used: int
    percentage: float = 0.0


class AICreditBreakdownResponse(BaseModel):
    period: str
    total_used: int
    items: list[AICreditBreakdownItem]


class AICreditHistoryItem(BaseModel):
    id: str
    date: str
    module: str
    operation: str
    credits_used: int
    user: str = "Système"


class AICreditHistoryResponse(BaseModel):
    items: list[AICreditHistoryItem]
    total: int
    offset: int
    limit: int


class InvoiceResponse(BaseModel):
    id: UUID
    stripe_invoice_id: str
    stripe_subscription_id: str | None
    stripe_customer_id: str | None
    number: str | None
    plan_code: str | None
    status: str
    currency: str
    subtotal: int
    discount_total: int
    tax_total: int
    total: int
    amount_due: int
    amount_paid: int
    line_items: list[dict]
    billing_details: dict
    tax_identifiers: list[dict]
    hosted_invoice_url: str | None
    invoice_pdf: str | None
    period_start: datetime | None
    period_end: datetime | None
    issued_at: datetime
    paid_at: datetime | None
    due_at: datetime | None
    stripe_confirmed: bool | None = None

    model_config = {"from_attributes": True}


class TestInvoiceDocumentResponse(BaseModel):
    id: UUID
    number: str
    currency: str
    total: int
    issued_at: datetime
    model_config = {"from_attributes": True}


class InvoiceHistoryResponse(BaseModel):
    environment: str = "live"
    synchronization_status: str = "ready"
    items: list[InvoiceResponse]
    total: int
    offset: int
    limit: int
    test_documents: list[TestInvoiceDocumentResponse] = []


class InvoiceFiscalSummaryResponse(BaseModel):
    fiscal_year: int
    invoices_paid: int
    totals_by_currency: list[dict]
    missing_or_unpaid_invoices: int


class AdminInvoiceSummaryResponse(BaseModel):
    company_id: UUID
    company_name: str
    plan_code: str
    invoice_count: int
    latest_invoice: dict | None
    fiscal_totals: InvoiceFiscalSummaryResponse


class EnterpriseQuoteRequest(BaseModel):
    requested_modules: list[str] = Field(default_factory=list)
    estimated_users: int = Field(default=10, ge=1, le=10000)
    monthly_volume: str = Field(default="Standard")
    required_integrations: list[str] = Field(default_factory=list)
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    notes: str | None = None


class EnterpriseQuoteResponse(BaseModel):
    reference_id: str
    status: str = "received"
    message: str
    created_at: datetime

