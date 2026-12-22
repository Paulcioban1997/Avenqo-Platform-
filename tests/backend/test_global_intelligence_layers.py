"""Global Data layers plot only coordinates already stored on tenant records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Company
from backend.app.models.commerce_connection import NormalizedCommerceRecord
from backend.app.models.tax_intelligence import TaxEstablishment
from backend.app.services.commerce_sync_service import CommerceSyncService
from backend.app.services.global_intelligence_service import GlobalIntelligenceService
from shared.ai_engine.contracts import TenantContext


def _company(**kwargs) -> Company:
    values = dict(
        name="Layer Co",
        slug="layer-co",
        email="layer@example.test",
        billing_email="layer@example.test",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
        city="Montreal",
        latitude=45.5017,
        longitude=-73.5673,
    )
    values.update(kwargs)
    return Company(**values)


def test_orders_and_deliveries_use_stored_provider_coordinates_only(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-layers.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = _company()
        other = _company(name="Other", slug="other", email="other@example.test", billing_email="other@example.test")
        db.add_all([company, other])
        db.flush()
        db.add_all([
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="1001",
                normalized_data={
                    "order_id": "1001",
                    "order_timestamp": datetime.now(timezone.utc).isoformat(),
                    "customer_country": "CA",
                    "customer_city": "Quebec",
                    "customer_latitude": 46.8139,
                    "customer_longitude": -71.2080,
                    "fulfillment_status": "FULFILLED",
                    "total_amount": "42.50",
                },
            ),
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="1002",
                normalized_data={
                    "order_id": "1002",
                    "customer_country": "CA",
                    "fulfillment_status": "FULFILLED",
                },
            ),
            NormalizedCommerceRecord(
                company_id=other.id,
                provider="shopify",
                entity_type="order",
                source_record_id="2001",
                normalized_data={
                    "order_id": "foreign",
                    "customer_latitude": 48.8566,
                    "customer_longitude": 2.3522,
                    "fulfillment_status": "FULFILLED",
                },
            ),
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="demo",
                is_demo=True,
                normalized_data={
                    "order_id": "demo",
                    "customer_latitude": 1.0,
                    "customer_longitude": 1.0,
                },
            ),
        ])
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            layers=["orders", "deliveries", "employees", "warehouses", "suppliers"],
        )

    names = {marker["name"] for marker in payload["markers"]}
    assert "1001" in names
    assert "1002" not in names
    assert "foreign" not in names
    assert "demo" not in names
    assert payload["kpis"]["order_count"] == 1
    assert payload["kpis"]["delivery_count"] == 1
    assert payload["unavailable_layers"]["employees"] == "no_stored_coordinates"
    assert payload["unavailable_layers"]["warehouses"] == "no_stored_coordinates"
    assert payload["unavailable_layers"]["suppliers"] == "no_stored_coordinates"
    assert all(marker["precision"] == "stored_provider_coordinates" for marker in payload["markers"])
    assert {marker["amount"] for marker in payload["markers"]} == {"42.50"}


def test_branches_require_stored_establishment_coordinates(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-branches.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = _company()
        db.add(company)
        db.flush()
        db.add(TaxEstablishment(company_id=company.id, label="Sans GPS", country_code="CA", metadata_json={}))
        db.add(TaxEstablishment(
            company_id=company.id,
            label="Succursale Québec",
            country_code="CA",
            metadata_json={"latitude": 46.8139, "longitude": -71.2080, "city": "Québec"},
        ))
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            layers=["branches"],
        )
    assert [marker["name"] for marker in payload["markers"]] == ["Succursale Québec"]
    assert "no_stored_coordinates" not in payload["unavailable_layers"]


def test_shopify_and_woocommerce_keep_provider_coordinates_and_drop_invalid_ones():
    service = CommerceSyncService.__new__(CommerceSyncService)
    shopify = CommerceSyncService._normalize_order(
        service,
        {
            "id": "gid://shopify/Order/1",
            "name": "#1",
            "createdAt": "2026-12-20T12:00:00Z",
            "updatedAt": "2026-12-20T12:00:00Z",
            "shippingAddress": {
                "countryCodeV2": "CA",
                "city": "Montreal",
                "address1": "1 Main",
                "latitude": 45.5,
                "longitude": -73.5,
            },
            "lineItems": {"nodes": []},
        },
    )
    assert shopify["customer_latitude"] == 45.5
    assert shopify["customer_longitude"] == -73.5

    invalid = CommerceSyncService._normalize_order(
        service,
        {
            "id": "gid://shopify/Order/2",
            "name": "#2",
            "shippingAddress": {"countryCodeV2": "CA", "latitude": 120, "longitude": -73.5},
            "lineItems": {"nodes": []},
        },
    )
    assert "customer_latitude" not in invalid

    woo = CommerceSyncService._normalize_woocommerce_order(
        service,
        {
            "id": 9,
            "number": "9",
            "billing": {"country": "CA", "city": "Laval"},
            "shipping": {"country": "CA", "city": "Laval", "latitude": "45.6", "longitude": "-73.7"},
            "line_items": [],
            "total": "10",
            "total_tax": "0",
            "discount_total": "0",
        },
    )
    assert woo["customer_latitude"] == 45.6
    country_only = CommerceSyncService._normalize_woocommerce_order(
        service,
        {
            "id": 10,
            "billing": {"country": "CA"},
            "shipping": {"country": "CA"},
            "line_items": [],
            "total": "10",
            "total_tax": "0",
            "discount_total": "0",
        },
    )
    assert "customer_latitude" not in country_only


def test_history_mode_excludes_fresh_orders_and_live_excludes_old_orders(tmp_path: Path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-modes.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)

    class _Source:
        source_id = "src-live"
        last_synchronized_at = now

    class _Retail:
        def __init__(self, _session):
            pass

        def context(self, _tenant):
            return {
                "state": "READY",
                "source_type": "connector",
                "source_id": "src-live",
                "selected_source_ids": ["src-live"],
                "sources": [_Source()],
            }

    monkeypatch.setattr(
        "backend.app.services.global_intelligence_service.RetailSourceService",
        _Retail,
    )
    with factory() as db:
        company = _company()
        db.add(company)
        db.flush()
        db.add_all([
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="fresh",
                normalized_data={
                    "order_id": "fresh",
                    "order_timestamp": now.isoformat(),
                    "customer_latitude": 45.5,
                    "customer_longitude": -73.5,
                    "fulfillment_status": "UNFULFILLED",
                },
            ),
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="old",
                normalized_data={
                    "order_id": "old",
                    "order_timestamp": (now - timedelta(days=3)).isoformat(),
                    "customer_latitude": 45.6,
                    "customer_longitude": -73.6,
                    "fulfillment_status": "FULFILLED",
                },
            ),
        ])
        db.commit()
        live = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            mode="live",
            layers=["orders"],
        )
        history = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            mode="history",
            layers=["orders"],
        )
    assert {marker["name"] for marker in live["markers"]} == {"fresh"}
    assert {marker["name"] for marker in history["markers"]} == {"old"}
    assert "source_state" in live


def test_ready_source_with_old_sync_is_marked_stale(tmp_path: Path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-stale.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    stale_at = datetime.now(timezone.utc) - timedelta(hours=2)

    class _Source:
        source_id = "src-1"
        last_synchronized_at = stale_at

    class _Retail:
        def __init__(self, _session):
            pass

        def context(self, _tenant):
            return {
                "state": "READY",
                "source_type": "connector",
                "source_id": "src-1",
                "selected_source_ids": ["src-1"],
                "sources": [_Source()],
            }

    monkeypatch.setattr(
        "backend.app.services.global_intelligence_service.RetailSourceService",
        _Retail,
    )
    with factory() as db:
        company = _company()
        db.add(company)
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            layers=["sites"],
        )
    assert payload["source_state"]["state"] == "READY"
    assert payload["source_state"]["freshness"] == "STALE"
    assert payload["source_state"]["last_synchronized_at"]

    with factory() as db:
        live = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            mode="live",
            layers=["sites"],
        )
    assert live["markers"] == []
    assert live["kpis"]["marker_count"] == 0


def test_overlays_use_stored_coordinates_and_amounts_only(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-overlays.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = _company()
        other = _company(name="Other", slug="other-ov", email="other-ov@example.test", billing_email="other-ov@example.test")
        db.add_all([company, other])
        db.flush()
        db.add_all([
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="ov-1",
                normalized_data={
                    "order_id": "ov-1",
                    "customer_country": "CA",
                    "customer_city": "Quebec",
                    "customer_latitude": 46.8139,
                    "customer_longitude": -71.2080,
                    "total_amount": "42.50",
                    "fulfillment_status": "FULFILLED",
                },
            ),
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="ov-2",
                normalized_data={
                    "order_id": "ov-2",
                    "customer_country": "CA",
                    "customer_city": "Quebec",
                    "customer_latitude": 46.8139,
                    "customer_longitude": -71.2080,
                    "fulfillment_status": "FULFILLED",
                },
            ),
            NormalizedCommerceRecord(
                company_id=company.id,
                provider="shopify",
                entity_type="order",
                source_record_id="ov-missing",
                normalized_data={"order_id": "ov-missing", "total_amount": "9.00"},
            ),
            NormalizedCommerceRecord(
                company_id=other.id,
                provider="shopify",
                entity_type="order",
                source_record_id="foreign-ov",
                normalized_data={
                    "order_id": "foreign-ov",
                    "customer_latitude": 48.8566,
                    "customer_longitude": 2.3522,
                    "total_amount": "99.00",
                },
            ),
        ])
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            layers=["sites", "orders"],
        )

    overlays = payload["overlays"]
    assert {item["name"] for item in overlays["sales"]} == {"ov-1", "ov-2"}
    assert {item["name"] for item in overlays["revenue"]} == {"ov-1"}
    assert all(item["precision"] == "stored_provider_coordinates" for item in overlays["sales"])
    assert {item["amount"] for item in overlays["revenue"]} == {"42.50"}
    zone_names = {item["name"] for item in overlays["zones"]}
    assert "Montreal" in zone_names or "Montréal" in zone_names or any(
        item["city"] in {None, "Montreal"} and item["country"] == "CA" for item in overlays["zones"]
    )
    assert "Quebec" in zone_names
    assert all(item["precision"] == "stored_coordinate_centroid" for item in overlays["zones"])
    assert "foreign-ov" not in {item["name"] for item in overlays["sales"]}
    assert "ov-missing" not in {item["name"] for item in overlays["sales"]}
