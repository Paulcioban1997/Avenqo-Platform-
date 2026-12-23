from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Company
from backend.app.models.crm import CRMAddress, CRMClient
from backend.app.routers.crm import list_global_intelligence_markers, stored_company_site_marker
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
            latitude=45.5017,
            longitude=-73.5673,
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
            city="Paris",
            latitude=48.8566,
            longitude=2.3522,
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
        db.commit()

        result = list_global_intelligence_markers(
            tenant=TenantContext(company_id=company_a.id, user_id=uuid4()),
            db=db,
        )

    assert result["scope"] == "tenant_company_sites"
    assert result["workspace"]["industry"] == company_a.industry
    assert result["workspace"]["timezone"] == "America/Toronto"
    assert len(result["markers"]) == 1
    marker = result["markers"][0]
    assert marker["id"] == str(company_a.id)
    assert marker["name"] == "Tenant A"
    assert marker["city"] == "Montreal"
    assert marker["country"] == "CA"
    assert marker["timezone"] == "America/Toronto"
    assert marker["latitude"] == 45.5017
    assert marker["longitude"] == -73.5673
    assert marker["name"] != "Visible Client"
    assert str(company_b.id) not in {item["id"] for item in result["markers"]}
    assert "email" not in marker
    assert "phone" not in marker
    assert "total_revenue" not in marker
    assert "client_id" not in marker


def test_company_without_stored_location_gets_no_marker(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'unlocated-company.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    with factory() as db:
        unlocated = Company(
            name="No Coordinates",
            slug="no-coordinates",
            email="none@example.test",
            billing_email="none@example.test",
            country="CA",
            city="Quebec",
            timezone="America/Toronto",
            industry="Services",
            subscription_plan="base",
        )
        partial = Company(
            name="Latitude Only",
            slug="latitude-only",
            email="partial@example.test",
            billing_email="partial@example.test",
            country="CA",
            city="Ottawa",
            latitude=45.4215,
            timezone="America/Toronto",
            industry="Services",
            subscription_plan="base",
        )
        db.add_all([unlocated, partial])
        db.flush()
        client = CRMClient(
            company_id=unlocated.id,
            first_name="Stored",
            last_name="Client",
            email="client@example.test",
            is_synthetic=False,
        )
        db.add(client)
        db.flush()
        db.add(CRMAddress(
            company_id=unlocated.id,
            client_id=client.id,
            street="1 Rue",
            city="Quebec",
            postal_code="G1R 1R1",
            country="Canada",
            latitude=46.8139,
            longitude=-71.208,
        ))
        db.commit()

        assert stored_company_site_marker(unlocated) is None
        assert stored_company_site_marker(partial) is None
        result = list_global_intelligence_markers(
            tenant=TenantContext(company_id=unlocated.id, user_id=uuid4()),
            db=db,
        )

    assert result["markers"] == []
    assert result["workspace"]["city"] == "Quebec"
    assert "46.8139" not in str(result)
