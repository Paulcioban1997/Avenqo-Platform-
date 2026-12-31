"""Official Square POS REST API v2 Adapter (MVP 1 — strictly read-only scopes).

Supports both Sandbox (https://connect.squareupsandbox.com) and Production (https://connect.squareup.com).
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import os
from typing import Any
from urllib.parse import urlencode

import httpx

from backend.app.connectors.pos.base import (
    NormalizedPosLocation,
    NormalizedPosOrder,
    NormalizedPosPayment,
    UniversalPOSAdapter,
    sanitize_pci_dict,
)

SQUARE_READ_ONLY_SCOPES = (
    "MERCHANT_PROFILE_READ",
    "ORDERS_READ",
    "PAYMENTS_READ",
    "ITEMS_READ",
    "INVENTORY_READ",
    "EMPLOYEES_READ",
    "CUSTOMERS_READ",
)


def _base_url(environment: str) -> str:
    return "https://connect.squareup.com" if environment == "production" else "https://connect.squareupsandbox.com"


def _parse_iso(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _money_amount(obj: Any) -> int:
    if isinstance(obj, dict):
        return int(obj.get("amount") or 0)
    return 0


def _money_currency(obj: Any, fallback: str = "CAD") -> str:
    if isinstance(obj, dict) and obj.get("currency"):
        return str(obj["currency"]).upper()[:3]
    return fallback.upper()[:3]


class SquarePosAdapter(UniversalPOSAdapter):
    provider = "square"

    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        sandbox_access_token: str | None = None,
        api_version: str = "2025-10-16",
    ) -> None:
        self._app_id = app_id or os.environ.get("SQUARE_APPLICATION_ID", "") or os.environ.get("SQUARE_APP_ID", "")
        self._app_secret = app_secret or os.environ.get("SQUARE_APPLICATION_SECRET", "")
        self._sandbox_access_token = sandbox_access_token or os.environ.get("SQUARE_SANDBOX_ACCESS_TOKEN", "")
        self._api_version = api_version

    @property
    def is_configured(self) -> bool:
        return bool(self._app_id and self._app_secret)

    @property
    def is_sandbox_token_configured(self) -> bool:
        return bool(self._sandbox_access_token and (not self._app_id or self._app_id.startswith("sandbox-")))

    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str, environment: str = "sandbox") -> str:
        params = urlencode({
            "client_id": self._app_id,
            "scope": " ".join(SQUARE_READ_ONLY_SCOPES),
            "session": "false",
            "state": state,
            "redirect_uri": redirect_uri,
        })
        return f"{_base_url(environment)}/oauth2/authorize?{params}"

    async def exchange_oauth_code(self, *, code: str, redirect_uri: str, environment: str = "sandbox") -> dict[str, Any]:
        if not self.is_configured:
            raise ValueError("Square OAuth credentials (SQUARE_APPLICATION_ID/SECRET) are not configured")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{_base_url(environment)}/oauth2/token",
                headers={"Square-Version": self._api_version, "Content-Type": "application/json"},
                json={
                    "client_id": self._app_id,
                    "client_secret": self._app_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                },
            )
            resp.raise_for_status()
            return resp.json()

    def _headers(self, access_token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Square-Version": self._api_version,
            "Content-Type": "application/json",
        }

    async def fetch_locations(self, *, access_token: str, environment: str = "sandbox") -> list[NormalizedPosLocation]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{_base_url(environment)}/v2/locations", headers=self._headers(access_token))
            resp.raise_for_status()
            data = resp.json()
        out: list[NormalizedPosLocation] = []
        for loc in data.get("locations", []):
            addr = loc.get("address") or {}
            coords = loc.get("coordinates") or {}
            out.append(
                NormalizedPosLocation(
                    external_location_id=str(loc["id"]),
                    name=str(loc.get("name") or loc["id"]),
                    currency=str(loc.get("currency") or "CAD").upper()[:3],
                    timezone=str(loc.get("timezone") or "UTC"),
                    address=addr.get("address_line_1"),
                    city=addr.get("locality"),
                    region=addr.get("administrative_district_level_1"),
                    country_code=loc.get("country"),
                    latitude=float(coords["latitude"]) if coords.get("latitude") is not None else None,
                    longitude=float(coords["longitude"]) if coords.get("longitude") is not None else None,
                    is_active=loc.get("status", "ACTIVE") == "ACTIVE",
                )
            )
        return out

    async def fetch_orders(
        self,
        *,
        access_token: str,
        location_ids: list[str],
        begin_at: str | None = None,
        environment: str = "sandbox",
        limit: int = 200,
    ) -> list[NormalizedPosOrder]:
        if not location_ids:
            return []
        body: dict[str, Any] = {"location_ids": location_ids, "limit": min(limit, 500)}
        if begin_at:
            body["query"] = {"filter": {"date_time_filter": {"created_at": {"start_at": begin_at}}}}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{_base_url(environment)}/v2/orders/search",
                headers=self._headers(access_token),
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
        return [self.normalize_square_order(o) for o in data.get("orders", [])]

    async def fetch_payments(
        self,
        *,
        access_token: str,
        begin_at: str | None = None,
        environment: str = "sandbox",
        limit: int = 100,
    ) -> list[NormalizedPosPayment]:
        params: dict[str, Any] = {"limit": min(limit, 100)}
        if begin_at:
            params["begin_time"] = begin_at
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{_base_url(environment)}/v2/payments",
                headers=self._headers(access_token),
                params=params,
            )
            resp.raise_for_status()
            data = resp.json()
        return [self.normalize_square_payment(p) for p in data.get("payments", [])]

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str | None,
        notification_url: str,
        webhook_key: str,
    ) -> bool:
        """Square HMAC-SHA256 verification: base64(HMAC(key, notification_url + raw_body))."""
        if not signature_header or not webhook_key or not notification_url:
            return False
        message = notification_url.encode("utf-8") + raw_body
        digest = hmac.new(webhook_key.encode("utf-8"), message, hashlib.sha256).digest()
        expected = base64.b64encode(digest).decode("ascii")
        return hmac.compare_digest(expected, signature_header.strip())

    def normalize_square_order(self, raw: dict[str, Any]) -> NormalizedPosOrder:
        clean = sanitize_pci_dict(raw)
        total_money = clean.get("total_money") or {}
        tax_money = clean.get("total_tax_money") or {}
        tip_money = clean.get("total_tip_money") or {}
        disc_money = clean.get("total_discount_money") or {}
        ret_money = clean.get("return_amounts", {}).get("total_money") if isinstance(clean.get("return_amounts"), dict) else None
        currency = _money_currency(total_money)
        total_minor = _money_amount(total_money)
        tax_minor = _money_amount(tax_money)
        tip_minor = _money_amount(tip_money)
        discount_minor = _money_amount(disc_money)
        refunded_minor = _money_amount(ret_money)
        gross_minor = max(total_minor - tax_minor - tip_minor + discount_minor, 0)

        items = [
            {
                "name": li.get("name") or "Item",
                "quantity": float(li.get("quantity") or 1),
                "unit_price_minor": _money_amount(li.get("base_price_money")),
                "total_minor": _money_amount(li.get("total_money")),
                "variation": li.get("variation_name"),
            }
            for li in clean.get("line_items", [])
            if isinstance(li, dict)
        ]
        taxes = [
            {
                "name": tx.get("name") or "Tax",
                "percentage": tx.get("percentage"),
                "amount_minor": _money_amount(tx.get("applied_money")),
            }
            for tx in clean.get("taxes", [])
            if isinstance(tx, dict)
        ]
        return NormalizedPosOrder(
            external_order_id=str(clean["id"]),
            external_location_id=str(clean["location_id"]) if clean.get("location_id") else None,
            currency=currency,
            gross_sales_minor=gross_minor,
            discount_minor=discount_minor,
            tax_minor=tax_minor,
            tip_minor=tip_minor,
            refunded_minor=refunded_minor,
            total_minor=total_minor,
            occurred_at=_parse_iso(clean.get("created_at") or clean.get("updated_at")),
            order_state=str(clean.get("state") or "COMPLETED").lower(),
            channel="pos",
            table_label=str(clean.get("reference_id") or "") or None,
            register_id=str(clean.get("source", {}).get("name") or "") or None if isinstance(clean.get("source"), dict) else None,
            external_staff_id=str(clean.get("metadata", {}).get("staff_id") or "") or None if isinstance(clean.get("metadata"), dict) else None,
            customer_name=str(clean.get("customer_id") or "") or None,
            items=items,
            taxes=taxes,
        )

    def normalize_square_payment(self, raw: dict[str, Any], *, entry_kind: str = "payment") -> NormalizedPosPayment:
        clean = sanitize_pci_dict(raw)
        amount_obj = clean.get("amount_money") or {}
        tip_obj = clean.get("tip_money") or {}
        fees = clean.get("processing_fee") or []
        fee_minor = sum(_money_amount(f.get("amount_money")) for f in fees if isinstance(f, dict)) if fees else None
        card = (clean.get("card_details") or {}).get("card") if isinstance(clean.get("card_details"), dict) else {}
        return NormalizedPosPayment(
            external_payment_id=str(clean["id"]),
            external_order_id=str(clean.get("order_id") or clean["id"]),
            currency=_money_currency(amount_obj),
            amount_minor=_money_amount(amount_obj),
            tip_minor=_money_amount(tip_obj),
            provider_fee_minor=fee_minor,
            payment_type=str(clean.get("source_type") or "card").lower(),
            entry_kind=entry_kind,
            status=str(clean.get("status") or "COMPLETED").lower(),
            card_brand=str(card.get("card_brand")) if isinstance(card, dict) and card.get("card_brand") else None,
            card_last4=str(card.get("last_4"))[:4] if isinstance(card, dict) and card.get("last_4") else None,
            payout_reference=str(clean.get("reference_id") or "") or None,
            paid_at=_parse_iso(clean.get("created_at") or clean.get("updated_at")),
        )

    def normalize_webhook_event(self, payload: dict[str, Any]) -> tuple[list[NormalizedPosOrder], list[NormalizedPosPayment]]:
        event_type = str(payload.get("type") or "").lower()
        data_obj = ((payload.get("data") or {}).get("object")) or {}
        orders: list[NormalizedPosOrder] = []
        payments: list[NormalizedPosPayment] = []
        if "order" in event_type and isinstance(data_obj.get("order"), dict):
            orders.append(self.normalize_square_order(data_obj["order"]))
        if "payment" in event_type and isinstance(data_obj.get("payment"), dict):
            payments.append(self.normalize_square_payment(data_obj["payment"], entry_kind="payment"))
        if "refund" in event_type and isinstance(data_obj.get("refund"), dict):
            ref = data_obj["refund"]
            payments.append(
                NormalizedPosPayment(
                    external_payment_id=str(ref["id"]),
                    external_order_id=str(ref.get("order_id") or ref.get("payment_id") or ref["id"]),
                    currency=_money_currency(ref.get("amount_money")),
                    amount_minor=_money_amount(ref.get("amount_money")),
                    paid_at=_parse_iso(ref.get("created_at") or ref.get("updated_at")),
                    payment_type="refund",
                    entry_kind="refund",
                    status=str(ref.get("status") or "COMPLETED").lower(),
                )
            )
        return orders, payments
