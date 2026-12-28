"""Avenqo CRM AI Production Test Suite.

Couvre:
- Isolation multi-tenant stricte (Company A vs Company B)
- Recherche globale multi-entités et tolérance aux accents
- CRUD Clients et Fiche 360
- CRUD Rendez-vous et Détection de conflits / chevauchements
- Moteur de disponibilités (Availability Engine)
- Exécution et contrôle d'accès des outils IA Copilot
- Providers de calendrier
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.ai.tools.contracts import ToolExecutionContext
from backend.app.ai.tools.business.crm_tools import (
    SearchClientsTool,
    SearchClientsArgs,
    SearchAppointmentsTool,
    SearchAppointmentsArgs,
    GetClientTool,
    GetClientArgs,
    CheckAvailabilityTool,
    CheckAvailabilityArgs,
    CreateAppointmentTool,
    CreateAppointmentArgs,
    GetCRMMetricsTool,
    CRMGenericArgs,
    UpdateAppointmentTool,
    UpdateAppointmentArgs,
    CancelAppointmentTool,
    CancelAppointmentArgs,
)
from backend.app.models.base import Base
from backend.app.models.company import Company
from backend.app.models.crm import (
    CRMCalendarConnection,
    CRMCustomFieldDefinition,
    CRMCommunication,
    CRMClient,
    CRMService,
    CRMEmployee,
    CRMAppointment,
)
from backend.app.services.crm_service import CRMService as CRMAppService
from backend.app.services.crm_service import _tenant_month_bounds
import backend.app.services.crm_service as crm_service_module
from backend.app.services.crm_notification_service import CRMNotificationService
from backend.app.services.crm_recipient_policy import evaluate_crm_recipient, is_test_email, is_test_phone
from backend.app.services.crm_search_service import CRMSearchService
from backend.app.services.crm_availability_service import CRMAvailabilityService
from backend.app.services.calendar.google_provider import GoogleCalendarProvider
from backend.app.services.calendar.outlook_provider import OutlookCalendarProvider
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher
from backend.app.dependencies.auth import CurrentIdentity
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'crm_suite_test.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _create_company(session, slug: str) -> Company:
    co = Company(
        id=uuid4(),
        name=f"Company {slug}",
        slug=slug,
        email=f"{slug}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Automotive",
        subscription_plan="professional",
    )
    session.add(co)
    session.flush()
    _configure_availability_hours(session, co, full_day=True)
    return co


def test_crm_month_bounds_follow_tenant_timezone_at_utc_month_boundary():
    now = datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc)

    start, end = _tenant_month_bounds(now, "America/Toronto")

    assert start == datetime(2026, 9, 1, 4, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 10, 1, 4, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("target_date,expected", [
    (None, {"past", "today", "overnight", "tomorrow", "dst-evening"}),
    ("today", {"today", "overnight"}),
    ("2026-10-03", {"today", "overnight"}),
    ("2026-10-05", set()),
    ("2026-11-01", {"dst-evening"}),
])
def test_copilot_appointment_search_reads_real_service_rows_and_tenant_local_day(db_session, monkeypatch, target_date, expected):
    import backend.app.ai.tools.business.crm_tools as crm_tools

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            current = datetime(2026, 10, 4, 2, 0, tzinfo=timezone.utc)
            return current.astimezone(tz) if tz else current.replace(tzinfo=None)

    monkeypatch.setattr(crm_tools, "datetime", FrozenDateTime)
    company = _create_company(db_session, "appointment-reader")
    other = _create_company(db_session, "other-appointment-reader")
    service = CRMAppService(db_session)
    client = service.create_client(company.id, {"first_name": "Local", "last_name": "Client"})
    other_client = service.create_client(other.id, {"first_name": "Other", "last_name": "Client"})
    for owner, customer, title, start in [
        (company, client, "past", datetime(2026, 10, 2, 16, tzinfo=timezone.utc)),
        (company, client, "today", datetime(2026, 10, 3, 4, tzinfo=timezone.utc)),
        (company, client, "overnight", datetime(2026, 10, 4, 3, 30, tzinfo=timezone.utc)),
        (company, client, "tomorrow", datetime(2026, 10, 4, 4, tzinfo=timezone.utc)),
        (company, client, "dst-evening", datetime(2026, 11, 2, 4, 30, tzinfo=timezone.utc)),
        (other, other_client, "private-other-tenant", datetime(2026, 10, 3, 12, tzinfo=timezone.utc)),
    ]:
        db_session.add(CRMAppointment(company_id=owner.id, client_id=customer.id, title=title,
            start_time=start, end_time=start + timedelta(hours=1), duration_minutes=60, status="confirmed"))
    db_session.commit()
    before = db_session.query(CRMAppointment).count()
    context = ToolExecutionContext(tenant=TenantContext(company_id=company.id), user_id=uuid4(),
        permissions=frozenset({"ai:use"}), request_id="appointment-read")
    args = SearchAppointmentsArgs(**({"target_date": target_date} if target_date else {}))
    result = asyncio.run(SearchAppointmentsTool(db_session).run(context, args))
    assert result.success is True
    assert {row["title"] for row in result.data["appointments"]} == expected
    assert result.data["count"] == len(expected)
    assert result.source_refs == ("crm_appointments",)
    assert all("client_email" not in row and "client_phone" not in row for row in result.data["appointments"])
    assert db_session.query(CRMAppointment).count() == before


def test_crm_appointments_this_month_uses_tenant_local_month(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-month-boundary")
    crm_service = CRMAppService(db_session)
    client = crm_service.create_client(
        company_id=company.id,
        data={"first_name": "Monthly", "last_name": "Client", "email": "monthly@example.com"},
    )
    db_session.add(
        CRMAppointment(
            company_id=company.id,
            client_id=client.id,
            title="Existing appointment",
            start_time=datetime(2026, 9, 28, 12, 30, tzinfo=timezone.utc),
            end_time=datetime(2026, 9, 28, 13, 0, tzinfo=timezone.utc),
            duration_minutes=30,
            status="confirmed",
        )
    )
    db_session.commit()

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(crm_service_module, "datetime", FrozenDateTime)

    kpis = crm_service.get_kpis(company.id)
    assert kpis["appointments_this_month"] == 1
    assert kpis["attendance_rate_percent"] is None
    assert kpis["attendance_tracked_count"] == 0


def test_strict_multi_tenant_isolation(db_session):
    """Company A crée Client A. Company B NE DOIT JAMAIS trouver Client A."""
    company_a = _create_company(db_session, "tenant-alpha")
    company_b = _create_company(db_session, "tenant-beta")

    crm_svc = CRMAppService(db_session)
    search_svc = CRMSearchService(db_session)

    # 1. Créer Client A pour Company A
    client_a = crm_svc.create_client(
        company_id=company_a.id,
        data={
            "first_name": "Marc",
            "last_name": "Tremblay",
            "email": "marc.tremblay@quebec.ca",
            "phone": "514-555-0199",
            "company_name": "Garage Tremblay",
        },
    )

    # Vérifier que Company A peut le récupérer
    found_a = crm_svc.get_client(company_a.id, client_a.id)
    assert found_a is not None
    assert found_a.first_name == "Marc"

    # 2. Company B ne peut JAMAIS y accéder par ID direct
    found_by_b = crm_svc.get_client(company_b.id, client_a.id)
    assert found_by_b is None

    # 3. Company B ne peut JAMAIS le trouver par Recherche Globale
    search_res_b = search_svc.search(company_b.id, "Tremblay")
    assert len(search_res_b["clients"]) == 0

    # Alors que Company A le trouve
    search_res_a = search_svc.search(company_a.id, "Tremblay")
    assert len(search_res_a["clients"]) == 1
    assert search_res_a["clients"][0]["id"] == str(client_a.id)

    # 4. Company B ne peut JAMAIS y accéder via l'IA Copilot
    ctx_b = ToolExecutionContext(
        tenant=TenantContext(company_id=company_b.id),
        user_id=uuid4(),
        permissions=frozenset(["ai:use"]),
        request_id="req-b-isolation",
    )
    ai_search_tool = SearchClientsTool(db_session)
    ai_search_res = asyncio.run(ai_search_tool.run(ctx_b, SearchClientsArgs(query="Tremblay")))
    assert ai_search_res.data["count"] == 0

    ai_get_tool = GetClientTool(db_session)
    ai_get_res = asyncio.run(ai_get_tool.run(ctx_b, GetClientArgs(client_id=str(client_a.id))))
    assert ai_get_res.success is False


def _foreign_crm_resources(db_session):
    company_a = _create_company(db_session, "tenant-owner")
    company_b = _create_company(db_session, "tenant-intruder")
    crm_svc = CRMAppService(db_session)
    foreign = SimpleNamespace(
        client=crm_svc.create_client(company_a.id, {"first_name": "Secret", "last_name": "Client", "email": "secret.client@alpha.ca"}),
        service=crm_svc.create_service(company_a.id, {"name": "Secret service"}),
        employee=crm_svc.create_employee(company_a.id, {"name": "Secret Employee", "color_hex": "#123456"}),
    )
    own_client = crm_svc.create_client(company_b.id, {"first_name": "Own", "last_name": "Client", "email": "own.client@beta.ca"})
    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(hour=15, minute=0, second=0, microsecond=0)
    return crm_svc, company_b, own_client, foreign, start


@pytest.mark.parametrize("reference", ["client_id", "service_id", "employee_id"])
def test_appointment_creation_rejects_another_tenants_references(db_session, reference):
    crm_svc, company_b, own_client, foreign, start = _foreign_crm_resources(db_session)
    data = {"client_id": own_client.id, "title": "Intrusion", "start_time": start, "duration_minutes": 30}
    data[reference] = getattr(foreign, reference.removesuffix("_id")).id

    appointment, error = asyncio.run(crm_svc.create_appointment(company_b.id, data, check_conflicts=False))

    assert appointment is None
    assert error is not None
    assert "n'existe pas" in error
    assert db_session.query(CRMAppointment).filter(CRMAppointment.company_id == company_b.id).count() == 0


def test_appointment_update_cannot_attach_and_then_reveal_a_foreign_employee(db_session):
    crm_svc, company_b, own_client, foreign, start = _foreign_crm_resources(db_session)
    appointment, error = asyncio.run(crm_svc.create_appointment(company_b.id, {
        "client_id": own_client.id, "title": "Own booking", "start_time": start, "duration_minutes": 30,
    }, check_conflicts=False))
    assert error is None
    assert appointment is not None

    updated, error = asyncio.run(crm_svc.update_appointment(
        company_b.id, appointment.id, {"employee_id": foreign.employee.id}, check_conflicts=False))
    assert updated is None
    assert error is not None
    assert "n'existe pas" in error

    # Even a row polluted before this fix must not leak the other tenant's employee.
    db_session.expire_all()
    polluted = db_session.get(CRMAppointment, appointment.id)
    polluted.employee_id = foreign.employee.id
    polluted.service_id = foreign.service.id
    db_session.commit()
    listed = crm_svc.list_appointments(company_b.id)
    assert listed[0]["employee_name"] == "Non assigné"
    assert listed[0]["service_name"] is None
    assert "Secret" not in str(listed)


def test_note_creation_rejects_another_tenants_client(db_session):
    crm_svc, company_b, own_client, foreign, _start = _foreign_crm_resources(db_session)

    with pytest.raises(LookupError):
        crm_svc.create_note(company_b.id, {"client_id": foreign.client.id, "content": "Intrusion"})

    note = crm_svc.create_note(company_b.id, {"client_id": own_client.id, "content": "Legit"})
    assert note.company_id == company_b.id


def test_appointment_crud_and_conflict_detection(db_session):
    """Création de RDV, détection de conflit d'horaire et mise à jour de statut."""
    company = _create_company(db_session, "tenant-appointments")
    crm_svc = CRMAppService(db_session)

    client = crm_svc.create_client(
        company_id=company.id,
        data={
            "first_name": "Sophie",
            "last_name": "Gagnon",
            "email": "sophie@example.com",
        },
    )

    employee = crm_svc.create_employee(
        company_id=company.id,
        data={
            "name": "Jean Mécanicien",
            "role_title": "Mécanicien",
        },
    )

    service = crm_svc.create_service(
        company_id=company.id,
        data={
            "name": "Changement de Pneus",
            "duration_minutes": 60,
            "price": 89.99,
            "is_approved_by_owner": True,
            "is_published": True,
        },
    )

    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo(company.timezone)).replace(hour=10, minute=0, second=0, microsecond=0)
    slot1_start = now + timedelta(days=2)
    if slot1_start.weekday() == 6:
        slot1_start += timedelta(days=1)
    slot1_end = slot1_start + timedelta(minutes=60)

    # Créer le premier RDV
    app1, err1 = asyncio.run(
        crm_svc.create_appointment(
            company_id=company.id,
            data={
                "client_id": client.id,
                "service_id": service.id,
                "employee_id": employee.id,
                "title": "Changement de pneus d'hiver",
                "start_time": slot1_start,
                "end_time": slot1_end,
                "duration_minutes": 60,
                "price": 89.99,
            },
        )
    )
    assert app1 is not None
    assert err1 is None
    assert app1.status == "confirmed"

    # Tentative d'un 2e RDV chevauchant avec le MÊME employé (10:30 -> 11:30)
    conflict_start = slot1_start + timedelta(minutes=30)
    conflict_end = conflict_start + timedelta(minutes=60)

    conflict_app, conflict_err = asyncio.run(
        crm_svc.create_appointment(
            company_id=company.id,
            data={
                "client_id": client.id,
                "service_id": service.id,
                "employee_id": employee.id,
                "title": "Conflit attendu",
                "start_time": conflict_start,
                "end_time": conflict_end,
                "duration_minutes": 60,
                "price": 89.99,
            },
        )
    )
    assert conflict_app is None
    assert conflict_err is not None
    assert "Conflit" in conflict_err

    # Même créneau avec un employé DIFFÉRENT -> doit réussir
    employee2 = crm_svc.create_employee(
        company_id=company.id,
        data={
            "name": "Alex Technicien",
            "role_title": "Technicien",
        },
    )
    app2, err2 = asyncio.run(
        crm_svc.create_appointment(
            company_id=company.id,
            data={
                "client_id": client.id,
                "service_id": service.id,
                "employee_id": employee2.id,
                "title": "RDV parallèle sans conflit",
                "start_time": slot1_start,
                "end_time": slot1_end,
                "duration_minutes": 60,
                "price": 89.99,
            },
        )
    )
    assert app2 is not None
    assert err2 is None

    # Modification de statut
    updated_app, update_err = asyncio.run(
        crm_svc.update_appointment(
            company.id, app1.id, data={"status": "completed"}
        )
    )
    assert update_err is None
    assert updated_app is not None
    assert updated_app.status == "completed"


