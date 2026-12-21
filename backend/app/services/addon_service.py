"""Quote and confirm add-on changes. No silent purchase."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import BillingAccount
from backend.app.models.billing_addon import BillingAddon
from payments.addons import ADDONS_BY_CODE, addon_catalog_view, addon_quantity_change_allowed, recommend_upgrade
from payments.plans import get_plan


class AddonError(ValueError):
    pass


def _quantities(session: Session, company_id: UUID) -> dict[str, int]:
    rows = session.scalars(select(BillingAddon).where(BillingAddon.company_id == company_id))
    return {row.addon_code: row.quantity for row in rows if row.status == "active"}


def quote_addons(session: Session, company_id: UUID, requested: dict[str, int], interval: str) -> dict[str, object]:
    account = session.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
    plan_code = account.plan_code if account is not None else "base"
    plan = get_plan(plan_code if plan_code != "demo" else "base")
    current = _quantities(session, company_id)
    lines = []
    monthly = Decimal("0")
    for code, quantity in requested.items():
        offer = ADDONS_BY_CODE.get(code)
        if offer is None:
            raise AddonError(f"Option inconnue: {code}")
        qty = int(quantity)
        if not addon_quantity_change_allowed(code, current.get(code, 0), qty):
            raise AddonError(offer.unavailable_reason or "option_unavailable")
        unit = offer.unit_price_cad
        if offer.billing == "month" and interval == "year":
            line_total = unit * 12 * qty
        else:
            line_total = unit * qty
        if offer.billing == "month":
            monthly += unit * qty
        lines.append({
            "code": code,
            "quantity": qty,
            "current_quantity": current.get(code, 0),
            "unit_price_cad": float(unit),
            "line_total_cad": float(line_total),
            "billing": offer.billing,
        })
    trialing = bool(account and account.status == "trialing")
    return {
        "plan_code": plan.code.value,
        "interval": interval,
        "lines": lines,
        "addon_monthly_cad": float(monthly),
        "plan_monthly_cad": plan.monthly_price_cad,
        "recommended_plan": recommend_upgrade(plan.code.value, {**current, **requested}),
        "trial_requires_explicit_confirmation": trialing,
        "taxes": "calculated_at_payment",
        "immediate_charge_cad": 0 if trialing else None,
        "catalog": addon_catalog_view(),
    }


def confirm_addons(
    session: Session,
    company_id: UUID,
    requested: dict[str, int],
    *,
    interval: str,
    confirmed: bool,
    payment_confirmed: bool,
    provider: object | None = None,
    price_id_for: object | None = None,
) -> dict[str, object]:
    if not confirmed:
        raise AddonError("confirmation_required")
    quote = quote_addons(session, company_id, requested, interval)
    if quote["trial_requires_explicit_confirmation"] and not confirmed:
        raise AddonError("trial_confirmation_required")
    # The browser cannot declare a payment. Rights stay pending until Stripe confirms.
    del payment_confirmed
    account = session.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
    current_paid = _quantities(session, company_id)
    for code, quantity in requested.items():
        row = session.scalar(
            select(BillingAddon).where(
                BillingAddon.company_id == company_id,
                BillingAddon.addon_code == code,
            )
        )
        if row is None:
            row = BillingAddon(company_id=company_id, addon_code=code)
            session.add(row)
        qty = int(quantity)
        # Do not change an already active entitlement on any browser request.
        # Only the verified Stripe subscription reconciliation may alter it.
        if row.status == "active":
            continue
        row.quantity = qty
        row.billing_interval = "year" if interval == "year" else "month"
        row.status = "canceled" if qty == 0 else "pending"
    session.commit()
    stripe_started = False
    missing_prices: list[str] = []
    add_item = getattr(provider, "add_subscription_item", None)
    if account is not None and account.stripe_subscription_id and callable(add_item) and callable(price_id_for):
        for code, quantity in requested.items():
            offer = ADDONS_BY_CODE[code]
            qty = int(quantity)
            paid_qty = current_paid.get(code, 0)
            if offer.billing != "month" or not addon_quantity_change_allowed(code, paid_qty, qty):
                continue
            # Do not create/add a Stripe item for a no-op or a disabled offer.
            # Only a reduction of a previously paid module item is permitted.
            if qty == paid_qty or (not offer.purchase_enabled and (code != "extra_module" or qty >= paid_qty)):
                continue
            price_id = price_id_for(code, interval)
            if not price_id:
                missing_prices.append(code)
                continue
            add_item(
                account.stripe_subscription_id,
                str(price_id),
                qty,
                {"avenqo_company_id": str(company_id), "avenqo_addon_code": code},
                **({"allow_create": False} if not offer.purchase_enabled else {}),
            )
            stripe_started = True
    quote["status"] = "pending_payment"
    quote["rights_granted"] = False
    quote["stripe_update_started"] = stripe_started
    quote["missing_price_ids"] = missing_prices
    quote["taxes"] = "calculated_at_payment"
    return quote


def sync_subscription_addons(session: Session, account: BillingAccount, subscription: dict[str, object], addon_code_for) -> None:
    """Activate add-on quantities only after the subscription is paid and active."""

    raw_items = subscription.get("items") if isinstance(subscription, dict) else None
    item_rows = raw_items.get("data") if isinstance(raw_items, dict) else None
    items = item_rows if isinstance(item_rows, list) else []
    seen: set[str] = set()
    paid = str(subscription.get("status") or "") == "active"
    for item in items:
        if not isinstance(item, dict):
            continue
        price = item.get("price") or {}
        if not isinstance(price, dict):
            continue
        price_id = str(price.get("id") or "")
        code = addon_code_for(price_id) if price_id else None
        if not code:
            continue
        seen.add(code)
        quantity = max(int(item.get("quantity") or 0), 0)
        row = session.scalar(
            select(BillingAddon).where(
                BillingAddon.company_id == account.company_id,
                BillingAddon.addon_code == code,
            )
        )
        if row is None:
            row = BillingAddon(company_id=account.company_id, addon_code=code)
            session.add(row)
        row.quantity = quantity
        if paid and quantity:
            row.status = "active"
        elif quantity:
            row.status = "pending"
        else:
            row.status = "canceled"
    if paid:
        rows = session.scalars(select(BillingAddon).where(BillingAddon.company_id == account.company_id))
        for row in rows:
            offer = ADDONS_BY_CODE.get(row.addon_code)
            if offer is None or offer.billing != "month":
                continue
            if row.addon_code not in seen and row.status == "active":
                row.status = "canceled"
                row.quantity = 0


def capacity_snapshot(session: Session, company_id: UUID) -> dict[str, object]:
    """Return limits, usage, and regularization notices. Never deletes customer data."""

    from backend.app.services.plan_limits_service import PlanLimitsService

    limits = PlanLimitsService(session).limits_for(company_id)
    used_users = len(PlanLimitsService(session).active_user_ids(company_id))
    notices = []
    if limits.max_users is not None and used_users > limits.max_users:
        notices.append(
            f"Utilisateurs actifs {used_users} au-dessus de la limite {limits.max_users}. "
            "Aucune suppression automatique. Régularisez en réactivant l’option ou en désactivant des accès."
        )
    return {
        "plan_code": limits.plan_code,
        "max_users": limits.max_users,
        "max_sites": limits.max_sites,
        "active_users": used_users,
        "regularization_notices": notices,
        "data_deleted": False,
    }


def activate_paid_addon(session: Session, company_id: UUID, addon_code: str, quantity: int) -> None:
    """Grant rights only after a verified payment webhook."""

    offer = ADDONS_BY_CODE.get(addon_code)
    if offer is None or not offer.purchase_enabled:
        raise AddonError("option_unavailable")
    row = session.scalar(
        select(BillingAddon).where(
            BillingAddon.company_id == company_id,
            BillingAddon.addon_code == addon_code,
        )
    )
    if row is None:
        row = BillingAddon(company_id=company_id, addon_code=addon_code)
        session.add(row)
    row.quantity = max(int(quantity), 0)
    row.status = "active" if row.quantity else "canceled"
    session.commit()
