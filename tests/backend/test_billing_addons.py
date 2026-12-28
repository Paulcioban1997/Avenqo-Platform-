from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, BillingAddon, Company
from backend.app.services.addon_entitlements import paid_capacity_bonus
from backend.app.services.addon_service import AddonError, confirm_addons, quote_addons, sync_subscription_addons
from backend.app.services.billing_service import BillingConfigurationError, BillingService
from payments.addons import ADDONS_BY_CODE, recommend_upgrade
from payments.plans import PlanCode


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'addons.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session, name: str) -> Company:
    company = Company(
        id=uuid4(),
        name=name,
        slug=f"{name.lower().replace(' ', '-')}-{uuid4().hex[:6]}",
        email=f"{uuid4().hex[:8]}@example.test",
        country="CA",
        timezone="America/Toronto",
        industry="Services",
        subscription_plan="base",
    )
    session.add(company)
    session.commit()
    return company


def test_disabled_options_stay_unpurchasable():
    assert ADDONS_BY_CODE["voice_100"].purchase_enabled is False
    assert ADDONS_BY_CODE["extra_storage_25_gib"].purchase_enabled is False
    assert ADDONS_BY_CODE["extra_connection"].purchase_enabled is False
    assert ADDONS_BY_CODE["support_premium"].purchase_enabled is False
    assert ADDONS_BY_CODE["extra_user"].purchase_enabled is False
    assert ADDONS_BY_CODE["extra_user"].unavailable_reason == "users_included_unlimited"
    assert recommend_upgrade("base", {"extra_module": 3}) == "professional"


def test_quote_rejects_unprofitable_voice_pack():
    class FakeSession:
        def scalar(self, *_args, **_kwargs):
            return None

        def scalars(self, *_args, **_kwargs):
            return []

    try:
        quote_addons(FakeSession(), uuid4(), {"voice_100": 1}, "month")
    except AddonError as exc:
        assert "70" in str(exc) or "margin" in str(exc)
    else:
        raise AssertionError("voice pack should stay disabled")


def test_checkout_refuses_stripe_amount_that_differs_from_catalog():
    class Provider:
        def retrieve_price(self, price_id: str):
            return {"id": price_id, "currency": "cad", "unit_amount": 2999, "interval": "month"}

    service = BillingService.__new__(BillingService)
    service._provider = Provider()
    service._settings = SimpleNamespace()
    with pytest.raises(BillingConfigurationError, match="prix affiché"):
        service._assert_displayed_price("price_old_base", PlanCode.BASE, "CAD", "month")


def test_pending_addon_does_not_grant_capacity(db_session):
    company = _company(db_session, "Addon Co")
    db_session.add(BillingAddon(company_id=company.id, addon_code="extra_user", quantity=2, status="pending", billing_interval="month"))
    db_session.commit()
    assert paid_capacity_bonus(db_session, company.id)["max_users"] == 0

    account = SimpleNamespace(company_id=company.id, status="active")
    sync_subscription_addons(
        db_session,
        account,
        {
            "status": "active",
            "items": {"data": [{"quantity": 2, "price": {"id": "price_extra_user"}}]},
        },
        lambda price_id: "extra_user" if price_id == "price_extra_user" else None,
    )
    db_session.commit()
    assert paid_capacity_bonus(db_session, company.id)["max_users"] == 2


def test_confirm_without_stripe_keeps_rights_pending(db_session):
    company = _company(db_session, "Pending Co")
    result = confirm_addons(
        db_session,
        company.id,
        {"extra_site": 1},
        interval="month",
        confirmed=True,
        payment_confirmed=True,
    )
    assert result["rights_granted"] is False
    assert result["status"] == "pending_payment"
    assert paid_capacity_bonus(db_session, company.id)["max_sites"] == 0