def test_customer_deduplication_reuses_normalized_email_or_phone(db_session):
    company = _create_company(db_session, "tenant-customer-dedup")
    crm_svc = CRMAppService(db_session)

    first = crm_svc.create_client(
        company.id,
        {
            "first_name": "John",
            "last_name": "Smith",
            "email": " JOHN.SMITH@example.com ",
            "phone": "+1 (514) 555-0100",
        },
    )
    by_email = crm_svc.create_client(
        company.id,
        {
            "first_name": "John",
            "last_name": "Different",
            "email": "john.smith@example.com",
            "phone": "514-555-0199",
        },
    )
    by_phone = crm_svc.create_client(
        company.id,
        {
            "first_name": "Another",
            "last_name": "Name",
            "email": "another@example.com",
            "phone": "15145550100",
        },
    )

    assert by_email.id == first.id
    assert by_phone.id == first.id
    assert len(crm_svc.list_clients(company.id)) == 1


def test_custom_fields_are_tenant_scoped_and_unique(db_session):
    company_a = _create_company(db_session, "tenant-custom-fields-a")
    company_b = _create_company(db_session, "tenant-custom-fields-b")
    field = CRMCustomFieldDefinition(
        company_id=company_a.id,
        entity_type="appointment",
        field_key="practitioner",
        label="Practitioner",
        field_type="text",
    )
    db_session.add(field)
    db_session.commit()
    assert db_session.query(CRMCustomFieldDefinition).filter_by(company_id=company_a.id).count() == 1
    assert db_session.query(CRMCustomFieldDefinition).filter_by(company_id=company_b.id).count() == 0


