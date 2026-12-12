"""P1-C: automatic link between sources, data modes, modules and IA Central.

Regression coverage:
- source switch recomputes links and KPIs
- no cross-source contamination
- tenant isolation
- modules only see authorized / compatible data
- selected vs consolidated is always labelled
- Voice Master stays fail-closed; Accounting keeps its scope rules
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
    Dataset,
    DatasetStatus,
    Mapping,
    Module,
    User,
    UserRole,
)
from backend.app.schemas.tenant_dashboard import TenantDashboardResponse
from backend.app.services.accounting_source_scope import resolve_accounting_dataset_scope
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.source_module_bridge import (
    SCOPE_CONSOLIDATED,
    SCOPE_NONE,
    SCOPE_SELECTED,
    SourceModuleBridgeService,
    classify_source_data_modes,
    scope_indication,
)
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from backend.app.services.tenant_dashboard_service import TenantDashboardService
from backend.app.services.tenant_products_service import TenantProductsService
from backend.app.services.tenant_recommendations_service import TenantRecommendationsService
from shared.ai_engine.contracts import TenantContext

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


def _superstore_rows() -> list[dict[str, Any]]:
    return [
        {
            "Order ID": "CA-1", "Order Date": "2017-01-05", "Customer ID": "CG-1",
            "Product Name": "Bookcase", "Category": "Furniture", "Sales": 261.96, "Quantity": 2,
        },
        {
            "Order ID": "CA-2", "Order Date": "2017-02-11", "Customer ID": "DV-1",
            "Product Name": "Labels", "Category": "Office", "Sales": 14.62, "Quantity": 3,
        },
    ]


def _delivery_rows() -> list[dict[str, Any]]:
    return [
        {"Date": "2026-11-02", "No livraison": "L-001", "Chauffeur": "Jean", "Client": "C1", "Statut": "Livrée", "Km": "12", "Montant": "45.00"},
        {"Date": "2026-11-03", "No livraison": "L-002", "Chauffeur": "Luc", "Client": "C2", "Statut": "Échec", "Km": "8", "Montant": "0"},
    ]


def _company(session, name: str) -> tuple[Company, User]:
    company = Company(
        name=name,
        slug=f"{name.lower().replace(' ', '-')}-{uuid4().hex[:6]}",
        email=f"{uuid4().hex}@example.com",
        country="Canada",
        currency_code="CAD",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
    user = User(
        company_id=company.id,
        first_name="Owner",
        last_name="User",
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
        rows_count=2,
        columns_count=6,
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


@pytest.fixture
def env(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'source-module-bridge.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        modules = {}
        for code in ("retail", "crm", "accounting", "hr", "marketing", "voice"):
            modules[code] = Module(name=code.upper(), code=code, version="1.0.0", is_active=True)
            session.add(modules[code])
        session.commit()

        ero, owner = _company(session, "Produits Ero")
        _activate(session, ero, modules, ("crm", "accounting", "voice"))
        superstore = _dataset(session, ero, "Superstore-utf8.csv")
        delivery = _dataset(session, ero, "delivery_jl.csv")

        other, other_owner = _company(session, "Concurrent Inc")
        _activate(session, other, modules, ("crm", "hr"))
        other_store = _dataset(session, other, "other-store.csv")

        prepared = {
            superstore.id: _prepared(ero.id, superstore.id, _superstore_rows(), SUPERSTORE_COLUMNS),
            delivery.id: _prepared(ero.id, delivery.id, _delivery_rows(), DELIVERY_COLUMNS),
            other_store.id: _prepared(other.id, other_store.id, _superstore_rows(), SUPERSTORE_COLUMNS),
        }
        yield SimpleNamespace(
            session=session,
            modules=modules,
            ero=ero,
            owner=owner,
            superstore=superstore,
            delivery=delivery,
            other=other,
            other_owner=other_owner,
            other_store=other_store,
            prepared=prepared,
        )


def _tenant(company: Company, user: User) -> TenantContext:
    return TenantContext(company_id=company.id, user_id=user.id)


def _select(env, tenant: TenantContext, source_type: str, source_id=None) -> None:
    RetailSourceService(env.session).select_source(tenant, source_type=source_type, source_id=source_id)


def _bridge(env, tenant: TenantContext, **kwargs) -> Any:
    return SourceModuleBridgeService(
        env.session,
        prepared_by_dataset_id=env.prepared,
    ).resolve(tenant, **kwargs)


def _dashboard(env, tenant: TenantContext) -> dict[str, Any]:
    analytics = TenantAnalyticsService(env.session, cast(Any, _PreparedIngestion(env.prepared)))
    products = TenantProductsService(analytics)
    recommendations = TenantRecommendationsService(analytics, products, None)
    payload = TenantDashboardService(analytics, recommendations).build(tenant, "all")
    TenantDashboardResponse.model_validate(payload)
    return payload


def test_scope_indication_never_mixes_selected_and_consolidated() -> None:
    assert scope_indication("single") == (SCOPE_SELECTED, False)
    assert scope_indication("all") == (SCOPE_CONSOLIDATED, True)
    assert scope_indication("none") == (SCOPE_NONE, False)


def test_dataset_is_history_connector_is_live_and_history() -> None:
    dataset = SimpleNamespace(source_type="dataset")
    connector = SimpleNamespace(source_type="connector")
    assert classify_source_data_modes(dataset) == ("history",)
    assert classify_source_data_modes(connector) == ("live", "history")


def test_source_switch_relinks_modules_and_modes(env) -> None:
    tenant = _tenant(env.ero, env.owner)

    _select(env, tenant, "dataset", env.superstore.id)
    retail = _bridge(env, tenant)
    assert retail.scope_code == SCOPE_SELECTED
    assert retail.is_consolidated is False
    assert len(retail.links) == 2
    selected = next(link for link in retail.links if link.selected)
    assert selected.source_id == str(env.superstore.id)
    assert selected.data_modes == ("history",)
    assert selected.sector_code == "retail"
    assert "retail" in selected.compatible_modules
    assert "crm" in selected.authorized_modules
    assert "accounting" in selected.authorized_modules
    assert "hr" not in selected.authorized_modules
    assert "retail" not in selected.authorized_modules  # not activated

    _select(env, tenant, "dataset", env.delivery.id)
    delivery = _bridge(env, tenant)
    selected = next(link for link in delivery.links if link.selected)
    assert selected.source_id == str(env.delivery.id)
    assert selected.sector_code == "transport_logistics"
    assert selected.compatible_modules == ("crm", "accounting", "hr")
    assert selected.authorized_modules == ("crm", "accounting")
    assert selected.data_modes == ("history",)


def test_dashboard_attaches_bridge_and_explicit_scope_on_switch(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.superstore.id)
    retail = _dashboard(env, tenant)
    assert retail["source_scope"]["mode"] == "single"
    assert retail["source_scope"]["code"] == SCOPE_SELECTED
    assert retail["source_scope"]["is_consolidated"] is False
    assert retail["source_scope"]["label_fr"]
    assert retail["source_module_bridge"]["scope"]["code"] == SCOPE_SELECTED
    assert retail["source_profiles"][0]["data_modes"] == ["history"]
    retail_ids = {card["key"] for card in retail["visible_kpis"]}

    _select(env, tenant, "dataset", env.delivery.id)
    delivery = _dashboard(env, tenant)
    assert delivery["source_scope"]["source_id"] == str(env.delivery.id)
    assert delivery["source_module_bridge"]["links"]
    selected = next(link for link in delivery["source_module_bridge"]["links"] if link["selected"])
    assert selected["source_id"] == str(env.delivery.id)
    delivery_ids = {card["key"] for card in delivery["visible_kpis"]}
    assert "revenue" in retail_ids or "orders" in retail_ids
    assert "deliveries_total" in delivery_ids
    assert "deliveries_total" not in retail_ids
    assert "revenue" not in delivery_ids


def test_consolidated_mode_is_explicitly_labelled(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "all")

    bridge = _bridge(env, tenant)
    assert bridge.scope_mode == "all"
    assert bridge.scope_code == SCOPE_CONSOLIDATED
    assert bridge.is_consolidated is True
    assert "consolidated" in bridge.as_dict()["scope"]["label_en"].lower()

    payload = _dashboard(env, tenant)
    assert payload["source_scope"]["is_consolidated"] is True
    assert payload["source_scope"]["code"] == SCOPE_CONSOLIDATED


def test_no_cross_source_contamination_in_module_access(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.delivery.id)
    access = SourceModuleBridgeService(env.session, prepared_by_dataset_id=env.prepared).module_may_read(
        tenant, "accounting", data_mode="history",
    )
    assert access.authorized is True
    assert access.source_ids == (str(env.delivery.id),)
    assert str(env.superstore.id) not in access.source_ids

    crm = SourceModuleBridgeService(env.session, prepared_by_dataset_id=env.prepared).module_may_read(
        tenant, "crm",
    )
    assert crm.dataset_ids == (str(env.delivery.id),)

    retail = SourceModuleBridgeService(env.session, prepared_by_dataset_id=env.prepared).module_may_read(
        tenant, "retail",
    )
    assert retail.authorized is False
    assert retail.reason == "module_not_active"


def test_history_mode_keeps_datasets_global_mode_excludes_them(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.superstore.id)

    history = _bridge(env, tenant, data_mode="history")
    assert any(link.selected for link in history.links)
    assert all("history" in link.data_modes for link in history.links)

    global_bridge = _bridge(env, tenant, data_mode="global")
    assert global_bridge.links == ()
    access = SourceModuleBridgeService(env.session, prepared_by_dataset_id=env.prepared).module_may_read(
        tenant, "crm", data_mode="global",
    )
    assert access.authorized is False
    assert access.reason == "global_mode_uses_company_sites_only"


def test_tenant_isolation_on_bridge_and_dashboard(env) -> None:
    ero = _tenant(env.ero, env.owner)
    other = _tenant(env.other, env.other_owner)
    _select(env, ero, "dataset", env.superstore.id)
    _select(env, other, "dataset", env.other_store.id)

    ero_bridge = _bridge(env, ero)
    other_bridge = _bridge(env, other)
    assert all(link.source_id != str(env.other_store.id) for link in ero_bridge.links)
    assert all(link.source_id != str(env.superstore.id) for link in other_bridge.links)

    ero_dash = _dashboard(env, ero)
    other_dash = _dashboard(env, other)
    assert ero_dash["source_scope"]["dataset_ids"] == [str(env.superstore.id)]
    assert other_dash["source_scope"]["dataset_ids"] == [str(env.other_store.id)]
    assert ero_dash["source_module_bridge"]["company_id"] == str(env.ero.id)
    assert other_dash["source_module_bridge"]["company_id"] == str(env.other.id)


def test_voice_bridge_does_not_auto_expand_selection(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    # Explicit none selection
    RetailSourceService(env.session).select_source(tenant, source_type="none", source_id=None)
    voice = _bridge(env, tenant, for_voice=True)
    assert voice.scope_code == SCOPE_NONE
    assert voice.selected_source_ids == ()
    ia = voice.ia_central_payload()
    assert ia["sources"] == []
    assert ia["is_consolidated"] is False

    _select(env, tenant, "dataset", env.superstore.id)
    voice_ready = _bridge(env, tenant, for_voice=True)
    assert voice_ready.scope_code == SCOPE_SELECTED
    assert list(voice_ready.selected_source_ids) == [str(env.superstore.id)]
    voice_access = next(item for item in voice_ready.modules if item.module_key == "voice")
    assert voice_access.authorized is True
    assert voice_access.source_ids == (str(env.superstore.id),)


def test_accounting_scope_guard_preserves_dataset_filter(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.delivery.id)
    guard = SourceModuleBridgeService(env.session, prepared_by_dataset_id=env.prepared).accounting_scope_guard(tenant)
    scope, context = resolve_accounting_dataset_scope(env.session, tenant)
    assert guard["scope_code"] == SCOPE_SELECTED
    assert guard["is_consolidated"] is False
    assert guard["dataset_ids"] == [str(env.delivery.id)]
    assert scope == frozenset({env.delivery.id})
    assert context["selection"] == "dataset"


def test_ia_central_payload_lists_only_selected_ready_sources(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.superstore.id)
    ia = _bridge(env, tenant).ia_central_payload()
    assert ia["scope_code"] == SCOPE_SELECTED
    assert len(ia["sources"]) == 1
    assert ia["sources"][0]["source_id"] == str(env.superstore.id)
    assert "crm" in ia["module_access"]
    assert ia["module_access"]["crm"]["authorized"] is True
    assert ia["module_access"]["crm"]["source_ids"] == [str(env.superstore.id)]


def test_bridge_profiles_file_sources_through_real_ingestion_when_not_injected(env, monkeypatch) -> None:
    """Standalone callers (module-links, voice, retail) build the bridge without prepared data."""
    import backend.app.dependencies.datasets as datasets_dependencies

    monkeypatch.setattr(
        datasets_dependencies,
        "build_company_dataset_ingestion_service",
        lambda session, **_: _PreparedIngestion(env.prepared),
    )
    tenant = _tenant(env.ero, env.owner)

    _select(env, tenant, "dataset", env.delivery.id)
    delivery = SourceModuleBridgeService(env.session).resolve(tenant)
    selected = next(link for link in delivery.links if link.selected)
    assert selected.sector_code == "transport_logistics"
    assert "retail" not in selected.compatible_modules

    _select(env, tenant, "dataset", env.superstore.id)
    retail = SourceModuleBridgeService(env.session).resolve(tenant)
    selected = next(link for link in retail.links if link.selected)
    assert selected.sector_code == "retail"
    assert "retail" in selected.compatible_modules


def test_bridge_degrades_without_crashing_when_ingestion_is_unavailable(env, monkeypatch) -> None:
    import backend.app.dependencies.datasets as datasets_dependencies

    def _boom(session, **_):
        raise RuntimeError("storage offline")

    monkeypatch.setattr(datasets_dependencies, "build_company_dataset_ingestion_service", _boom)
    tenant = _tenant(env.ero, env.owner)
    _select(env, tenant, "dataset", env.superstore.id)

    result = SourceModuleBridgeService(env.session).resolve(tenant)

    assert next(link for link in result.links if link.selected).source_id == str(env.superstore.id)


def test_user_selected_source_is_enabled_for_that_user(env) -> None:
    tenant = _tenant(env.ero, env.owner)
    for dataset in (env.delivery, env.superstore):
        _select(env, tenant, "dataset", dataset.id)
        sources = RetailSourceService(env.session).list_sources(tenant)
        picked = next(source for source in sources if source.source_id == dataset.id)
        assert picked.enabled is True
        assert picked.active is True
