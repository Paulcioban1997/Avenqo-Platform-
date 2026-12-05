from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Company
from backend.app.models.crm import CRMAddress, CRMClient
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.routers.crm import list_global_intelligence_markers
from shared.ai_engine.contracts import TenantContext


def test_business_global_markers_are_tenant_scoped_real_and_geocoded_only(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'global-intelligence.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    with factory() as db:
        company_a = Company(
            name="Tenant A",
            slug="tenant-a",
            email="tenant-a@example.test",
            billing_email="tenant-a@example.test",
            country="CA",
            city="Montreal",
            latitude=45.5019,
            longitude=-73.5674,
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="base",
        )
        company_b = Company(
            name="Tenant B",
            slug="tenant-b",
            email="tenant-b@example.test",
            billing_email="tenant-b@example.test",
            country="FR",
            timezone="Europe/Paris",
            industry="Services",
            subscription_plan="professional",
        )
        db.add_all([company_a, company_b])
        db.flush()

        visible = CRMClient(
            company_id=company_a.id,
            first_name="Visible",
            last_name="Client",
            email="visible@example.test",
            is_synthetic=False,
        )
        synthetic = CRMClient(
            company_id=company_a.id,
            first_name="Synthetic",
            last_name="Client",
            email="synthetic@example.test",
            is_synthetic=True,
        )
        foreign = CRMClient(
            company_id=company_b.id,
            first_name="Foreign",
            last_name="Client",
            email="foreign@example.test",
            is_synthetic=False,
        )
        db.add_all([visible, synthetic, foreign])
        db.flush()
        db.add_all([
            CRMAddress(
                company_id=company_a.id,
                client_id=visible.id,
                street="1 Main",
                city="Toronto",
                postal_code="M1M 1M1",
                country="Canada",
                latitude=43.6532,
                longitude=-79.3832,
            ),
            CRMAddress(
                company_id=company_a.id,
                client_id=synthetic.id,
                street="2 Main",
                city="Toronto",
                postal_code="M1M 1M2",
                country="Canada",
                latitude=43.65,
                longitude=-79.38,
            ),
            CRMAddress(
                company_id=company_b.id,
                client_id=foreign.id,
                street="3 Rue",
                city="Paris",
                postal_code="75001",
                country="France",
                latitude=48.8566,
                longitude=2.3522,
            ),
        ])
        db.add_all([
            LiveBusinessEvent(
                seq_id=1,
                company_id=company_a.id,
                event_type="DeliveryCompleted",
                sector_code="transport_logistics",
                source_mode="direct_entry",
                idempotency_key="tenant-a-verified",
                occurred_at=datetime.now(timezone.utc),
                product_or_service="Livraison Montréal",
                provenance="authenticated_direct_entry",
                payload_json={
                    "_avenqo_geo": {
                        "origin": {
                            "city": "Montreal",
                            "country": "Canada",
                            "latitude": 45.5019,
                            "longitude": -73.5674,
                            "verified": True,
                            "provenance": "customer_entry",
                            "precision": "city",
                        },
                        "destination": None,
                    },
                },
            ),
            LiveBusinessEvent(
                seq_id=2,
                company_id=company_a.id,
                event_type="SaleCreated",
                sector_code="retail",
                source_mode="direct_entry",
                idempotency_key="tenant-a-no-geo",
                occurred_at=datetime.now(timezone.utc),
                product_or_service="Vente sans coordonnées",
                provenance="authenticated_direct_entry",
            ),
            LiveBusinessEvent(
                seq_id=1,
                company_id=company_b.id,
                event_type="DeliveryCompleted",
                sector_code="transport_logistics",
                source_mode="direct_entry",
                idempotency_key="tenant-b-verified",
                occurred_at=datetime.now(timezone.utc),
                provenance="authenticated_direct_entry",
                payload_json={
                    "_avenqo_geo": {
                        "origin": {
                            "city": "Paris",
                            "country": "France",
                            "latitude": 48.8566,
                            "longitude": 2.3522,
                            "verified": True,
                            "provenance": "customer_entry",
                            "precision": "city",
                        },
                    },
                },
            ),
        ])
        db.commit()

        result = list_global_intelligence_markers(
            tenant=TenantContext(company_id=company_a.id, user_id=uuid4()),
            db=db,
        )

    assert result["scope"] == "tenant_business_only"
    assert result["workspace"] == {
        "industry": company_a.industry,
        "timezone": company_a.timezone,
        "city": company_a.city,
        "country": company_a.country,
        "latitude": company_a.latitude,
        "longitude": company_a.longitude,
    }
    assert len(result["markers"]) == 2
    crm_marker = next(marker for marker in result["markers"] if marker["kind"] == "crm_client")
    event_marker = next(marker for marker in result["markers"] if marker["kind"] == "live_event")
    assert crm_marker["client_id"] == str(visible.id)
    assert crm_marker["city"] == "Toronto"
    assert event_marker["name"] == "Livraison Montréal"
    assert event_marker["city"] == "Montreal"
    assert event_marker["provenance"] == "customer_entry"
    assert event_marker["precision"] == "city"
    assert "email" not in crm_marker
    assert "phone" not in crm_marker