def test_appointment_idempotency_returns_one_record_and_is_tenant_scoped(db_session):
    company_a = _create_company(db_session, "tenant-idempotent-a")
    company_b = _create_company(db_session, "tenant-idempotent-b")
    crm_svc = CRMAppService(db_session)
    client_a = crm_svc.create_client(company_a.id, {
        "first_name": "Alex", "last_name": "A", "email": "alex-a@example.com",
    })
    client_b = crm_svc.create_client(company_b.id, {
        "first_name": "Alex", "last_name": "B", "email": "alex-b@example.com",
    })
    start = datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company_a.timezone))
    payload = {
        "client_id": client_a.id,
        "title": "Consultation",
        "start_time": start,
        "duration_minutes": 30,
        "idempotency_key": "booking-operation-1",
    }

    first, first_error = asyncio.run(crm_svc.create_appointment(company_a.id, payload))
    replay, replay_error = asyncio.run(crm_svc.create_appointment(company_a.id, payload))
    other_tenant, other_error = asyncio.run(
        crm_svc.create_appointment(
            company_b.id,
            {**payload, "client_id": client_b.id},
        )
    )

    assert first_error is None and replay_error is None
    assert first is not None and replay is not None
    assert replay.id == first.id
    assert other_error is None and other_tenant is not None
    assert other_tenant.id != first.id
    assert db_session.query(CRMAppointment).filter_by(company_id=company_a.id).count() == 1
    assert db_session.query(CRMAppointment).filter_by(company_id=company_b.id).count() == 1


def test_customer_resolution_is_exact_and_never_uses_test_mailbox(db_session):
    company = _create_company(db_session, "tenant-customer-resolution")
    crm_svc = CRMAppService(db_session)
    alice = crm_svc.create_client(company.id, {
        "first_name": "Alice", "last_name": "Smith", "email": "alice@customer.ca",
    })
    bob = crm_svc.create_client(company.id, {
        "first_name": "Bob", "last_name": "Smith", "email": "bob@customer.ca",
    })
    test_client = crm_svc.create_client(company.id, {
        "first_name": "Avenqo", "last_name": "CRM Test", "email": "crm_test_client@avenqo.ca",
    })

    resolved_alice, error = crm_svc.resolve_client_for_appointment(company.id, "alice@customer.ca")
    resolved_bob, phone_error = crm_svc.resolve_client_for_appointment(company.id, "Bob")
    ambiguous, ambiguous_error = crm_svc.resolve_client_for_appointment(company.id, "Smith")

    assert resolved_alice is alice and error is None
    assert resolved_bob is bob and phone_error is None
    assert ambiguous is None and ambiguous_error is not None
    assert crm_svc.is_valid_customer_email(test_client.email) is False


def test_crm_notifications_block_seed_recipients_before_transport(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-notification-safety")
    service = CRMAppService(db_session)
    test_client = service.create_client(company.id, {
        "first_name": "Avenqo", "last_name": "CRM Test",
        "email": "crm_test_client@avenqo.ca", "phone": "+15145550199",
    })
    appointment = CRMAppointment(
        company_id=company.id,
        client_id=test_client.id,
        title="Safety test",
        start_time=datetime.now(timezone.utc) + timedelta(days=1),
        end_time=datetime.now(timezone.utc) + timedelta(days=1, minutes=30),
        duration_minutes=30,
        industry_data={},
    )
    db_session.add(appointment)
    db_session.commit()

    sent = []

    class RecordingNotifier:
        def send_transactional(self, recipient, subject, body):
            sent.append(recipient)

    monkeypatch.setattr(
        "backend.app.services.crm_notification_service.get_account_notifier",
        lambda: RecordingNotifier(),
    )
    notifications = CRMNotificationService(db_session)
    asyncio.run(notifications._record(
        company.id, appointment, test_client,
        channel="email", event="created", recipient=test_client.email, status="queued",
    ))
    asyncio.run(notifications._record(
        company.id, appointment, test_client,
        channel="sms", event="created", recipient=test_client.phone, status="queued",
    ))
    db_session.commit()

    communications = db_session.query(CRMCommunication).filter_by(client_id=test_client.id).all()
    assert sent == []
    assert {item.status for item in communications} == {"blocked_test_recipient"}


def test_crm_notifications_send_once_only_to_valid_tenant_contact(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-notification-real")
    service = CRMAppService(db_session)
    client = service.create_client(company.id, {
        "first_name": "Marie", "last_name": "Tremblay",
        "email": "marie@customer.ca", "phone": "+15141234567",
    })
    appointment = CRMAppointment(
        company_id=company.id,
        client_id=client.id,
        title="Consultation",
        start_time=datetime.now(timezone.utc) + timedelta(days=1),
        end_time=datetime.now(timezone.utc) + timedelta(days=1, minutes=30),
        duration_minutes=30,
        industry_data={},
    )
    db_session.add(appointment)
    db_session.commit()
    sent = []

    class RecordingNotifier:
        def send_transactional(self, recipient, subject, body):
            sent.append(recipient)

    monkeypatch.setattr(
        "backend.app.services.crm_notification_service.get_account_notifier",
        lambda: RecordingNotifier(),
    )
    notifications = CRMNotificationService(db_session)
    for _ in range(2):
        asyncio.run(notifications._record(
            company.id, appointment, client,
            channel="email", event="created", recipient=client.email, status="queued",
        ))
        db_session.commit()

    assert sent == ["marie@customer.ca"]
    assert db_session.query(CRMCommunication).filter_by(client_id=client.id).count() == 1
    assert evaluate_crm_recipient(client, company.id, "email").allowed is True


@pytest.mark.parametrize("email", [
    "crm_test_client@avenqo.ca",
    "test@example.com",
    "alice@example.org",
    "demo@production-test.ca",
    "seed@avenqo-e2e.ca",
    "fake.user@customer.ca",
])
def test_crm_recipient_policy_blocks_seed_and_reserved_emails(email):
    assert is_test_email(email) is True


@pytest.mark.parametrize("phone", [None, "", "+15145550199", "+12125550100", "1111111111"])
def test_crm_recipient_policy_blocks_missing_and_fictional_phones(phone):
    assert is_test_phone(phone) is True


def test_copilot_destructive_appointment_tools_require_confirmation(db_session):
    company = _create_company(db_session, "tenant-tool-confirmation")
    client = CRMAppService(db_session).create_client(company.id, {
        "first_name": "Marie", "last_name": "Tremblay", "email": "marie@customer.ca",
    })
    appointment, error = asyncio.run(CRMAppService(db_session).create_appointment(company.id, {
        "client_id": client.id,
        "title": "Consultation",
        "start_time": datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone)),
    }))
    assert error is None and appointment is not None
    original_start = appointment.start_time
    appointment_count = db_session.query(CRMAppointment).filter_by(company_id=company.id).count()
    context = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id),
        user_id=uuid4(),
        permissions=frozenset({"ai:use"}),
        request_id="confirmation-required",
    )

    create = asyncio.run(CreateAppointmentTool(db_session).run(
        context,
        CreateAppointmentArgs(
            client_name_or_id=str(client.id),
            start_time=datetime(2027, 2, 10, 10, tzinfo=ZoneInfo(company.timezone)).isoformat(),
            title="Another consultation",
        ),
    ))
    update = asyncio.run(UpdateAppointmentTool(db_session).run(
        context,
        UpdateAppointmentArgs(
            appointment_id=str(appointment.id),
            new_start_time=(original_start + timedelta(days=1)).isoformat(),
        ),
    ))
    cancel = asyncio.run(CancelAppointmentTool(db_session).run(
        context,
        CancelAppointmentArgs(appointment_id=str(appointment.id)),
    ))
    db_session.refresh(appointment)

    assert create.success is False and create.data["confirmation_required"] is True
    assert db_session.query(CRMAppointment).filter_by(company_id=company.id).count() == appointment_count
    assert update.success is False and update.data["confirmation_required"] is True
    assert cancel.success is False and cancel.data["confirmation_required"] is True
    refreshed_start = appointment.start_time.replace(tzinfo=timezone.utc) if appointment.start_time.tzinfo is None else appointment.start_time
    assert refreshed_start == original_start
    assert appointment.status == "confirmed"


