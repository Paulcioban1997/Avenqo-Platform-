"""Server-side add-on rights. Pending rows never increase capacity."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.billing_addon import BillingAddon
from payments.addons import ADDONS_BY_CODE


def paid_capacity_bonus(session: Session, company_id: UUID) -> dict[str, int]:
    bonuses = {"max_users": 0, "max_sites": 0, "max_selectable_modules": 0}
    rows = session.scalars(
        select(BillingAddon).where(
            BillingAddon.company_id == company_id,
            BillingAddon.status == "active",
        )
    )
    for row in rows:
        offer = ADDONS_BY_CODE.get(row.addon_code)
        if offer is None or offer.capacity_key not in bonuses or offer.capacity_delta is None:
            continue
        bonuses[offer.capacity_key] += offer.capacity_delta * max(row.quantity, 0)
    return bonuses


def regularization_notice(session: Session, company_id: UUID, limits: dict[str, int | None], usage: dict[str, int]) -> list[str]:
    """Describe over-capacity after an add-on removal. Never deletes customer data."""

    notices: list[str] = []
    for key, used in usage.items():
        limit = limits.get(key)
        if limit is not None and used > limit:
            notices.append(f"{key}:{used}>{limit}")
    return notices
