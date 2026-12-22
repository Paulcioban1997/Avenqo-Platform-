"""Align ai_credit_pack_offers with the approved CAD AI credit packs.

Revision ID: 0120_align_ai_credit_pack_offers
Revises: 0119_company_subsector_code

Idempotent. Disables legacy v1 draft offers and enables the three approved
CAD packs (Starter 6 500 @ 19.99, Growth 25 000 @ 69.99, Scale 65 000 @ 129.99)
so /api/v1/billing/credit-packs matches /api/v1/billing/addons and pricing.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0120_align_ai_credit_pack_offers"
down_revision = "0119_company_subsector_code"
branch_labels = depends_on = None

_LEGACY_CODES = ("starter_1000_v1", "growth_4000_v1", "power_10000_v1")

_APPROVED_PACKS = (
    {
        "code": "credits_6500",
        "name": "Starter",
        "credits": 6500,
        "price_cents": 1999,
        "enabled": True,
        "profitability_review": {"currency": "CAD", "approved": True, "source": "commercial_catalog_2026"},
    },
    {
        "code": "credits_25000",
        "name": "Growth",
        "credits": 25000,
        "price_cents": 6999,
        "enabled": True,
        "profitability_review": {"currency": "CAD", "approved": True, "source": "commercial_catalog_2026"},
    },
    {
        "code": "credits_65000",
        "name": "Scale",
        "credits": 65000,
        "price_cents": 12999,
        "enabled": True,
        "profitability_review": {"currency": "CAD", "approved": True, "source": "commercial_catalog_2026"},
    },
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("ai_credit_pack_offers"):
        return

    table = sa.Table("ai_credit_pack_offers", sa.MetaData(), autoload_with=bind)
    bind.execute(
        table.update()
        .where(table.c.code.in_(_LEGACY_CODES))
        .values(enabled=False)
    )
    existing = set(bind.execute(sa.select(table.c.code)).scalars())
    for pack in _APPROVED_PACKS:
        if pack["code"] in existing:
            bind.execute(
                table.update()
                .where(table.c.code == pack["code"])
                .values(
                    name=pack["name"],
                    credits=pack["credits"],
                    price_cents=pack["price_cents"],
                    enabled=True,
                    profitability_review=pack["profitability_review"],
                )
            )
        else:
            op.bulk_insert(table, [pack])


def downgrade() -> None:
    return