def test_google_attendee_matches_resolved_customer_and_missing_email_is_omitted(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-attendee-identity")
    captured: list[str | None] = []

    class FakeCipher(ConnectorSecretCipher):
        def __init__(self) -> None:
            pass

        def decrypt(self, encrypted_payload: str) -> dict[str, Any]:
            return {"access_token": "runtime-only"}

    class FakeProvider:
        async def check_busy_slots(self, *args):
            return []

        async def create_event(self, credentials, event, calendar_id):
            captured.append(event.attendee_email)
            return f"event-{len(captured)}"

    monkeypatch.setattr("backend.app.services.crm_service.GoogleCalendarProvider", lambda: FakeProvider())
    monkeypatch.setattr("backend.app.services.crm_availability_service.GoogleCalendarProvider", lambda *args: FakeProvider())
    crm_svc = CRMAppService(db_session, FakeCipher())
    alice = crm_svc.create_client(company.id, {
        "first_name": "Alice", "last_name": "Example", "email": "alice@customer.ca",
    })
    no_email = crm_svc.create_client(company.id, {
        "first_name": "No", "last_name": "Email", "email": "",
    })
    db_session.add(CRMCalendarConnection(
        company_id=company.id,
        provider="google",
        account_email="organizer@avenqo.ca",
        encrypted_credentials="encrypted",
        sync_status="connected",
    ))
    db_session.commit()
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )
    while start.weekday() >= 5:
        start += timedelta(days=1)
    first, first_error = asyncio.run(crm_svc.create_appointment(
        company.id, {"client_id": alice.id, "title": "Alice booking", "start_time": start},
    ))
    second, second_error = asyncio.run(crm_svc.create_appointment(
        company.id, {"client_id": no_email.id, "title": "No email booking", "start_time": start + timedelta(hours=2)},
    ))

    assert first_error is None and second_error is None
    assert first is not None and second is not None
    assert captured == ["alice@customer.ca", None]


def test_google_calendar_create_failure_keeps_crm_appointment(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-calendar-create-failure")

    class FakeCipher(ConnectorSecretCipher):
        def __init__(self) -> None:
            pass

        def decrypt(self, encrypted_payload: str) -> dict[str, Any]:
            return {"access_token": "runtime-only"}

    class FailingProvider:
        async def check_busy_slots(self, *args):
            return []

        async def create_event(self, credentials, event, calendar_id):
            raise RuntimeError("provider rejected event")

    monkeypatch.setattr("backend.app.services.crm_service.GoogleCalendarProvider", lambda: FailingProvider())
    monkeypatch.setattr("backend.app.services.crm_availability_service.GoogleCalendarProvider", lambda *args: FailingProvider())
    crm_svc = CRMAppService(db_session, FakeCipher())
    client = crm_svc.create_client(company.id, {
        "first_name": "Taylor", "last_name": "Example", "email": "taylor@customer.ca",
    })
    db_session.add(CRMCalendarConnection(
        company_id=company.id,
        provider="google",
        account_email="organizer@avenqo.ca",
        encrypted_credentials="encrypted",
        sync_status="connected",
    ))
    db_session.commit()
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=15, minute=0, second=0, microsecond=0
    )
    while start.weekday() >= 5:
        start += timedelta(days=1)

    appointment, error = asyncio.run(crm_svc.create_appointment(
        company.id,
        {"client_id": client.id, "title": "Unconfirmed booking", "start_time": start},
    ))

    assert error is None
    assert appointment is not None
    assert appointment.external_event_id is None
    assert appointment.industry_data == {}
    assert "calendar_sync" not in (appointment.industry_data or {})
    calendar_sync, sync_error = CRMAppService.calendar_sync_state(appointment)
    assert calendar_sync == "failed"
    assert "Synchronisation Google Calendar impossible" in str(sync_error or "")
    assert db_session.query(CRMAppointment).filter_by(company_id=company.id).count() == 1


def test_google_inbound_sync_is_tenant_scoped_idempotent_and_reflects_cancellation(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-google-inbound")
    alice = CRMAppService(db_session).create_client(company.id, {
        "first_name": "Alice", "last_name": "Example", "email": "alice@customer.ca",
    })
    CRMAppService(db_session).create_client(company.id, {
        "first_name": "Bob", "last_name": "Example", "email": "bob@customer.ca",
    })
    db_session.add(CRMCalendarConnection(
        company_id=company.id,
        provider="google",
        account_email="organizer@example.com",
        encrypted_credentials="encrypted",
        sync_status="connected",
    ))
    db_session.commit()

    class FakeCipher(ConnectorSecretCipher):
        def __init__(self) -> None:
            pass

        def decrypt(self, encrypted_payload: str) -> dict[str, Any]:
            return {"access_token": "runtime-only", "refresh_token": "refresh-only"}

        def encrypt(self, payload: Mapping[str, Any]) -> str:
            return "encrypted-refreshed"

    events = [{
        "id": "google-event-1",
        "status": "confirmed",
        "summary": "Physiotherapy",
        "description": "Imported from Google",
        "start": {"dateTime": "2026-10-01T08:30:00-04:00"},
        "end": {"dateTime": "2026-10-01T09:00:00-04:00"},
        "attendees": [{"email": "alice@customer.ca"}],
    }, {
        "id": "google-organizer-only",
        "status": "confirmed",
        "summary": "Personal event",
        "start": {"dateTime": "2026-10-02T08:30:00-04:00"},
        "end": {"dateTime": "2026-10-02T09:00:00-04:00"},
        "attendees": [{"email": "organizer@example.com"}],
    }]

    class FakeProvider:
        def __init__(self, *args):
            pass

        async def list_events(self, *args):
            return events

    monkeypatch.setattr("backend.app.services.crm_service.GoogleCalendarProvider", FakeProvider)
    service = CRMAppService(db_session, FakeCipher())

    first = asyncio.run(service.sync_from_google(company.id))
    second = asyncio.run(service.sync_from_google(company.id))
    appointments = list(db_session.query(CRMAppointment).filter_by(company_id=company.id).all())

    assert first["created"] == 1
    assert first["skipped"] == 1
    assert second["created"] == 0
    assert second["updated"] == 1
    assert len(appointments) == 1
    assert appointments[0].client_id == alice.id
    assert appointments[0].external_event_id == "google-event-1"

    events[0]["status"] = "cancelled"
    cancelled = asyncio.run(service.sync_from_google(company.id))
    db_session.refresh(appointments[0])

    assert cancelled["cancelled"] == 1
    assert appointments[0].status == "cancelled"
    assert appointments[0].is_deleted is False


def test_appointment_search_filters_client_and_title(db_session):
    company = _create_company(db_session, "tenant-appointment-search")
    crm_svc = CRMAppService(db_session)
    client = crm_svc.create_client(company.id, {
        "first_name": "Sarah", "last_name": "Martin", "email": "sarah@example.com",
    })
    start = datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone))
    appointment, error = asyncio.run(crm_svc.create_appointment(company.id, {
        "client_id": client.id,
        "title": "Physiothérapie",
        "start_time": start,
        "duration_minutes": 30,
    }))

    assert error is None and appointment is not None
    results = crm_svc.list_appointments(company.id, search="Sarah", limit=10)
    assert len(results) == 1
    assert results[0]["client_name"] == "Sarah Martin"
    assert crm_svc.list_appointments(company.id, search="inconnu", limit=10) == []


def test_cancel_is_idempotent_and_preserves_history(db_session, monkeypatch):
    monkeypatch.setattr(
        "backend.app.services.crm_notification_service.get_settings",
        lambda: SimpleNamespace(email_delivery_configured=False, telnyx_api_key=None),
    )
    company = _create_company(db_session, "tenant-cancel")
    crm_svc = CRMAppService(db_session)
    client = crm_svc.create_client(company.id, {
        "first_name": "Paul", "last_name": "Martin", "email": "paul@customer.ca",
    })
    appointment, error = asyncio.run(crm_svc.create_appointment(company.id, {
        "client_id": client.id,
        "title": "Consultation",
        "start_time": datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone)),
        "duration_minutes": 30,
    }))
    assert error is None and appointment is not None

    first = asyncio.run(crm_svc.cancel_appointment_detailed(company.id, appointment.id))
    second = asyncio.run(crm_svc.cancel_appointment_detailed(company.id, appointment.id))

    assert first.appointment is not None
    assert first.appointment.status == "cancelled"
    assert second.calendar_sync == "already_cancelled"
    assert db_session.query(CRMAppointment).filter_by(id=appointment.id).one().is_deleted is False
    communications = db_session.query(CRMCommunication).filter_by(appointment_id=appointment.id).all()
    assert {communication.channel for communication in communications} == {"email", "sms"}
    assert {communication.status for communication in communications} == {
        "blocked_external_configuration",
        "blocked_invalid_recipient",
    }


