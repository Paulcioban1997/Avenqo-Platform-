from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Company
from backend.app.models.crm import CRMAddress, CRMClient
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
        db.commit()

        result = list_global_intelligence_markers(
            tenant=TenantContext(company_id=company_a.id, user_id=uuid4()),
            db=db,
        )

    assert result["scope"] == "tenant_crm_only"
    assert result["workspace"] == {"industry": company_a.industry}
    assert len(result["markers"]) == 1
    assert result["markers"][0]["client_id"] == str(visible.id)
    assert result["markers"][0]["city"] == "Toronto"
    assert "email" not in result["markers"][0]
    assert "phone" not in result["markers"][0]
