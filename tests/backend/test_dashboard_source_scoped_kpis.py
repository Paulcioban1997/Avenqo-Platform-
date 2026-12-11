"""Dashboard KPIs must come only from the selected source (or the explicit all-sources mode).

Regression for "Produits Ero": switching between a retail file (Superstore) and a
delivery file showed the same CRM conversion, completed deliveries and active
drivers, because those came from company-wide tables and the company sector.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    CRMLead,
    Dataset,
    DatasetStatus,
    LiveBusinessEvent,
    Mapping,
    Module,
    User,
    UserRole,
)
from backend.app.schemas.tenant_dashboard import TenantDashboardResponse
from backend.app.services.accounting_source_scope import resolve_accounting_dataset_scope
from backend.app.services.company_sector_dashboard import (
    RETAIL_DASHBOARD_KEYS,
    apply_company_sector_dashboard,
    profile_prepared_source,
)
from backend.app.services.retail_source_service import RetailSourceNotFound, RetailSourceService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from backend.app.services.tenant_dashboard_service import TenantDashboardService
from backend.app.services.tenant_products_service import TenantProductsService
from backend.app.services.tenant_recommendations_service import TenantRecommendationsService
from shared.ai_engine.contracts import TenantContext

DELIVERY_KEYS = {
    "deliveries_total",
    "deliveries_completed",
    "deliveries_failed",
    "delivery_completion_rate",
    "active_drivers",
    "distance_total_km",
    "transport_revenue",
}

SUPERSTORE_COLUMNS = {
    "Order ID": "order_id",
    "Order Date": "order_timestamp",
    "Customer ID": "customer_id",
    "Product Name": "product_name",
    "Category": "product_category",
    "Sales": "total_amount",
    "Quantity": "quantity",
}
DELIVERY_COLUMNS = {
    "Date": "order_timestamp",
    "Client": "customer_id",
    "Montant": "total_amount",
}


class _PreparedIngestion:
    def __init__(self, prepared_by_id):
        self._prepared_by_id = prepared_by_id

    def get_prepared_dataset(self, tenant, dataset_id):
        prepared = self._prepared_by_id.get(dataset_id)
        if prepared is None or prepared.company_id != tenant.company_id:
            raise LookupError("Dataset not found")
        return prepared


def _prepared(company_id, dataset_id, rows, canonical_columns):
    return SimpleNamespace(
        company_id=company_id,
        dataset_id=dataset_id,
        version=1,
        canonical_columns=dict(canonical_columns),
        rows=tuple(rows),
        profile=SimpleNamespace(),
        mapping=(),
        cleaning_report=SimpleNamespace(),
        quality=SimpleNamespace(),
        capability_readiness=(),
    )


def _superstore_rows(scale: float = 1.0) -> list[dict[str, Any]]:
    rows = []
    for index, (day, customer, product, sales, profit) in enumerate([
        ("2017-01-05", "CG-12520", "Bretford Bookcase", 261.96, 41.91),
        ("2017-01-05", "CG-12520", "Hon Chairs", 731.94, 219.58),
        ("2017-02-11", "DV-13045", "Self-Adhesive Labels", 14.62, 6.87),
        ("2017-03-20", "SO-20335", "Bretford Table", 957.58, -383.03),
        ("2017-03-21", "BH-11710", "Eldon Holder", 22.37, 2.52),
    ]):
        rows.append({
            "Row ID": index + 1,
            "Order ID": f"CA-2017-{100 + index // 2}",
            "Order Date": day,
            "Ship Date": day,
            "Ship Mode": "Second Class",
            "Customer ID": customer,
            "State": "Kentucky",
            "Product Name": product,
            "Category": "Furniture",
            "Sales": round(sales * scale, 2),
            "Quantity": 2,
            "Profit": round(profit * scale, 2),
        })
    return rows


def _delivery_rows(drivers=("Jean Tremblay", "Luc Gagnon")) -> list[dict[str, Any]]:
    return [
        {"Date": "2026-11-02", "No livraison": "L-001", "Chauffeur": drivers[0], "Client": "C1", "Statut": "Livrée", "Km": "12,5", "Montant": "45.00"},
        {"Date": "2026-11-02", "No livraison": "L-002", "Chauffeur": drivers[1], "Client": "C2", "Statut": "Livrée", "Km": "30", "Montant": "80.00"},
        {"Date": "2026-11-03", "No livraison": "L-003", "Chauffeur": drivers[0], "Client": "C3", "Statut": "Échec", "Km": "8", "Montant": "0"},
        {"Date": "2026-11-04", "No livraison": "L-004", "Chauffeur": drivers[1], "Client": "C1", "Statut": "En cours", "Km": "21.5", "Montant": "60.00"},
    ]


def _company(session, name: str, industry: str) -> tuple[Company, User]:
    company = Company(
        name=name,
        slug=f"{name.lower().replace(' ', '-')}-{uuid4().hex[:6]}",
        email=f"{uuid4().hex}@example.com",
        country="Canada",
        currency_code="CAD",
        timezone="America/Toronto",
        industry=industry,
        subscription_plan="professional",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
    user = User(
        company_id=company.id,
        first_name="Francis",
        last_name="Owner",
        email=f"{uuid4().hex}@example.com",
        password_hash="hash",
        role=UserRole.OWNER,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.commit()
    return company, user


def _dataset(session, company: Company, name: str) -> Dataset:
    dataset = Dataset(
        company_id=company.id,
        name=name,
        type="csv",
        source=str(Path(name)),
        rows_count=5,
        columns_count=8,
        status=DatasetStatus.READY,
        uploaded_at=datetime(2026, 11, 10, tzinfo=timezone.utc),
    )
    dataset.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1, approved=True)
    session.add(dataset)
    session.commit()
    return dataset


def _activate(session, company: Company, modules: dict[str, Module], codes: tuple[str, ...]) -> None:
    for code in codes:
        session.add(CompanyModule(
            company_id=company.id,
            module_id=modules[code].id,
            activated_at=datetime.now(timezone.utc) - timedelta(days=1),
            status=CompanyModuleStatus.ACTIVE,
        ))
    session.commit()


def _company_wide_noise(session, company: Company, users: list[User]) -> None:
    """CRM leads and live events that belong to the company, not to any imported file."""
    session.add_all([
        CRMLead(company_id=company.id, first_name="A", last_name="Lead", email=f"{uuid4().hex}@x.io", status="qualified"),
        CRMLead(company_id=company.id, first_name="B", last_name="Lead", email=f"{uuid4().hex}@x.io", status="won"),
        CRMLead(company_id=company.id, first_name="C", last_name="Lead", email=f"{uuid4().hex}@x.io", status="new"),
    ])
    now = datetime.now(timezone.utc)
    for seq, (event_type, user) in enumerate([
        ("DeliveryCompleted", users[0]),
        ("ShipmentDispatched", users[0]),
        ("ShipmentDispatched", users[1]),
    ], start=1):
        session.add(LiveBusinessEvent(
            company_id=company.id,
            seq_id=seq,
            event_type=event_type,
            sector_code="transport_logistics",
            idempotency_key=f"live-{company.id}-{seq}",
            employee_user_id=user.id,
            occurred_at=now,
            amount=10,
            currency="CAD",
            status="validated",
        ))
    session.commit()


@pytest.fixture
def env(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'source-scoped.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        modules = {}
        for code in ("retail", "crm", "accounting", "hr", "marketing"):
            modules[code] = Module(name=code.upper(), code=code, version="1.0.0", is_active=True)
            session.add(modules[code])
        session.commit()

        ero, francis = _company(session, "Produits Ero", "Transport et logistique")
        _activate(session, ero, modules, ("crm", "accounting"))
        dispatcher = User(
            company_id=ero.id, first_name="Dispatch", last_name="Two", email=f"{uuid4().hex}@example.com",
            password_hash="hash", role=UserRole.USER, email_verified_at=datetime.now(timezone.utc),
        )
        session.add(dispatcher)
        session.commit()
        _company_wide_noise(session, ero, [francis, dispatcher])
        superstore = _dataset(session, ero, "Superstore-utf8.csv")
        delivery = _dataset(session, ero, "delivery_jl.csv")

        other, other_owner = _company(session, "Concurrent Inc", "Transport")
        _activate(session, other, modules, ("crm", "hr"))
        other_superstore = _dataset(session, other, "Superstore-utf8.csv")
        other_delivery = _dataset(session, other, "delivery_jl.csv")

        prepared = {
            superstore.id: _prepared(ero.id, superstore.id, _superstore_rows(), SUPERSTORE_COLUMNS),
            delivery.id: _prepared(ero.id, delivery.id, _delivery_rows(), DELIVERY_COLUMNS),
            other_superstore.id: _prepared(other.id, other_superstore.id, _superstore_rows(scale=10), SUPERSTORE_COLUMNS),
            other_delivery.id: _prepared(
                other.id, other_delivery.id, _delivery_rows(drivers=("Ana", "Bo"))[:2], DELIVERY_COLUMNS,
            ),
        }
        yield SimpleNamespace(
            session=session,
            ero=ero,
            francis=francis,
            superstore=superstore,
            delivery=delivery,
            other=other,
            other_owner=other_owner,
            other_superstore=other_superstore,
            other_delivery=other_delivery,
            prepared=prepared,
        )


def _tenant(company: Company, user: User) -> TenantContext:
    return TenantContext(company_id=company.id, user_id=user.id)


def _dashboard(env, tenant: TenantContext, period: str = "all") -> dict[str, Any]:
    analytics = TenantAnalyticsService(env.session, cast(Any, _PreparedIngestion(env.prepared)))
    products = TenantProductsService(analytics)
    recommendations = TenantRecommendationsService(analytics, products, None)
    payload = TenantDashboardService(analytics, recommendations).build(tenant, period)
    TenantDashboardResponse.model_validate(payload)
    return payload


def _select(env, tenant: TenantContext, source_type: str, source_id=None) -> None:
    RetailSourceService(env.session).select_source(tenant, source_type=source_type, source_id=source_id)


def _cards(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {card["key"]: card for card in payload["visible_kpis"]}


def test_switching_retail_and_delivery_files_recomputes_every_kpi(env) -> None:
    tenant = _tenant(env.ero, env.francis)

    _select(env, tenant, "dataset", env.superstore.id)
    retail = _dashboard(env, tenant)
    retail_cards = _cards(retail)
    assert retail["source_scope"]["mode"] == "single"
    assert retail["source_scope"]["source_id"] == str(env.superstore.id)
    assert retail["source_scope"]["dataset_ids"] == [str(env.superstore.id)]
    assert retail["sector"]["retail_metrics"] is True
    assert retail["sector"]["sector_code"] == "retail"
    assert retail["sector"]["company_sector_code"] == "transport_logistics"
    assert retail_cards["revenue"]["value"] == pytest.approx(1988.47)
    assert retail_cards["orders"]["value"] == 3
    assert retail_cards["profit_total"]["value"] == pytest.approx(-112.15)
    assert retail["trend"]["points"], "a retail file must keep its sales chart"
    assert set(retail_cards).isdisjoint(DELIVERY_KEYS)
    assert "lead_conversion_rate" not in retail_cards
    retail_library = {card["key"]: card for card in retail["kpi_library"]}
    assert retail_library["lead_conversion_rate"]["value"] is None
    assert all(card.get("provenance_fr") != "Modules de l'entreprise · toutes les sources actives" for card in retail["visible_kpis"])

    _select(env, tenant, "dataset", env.delivery.id)
    delivery = _dashboard(env, tenant)
    delivery_cards = _cards(delivery)
    assert delivery["source_scope"]["dataset_ids"] == [str(env.delivery.id)]
    assert delivery["sector"]["retail_metrics"] is False
    assert delivery["sector"]["sector_code"] == "transport_logistics"
    assert set(delivery_cards).isdisjoint(RETAIL_DASHBOARD_KEYS)
    assert "lead_conversion_rate" not in delivery_cards
    assert all(not item["available"] for item in delivery["kpis"] if item["key"] in RETAIL_DASHBOARD_KEYS)
    assert delivery["trend"]["points"] == []
    assert delivery_cards["deliveries_total"]["value"] == 4
    assert delivery_cards["deliveries_completed"]["value"] == 2
    assert delivery_cards["deliveries_failed"]["value"] == 1
    assert delivery_cards["delivery_completion_rate"]["value"] == 50.0
    assert delivery_cards["active_drivers"]["value"] == 2
    assert delivery_cards["distance_total_km"]["value"] == 72.0
    assert delivery_cards["transport_revenue"]["value"] == 185.0
    for key in DELIVERY_KEYS:
        details = delivery_cards[key]["provenance_details"]
        assert details["dataset_ids"] == [str(env.delivery.id)]
        assert details["scope"] == "single"
    assert delivery_cards["active_drivers"]["provenance_details"]["columns"] == ["Chauffeur"]

    _select(env, tenant, "dataset", env.superstore.id)
    retail_again = _dashboard(env, tenant)
    assert _cards(retail_again)["revenue"]["value"] == retail_cards["revenue"]["value"]
    assert set(_cards(retail_again)).isdisjoint(DELIVERY_KEYS)


def test_all_active_sources_mode_consolidates_files_and_company_modules(env) -> None:
    tenant = _tenant(env.ero, env.francis)
    _select(env, tenant, "all")
    payload = _dashboard(env, tenant)
    cards = _cards(payload)
    every_card = {**{card["key"]: card for card in payload["kpi_library"]}, **cards}

    assert payload["source_scope"]["mode"] == "all"
    assert sorted(payload["source_scope"]["dataset_ids"]) == sorted([str(env.superstore.id), str(env.delivery.id)])
    assert every_card["lead_conversion_rate"]["calculable"] is True
    assert every_card["lead_conversion_rate"]["value"] == pytest.approx(66.7, abs=0.05)
    assert every_card["lead_conversion_rate"]["provenance_details"]["adapter"] == "crm_leads"
    assert cards["revenue"]["value"] > 0
    assert cards["deliveries_total"]["value"] == 4
    assert cards["active_drivers"]["value"] == 2
    assert cards["active_drivers"]["provenance_details"]["adapter"] == "source_business_profile"
    assert payload["sector"]["source_scope"] == "all"


def test_single_file_never_borrows_company_wide_figures(env) -> None:
    tenant = _tenant(env.ero, env.francis)
    _select(env, tenant, "dataset", env.superstore.id)
    payload = _dashboard(env, tenant)
    library = {card["key"]: card for card in payload["kpi_library"]}
    assert library["lead_conversion_rate"]["calculable"] is False
    assert library["lead_conversion_rate"]["value"] is None
    assert "Toutes les sources actives" in library["lead_conversion_rate"]["unavailable_reason_fr"]


def test_companies_never_see_each_others_sources(env) -> None:
    ero = _tenant(env.ero, env.francis)
    other = _tenant(env.other, env.other_owner)

    _select(env, ero, "dataset", env.superstore.id)
    _select(env, other, "dataset", env.other_superstore.id)
    ero_cards = _cards(_dashboard(env, ero))
    other_payload = _dashboard(env, other)
    other_cards = _cards(other_payload)
    assert other_payload["source_scope"]["dataset_ids"] == [str(env.other_superstore.id)]
    assert other_cards["revenue"]["value"] == pytest.approx(19884.7)
    assert ero_cards["revenue"]["value"] == pytest.approx(1988.47)

    _select(env, other, "dataset", env.other_delivery.id)
    other_delivery = _cards(_dashboard(env, other))
    assert other_delivery["deliveries_total"]["value"] == 2
    assert other_delivery["active_drivers"]["value"] == 2

    with pytest.raises(RetailSourceNotFound):
        _select(env, other, "dataset", env.delivery.id)


def test_activated_modules_read_the_selected_file_without_reconnecting(env) -> None:
    tenant = _tenant(env.ero, env.francis)

    _select(env, tenant, "dataset", env.delivery.id)
    profiles = _dashboard(env, tenant)["source_profiles"]
    assert len(profiles) == 1
    profile = profiles[0]
    assert profile["dataset_id"] == str(env.delivery.id)
    assert profile["sector_code"] == "transport_logistics"
    assert profile["domains"] == {"commerce": False, "delivery": True}
    assert profile["compatible_modules"] == ["crm", "accounting", "hr"]
    assert profile["authorized_modules"] == ["crm", "accounting"]
    assert profile["date_range"] == {"min_date": "2026-11-02", "max_date": "2026-11-04"}
    roles = {column["name"]: column["role"] for column in profile["columns"]}
    assert roles["Chauffeur"] == "driver"
    assert roles["No livraison"] == "delivery_id"
    assert roles["Statut"] == "status"
    assert roles["Km"] == "distance"
    types = {column["name"]: column["type"] for column in profile["columns"]}
    assert types["Date"] == "date"
    assert types["Montant"] == "number"
    assert types["Chauffeur"] == "text"
    scope, context = resolve_accounting_dataset_scope(env.session, tenant)
    assert scope == frozenset({env.delivery.id})
    assert context["selection"] == "dataset"

    _select(env, tenant, "dataset", env.superstore.id)
    profile = _dashboard(env, tenant)["source_profiles"][0]
    assert profile["sector_code"] == "retail"
    assert profile["compatible_modules"] == ["retail", "crm", "marketing", "accounting"]
    assert profile["authorized_modules"] == ["crm", "accounting"]
    scope, _ = resolve_accounting_dataset_scope(env.session, tenant)
    assert scope == frozenset({env.superstore.id})


def test_kpis_without_the_needed_columns_stay_unavailable(env) -> None:
    tenant = _tenant(env.ero, env.francis)
    bare_rows = [{"No livraison": f"L-{i}", "Chauffeur": "Jean"} for i in range(3)]
    env.prepared[env.delivery.id] = _prepared(env.ero.id, env.delivery.id, bare_rows, {})
    _select(env, tenant, "dataset", env.delivery.id)

    cards = _cards(_dashboard(env, tenant))
    assert cards["deliveries_total"]["value"] == 3
    assert cards["active_drivers"]["value"] == 1
    for missing in ("deliveries_completed", "delivery_completion_rate", "distance_total_km", "transport_revenue"):
        assert missing not in cards
    assert set(cards).isdisjoint(RETAIL_DASHBOARD_KEYS)

    period_cards = _cards(_dashboard(env, tenant, period="last_30_days"))
    assert set(period_cards).isdisjoint(DELIVERY_KEYS), "no date column: period KPIs cannot be scoped"


def test_superstore_shipping_columns_are_not_mistaken_for_deliveries() -> None:
    company_id, dataset_id = uuid4(), uuid4()
    profile = profile_prepared_source(
        _prepared(company_id, dataset_id, _superstore_rows(), SUPERSTORE_COLUMNS),
        "Superstore-utf8.csv",
        ("crm",),
    )
    assert profile.delivery is False
    assert profile.commerce is True
    assert profile.sector_code == "retail"
    assert profile.date_column == "Order Date"
    assert profile.min_date is not None and profile.min_date.date().isoformat() == "2017-01-05"
    assert {"revenue", "orders", "active_customers"} <= set(profile.business_indicators)
    assert profile.authorized_modules == ("crm",)


def test_company_live_driver_count_is_distinct_across_event_types(env) -> None:
    payload = apply_company_sector_dashboard(
        {"kpis": [], "visible_kpis": [], "kpi_library": [], "priorities": []},
        env.session,
        TenantContext(company_id=env.ero.id),
    )
    cards = _cards(payload)
    assert cards["active_drivers"]["value"] == 2
    assert cards["deliveries_completed"]["value"] == 1


def test_declared_company_sector_never_overrides_the_selected_source(env) -> None:
    from backend.app.models import CompanySectorEvidence
    from backend.app.services.company_sector_profile import declare_company_sectors

    declare_company_sectors(env.session, env.ero.id, primary_code="retail", source="settings")
    env.session.commit()
    tenant = _tenant(env.ero, env.francis)

    _select(env, tenant, "dataset", env.delivery.id)
    delivery = _dashboard(env, tenant)
    delivery_cards = _cards(delivery)
    assert delivery["sector"]["company_sector_code"] == "retail"
    assert delivery["sector"]["sector_code"] == "transport_logistics"
    assert delivery["sector"]["retail_metrics"] is False
    assert set(delivery_cards).isdisjoint(RETAIL_DASHBOARD_KEYS)
    assert delivery_cards["deliveries_total"]["value"] == 4
    assert delivery_cards["active_drivers"]["value"] == 2
    profile = delivery["company_sector_profile"]
    assert profile["primary"] == "retail"
    assert profile["pending_suggestions"] == 1
    evidence = env.session.query(CompanySectorEvidence).filter_by(company_id=env.ero.id).one()
    assert (evidence.sector_code, evidence.status) == ("transport_logistics", "suggested")
    assert evidence.source_key == str(env.delivery.id)

    _select(env, tenant, "dataset", env.superstore.id)
    retail = _dashboard(env, tenant)
    assert retail["sector"]["sector_code"] == "retail"
    assert set(_cards(retail)).isdisjoint(DELIVERY_KEYS)
    assert retail["company_sector_profile"]["primary"] == "retail"
    other = env.session.query(CompanySectorEvidence).filter_by(company_id=env.other.id).count()
    assert other == 0