def test_cancel_with_external_event_and_disconnected_calendar_fails_closed(db_session, monkeypatch):
    monkeypatch.setattr(
        "backend.app.services.crm_notification_service.get_settings",
        lambda: SimpleNamespace(email_delivery_configured=False, telnyx_api_key=None),
    )
    company = _create_company(db_session, "tenant-cancel-disconnected")
    service = CRMAppService(db_session)
    client = service.create_client(company.id, {"first_name": "Fixture", "last_name": "Calendar"})
    appointment, error = asyncio.run(service.create_appointment(company.id, {
        "client_id": client.id, "title": "Fixture calendar appointment",
        "start_time": datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone)),
        "duration_minutes": 30,
    }))
    assert error is None
    assert appointment is not None
    appointment.external_event_id = "fixture-external-event"
    appointment.calendar_provider = "google"
    db_session.commit()
    result = asyncio.run(service.cancel_appointment_detailed(company.id, appointment.id))
    assert result.appointment is None and result.calendar_sync == "failed"
    db_session.refresh(appointment)
    assert appointment.status == "confirmed"
    assert appointment.external_event_id == "fixture-external-event"


def test_calendar_switch_does_not_orphan_existing_external_events(db_session):
    from fastapi import HTTPException
    from backend.app.routers.crm import GoogleCalendarSelectionRequest, select_google_calendar
    company = _create_company(db_session, "tenant-calendar-switch")
    client = CRMAppService(db_session).create_client(company.id, {"first_name": "Fixture", "last_name": "Switch"})
    conn = CRMCalendarConnection(company_id=company.id, provider="google", account_email="fixture@example.test",
                                 calendar_id="primary", encrypted_credentials="fixture-encrypted", sync_status="connected")
    db_session.add(conn)
    db_session.add(CRMAppointment(company_id=company.id, client_id=client.id, title="Fixture event",
        start_time=datetime(2027, 2, 8, 14, tzinfo=timezone.utc), end_time=datetime(2027, 2, 8, 15, tzinfo=timezone.utc),
        calendar_provider="google", external_event_id="fixture-event"))
    db_session.commit()
    tenant = TenantContext(company_id=company.id)
    with pytest.raises(HTTPException) as raised:
        select_google_calendar(GoogleCalendarSelectionRequest(calendar_id="different-calendar"), tenant=tenant, db=db_session)
    assert raised.value.status_code == 409
    assert conn.calendar_id == "primary"
    same = select_google_calendar(GoogleCalendarSelectionRequest(calendar_id="fixture@example.test"), tenant=tenant, db=db_session)
    assert same["status"] == "selected"


def test_permanent_delete_is_tenant_scoped_and_idempotent(db_session):
    company_a = _create_company(db_session, "tenant-delete-a")
    company_b = _create_company(db_session, "tenant-delete-b")
    crm_svc = CRMAppService(db_session)
    client_a = crm_svc.create_client(company_a.id, {
        "first_name": "Delete", "last_name": "Me", "email": "delete@example.com",
    })
    appointment, error = asyncio.run(crm_svc.create_appointment(company_a.id, {
        "client_id": client_a.id,
        "title": "Delete test",
        "start_time": datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company_a.timezone)),
        "duration_minutes": 30,
    }))
    assert error is None and appointment is not None

    forbidden = asyncio.run(crm_svc.delete_appointment(company_b.id, appointment.id))
    deleted = asyncio.run(crm_svc.delete_appointment(company_a.id, appointment.id))
    replay = asyncio.run(crm_svc.delete_appointment(company_a.id, appointment.id))

    assert forbidden.appointment is None
    assert deleted.appointment is not None and deleted.calendar_sync == "deleted"
    assert replay.appointment is None
    stored = db_session.query(CRMAppointment).filter_by(id=appointment.id).one()
    assert stored.is_deleted is True


def test_create_appointment_accepts_null_industry_data(db_session):
    company = _create_company(db_session, "tenant-null-industry")
    crm_svc = CRMAppService(db_session)

    client = crm_svc.create_client(
        company_id=company.id,
        data={
            "first_name": "Avenqo",
            "last_name": "Test",
            "email": "avenqo@example.com",
        },
    )

    app, err = asyncio.run(
        crm_svc.create_appointment(
            company_id=company.id,
            data={
                "client_id": client.id,
                "title": "Test production CRM",
                "start_time": (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0),
                "duration_minutes": 30,
                "industry_data": None,
            },
        )
    )

    assert err is None
    assert app is not None
    assert app.industry_data == {}
    assert "calendar_sync" not in (app.industry_data or {})
    calendar_sync, sync_error = CRMAppService.calendar_sync_state(app)
    assert calendar_sync == "not_configured"
    assert sync_error is None
    assert app.external_event_id is None
    assert bool(app.external_event_id) is False


def test_availability_engine_open_slots(db_session):
    """Vérifie le calcul des créneaux libres sans double réservation."""
    company = _create_company(db_session, "tenant-availability")
    _configure_availability_hours(db_session, company)
    crm_svc = CRMAppService(db_session)
    avail_svc = CRMAvailabilityService(db_session)

    emp = crm_svc.create_employee(
        company_id=company.id,
        data={
            "name": "Pierre Consultant",
            "working_hours": {
                "monday": {"start": "09:00", "end": "12:00"},
                "tuesday": {"start": "09:00", "end": "12:00"},
                "wednesday": {"start": "09:00", "end": "12:00"},
                "thursday": {"start": "09:00", "end": "12:00"},
                "friday": {"start": "09:00", "end": "12:00"},
                "saturday": {"start": "09:00", "end": "12:00"},
                "sunday": {"start": "09:00", "end": "12:00"},
            },
        },
    )

    client = crm_svc.create_client(
        company_id=company.id,
        data={
            "first_name": "Paul",
            "last_name": "Martin",
            "email": "paul.martin@example.ca",
        },
    )

    # Réserver 10:00 -> 11:00
    target_date = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    from zoneinfo import ZoneInfo
    start_app = target_date.replace(hour=10, tzinfo=ZoneInfo(company.timezone))
    end_app = start_app + timedelta(minutes=60)

    asyncio.run(
        crm_svc.create_appointment(
            company_id=company.id,
            data={
                "client_id": client.id,
                "employee_id": emp.id,
                "title": "Réunion 10h",
                "start_time": start_app,
                "end_time": end_app,
                "duration_minutes": 60,
            },
        )
    )

    # Vérifier les créneaux disponibles pour 60 min
    slots = asyncio.run(
        avail_svc.list_available_slots(
            company_id=company.id,
            target_date=target_date.date(),
            duration_minutes=60,
            employee_id=emp.id,
        )
    )

    # 9h00 -> 10h00 et 11h00 -> 12h00 doivent être disponibles
    # 10h00 -> 11h00 DOIT ÊTRE OCCUPÉ
    available_starts = [
        datetime.fromisoformat(s["start_time"]).hour for s in slots
    ]
    assert 9 in available_starts
    assert 10 not in available_starts
    assert 11 in available_starts


def _configure_availability_hours(session, company, full_day=False):
    from backend.app.models.voice import VoiceBusinessConfig
    from sqlalchemy import select
    existing = session.scalar(select(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == company.id))
    hours = {day: {"open": "00:00" if full_day else "09:00", "close": "23:59" if full_day else "18:00"} for day in (
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")}
    if existing:
        existing.opening_hours = hours
        session.flush()
        return existing
    config = VoiceBusinessConfig(
        company_id=company.id, business_name="Test business", timezone_name=company.timezone,
        opening_hours=hours,
        services=[], telnyx_phone_number=uuid4().hex, greeting_message="Test",
        retell_agent_id=str(uuid4()), retell_sip_uri="sip:test", voice_api_key_hash=str(uuid4()),
        voice_api_key_last4="test", enabled=False,
    )
    session.add(config)
    session.flush()
    return config


@pytest.fixture
def combined_availability(db_session, monkeypatch):
    from zoneinfo import ZoneInfo
    company = _create_company(db_session, "combined-availability")
    config = _configure_availability_hours(db_session, company)
    client = CRMAppService(db_session).create_client(company.id, {
        "first_name": "Scheduling", "last_name": "Test", "email": "schedule@example.ca",
    })
    db_session.add(CRMCalendarConnection(company_id=company.id, provider="google",
        account_email="calendar@example.ca", encrypted_credentials="encrypted", sync_status="connected"))
    db_session.commit()
    start = datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone))
    state = {"busy": [], "error": None, "refreshed": False, "refresh_error": False, "calls": 0}

    class Cipher(ConnectorSecretCipher):
        def __init__(self) -> None:
            pass

        def decrypt(self, encrypted_payload: str) -> dict[str, Any]:
            assert encrypted_payload == "encrypted"
            return {"access_token": "test", "refresh_token": "refresh-test"}

        def encrypt(self, payload: Mapping[str, Any]) -> str:
            return "encrypted"

    class Provider:
        async def check_busy_slots(self, credentials, begin, end, calendar_id):
            state["calls"] += 1
            if state["error"] and not state["refreshed"]:
                raise state["error"]
            return state["busy"]

        async def refresh_access_token(self, refresh_token):
            if state["refresh_error"]:
                raise RuntimeError("refresh failed")
            state["refreshed"] = True
            return {"access_token": "new-test"}

    monkeypatch.setattr("backend.app.services.crm_availability_service.GoogleCalendarProvider", lambda *args: Provider())
    return company, client, config, start, state, CRMAvailabilityService(db_session, Cipher())


