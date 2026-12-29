"""Phase 4 P0 backend tests: verified geo resolver, single-dataset Global Intelligence,
zero 200-cluster cap, P0 company geolocation endpoints, and universal connector credentials.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import Base, Company, CompanyLegalProfile, User
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.base import DatasetStatus, UserRole
from backend.app.models.dataset import Dataset
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService
from backend.app.services.geo_resolver import (
    UNKNOWN_LOCATION_LABEL,
    resolve_coordinates,
    resolve_place,
    season_for_date_and_lat,
)
from backend.app.services.global_intelligence_service import GlobalIntelligenceService
from backend.main import create_application
from shared.ai_engine.contracts import TenantContext
from tests.backend.test_auth import RecordingNotifier, registration_payload, verify_and_login
from tests.subscription_helpers import activate_subscription_by_id


@pytest.fixture
def gi_p0_env(tmp_path: Path) -> Generator[tuple[TestClient, RecordingNotifier, sessionmaker], None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gi_p0.db'}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    notifier = RecordingNotifier()
    app = create_application()

    def override_db() -> Generator[Session, None, None]:
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_account_notifier] = lambda: notifier
    with TestClient(app) as client:
        yield client, notifier, testing_session


def _register_owner(
    client: TestClient,
    notifier: RecordingNotifier,
    session_factory: sessionmaker,
    email: str,
    company_name: str,
) -> tuple[dict[str, str], Company, User]:
    res = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email=email, company_name=company_name),
    )
    assert res.status_code == 201, res.text
    tokens = verify_and_login(client, notifier, email)
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        company = db.get(Company, user.company_id)
        assert company is not None
        company.city = None
        company.latitude = None
        company.longitude = None
        company.country = "CA"
        company.timezone = "America/Toronto"
        activate_subscription_by_id(db, user.company_id)
        db.commit()
        db.refresh(company)
        db.refresh(user)
    return {"Authorization": f"Bearer {tokens['access_token']}"}, company, user


def test_geo_resolver_jilin_and_six_continents():
    jilin = resolve_coordinates(43.8378, 126.5496)
    assert jilin is not None
    assert jilin.country == "Chine"
    assert jilin.country_code == "CN"
    assert jilin.city == "Jilin"
    assert jilin.timezone == "Asia/Shanghai"
    assert jilin.continent == "Asie"

    hubs = [
        (45.5017, -73.5673, "CA", "America/Toronto", "Amérique du Nord"),
        (-23.5505, -46.6333, "BR", "America/Sao_Paulo", "Amérique du Sud"),
        (48.8566, 2.3522, "FR", "Europe/Paris", "Europe"),
        (-26.2041, 28.0473, "ZA", "Africa/Johannesburg", "Afrique"),
        (35.6762, 139.6503, "JP", "Asia/Tokyo", "Asie"),
        (-33.8688, 151.2093, "AU", "Australia/Sydney", "Océanie"),
    ]
    for lat, lng, cc, tz, cont in hubs:
        res = resolve_coordinates(lat, lng)
        assert res is not None, f"failed for {lat},{lng}"
        assert res.country_code == cc
        assert res.timezone == tz
        assert res.continent == cont

    # Open ocean & null island must NOT invent a location
    assert resolve_coordinates(0.0, 0.0) is None
    assert resolve_coordinates(-40.0, -140.0) is None

    # Northern vs Southern hemisphere seasons
    dec = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    assert season_for_date_and_lat(dec, 45.5) == "Hiver"
    assert season_for_date_and_lat(dec, -33.8) == "Été"


def test_single_dataset_isolation_no_hq_fallback_and_no_200_cap(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-ds.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    with factory() as db:
        comp_a = Company(
            name="Produits Test CA",
            slug="produits-test-ca",
            email="a@test.ca",
            billing_email="a@test.ca",
            country="CA",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        comp_b = Company(
            name="Other Tenant",
            slug="other-tenant",
            email="b@test.ca",
            billing_email="b@test.ca",
            country="FR",
            timezone="Europe/Paris",
            industry="Retail",
            subscription_plan="professional",
        )
        db.add_all([comp_a, comp_b])
        db.flush()

        ds_delivery = Dataset(
            company_id=comp_a.id,
            name="delivery_jl.csv",
            type="csv",
            source="upload",
            rows_count=260,
            columns_count=5,
            status=DatasetStatus.READY,
        )
        ds_superstore = Dataset(
            company_id=comp_a.id,
            name="Superstore-utf8.csv",
            type="csv",
            source="upload",
            rows_count=4,
            columns_count=6,
            status=DatasetStatus.READY,
        )
        db.add_all([ds_delivery, ds_superstore])
        db.commit()

        # 250 distinct small coordinate offsets around Jilin (> old 200 cap!) + 10 unverifiable rows
        delivery_rows = [
            {
                "delivery_id": f"DLV-{i}",
                "accept_time": "2024-12-28 10:14:00",
                "lat": 43.80 + (i * 0.0005),
                "lng": 126.50 + (i * 0.0005),
                "status": "Delivered",
            }
            for i in range(250)
        ] + [
            {
                "delivery_id": f"DLV-UNK-{i}",
                "accept_time": "2024-12-28 11:00:00",
                "lat": None,
                "lng": None,
                "status": "Pending",
            }
            for i in range(10)
        ]
        superstore_rows = [
            {"Order ID": "CA-1001", "Order Date": "2024-01-10", "City": "New York City", "State": "New York", "Country": "United States", "Sales": 250.50},
            {"Order ID": "CA-1001", "Order Date": "2024-01-10", "City": "New York City", "State": "New York", "Country": "United States", "Sales": 100.00},
            {"Order ID": "CA-1002", "Order Date": "2024-02-12", "City": "Seattle", "State": "Washington", "Country": "United States", "Sales": 400.25},
            {"Order ID": "CA-1003", "Order Date": "2024-03-05", "City": "Los Angeles", "State": "California", "Country": "United States", "Sales": 99.25},
        ]

        class _StubIngestion:
            def __init__(self, _s):
                pass

            def get_cleaned_rows(self, _tenant, dataset_id):
                if dataset_id == ds_delivery.id:
                    return tuple(delivery_rows)
                if dataset_id == ds_superstore.id:
                    return tuple(superstore_rows)
                return ()

        with patch("backend.app.dependencies.datasets.build_company_dataset_ingestion_service", side_effect=_StubIngestion):
            svc = GlobalIntelligenceService(db)
            tenant_a = TenantContext(company_id=comp_a.id, user_id=uuid4())
            tenant_b = TenantContext(company_id=comp_b.id, user_id=uuid4())

            # 1. delivery_jl.csv selected EXCLUSIVELY
            snap_jl = svc.snapshot(tenant_a, mode="history", dataset_id=ds_delivery.id, page=1, page_size=20)
            assert snap_jl["selected_dataset"]["name"] == "delivery_jl.csv"
            assert snap_jl["selected_dataset"]["rows_count"] == 260
            assert snap_jl["selected_dataset"]["valid_coords_count"] == 250
            # ONE single clustered Jilin marker — NEVER Canada, NEVER duplicated!
            assert len(snap_jl["markers"]) == 1
            jilin_m = snap_jl["markers"][0]
            assert jilin_m["city"] == "Jilin"
            assert jilin_m["country"] == "Chine"
            assert jilin_m["timezone"] == "Asia/Shanghai"
            assert jilin_m["marker_count"] == 250

            # Unverifiable rows on page 14 must NOT inherit CA / America/Toronto!
            snap_unk = svc.snapshot(tenant_a, mode="history", dataset_id=ds_delivery.id, page=14, page_size=20)
            assert len(snap_unk["operations"]["items"]) == 0
            snap_last = svc.snapshot(tenant_a, mode="history", dataset_id=ds_delivery.id, page=13, page_size=20)
            unk_ops = [op for op in snap_last["operations"]["items"] if op["reference"].startswith("DLV-UNK-")]
            assert len(unk_ops) == 10
            assert unk_ops[0]["country"] == UNKNOWN_LOCATION_LABEL
            assert unk_ops[0]["timezone"] is None

            # 2. Superstore-utf8.csv selected EXCLUSIVELY (no mixing with delivery_jl!)
            snap_ss = svc.snapshot(tenant_a, mode="history", dataset_id=ds_superstore.id)
            assert snap_ss["selected_dataset"]["name"] == "Superstore-utf8.csv"
            assert snap_ss["selected_dataset"]["rows_count"] == 4
            assert snap_ss["selected_dataset"]["distinct_orders"] == 3
            assert snap_ss["selected_dataset"]["total_revenue"] == 850.0
            assert snap_ss["selected_dataset"]["currency"] is None
            assert not snap_ss["selected_dataset"]["currency_confirmed"]
            assert all(m["currency"] is None for m in snap_ss["markers"])
            assert all(op["currency"] is None for op in snap_ss["operations"]["items"])

            # Same content under a neutral filename, distinct currencies cannot be added.
            ds_superstore.name = "export-2026.csv"
            db.commit()
            for index, row in enumerate(superstore_rows):
                row["Currency"] = "EUR" if index < 2 else "CAD"
            from backend.app.core.cache import tenant_cache
            tenant_cache.invalidate_tenant(comp_a.id)
            mixed = svc.snapshot(tenant_a, mode="history", dataset_id=ds_superstore.id)
            assert mixed["selected_dataset"]["dataset_kind"] == "commerce"
            assert mixed["selected_dataset"]["mixed_currencies"] is True
            assert mixed["selected_dataset"]["total_revenue"] is None
            assert {op["currency"] for op in mixed["operations"]["items"]} == {"EUR", "CAD"}
            cities_ss = {m["city"] for m in snap_ss["markers"]}
            assert cities_ss == {"New York City", "Seattle", "Los Angeles"}
            assert "Jilin" not in cities_ss

            # An approved semantic mapping works for arbitrary customer column names.
            from backend.app.models import Mapping
            ds_superstore.mapping = Mapping(mapping_json={"accepted": {"ticket": "order_id", "total confirmé": "total_amount", "monnaie": "currency", "fiche": "customer_id"}}, confidence=1.0, approved=True)
            superstore_rows[:] = [
                {"ticket": "A", "total confirmé": 5.25, "monnaie": "CAD", "fiche": "C1", "City": "Seattle", "State": "Washington", "Country": "United States"},
                {"ticket": "A", "total confirmé": 4.75, "monnaie": "CAD", "fiche": "C1", "City": "Seattle", "State": "Washington", "Country": "United States"},
                {"ticket": "B", "total confirmé": 2, "monnaie": "CAD", "fiche": "C2", "City": "Unverified locality 42", "Country": "Unknown"},
            ]
            db.commit()
            tenant_cache.invalidate_tenant(comp_a.id)
            mapped = svc.snapshot(tenant_a, mode="history", dataset_id=ds_superstore.id)
            assert mapped["selected_dataset"]["distinct_orders"] == 2
            assert mapped["selected_dataset"]["distinct_customers"] == 2
            assert mapped["selected_dataset"]["total_revenue"] == 12.0
            assert mapped["selected_dataset"]["currency"] == "CAD"
            assert mapped["selected_dataset"]["distinct_source_localities"] == 2

            ds_superstore.mapping.approved = False
            ds_superstore.status = DatasetStatus.MAPPING_REQUIRED
            db.commit()
            tenant_cache.invalidate_tenant(comp_a.id)
            pending = svc.snapshot(tenant_a, mode="history", dataset_id=ds_superstore.id)
            assert pending["selected_dataset"] is None
            assert pending["markers"] == []

            # 3. Tenant B isolation
            snap_b = svc.snapshot(tenant_b, mode="history", dataset_id=ds_delivery.id)
            assert snap_b["markers"] == []
            assert snap_b["available_datasets"] == []


def test_live_mode_excludes_historical_imports(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-live.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    with factory() as db:
        comp = Company(
            name="Live Co",
            slug="live-co",
            email="live@test.ca",
            billing_email="live@test.ca",
            country="CA",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        db.add(comp)
        db.flush()
        now = datetime.now(timezone.utc)
        db.add_all([
            LiveBusinessEvent(
                seq_id=1,
                company_id=comp.id,
                event_type="SaleCreated",
                source_mode="file_import",
                idempotency_key="hist-1",
                occurred_at=now,
                amount=100.0,
                currency="CAD",
                status="validated",
                provenance="historical_import",
                payload_json={"city": "Jilin", "latitude": 43.84, "longitude": 126.55},
            ),
            LiveBusinessEvent(
                seq_id=2,
                company_id=comp.id,
                event_type="PaymentReceived",
                source_mode="webhook_api",
                idempotency_key="live-1",
                occurred_at=now,
                amount=250.0,
                currency="JPY",
                status="validated",
                provenance="shopify_webhook",
                payload_json={"city": "Tokyo", "latitude": 35.6762, "longitude": 139.6503},
            ),
            LiveBusinessEvent(
                seq_id=3,
                company_id=comp.id,
                event_type="PaymentReceived",
                source_mode="webhook_api",
                idempotency_key="live-unconfirmed-currency",
                occurred_at=now,
                amount=10.0,
                currency="XXX",
                status="validated",
                provenance="shopify_webhook",
                payload_json={"city": "Tokyo", "latitude": 35.6762, "longitude": 139.6503},
            ),
        ])
        db.commit()

        snap = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=comp.id, user_id=uuid4()),
            mode="live",
            period="today",
        )
        assert len(snap["markers"]) == 1
        assert snap["markers"][0]["city"] == "Tokyo"
        assert snap["markers"][0]["country"] == "Japon"
        assert snap["markers"][0]["timezone"] == "Asia/Tokyo"
        assert {op["currency"] for op in snap["operations"]["items"]} == {"JPY", None}
        assert all(op["source_name"] != "historical_import" for op in snap["operations"]["items"])


def test_company_location_verify_save_sync_and_rbac(gi_p0_env):
    client, notifier, session_factory = gi_p0_env
    headers_a, company_a, _user_a = _register_owner(
        client, notifier, session_factory, "loc-a@example.com", "Loc Tenant A"
    )
    with session_factory() as db:
        db.add(
            CompanyLegalProfile(
                company_id=company_a.id,
                legal_name="Loc Tenant A Inc.",
                country="Canada",
                province_state="Québec",
                registered_address_street="1 Rue Ancienne",
                registered_address_city="OldCity",
                registered_address_state_province="Québec",
                registered_address_postal_code="H1A 1A1",
                registered_address_country="Canada",
                phone="+1 514-555-0100",
                general_email="loc-a@example.com",
                billing_email="loc-a@example.com",
                industry="Retail",
                authorized_representative_first_name="Alex",
                authorized_representative_last_name="Owner",
                authorized_representative_email="loc-a@example.com",
                authorized_representative_title="President",
                authorized_representative_capacity="President",
                authorized_representative_authority_confirmed=True,
            )
        )
        db.commit()

    # 1. Initial GET shows pending / saved without coordinates
    get_res = client.get("/api/v1/global-intelligence/company-location", headers=headers_a)
    assert get_res.status_code == 200
    assert get_res.json()["latitude"] is None
    assert get_res.json()["geolocation_status"] != "geocoded"

    # 2. Verify invalid location -> honest failed status (never green geocoded!)
    bad = client.post(
        "/api/v1/global-intelligence/company-location/verify",
        headers=headers_a,
        json={"city": "XyzzyNoSuchTown999", "country": "Atlantis"},
    )
    assert bad.status_code == 200
    assert bad.json()["geolocation_status"] == "failed"
    assert bad.json()["latitude"] is None

    # 3. Verify valid Montréal location -> geocoded + America/Toronto
    good = client.post(
        "/api/v1/global-intelligence/company-location/verify",
        headers=headers_a,
        json={
            "company_name": "Loc Tenant A Global",
            "street": "1000 Rue de la Gauchetière",
            "city": "Montréal",
            "province_state": "Québec",
            "postal_code": "H3B 4W5",
            "country": "Canada",
        },
    )
    assert good.status_code == 200
    assert good.json()["geolocation_status"] == "geocoded"
    assert good.json()["timezone"] == "America/Toronto"
    assert abs(good.json()["latitude"] - 45.5017) < 0.2

    # 4. PUT persists to Company + CompanyLegalProfile + AuditLogEntry
    saved = client.put(
        "/api/v1/global-intelligence/company-location",
        headers=headers_a,
        json={
            "company_name": "Loc Tenant A Global",
            "street": "1000 Rue de la Gauchetière",
            "city": "Montréal",
            "province_state": "Québec",
            "postal_code": "H3B 4W5",
            "country": "Canada",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["geolocation_status"] == "geocoded"
    assert body["platform_globe_visible"] is True
    assert body["timezone"] == "America/Toronto"

    with session_factory() as db:
        comp_after = db.get(Company, company_a.id)
        legal_after = db.scalar(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company_a.id))
        assert comp_after is not None and comp_after.latitude is not None
        assert comp_after.name == "Loc Tenant A Global"
        assert legal_after is not None and legal_after.registered_address_city == "Montréal"
        audits = list(
            db.scalars(
                select(AuditLogEntry).where(
                    AuditLogEntry.company_id == company_a.id,
                    AuditLogEntry.action == "company_location.updated",
                )
            ).all()
        )
        assert len(audits) == 1

    # 5. Non-owner/non-admin viewer gets 403 on PUT
    from backend.app.core.security import create_access_token
    from backend.app.models.auth_session import AuthSession
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    with session_factory() as db:
        viewer = User(
            company_id=company_a.id,
            email="viewer-loc@example.com",
            password_hash="not-used",
            first_name="View",
            last_name="Only",
            role=UserRole.VIEWER,
            is_active=True,
        )
        db.add(viewer)
        db.flush()
        sess = AuthSession(
            user_id=viewer.id,
            token_hash="a" * 64,
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        db.add(sess)
        db.commit()
        viewer_token, _exp = create_access_token(viewer.id, company_a.id, sess.id)
    denied = client.put(
        "/api/v1/global-intelligence/company-location",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"city": "Paris", "country": "France"},
    )
    assert denied.status_code == 403


def test_city_geocoding_service_fallback_raises_on_unknown():
    settings = get_settings().model_copy(update={"city_geocoding_enabled": False})
    svc = CityGeocodingService(settings)
    coords = svc.geocode("Montréal", "Canada", region="Québec")
    assert coords.timezone == "America/Toronto"
    assert abs(coords.latitude - 45.5017) < 0.1
    with pytest.raises(CityGeocodingError):
        svc.geocode("NoSuchPlaceXYZ", "NowhereLand")
    assert resolve_place("Paris", country="JP") is None
    # State disambiguation: Henderson, Kentucky must NEVER match Henderson, Nevada!
    henderson_ky = resolve_place("Henderson", "Kentucky", "United States")
    assert henderson_ky is not None
    assert henderson_ky.region == "Kentucky"
    assert henderson_ky.timezone == "America/New_York"
