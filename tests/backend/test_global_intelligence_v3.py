"""Transversal Global Data snapshot: stored coordinates only, tenant scoped."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Company
from backend.app.models.crm import CRMAddress, CRMAppointment, CRMClient, CRMLead
from backend.app.services.global_intelligence_service import GlobalIntelligenceService
from shared.ai_engine.contracts import TenantContext

def _company(name: str, slug: str, **kwargs) -> Company:
    defaults = dict(
        name=name,
        slug=slug,
        email=f"{slug}@example.test",
        billing_email=f"{slug}@example.test",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    defaults.update(kwargs)
    return Company(**defaults)


def test_snapshot_plots_only_stored_company_site_without_crm(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-v3.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = _company("Tenant A", "tenant-a", city="Montreal", latitude=45.5017, longitude=-73.5673)
        db.add(company)
        db.flush()
        client = CRMClient(
            company_id=company.id,
            first_name="Visible",
            last_name="Client",
            email="visible@example.test",
            is_synthetic=False,
        )
        db.add(client)
        db.flush()
        db.add(CRMAddress(
            company_id=company.id,
            client_id=client.id,
            street="1 Main",
            city="Toronto",
            postal_code="M1M 1M1",
            country="Canada",
            latitude=43.6532,
            longitude=-79.3832,
        ))
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company.id, user_id=uuid4()),
            crm_allowed=False,
        )

    assert payload["scope"] == "tenant_authorized_geography"
    assert payload["kpis"]["site_count"] == 1
    assert payload["kpis"]["client_count"] == 0
    assert payload["unavailable_layers"]["clients"] == "crm_module_or_permission_required"
    assert all(marker["layer"] == "sites" for marker in payload["markers"])
    assert "43.6532" not in str(payload)


def test_snapshot_never_invents_coordinates_or_cross_tenant_rows(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-iso.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company_a = _company("Tenant A", "tenant-a", city="Quebec")
        company_b = _company("Tenant B", "tenant-b", city="Paris", country="FR", latitude=48.8566, longitude=2.3522)
        db.add_all([company_a, company_b])
        db.flush()
        foreign = CRMClient(
            company_id=company_b.id,
            first_name="Foreign",
            last_name="Client",
            email="foreign@example.test",
            is_synthetic=False,
        )
        local = CRMClient(
            company_id=company_a.id,
            first_name="Local",
            last_name="Client",
            email="local@example.test",
            is_synthetic=False,
        )
        synthetic = CRMClient(
            company_id=company_a.id,
            first_name="Synthetic",
            last_name="Client",
            email="synthetic@example.test",
            is_synthetic=True,
        )
        db.add_all([foreign, local, synthetic])
        db.flush()
        db.add_all([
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
            CRMAddress(
                company_id=company_a.id,
                client_id=local.id,
                street="1 Rue",
                city="Quebec",
                postal_code="G1R 1R1",
                country="Canada",
                latitude=None,
                longitude=None,
            ),
            CRMAddress(
                company_id=company_a.id,
                client_id=synthetic.id,
                street="2 Rue",
                city="Quebec",
                postal_code="G1R 1R2",
                country="Canada",
                latitude=46.8139,
                longitude=-71.208,
            ),
        ])
        db.commit()
        payload = GlobalIntelligenceService(db).snapshot(
            TenantContext(company_id=company_a.id, user_id=uuid4()),
            crm_allowed=True,
        )

    assert payload["markers"] == []
    assert payload["view"]["scale"] == "world"
    assert "48.8566" not in str(payload)
    assert "46.8139" not in str(payload)


def test_crm_layers_use_stored_addresses_and_live_history_filters(tmp_path: Path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'gi-crm.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory() as db:
        company = _company("Tenant A", "tenant-a", city="Montreal", latitude=45.5017, longitude=-73.5673)
        db.add(company)
        db.flush()
        client = CRMClient(
            company_id=company.id,
            first_name="Ada",
            last_name="Client",
            email="ada@example.test",
            is_synthetic=False,
        )
        db.add(client)
        db.flush()
        db.add(CRMAddress(
            company_id=company.id,
            client_id=client.id,
            street="10 Peel",
            city="Montreal",
            postal_code="H3A 1A1",
            country="Canada",
            latitude=45.5048,
            longitude=-73.5745,
        ))
        db.add(CRMLead(
            company_id=company.id,
            first_name="Lee",
            last_name="Prospect",
            email="lee@example.test",
            extra_data={"latitude": 45.51, "longitude": -73.58, "city": "Montreal", "country": "Canada"},
        ))
        db.add(CRMAppointment(
            company_id=company.id,
            client_id=client.id,
            title="Past visit",
            start_time=now - timedelta(days=3),
            end_time=now - timedelta(days=3, hours=-1),
        ))
        db.add(CRMAppointment(
            company_id=company.id,
            client_id=client.id,
            title="Soon visit",
            start_time=now + timedelta(hours=2),
            end_time=now + timedelta(hours=3),
        ))
        db.commit()
        service = GlobalIntelligenceService(db)
        tenant = TenantContext(company_id=company.id, user_id=uuid4())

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
        live = service.snapshot(tenant, mode="live", crm_allowed=True)
        history = service.snapshot(tenant, mode="history", crm_allowed=True)

    live_layers = {marker["layer"] for marker in live["markers"]}
    history_names = {marker["name"] for marker in history["markers"] if marker["layer"] == "appointments"}
    live_names = {marker["name"] for marker in live["markers"] if marker["layer"] == "appointments"}
    assert {"sites", "clients", "prospects", "appointments"} <= live_layers
    assert "Soon visit" in live_names
    assert "Past visit" not in live_names
    assert "Past visit" in history_names
    assert "Soon visit" not in history_names
    assert live["view"]["scale"] in {"address", "city", "metro"}