@pytest.mark.parametrize("google_busy,crm_busy", [(True, False), (False, True), (True, True), (False, False)])
def test_combined_authoritative_availability(db_session, combined_availability, google_busy, crm_busy):
    from backend.app.services.calendar.base import BusySlot
    company, client, _, start, state, service = combined_availability
    end = start + timedelta(hours=1)
    if google_busy:
        state["busy"] = [BusySlot(start_time=start, end_time=end)]
    if crm_busy:
        db_session.add(CRMAppointment(company_id=company.id, client_id=client.id, title="Busy",
            start_time=start.astimezone(timezone.utc), end_time=end.astimezone(timezone.utc), status="confirmed"))
        db_session.commit()
    first = asyncio.run(service.check_availability(company.id, start))
    second = asyncio.run(service.check_availability(company.id, start))
    assert first == second
    assert first["available"] is not (google_busy or crm_busy)
    assert not db_session.new and not db_session.dirty


@pytest.mark.parametrize("failure", ["timeout", "403", "malformed", "refresh_failure", "401_refresh"])
def test_external_availability_failure_and_refresh(combined_availability, failure):
    from email.message import Message
    import urllib.error
    from backend.app.services.calendar.base import CalendarProviderError
    company, _, _, start, state, service = combined_availability
    error = CalendarProviderError("EXTERNAL_AVAILABILITY_UNAVAILABLE")
    error.__cause__ = urllib.error.HTTPError("https://example.test", 401 if "refresh" in failure else 403, "test", Message(), None)
    state["error"] = TimeoutError() if failure == "timeout" else ValueError() if failure == "malformed" else error
    state["refresh_error"] = failure == "refresh_failure"
    result = asyncio.run(service.check_availability(company.id, start))
    assert result["available"] is (failure == "401_refresh")
    if failure != "401_refresh":
        assert result["state"] == "EXTERNAL_AVAILABILITY_UNAVAILABLE"


def test_availability_resource_isolation_and_missing_hours(db_session, combined_availability):
    company, _, config, start, state, service = combined_availability
    other = _create_company(db_session, "other-availability")
    employee = CRMAppService(db_session).create_employee(other.id, {"name": "Other staff"})
    result = asyncio.run(service.check_availability(company.id, start, employee_id=employee.id))
    assert result["state"] == "RESOURCE_NOT_AUTHORIZED"
    assert state["calls"] == 0
    # Explicitly configure the canonical tenant schedule with no open windows.
    # An empty legacy Voice schedule alone triggers the CRM weekday fallback.
    company.business_hours = {"weekly": {}}
    config.opening_hours = {}
    db_session.commit()
    closed = asyncio.run(service.check_availability(company.id, start))
    assert closed["available"] is False
    assert closed["state"] == "BUSY"
    assert closed["reason"] == "OUTSIDE_WORKING_HOURS"


@pytest.mark.parametrize("value", [datetime(2027, 3, 14, 2, 30), datetime(2027, 11, 7, 1, 30)])
def test_availability_rejects_dst_gap_and_ambiguous_local_time(combined_availability, value):
    company, _, _, _, _, service = combined_availability
    result = asyncio.run(service.check_availability(company.id, value))
    assert result["available"] is False
    assert result["state"] == "AMBIGUOUS_OR_NONEXISTENT_LOCAL_TIME"


def test_availability_timezone_offsets_and_buffers(db_session, combined_availability):
    company, _, _, start, _, service = combined_availability
    assert service.normalize(company.id, start.replace(tzinfo=None)) == start.astimezone(timezone.utc)
    summer = start.replace(month=7)
    assert service.normalize(company.id, summer.replace(tzinfo=None)).hour == 14
    assert service.normalize(company.id, start.replace(tzinfo=None)).hour == 15
    model = CRMAppService(db_session).create_service(company.id, {"name": "Buffered", "duration_minutes": 60,
        "buffer_before_minutes": 30, "buffer_after_minutes": 30})
    result = asyncio.run(service.check_availability(company.id, start.replace(hour=9), service_id=model.id))
    assert result["available"] is False


def test_existing_appointment_buffers_and_timezone_mismatch(db_session, combined_availability):
    company, client, config, start, _, availability = combined_availability
    service = CRMAppService(db_session).create_service(company.id, {"name": "Existing buffered", "buffer_after_minutes": 30})
    db_session.add(CRMAppointment(company_id=company.id, client_id=client.id, service_id=service.id,
        title="Buffered", start_time=start.astimezone(timezone.utc),
        end_time=(start + timedelta(hours=1)).astimezone(timezone.utc), status="confirmed"))
    db_session.commit()
    assert asyncio.run(availability.check_availability(company.id, start + timedelta(hours=1, minutes=15)))["available"] is False
    config.timezone_name = "Europe/Paris"
    db_session.commit()
    assert asyncio.run(availability.check_availability(company.id, start))["state"] == "BUSINESS_TIMEZONE_MISMATCH"


def test_availability_never_decrypts_other_tenant_calendar(db_session, combined_availability):
    company, _, _, start, _, availability = combined_availability
    other = _create_company(db_session, "foreign-google-availability")
    db_session.add(CRMCalendarConnection(company_id=other.id, provider="google", account_email="other@example.ca",
        encrypted_credentials="must-not-be-decrypted", sync_status="connected"))
    db_session.commit()
    assert asyncio.run(availability.check_availability(company.id, start))["available"] is True


def test_tenant_business_hours_normal_configuration_path(db_session, combined_availability):
    from backend.app.dependencies.auth import CurrentIdentity
    from backend.app.models import UserRole
    from backend.app.routers.crm import BusinessHoursRequest, save_business_hours
    company, _, _, start, _, availability = combined_availability
    user_id = uuid4()
    identity = cast(CurrentIdentity, SimpleNamespace(user=SimpleNamespace(id=user_id)))
    membership = SimpleNamespace(role=UserRole.OWNER, user_id=user_id, company_id=company.id)
    payload = BusinessHoursRequest(timezone=company.timezone, hours={"monday": [{"open": "09:00", "close": "12:00"}, {"open": "13:00", "close": "17:00"}]})
    result = save_business_hours(payload, TenantContext(company.id), identity, membership, db_session)
    assert len(result["hours"]["monday"]) == 2
    assert asyncio.run(availability.check_availability(company.id, start))["available"] is True
    assert asyncio.run(availability.check_availability(company.id, start.replace(hour=12)))["available"] is False
    with pytest.raises(Exception):
        save_business_hours(payload, TenantContext(uuid4()), identity, membership, db_session)


@pytest.mark.parametrize("target_day,expected_count", [(date(2027, 3, 14), 6), (date(2027, 11, 7), 10)])
def test_slot_generation_spans_dst_in_real_instants(db_session, combined_availability, target_day, expected_count):
    company, _, config, _, _, availability = combined_availability
    config.opening_hours = {"sunday": {"open": "00:00", "close": "04:00"}}
    db_session.commit()
    slots = asyncio.run(availability.list_available_slots(company.id, target_day, duration_minutes=30))
    assert len(slots) == expected_count
    instants = [datetime.fromisoformat(slot["start_time"]).astimezone(timezone.utc) for slot in slots]
    assert len(set(instants)) == len(slots)


