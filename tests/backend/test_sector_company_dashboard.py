"""A non-retail company dashboard must not surface retail sales, orders, or products."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import (
    Base,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    CRMAppointment,
    CRMClient,
    LiveBusinessEvent,
    Module,
)
from backend.app.services.company_sector_dashboard import (
    RETAIL_DASHBOARD_KEYS,
    apply_company_sector_dashboard,
)
from shared.ai_engine.contracts import TenantContext


def _company(session, name: str, industry: str) -> Company:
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
    session.commit()
    return company


def _retail_payload() -> dict:
    return {
        "kpis": [
            {"key": "revenue", "available": True, "value": 150, "previous_value": 0, "absolute_change": 150, "change_percent": None, "state": "AVAILABLE"},
            {"key": "orders", "available": True, "value": 2, "previous_value": 0, "absolute_change": 2, "change_percent": None, "state": "AVAILABLE"},
            {"key": "customers", "available": True, "value": 2, "previous_value": None, "absolute_change": None, "change_percent": None, "state": "AVAILABLE"},
            {"key": "average_order_value", "available": True, "value": 75, "previous_value": None, "absolute_change": None, "change_percent": None, "state": "AVAILABLE"},
        ],
        "visible_kpis": [
            {"key": "revenue", "label_fr": "Chiffre d'affaires", "label_en": "Revenue", "value": 150, "calculable": True, "visible": True},
            {"key": "orders", "label_fr": "Commandes", "label_en": "Orders", "value": 2, "calculable": True, "visible": True},
            {"key": "top_profitable_products", "label_fr": "Produits rentables", "label_en": "Profitable Products", "value": 4, "calculable": True, "visible": True},
        ],
        "kpi_library": [
            {"key": "sales_forecast", "label_fr": "Prévisions de ventes", "label_en": "Sales Forecast", "value": None},
        ],
        "trend": {"points": [{"period": "2026-08", "revenue": 150.0, "orders": 2}]},
        "category_split": {"available": True, "items": [{"label": "Soins", "revenue": 150, "orders": 2, "share": 100}]},
        "regional_split": {"available": True, "items": [{"label": "QC", "revenue": 150, "orders": 2, "share": 100}]},
        "conversion": {"available": True, "type": "sessions", "value": 3.0},
        "priorities": [
            {"id": "p1", "type": "revenue_decline", "title": "Baisse des ventes"},
            {"id": "p2", "type": "lead_follow_up", "title": "Relancer un prospect"},
        ],
    }


def _labels(dashboard: dict) -> str:
    return " ".join(
        f"{card.get('label_fr', '')} {card.get('label_en', '')}"
        for card in dashboard["visible_kpis"]
    ).lower()


def test_clinic_salon_and_transport_keep_only_supplied_sector_kpis(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'sector-dashboard.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        clinic = _company(session, "Clinique Nord", "Clinique")
        salon = _company(session, "Salon Lumiere", "Salon de coiffure")
        transport = _company(session, "Transport Laurentides", "Transport routier")
        other_transport = _company(session, "Transport Estrie", "Transport")
        retail = _company(session, "Boutique Centre", "Retail")

        crm = Module(name="CRM", code="crm", version="1.0.0", is_active=True)
        session.add(crm)
        session.flush()
        session.add(CompanyModule(
            company_id=clinic.id,
            module_id=crm.id,
            activated_at=datetime.now(timezone.utc),
            status=CompanyModuleStatus.ACTIVE,
        ))
        patient = CRMClient(
            company_id=clinic.id,
            first_name="Nora",
            last_name="Patient",
            email=f"{uuid4().hex}@example.com",
        )
        other_patient = CRMClient(
            company_id=transport.id,
            first_name="Eve",
            last_name="Client",
            email=f"{uuid4().hex}@example.com",
        )
        session.add_all([patient, other_patient])
        session.flush()
        start = datetime(2026, 8, 12, 15, tzinfo=timezone.utc)
        session.add_all([
            CRMAppointment(
                company_id=clinic.id,
                client_id=patient.id,
                title="Consultation",
                start_time=start,
                end_time=start + timedelta(hours=1),
                duration_minutes=60,
                status="confirmed",
            ),
            CRMAppointment(
                company_id=transport.id,
                client_id=other_patient.id,
                title="Other tenant visit",
                start_time=start,
                end_time=start + timedelta(hours=1),
                duration_minutes=60,
                status="confirmed",
            ),
        ])
        now = datetime.now(timezone.utc)
        session.add_all([
            LiveBusinessEvent(
                company_id=transport.id,
                seq_id=1,
                event_type="DeliveryCompleted",
                sector_code="transport_logistics",
                idempotency_key="delivery-transport",
                occurred_at=now,
                amount=40,
                currency="CAD",
                status="validated",
            ),
            LiveBusinessEvent(
                company_id=other_transport.id,
                seq_id=1,
                event_type="DeliveryCompleted",
                sector_code="transport_logistics",
                idempotency_key="delivery-other",
                occurred_at=now,
                amount=80,
                currency="CAD",
                status="validated",
            ),
        ])
        session.commit()

        clinic_dash = apply_company_sector_dashboard(_retail_payload(), session, TenantContext(company_id=clinic.id))
        salon_dash = apply_company_sector_dashboard(_retail_payload(), session, TenantContext(company_id=salon.id))
        transport_dash = apply_company_sector_dashboard(_retail_payload(), session, TenantContext(company_id=transport.id))
        retail_dash = apply_company_sector_dashboard(_retail_payload(), session, TenantContext(company_id=retail.id))

    for dashboard, code in (
        (clinic_dash, "healthcare_services"),
        (salon_dash, "hair_barbershop"),
        (transport_dash, "transport_logistics"),
    ):
        assert dashboard["sector"]["sector_code"] == code
        assert dashboard["sector"]["retail_metrics"] is False
        assert {card["key"] for card in dashboard["visible_kpis"]}.isdisjoint(RETAIL_DASHBOARD_KEYS)
        assert dashboard["trend"]["points"] == []
        assert dashboard["category_split"]["items"] == []
        assert dashboard["regional_split"]["items"] == []
        assert all(not item["available"] for item in dashboard["kpis"] if item["key"] in RETAIL_DASHBOARD_KEYS)
        labels = _labels(dashboard)
        assert "commande" not in labels
        assert "produit" not in labels
        assert "vente" not in labels
        assert all(item["type"] != "revenue_decline" for item in dashboard["priorities"])

    clinic_cards = {card["key"]: card for card in clinic_dash["visible_kpis"]}
    assert clinic_dash["sector"]["enabled_modules"] == ["crm"]
    assert clinic_cards["appointments_booked"]["value"] == 1
    assert clinic_dash["priorities"] == [{"id": "p2", "type": "lead_follow_up", "title": "Relancer un prospect"}]

    transport_cards = {card["key"]: card for card in transport_dash["visible_kpis"]}
    assert transport_cards["deliveries_completed"]["value"] == 1
    assert "appointments_booked" not in transport_cards

    assert salon_dash["visible_kpis"] == []

    retail_kpis = {item["key"]: item for item in retail_dash["kpis"]}
    assert retail_dash["sector"]["retail_metrics"] is True
    assert retail_dash["sector"]["sector_code"] == "retail"
    assert retail_kpis["revenue"]["available"] is True
    assert retail_kpis["revenue"]["value"] == 150
    assert retail_kpis["orders"]["value"] == 2
    assert retail_dash["trend"]["points"][0]["orders"] == 2
    assert retail_dash["category_split"]["available"] is True
