"""Universal POS adapter contracts, normalized records, and strict PCI hygiene."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Any

# Reject full card PANs (13-19 digits) and CVV keys before persistence
_PAN_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_FORBIDDEN_KEYS = frozenset({"card_number", "pan", "cvv", "cvc", "security_code", "pin", "bank_password", "routing_secret", "iban_secret"})


def sanitize_pci_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip any forbidden PCI or bank-secret fields from incoming POS payloads."""
    cleaned: dict[str, Any] = {}
    for k, v in payload.items():
        if k.lower() in _FORBIDDEN_KEYS:
            continue
        if isinstance(v, dict):
            cleaned[k] = sanitize_pci_dict(v)
        elif isinstance(v, list):
            cleaned[k] = [sanitize_pci_dict(i) if isinstance(i, dict) else i for i in v]
        elif isinstance(v, str) and _PAN_RE.search(v):
            cleaned[k] = "[REDACTED_PCI]"
        else:
            cleaned[k] = v
    return cleaned


@dataclass(frozen=True, slots=True)
class NormalizedPosLocation:
    external_location_id: str
    name: str
    currency: str
    timezone: str = "UTC"
    address: str | None = None
    city: str | None = None
    region: str | None = None
    country_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class NormalizedPosOrder:
    external_order_id: str
    external_location_id: str | None
    currency: str
    gross_sales_minor: int
    discount_minor: int
    tax_minor: int
    tip_minor: int
    refunded_minor: int
    total_minor: int
    occurred_at: datetime
    timezone: str = "UTC"
    order_state: str = "completed"
    channel: str = "pos"
    table_label: str | None = None
    register_id: str | None = None
    external_staff_id: str | None = None
    customer_name: str | None = None
    ingredient_cost_minor: int | None = None
    items: list[dict[str, Any]] = field(default_factory=list)
    taxes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def net_sales_minor(self) -> int:
        return max(self.gross_sales_minor - self.discount_minor - self.refunded_minor, 0)


@dataclass(frozen=True, slots=True)
class NormalizedPosPayment:
    external_payment_id: str
    external_order_id: str
    currency: str
    amount_minor: int
    paid_at: datetime
    tip_minor: int = 0
    provider_fee_minor: int | None = None
    payment_type: str = "card"
    entry_kind: str = "payment"  # payment | refund
    status: str = "completed"
    card_brand: str | None = None
    card_last4: str | None = None
    payout_reference: str | None = None


class UniversalPOSAdapter(ABC):
    provider: str

    @abstractmethod
    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str, environment: str = "sandbox") -> str:
        """Return official OAuth 2.0 authorization URL (read-only scopes)."""

    @abstractmethod
    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str | None,
        notification_url: str,
        webhook_key: str,
    ) -> bool:
        """Verify provider webhook HMAC signature using constant-time comparison."""

    @abstractmethod
    def normalize_webhook_event(self, payload: dict[str, Any]) -> tuple[list[NormalizedPosOrder], list[NormalizedPosPayment]]:
        """Convert a verified webhook payload into normalized PCI-safe records."""