@pytest.mark.parametrize("locale,message", [
    ("fr", "Est-ce que j'ai de la place demain à 14 h ?"),
    ("en", "What's available Friday afternoon?"),
    ("ro", "Am program liber mâine la 10?"),
    ("es", "¿Hay disponibilidad el lunes?"),
])
def test_copilot_multilingual_availability_is_read_only(db_session, monkeypatch, combined_availability, locale, message):
    from types import SimpleNamespace
    from backend.app.routers.crm import CRMCopilotChatRequest, crm_copilot_chat
    from backend.app.models import UserRole
    company, _, _, _, _, service = combined_availability
    monkeypatch.setattr("backend.app.routers.crm.CRMAvailabilityService", lambda session: service)
    monkeypatch.setattr("backend.app.routers.crm.ModuleEntitlementService", lambda session: SimpleNamespace(can_use_module=lambda *args: True))
    response = asyncio.run(crm_copilot_chat(CRMCopilotChatRequest(message=message, locale=locale),
        TenantContext(company.id), cast(CurrentIdentity, SimpleNamespace(user=SimpleNamespace(id=uuid4(), role=UserRole.OWNER))), SimpleNamespace(role=UserRole.OWNER), db_session, CRMAppService(db_session)))
    assert response["locale"] == locale
    assert response["status"] in ("success", "unavailable")
    assert response.get("action") != "appointment_created"
    assert not db_session.new and not db_session.dirty


def test_copilot_today_agenda_is_not_treated_as_create_intent(db_session, monkeypatch):
    from types import SimpleNamespace
    from backend.app.models import UserRole
    from backend.app.routers.crm import CRMCopilotChatRequest, crm_copilot_chat

    company = _create_company(db_session, "agenda-reader")
    service = CRMAppService(db_session)
    client = service.create_client(company.id, {"first_name": "Marie", "last_name": "Tremblay"})
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    db_session.add(
        CRMAppointment(
            company_id=company.id,
            client_id=client.id,
            title="Physiotherapie probe",
            start_time=start,
            end_time=start + timedelta(minutes=30),
            duration_minutes=30,
            status="confirmed",
        )
    )
    db_session.commit()
    monkeypatch.setattr(
        "backend.app.routers.crm.ModuleEntitlementService",
        lambda session: SimpleNamespace(can_use_module=lambda *args: True),
    )
    response = asyncio.run(
        crm_copilot_chat(
            CRMCopilotChatRequest(message="mes rendez-vous aujourd'hui", locale="fr"),
            TenantContext(company.id),
            cast(CurrentIdentity, SimpleNamespace(user=SimpleNamespace(id=client.id, role=UserRole.OWNER))),
            SimpleNamespace(role=UserRole.OWNER),
            db_session,
            service,
        )
    )
    assert response["status"] == "success"
    assert response.get("action") != "appointment_not_created"
    assert any(item.get("title") == "Physiotherapie probe" for item in response.get("appointments") or [])


def test_booking_lock_precedes_combined_check(db_session, monkeypatch, combined_availability):
    company, client, _, start, _, _ = combined_availability
    service = CRMAppService(db_session)
    order = []
    monkeypatch.setattr(service, "_lock_appointment_writes", lambda tenant: order.append("lock"))

    async def conflict(*args, **kwargs):
        order.append("combined_read")
        return True, "GOOGLE_BUSY"

    monkeypatch.setattr(service._availability, "check_combined_conflict", conflict)
    appointment, error = asyncio.run(service.create_appointment(company.id, {
        "client_id": client.id, "start_time": start, "idempotency_key": "same-slot",
    }))
    assert order == ["lock", "combined_read"]
    assert appointment is None and error == "GOOGLE_BUSY"


def test_simultaneous_booking_attempts_do_not_duplicate_slot(db_session, monkeypatch, combined_availability):
    from sqlalchemy import select
    company, client, _, start, _, availability = combined_availability
    service = CRMAppService(db_session)
    service._availability = availability

    async def no_external_write(*args, **kwargs):
        return "not_configured", None

    monkeypatch.setattr(service, "_sync_to_external_calendar", no_external_write)

    async def attempts():
        return await asyncio.gather(*[service.create_appointment(company.id, {
            "client_id": client.id, "start_time": start, "idempotency_key": f"booking-{index}",
        }) for index in range(2)])

    results = asyncio.run(attempts())
    assert sum(appointment is not None for appointment, error in results) == 1
    assert sum(error is not None for appointment, error in results) == 1
    assert len(db_session.scalars(select(CRMAppointment).where(CRMAppointment.company_id == company.id)).all()) == 1


def test_postgresql_concurrent_authorized_same_slot(monkeypatch):
    import os
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import select
    from backend.app.models import CompanyMembership, User, UserRole
    url = os.environ.get("AVENQO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Isolated PostgreSQL integration URL required")
    engine = create_engine(url)
    assert engine.dialect.name == "postgresql"
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _create_company(session, f"pg-concurrency-{uuid4()}")
        user = User(company_id=company.id, first_name="Test", last_name="Owner", email=f"{uuid4()}@example.test",
            password_hash="non-login-test-hash", role=UserRole.OWNER, is_active=True)
        session.add(user)
        session.flush()
        session.add(CompanyMembership(company_id=company.id, user_id=user.id, role=UserRole.OWNER, is_active=True))
        client = CRMAppService(session).create_client(company.id, {"first_name": "Test", "last_name": "Client", "email": f"{uuid4()}@example.test"})
        company_id, user_id, client_id = company.id, user.id, client.id
        session.commit()
    barrier = threading.Barrier(2)
    start = datetime(2027, 2, 8, 15, tzinfo=timezone.utc)

    async def no_event_write(*args, **kwargs):
        return "not_configured", None

    monkeypatch.setattr(CRMAppService, "_sync_to_external_calendar", no_event_write)

    def book(index):
        with factory() as session:
            membership = session.scalar(select(CompanyMembership).where(CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user_id, CompanyMembership.is_active.is_(True)))
            assert membership is not None and membership.role == UserRole.OWNER
            barrier.wait(timeout=20)
            result, error = asyncio.run(CRMAppService(session).create_appointment(company_id, {
                "client_id": client_id, "start_time": start, "idempotency_key": f"pg-attempt-{index}",
            }))
            return result is not None, error

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(book, (1, 2)))
    assert sum(success for success, _ in results) == 1
    assert sum(error is not None for _, error in results) == 1
    with factory() as session:
        rows = session.scalars(select(CRMAppointment).where(CRMAppointment.company_id == company_id)).all()
        assert len(rows) == 1
    engine.dispose()


def test_ai_copilot_crm_tools_execution(db_session):
    """Validation de l'exécution sécurisée des outils IA par le Copilot."""
    company = _create_company(db_session, "tenant-copilot")
    crm_svc = CRMAppService(db_session)

    client = crm_svc.create_client(
        company_id=company.id,
        data={
            "first_name": "Helene",
            "last_name": "Bouchard",
            "email": "helene@example.ca",
        },
    )

    ctx = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id),
        user_id=uuid4(),
        permissions=frozenset(["ai:use"]),
        request_id="copilot-test-1",
        user_message="/confirm",
    )

    # 1. Vérification métriques KPI
    metrics_tool = GetCRMMetricsTool(db_session)
    metrics_res = asyncio.run(metrics_tool.run(ctx, CRMGenericArgs()))
    assert metrics_res.data["active_clients"] == 1

    # 2. Création de rendez-vous par l'IA
    create_tool = CreateAppointmentTool(db_session)
    future_time = datetime(2027, 2, 8, 10, tzinfo=ZoneInfo(company.timezone))

    create_res = asyncio.run(
        create_tool.run(
            ctx,
            CreateAppointmentArgs(
                client_name_or_id=str(client.id),
                title="Consultation IA",
                start_time=future_time.isoformat(),
                duration_minutes=45,
                    confirmed=True,
            ),
        )
    )
    assert create_res.success is True
    assert create_res.data["title"] == "Consultation IA"


def test_create_appointment_tool_requires_consent_after_explicit_user_request(db_session):
    company = _create_company(db_session, "tenant-explicit-booking")
    crm_svc = CRMAppService(db_session)
    ctx = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id),
        user_id=uuid4(),
        permissions=frozenset(["ai:use"]),
        request_id="explicit-booking-1",
        user_message="tu peu me prendre un rdv vous pour aujourd'hui au gym a 10h30 ? c'est le 14 octobre 2026",
    )
    arguments = CreateAppointmentArgs(
        client_name_or_id="vous",
        title="Gym",
        start_time=datetime(2026, 10, 14, 10, 30, tzinfo=ZoneInfo(company.timezone)).isoformat(),
        duration_minutes=60,
        service_name="gym",
        confirmed=False,
    )
    tool = CreateAppointmentTool(db_session)
    pending = asyncio.run(tool.run(ctx, arguments))
    assert pending.success is False
    assert pending.data["confirmation_required"] is True
    assert crm_svc.list_appointments(company.id, limit=10) == []

    # The executor supplies this flag only after validated user consent.
    create_res = asyncio.run(tool.run(ctx, arguments.model_copy(update={"confirmed": True})))
    assert create_res.success is True
    assert create_res.data["id"]
    assert create_res.data["title"] == "Gym"
    appointments = crm_svc.list_appointments(company.id, limit=10)
    assert len(appointments) == 1


def test_calendar_provider_abstractions():
    """Vérifie l'instanciation des providers de calendrier Google et Outlook."""
    google = GoogleCalendarProvider()
    assert google.provider_name == "google"

    outlook = OutlookCalendarProvider()
    assert outlook.provider_name == "outlook"


def test_search_appointments_merges_live_google_events_for_authenticated_staff(db_session, monkeypatch):
    company = _create_company(db_session, "tenant-voice-calendar-list")
    crm_svc = CRMAppService(db_session)
    client = crm_svc.create_client(company.id, {
        "first_name": "Pat", "last_name": "Client", "email": "pat@customer.ca",
    })
    start = datetime.now(timezone.utc) + timedelta(days=1)
    db_session.add(CRMAppointment(
        company_id=company.id,
        client_id=client.id,
        title="CRM only visit",
        start_time=start,
        end_time=start + timedelta(hours=1),
        duration_minutes=60,
        status="confirmed",
    ))
    db_session.add(CRMCalendarConnection(
        company_id=company.id,
        provider="google",
        account_email="staff@avenqo.ca",
        encrypted_credentials="encrypted",
        sync_status="connected",
    ))
    db_session.commit()

    async def _fake_list_google_events(self, company_id, *, start_time, end_time):
        assert company_id == company.id
        return [{
            "external_event_id": "gcal-event-1",
            "title": "Google private planning",
            "start_time": (start + timedelta(hours=3)).isoformat(),
            "end_time": (start + timedelta(hours=4)).isoformat(),
            "duration_minutes": 60,
            "location": "Montreal",
        }]

    monkeypatch.setattr(CRMAppService, "list_google_events", _fake_list_google_events)

    ctx = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id),
        user_id=uuid4(),
        permissions=frozenset({"ai:use", "crm:appointments:read"}),
        request_id="voice-cal-list",
        voice_path=True,
    )
    result = asyncio.run(SearchAppointmentsTool(db_session).run(ctx, SearchAppointmentsArgs(limit=20)))
    assert result.success is True
    titles = {row["title"] for row in result.data["appointments"]}
    assert "CRM only visit" in titles
    assert "Google private planning" in titles
    assert result.data["calendar_status"] == "connected"
    assert "google_calendar" in result.source_refs
    google_rows = [row for row in result.data["appointments"] if row.get("source") == "google_calendar"]
    assert google_rows and google_rows[0]["external_event_id"] == "gcal-event-1"


def test_search_appointments_forbids_public_customer_mode(db_session):
    from backend.app.voice.caller_scope import PUBLIC_VOICE_CALLER_PERMISSION

    company = _create_company(db_session, "tenant-public-calendar-deny")
    ctx = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id),
        user_id=uuid4(),
        permissions=frozenset({"ai:use", PUBLIC_VOICE_CALLER_PERMISSION}),
        request_id="public-cal-deny",
        voice_path=True,
    )
    result = asyncio.run(SearchAppointmentsTool(db_session).run(ctx, SearchAppointmentsArgs()))
    assert result.success is False
    assert result.data["count"] == 0
    assert result.data["error"] == "PRIVATE_APPOINTMENTS_FORBIDDEN"


def test_rescheduling_end_only_and_reactivation_cannot_double_book(db_session):
    company = _create_company(db_session, "reschedule-conflict")
    crm = CRMAppService(db_session)
    client = crm.create_client(company.id, {"first_name": "QA", "last_name": "Booking"})
    employee = crm.create_employee(company.id, {"name": "QA resource"})
    slot = datetime(2030, 1, 7, 15, tzinfo=timezone.utc)
    first, error = asyncio.run(crm.create_appointment(company.id, {
        "client_id": client.id, "employee_id": employee.id, "start_time": slot,
        "duration_minutes": 60, "industry_data": {"vehicle": "QA-only"},
    }))
    assert first is not None and error is None
    second, error = asyncio.run(crm.create_appointment(company.id, {
        "client_id": client.id, "employee_id": employee.id,
        "start_time": slot + timedelta(minutes=60), "duration_minutes": 60,
    }))
    assert second is not None and error is None
    changed, error = asyncio.run(crm.update_appointment(company.id, first.id, {
        "end_time": slot + timedelta(minutes=90),
    }))
    assert changed is None and error and "CRM_BUSY" in error
    assert first.duration_minutes == 60
    cancelled, error = asyncio.run(crm.update_appointment(company.id, first.id, {"status": "cancelled"}))
    assert cancelled is not None and error is None
    changed, error = asyncio.run(crm.update_appointment(company.id, first.id, {
        "end_time": slot + timedelta(minutes=90),
    }))
    assert changed is not None and error is None
    assert changed.duration_minutes == 90
    reactivated, error = asyncio.run(crm.update_appointment(company.id, first.id, {"status": "confirmed"}))
    assert reactivated is None and error and "CRM_BUSY" in error
    assert first.status == "cancelled"
    changed, error = asyncio.run(crm.update_appointment(company.id, first.id, {"industry_data": {"work_order": "QA-001"}}))
    assert changed is not None and error is None
    assert changed.industry_data == {"vehicle": "QA-only", "work_order": "QA-001"}
    assert changed.duration_minutes == 90


def test_appointment_interval_validation_and_service_edit(db_session):
    company = _create_company(db_session, "service-edit")
    crm = CRMAppService(db_session)
    client = crm.create_client(company.id, {"first_name": "QA", "last_name": "Client"})
    approved = crm.create_service(company.id, {"name": "Approved", "is_approved_by_owner": True, "is_published": True})
    draft = crm.create_service(company.id, {"name": "Draft"})
    start = datetime(2030, 1, 7, 15, tzinfo=timezone.utc)
    bad, error = asyncio.run(crm.create_appointment(company.id, {
        "client_id": client.id, "start_time": start, "end_time": start,
    }, check_conflicts=False))
    assert bad is None and error == "INVALID_INTERVAL"
    apt, error = asyncio.run(crm.create_appointment(company.id, {
        "client_id": client.id, "start_time": start,
    }))
    assert apt is not None and error is None
    bad, error = asyncio.run(crm.update_appointment(company.id, apt.id, {"service_id": draft.id}))
    assert bad is None and error == "SERVICE_NOT_APPROVED"
    updated, error = asyncio.run(crm.update_appointment(company.id, apt.id, {
        "service_id": approved.id, "end_time": start + timedelta(minutes=45),
    }))
    assert updated is not None and error is None
    assert updated.service_id == approved.id and updated.duration_minutes == 45
    from backend.app.routers.crm import UpdateAppointmentRequest
    assert UpdateAppointmentRequest(service_id=approved.id).model_dump(exclude_unset=True) == {"service_id": approved.id}


def test_restaurant_booking_context_and_metadata_are_tenant_specific(db_session):
    from backend.app.services.crm_booking_context import booking_context
    restaurant = _create_company(db_session, "qa-restaurant")
    restaurant.sector_code = "restaurant"
    garage = _create_company(db_session, "qa-garage")
    garage.sector_code = "auto"
    db_session.commit()
    assert [f["key"] for f in booking_context(db_session, restaurant.id)["fields"]] == ["party_size"]
    assert [f["key"] for f in booking_context(db_session, garage.id)["fields"]] == ["vehicle_reference", "work_order"]
    crm = CRMAppService(db_session)
    client = crm.create_client(restaurant.id, {"first_name": "QA", "last_name": "Guest"})
    payload = {"client_id": client.id, "start_time": datetime(2030, 1, 7, 15, tzinfo=timezone.utc)}
    bad, error = asyncio.run(crm.create_appointment(restaurant.id, {**payload, "industry_data": {"party_size": 0}}))
    assert bad is None and error == "INVALID_BOOKING_METADATA"
    appointment, error = asyncio.run(crm.create_appointment(restaurant.id, {**payload, "industry_data": {"party_size": 4}}))
    assert appointment is not None and error is None
    assert appointment.industry_data["party_size"] == 4
    updated, error = asyncio.run(crm.update_appointment(restaurant.id, appointment.id, {"industry_data": {"party_size": 6}}))
    assert updated is not None and error is None and updated.industry_data["party_size"] == 6
