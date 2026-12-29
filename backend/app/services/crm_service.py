"""Core business service for Avenqo CRM AI operations and tenant data management."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from dataclasses import dataclass
import logging
import re
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, desc, func, or_, select, text
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.services.tenant_locale_service import get_company_locale
from backend.app.models.crm import (
    CRMActivity,
    CRMActivityLog,
    CRMAppointment,
    CRMAutomation,
    CRMCalendarConnection,
    CRMClient,
    CRMCommunication,
    CRMEmployee,
    CRMNote,
    CRMOpportunity,
    CRMPipeline,
    CRMPipelineStage,
    CRMService as CRMServiceModel,
)
from backend.app.models.company import Company
from backend.app.services.calendar.base import (
    CalendarEventData,
    CalendarProviderError,
    CalendarTokenRevokedError,
    CalendarTokenTransientError,
    requires_calendar_reconnect,
)
from backend.app.services.calendar.google_provider import GoogleCalendarProvider
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher
from backend.app.services.crm_availability_service import AvailabilityUnavailable, CRMAvailabilityService
from backend.app.services.crm_notification_service import CRMNotificationService
from backend.app.services.crm_recipient_policy import evaluate_crm_recipient, is_test_email

logger = logging.getLogger(__name__)


def _tenant_month_bounds(now: datetime, timezone_name: str | None) -> tuple[datetime, datetime]:
    try:
        tenant_timezone = ZoneInfo(timezone_name or "UTC")
    except ZoneInfoNotFoundError:
        tenant_timezone = timezone.utc
    local_now = now.astimezone(tenant_timezone)
    start_local = datetime(local_now.year, local_now.month, 1, tzinfo=tenant_timezone)
    if local_now.month == 12:
        next_local = datetime(local_now.year + 1, 1, 1, tzinfo=tenant_timezone)
    else:
        next_local = datetime(local_now.year, local_now.month + 1, 1, tzinfo=tenant_timezone)
    return start_local.astimezone(timezone.utc), next_local.astimezone(timezone.utc)


def _client_preferred_language(session: Session, company_id: UUID, data: dict[str, Any]) -> str:
    """Use the client's explicit locale, else the tenant profile. Never invent en/fr from country."""

    explicit = data.get("preferred_language")
    if explicit:
        return str(explicit).strip()
    return get_company_locale(session, company_id) or "fr"


@dataclass(frozen=True, slots=True)
class AppointmentMutationResult:
    appointment: CRMAppointment | None
    calendar_sync: str
    error: str | None = None


class CRMService:
    """Enterprise multi-tenant CRM management service."""

    def __init__(self, session: Session, cipher: ConnectorSecretCipher | None = None) -> None:
        self._session = session
        self._cipher = cipher
        self._availability = CRMAvailabilityService(session, cipher)

    # --- KPI Metrics ---

    def get_kpis(self, company_id: UUID) -> dict[str, Any]:
        """Calculates real tenant KPI metrics directly from database records."""
        now = datetime.now(timezone.utc)
        tenant_timezone = self._session.scalar(
            select(Company.timezone).where(Company.id == company_id)
        )
        start_of_month, start_of_next_month = _tenant_month_bounds(now, tenant_timezone)
        # 1. Active clients count
        active_clients = self._session.scalar(
            select(func.count(CRMClient.id)).where(
                CRMClient.company_id == company_id,
                CRMClient.is_deleted.is_(False),
                CRMClient.status == "active",
            )
        ) or 0

        # 2. Appointments this month
        apts_this_month = self._session.scalar(
            select(func.count(CRMAppointment.id)).where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status != "cancelled",
                CRMAppointment.start_time >= start_of_month,
                CRMAppointment.start_time < start_of_next_month,
            )
        ) or 0

        # 3. Attendance rate
        completed_count = self._session.scalar(
            select(func.count(CRMAppointment.id)).where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status == "completed",
            )
        ) or 0

        no_show_count = self._session.scalar(
            select(func.count(CRMAppointment.id)).where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status == "no_show",
            )
        ) or 0

        total_tracked = completed_count + no_show_count
        attendance_rate = round((completed_count / total_tracked * 100), 1) if total_tracked > 0 else None

        # 4. Total revenue generated (completed appointments + won opportunities)
        apt_revenue = self._session.scalar(
            select(func.sum(CRMAppointment.price)).where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status.in_(["completed", "confirmed"]),
            )
        ) or 0.0

        won_opp_revenue = self._session.scalar(
            select(func.sum(CRMOpportunity.amount)).where(
                CRMOpportunity.company_id == company_id,
                CRMOpportunity.stage == "closed_won",
            )
        ) or 0.0

        total_revenue = float(apt_revenue) + float(won_opp_revenue)

        return {
            "active_clients": active_clients,
            "appointments_this_month": apts_this_month,
            "attendance_rate_percent": attendance_rate,
            "attendance_tracked_count": total_tracked,
            "total_revenue_generated": round(total_revenue, 2),
            "currency": "CAD",
        }

    # --- Client Management ---

    def list_clients(
        self,
        company_id: UUID,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CRMClient]:
        query = select(CRMClient).where(
            CRMClient.company_id == company_id,
            CRMClient.is_deleted.is_(False),
        )
        if status:
            query = query.where(CRMClient.status == status)
        if search:
            pat = f"%{search.strip()}%"
            query = query.where(
                or_(
                    CRMClient.first_name.ilike(pat),
                    CRMClient.last_name.ilike(pat),
                    (CRMClient.first_name + " " + CRMClient.last_name).ilike(pat),
                    CRMClient.email.ilike(pat),
                    CRMClient.phone.ilike(pat),
                    CRMClient.company_name.ilike(pat),
                )
            )
        query = query.order_by(CRMClient.created_at.desc()).offset(offset).limit(limit)
        return list(self._session.scalars(query).all())

    def get_client(self, company_id: UUID, client_id: UUID) -> CRMClient | None:
        return self._session.scalars(
            select(CRMClient).where(
                CRMClient.id == client_id,
                CRMClient.company_id == company_id,
                CRMClient.is_deleted.is_(False),
            )
        ).first()

    _REFERENCE_MODELS = {
        "client_id": (CRMClient, "Le client spécifié n'existe pas."),
        "service_id": (CRMServiceModel, "Le service spécifié n'existe pas."),
        "employee_id": (CRMEmployee, "L'employé spécifié n'existe pas."),
        "appointment_id": (CRMAppointment, "Le rendez-vous spécifié n'existe pas."),
    }

    def _owned(self, model: Any, record_id: Any, company_id: UUID) -> Any:
        if record_id is None:
            return None
        if isinstance(record_id, str):
            try:
                record_id = UUID(record_id)
            except Exception:
                pass
        record = self._session.get(model, record_id)
        return record if record is not None and record.company_id == company_id else None

    def _foreign_reference_error(self, company_id: UUID, data: dict[str, Any]) -> str | None:
        for key, (model, message) in self._REFERENCE_MODELS.items():
            val = data.get(key)
            if (
                val is not None
                and str(val).strip() != ""
                and str(val).strip().lower() not in {"none", "null"}
                and self._owned(model, val, company_id) is None
            ):
                return message
        return None

    def resolve_client_for_appointment(
        self,
        company_id: UUID,
        identifier: str,
        *,
        email: str | None = None,
        phone: str | None = None,
    ) -> tuple[CRMClient | None, str | None]:
        """Resolve only an exact ID/email/phone or one unique CRM name match."""
        explicit_email = (email or "").strip().lower()
        identifier_email = identifier.strip().lower() if "@" in identifier else ""
        normalized_email = explicit_email or identifier_email
        if normalized_email:
            if not self.is_valid_customer_email(normalized_email):
                return None, "L'adresse courriel du client est invalide."
            client = self._session.scalars(
                select(CRMClient).where(
                    CRMClient.company_id == company_id,
                    func.lower(CRMClient.email) == normalized_email,
                    CRMClient.is_deleted.is_(False),
                )
            ).first()
            if client:
                return client, None
            return None, "Aucun client ne correspond à cette adresse courriel. Demandez le bon dossier client."

        explicit_phone = (phone or "").strip()
        identifier_phone = identifier.strip() if self._normalize_phone(identifier) else ""
        normalized_phone = self._normalize_phone(explicit_phone or identifier_phone)
        if explicit_phone or identifier_phone:
            candidates = [
                client
                for client in self.list_clients(company_id, limit=500)
                if self._normalize_phone(client.phone) == normalized_phone
            ]
            if len(candidates) == 1:
                return candidates[0], None
            return None, "Aucun client unique ne correspond à ce numéro de téléphone."

        candidates = self.list_clients(company_id, search=identifier, limit=20)
        if len(candidates) == 1:
            return candidates[0], None
        if len(candidates) > 1:
            return None, "Plusieurs clients correspondent. Demandez l'adresse courriel ou le téléphone."
        return None, "Client introuvable. Demandez l'adresse courriel réelle avant de créer le rendez-vous."

    def create_client(self, company_id: UUID, data: dict[str, Any], actor_name: str = "Utilisateur") -> CRMClient:
        email = str(data.get("email") or "").strip().lower() or None
        phone = self._normalize_phone(data.get("phone"))
        existing = self._find_existing_client(company_id, email=email, phone=phone)
        if existing:
            return existing

        client = CRMClient(
            company_id=company_id,
            first_name=data["first_name"].strip(),
            last_name=data["last_name"].strip(),
            email=email or "",
            phone=phone,
            preferred_language=_client_preferred_language(self._session, company_id, data),
            company_name=data.get("company_name"),
            industry_type=data.get("industry_type", "general"),
            industry_metadata=data.get("industry_metadata", {}),
            status=data.get("status", "active"),
            tags=data.get("tags", []),
        )
        self._session.add(client)
        self._session.flush()

        self._log_activity(
            company_id,
            entity_type="client",
            entity_id=client.id,
            action="create",
            actor_name=actor_name,
            details={"name": client.full_name, "email": client.email},
        )
        self._session.commit()
        return client

    @staticmethod
    def _normalize_phone(phone: Any) -> str | None:
        digits = "".join(character for character in str(phone or "") if character.isdigit())
        return digits or None

    @staticmethod
    def is_valid_customer_email(email: str | None) -> bool:
        return not is_test_email(email)

    def _find_existing_client(
        self,
        company_id: UUID,
        *,
        email: str | None = None,
        phone: str | None = None,
    ) -> CRMClient | None:
        query = select(CRMClient).where(
            CRMClient.company_id == company_id,
            CRMClient.is_deleted.is_(False),
        )
        candidates = list(self._session.scalars(query).all())
        for client in candidates:
            if email and client.email and client.email.strip().lower() == email:
                return client
            if phone and self._normalize_phone(client.phone) == phone:
                return client
        return None

    def update_client(self, company_id: UUID, client_id: UUID, data: dict[str, Any], actor_name: str = "Utilisateur") -> CRMClient | None:
        client = self.get_client(company_id, client_id)
        if not client:
            return None

        for field in ["first_name", "last_name", "email", "phone", "preferred_language", "company_name", "industry_type", "status"]:
            if field in data and data[field] is not None:
                setattr(client, field, data[field])
        if "industry_metadata" in data:
            client.industry_metadata = data["industry_metadata"]
        if "tags" in data:
            client.tags = data["tags"]

        self._log_activity(
            company_id,
            entity_type="client",
            entity_id=client.id,
            action="update",
            actor_name=actor_name,
            details=data,
        )
        self._session.commit()
        return client

    def get_client_360(self, company_id: UUID, client_id: UUID) -> dict[str, Any] | None:
        """Assembles complete Client 360 profile: details, appointments, notes, communications and revenue."""
        client = self.get_client(company_id, client_id)
        if not client:
            return None

        # Appointments
        apts = list(
            self._session.scalars(
                select(CRMAppointment)
                .where(
                    CRMAppointment.company_id == company_id,
                    CRMAppointment.client_id == client_id,
                    CRMAppointment.is_deleted.is_(False),
                )
                .order_by(CRMAppointment.start_time.desc())
            ).all()
        )

        # Notes
        notes = list(
            self._session.scalars(
                select(CRMNote)
                .where(
                    CRMNote.company_id == company_id,
                    CRMNote.client_id == client_id,
                )
                .order_by(CRMNote.created_at.desc())
            ).all()
        )

        # Communications
        comms = list(
            self._session.scalars(
                select(CRMCommunication)
                .where(
                    CRMCommunication.company_id == company_id,
                    CRMCommunication.client_id == client_id,
                )
                .order_by(CRMCommunication.sent_at.desc())
            ).all()
        )

        total_spent = sum(a.price for a in apts if a.status in {"completed", "confirmed"})

        return {
            "client": {
                "id": str(client.id),
                "full_name": client.full_name,
                "first_name": client.first_name,
                "last_name": client.last_name,
                "email": client.email,
                "phone": client.phone,
                "preferred_language": client.preferred_language,
                "company_name": client.company_name,
                "industry_type": client.industry_type,
                "industry_metadata": client.industry_metadata,
                "status": client.status,
                "tags": client.tags,
                "attendance_rate": client.attendance_rate,
                "created_at": client.created_at.isoformat(),
            },
            "metrics": {
                "total_appointments": len(apts),
                "completed_appointments": sum(1 for a in apts if a.status == "completed"),
                "total_spent": round(total_spent, 2),
            },
            "appointments": [
                {
                    "id": str(a.id),
                    "title": a.title,
                    "start_time": a.start_time.isoformat(),
                    "end_time": a.end_time.isoformat(),
                    "status": a.status,
                    "price": a.price,
                    "notes": a.notes,
                }
                for a in apts
            ],
            "notes": [
                {
                    "id": str(n.id),
                    "author_name": n.author_name,
                    "content": n.content,
                    "pinned": n.pinned,
                    "created_at": n.created_at.isoformat(),
                }
                for n in notes
            ],
            "communications": [
                {
                    "id": str(c.id),
                    "channel": c.channel,
                    "direction": c.direction,
                    "subject": c.subject,
                    "content": c.content,
                    "status": c.status,
                    "sent_at": c.sent_at.isoformat(),
                }
                for c in comms
            ],
        }

    # --- Appointment Management ---

    def list_appointments(
        self,
        company_id: UUID,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        status: str | None = None,
        employee_id: UUID | None = None,
        client_id: UUID | None = None,
        search: str | None = None,
        limit: int | None = None,
        starting_before: datetime | None = None,
    ) -> list[dict[str, Any]]:
        query = select(CRMAppointment).where(
            CRMAppointment.company_id == company_id,
            CRMAppointment.is_deleted.is_(False),
        )
        if start_date:
            query = query.where(CRMAppointment.start_time >= start_date)
        if starting_before:
            query = query.where(CRMAppointment.start_time < starting_before)
        if end_date:
            query = query.where(CRMAppointment.end_time <= end_date)
        if status:
            query = query.where(CRMAppointment.status == status)
        if employee_id:
            query = query.where(CRMAppointment.employee_id == employee_id)
        if client_id:
            query = query.where(CRMAppointment.client_id == client_id)

        query = query.order_by(CRMAppointment.start_time.asc())
        if limit is not None:
            query = query.limit(min(max(limit, 1), 500))
        apts = list(self._session.scalars(query).all())

        results = []
        for a in apts:
            client = self._owned(CRMClient, a.client_id, company_id)
            service = self._owned(CRMServiceModel, a.service_id, company_id)
            employee = self._owned(CRMEmployee, a.employee_id, company_id)

            if search:
                needle = search.strip().lower()
                searchable = " ".join(
                    value.lower()
                    for value in (
                        a.title,
                        a.notes or "",
                        client.full_name if client else "",
                        service.name if service else "",
                    )
                )
                if needle not in searchable:
                    continue

            results.append({
                "id": str(a.id),
                "client_id": str(a.client_id),
                "client_name": client.full_name if client else "Client Inconnu",
                "client_phone": client.phone if client else None,
                "client_email": client.email if client else None,
                "service_id": str(a.service_id) if a.service_id else None,
                "service_name": service.name if service else None,
                "employee_id": str(a.employee_id) if a.employee_id else None,
                "employee_name": employee.name if employee else "Non assigné",
                "employee_color": employee.color_hex if employee else "#00D4FF",
                "title": a.title,
                "start_time": a.start_time.isoformat(),
                "end_time": a.end_time.isoformat(),
                "duration_minutes": a.duration_minutes,
                "status": a.status,
                "price": a.price,
                "currency": a.currency,
                "notes": a.notes,
                "industry_data": a.industry_data,
                "calendar_provider": a.calendar_provider,
                "external_event_id": a.external_event_id,
            })
        return results

    async def create_appointment(
        self,
        company_id: UUID,
        data: dict[str, Any],
        actor_name: str = "Utilisateur",
        check_conflicts: bool = True,
    ) -> tuple[CRMAppointment | None, str | None]:
        """Creates appointment with conflict detection and external Google Calendar synchronization."""
        try:
            start_time = self._availability.normalize(company_id, data["start_time"])
            duration = data.get("duration_minutes", 60)
            end_time = self._availability.normalize(company_id, data["end_time"]) if data.get("end_time") else (start_time + timedelta(minutes=duration))
        except (AvailabilityUnavailable, TypeError, ValueError) as exc:
            return None, str(exc) if isinstance(exc, AvailabilityUnavailable) else "INVALID_INTERVAL"
        actual_minutes = (end_time - start_time).total_seconds() / 60
        if not 1 <= actual_minutes <= 480 or not actual_minutes.is_integer():
            return None, "INVALID_INTERVAL"
        duration = int(actual_minutes)
        service_id = data.get("service_id")
        if service_id and (str(service_id).strip() == "" or str(service_id).strip().lower() in {"none", "null"}):
            service_id = None
            data["service_id"] = None
        employee_id = data.get("employee_id")
        if employee_id and (str(employee_id).strip() == "" or str(employee_id).strip().lower() in {"none", "null"}):
            employee_id = None
            data["employee_id"] = None
        reference_error = self._foreign_reference_error(company_id, data)
        if reference_error:
            return None, reference_error

        if service_id:
            svc_obj = self._owned(CRMServiceModel, service_id, company_id)
            if not svc_obj or not svc_obj.is_active or not svc_obj.is_approved_by_owner or not svc_obj.is_published:
                return None, "Cette prestation n'a pas été approuvée et publiée par le propriétaire pour la réservation commerciale."

        idempotency_key = str(data.get("idempotency_key") or "").strip() or None
        if idempotency_key:
            existing = self._session.scalar(
                select(CRMAppointment).where(
                    CRMAppointment.company_id == company_id,
                    CRMAppointment.idempotency_key == idempotency_key,
                    CRMAppointment.is_deleted.is_(False),
                )
            )
            if existing:
                return existing, None

        await self._acquire_appointment_lock(company_id)

        if idempotency_key:
            existing = self._session.scalar(select(CRMAppointment).where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.idempotency_key == idempotency_key,
                CRMAppointment.is_deleted.is_(False),
            ))
            if existing:
                return existing, None

        if check_conflicts:
            try:
                has_conflict, reason = await self._availability.check_booking_conflict(
                    company_id,
                    start_time,
                    end_time,
                    employee_id,
                    data.get("service_id"),
                    allow_unconfigured_hours=True,
                )
            except AvailabilityUnavailable as exc:
                return None, str(exc)
            if has_conflict:
                return None, reason or "Conflit d'horaire détecté."

        # Verify client exists
        client = self.get_client(company_id, data["client_id"])
        if not client:
            return None, "Le client spécifié n'existe pas."

        # Resolve price from service if not provided
        price = data.get("price", 0.0)
        title = data.get("title")
        if data.get("service_id"):
            try:
                svc_id = UUID(str(data["service_id"]))
            except Exception:
                svc_id = None
            svc = self._session.get(CRMServiceModel, svc_id) if svc_id else None
            if svc and svc.company_id == company_id:
                if price == 0.0:
                    price = svc.price
                if not title:
                    title = f"{svc.name} - {client.full_name}"

        if not title:
            title = f"Rendez-vous - {client.full_name}"

        raw_industry_data = data.get("industry_data")
        from backend.app.services.crm_booking_context import booking_metadata_error

        metadata_error = booking_metadata_error(self._session, company_id, raw_industry_data)
        if metadata_error:
            return None, metadata_error
        appointment = CRMAppointment(
            company_id=company_id,
            client_id=UUID(str(data["client_id"])) if isinstance(data.get("client_id"), (str, UUID)) else data.get("client_id"),
            service_id=UUID(str(data["service_id"])) if data.get("service_id") and isinstance(data["service_id"], (str, UUID)) else None,
            employee_id=UUID(str(employee_id)) if employee_id and isinstance(employee_id, (str, UUID)) else None,
            title=title,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=duration,
            status=data.get("status", "confirmed"),
            price=price,
            currency=data.get("currency", "CAD"),
            notes=data.get("notes"),
            industry_data=(raw_industry_data if isinstance(raw_industry_data, dict) else {}),
            idempotency_key=idempotency_key,
        )
        self._session.add(appointment)
        self._session.flush()

        # External Calendar Sync (Google Calendar). CRM row stays even if sync fails.
        calendar_sync, sync_error = await self._sync_to_external_calendar(
            company_id, appointment, client, action="create"
        )
        self._record_calendar_sync_state(appointment, calendar_sync, sync_error)
        await CRMNotificationService(self._session).record_appointment_event(
            company_id, appointment, client, "created"
        )

        # Increment client appointment count
        client.appointments_count += 1

        self._log_activity(
            company_id,
            entity_type="appointment",
            entity_id=appointment.id,
            action="create",
            actor_name=actor_name,
            details={
                "title": appointment.title,
                "start": appointment.start_time.isoformat(),
                "calendar_sync": calendar_sync,
            },
        )
        self._session.commit()
        return appointment, None

    def _lock_appointment_writes(self, company_id: UUID) -> None:
        """Serialize tenant appointment changes across Postgres app workers."""
        if self._session.get_bind().dialect.name == "postgresql":
            self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                {"lock_key": f"crm_appointments:{company_id}"},
            )

    async def _acquire_appointment_lock(self, company_id: UUID) -> None:
        if self._session.get_bind().dialect.name == "postgresql":
            import asyncio
            await asyncio.to_thread(self._lock_appointment_writes, company_id)
        else:
            self._lock_appointment_writes(company_id)

    async def update_appointment(
        self,
        company_id: UUID,
        appointment_id: UUID,
        data: dict[str, Any],
        actor_name: str = "Utilisateur",
        check_conflicts: bool = True,
    ) -> tuple[CRMAppointment | None, str | None]:
        await self._acquire_appointment_lock(company_id)
        apt = self._session.scalars(
            select(CRMAppointment).where(
                CRMAppointment.id == appointment_id,
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
            )
        ).first()
        if not apt:
            return None, "Rendez-vous introuvable."
        reference_error = self._foreign_reference_error(company_id, data)
        if reference_error:
            return None, reference_error

        from backend.app.services.crm_booking_context import booking_metadata_error

        metadata_error = booking_metadata_error(self._session, company_id, data.get("industry_data"))
        if metadata_error:
            return None, metadata_error

        # Retain the stored interval for a metadata-only edit. Normalize explicit
        # timestamps and validate every path that can introduce a booking conflict.
        supplied_start = data.get("start_time") or apt.start_time
        if data.get("start_time") is None and supplied_start.tzinfo is None:
            supplied_start = supplied_start.replace(tzinfo=timezone.utc)
        try:
            start_time = self._availability.normalize(company_id, supplied_start)
            duration = data.get("duration_minutes")
            if duration is None:
                duration = apt.duration_minutes
            if data.get("end_time") is not None:
                end_time = self._availability.normalize(company_id, data["end_time"])
            elif data.get("start_time") is not None or data.get("duration_minutes") is not None:
                end_time = start_time + timedelta(minutes=duration)
            else:
                stored_end = apt.end_time
                end_time = self._availability.normalize(
                    company_id, stored_end if stored_end.tzinfo else stored_end.replace(tzinfo=timezone.utc)
                )
        except (AvailabilityUnavailable, TypeError, ValueError) as exc:
            return None, str(exc) if isinstance(exc, AvailabilityUnavailable) else "INVALID_INTERVAL"
        actual_minutes = (end_time - start_time).total_seconds() / 60
        if not 1 <= actual_minutes <= 480 or not actual_minutes.is_integer():
            return None, "INVALID_INTERVAL"
        duration = int(actual_minutes)
        emp_id = data.get("employee_id", apt.employee_id)
        service_id = data.get("service_id", apt.service_id)
        if "service_id" in data and service_id is not None and service_id != apt.service_id:
            selected = self._owned(CRMServiceModel, service_id, company_id)
            if not selected or not selected.is_active or not selected.is_approved_by_owner or not selected.is_published:
                return None, "SERVICE_NOT_APPROVED"
        active_statuses = {"confirmed", "pending", "blocked"}
        next_status = data.get("status", apt.status)
        if next_status not in active_statuses | {"cancelled", "completed", "no_show"}:
            return None, "INVALID_APPOINTMENT_STATUS"
        schedule_changed = any(key in data for key in ("start_time", "end_time", "employee_id", "duration_minutes", "service_id"))
        reactivated = apt.status not in active_statuses and next_status in active_statuses
        if check_conflicts and next_status in active_statuses and (schedule_changed or reactivated):
            try:
                has_conflict, reason = await self._availability.check_booking_conflict(
                    company_id, start_time, end_time, emp_id, service_id,
                    exclude_appointment_id=appointment_id,
                    allow_unconfigured_hours=True,
                )
            except AvailabilityUnavailable as exc:
                return None, str(exc)
            if has_conflict:
                return None, reason or "Conflit d'horaire détecté pour ce déplacement."

        apt.start_time = start_time
        apt.end_time = end_time
        apt.duration_minutes = duration
        if "employee_id" in data:
            apt.employee_id = UUID(str(emp_id)) if emp_id else None
        if "service_id" in data:
            apt.service_id = UUID(str(service_id)) if service_id else None
        if "status" in data:
            apt.status = data["status"]
        if "notes" in data:
            apt.notes = data["notes"]
        if data.get("price") is not None:
            apt.price = data["price"]
        if data.get("title") is not None:
            apt.title = data["title"]
        if isinstance(data.get("industry_data"), dict):
            # Merge explicit changes; an empty form must not erase historic data.
            apt.industry_data = {**(apt.industry_data or {}), **data["industry_data"]}

        client = self.get_client(company_id, apt.client_id)
        if client:
            calendar_sync, sync_error = await self._sync_to_external_calendar(
                company_id, apt, client, action="update"
            )
            if calendar_sync == "failed":
                self._session.rollback()
                return None, sync_error or "Google Calendar did not confirm the update."
            await CRMNotificationService(self._session).record_appointment_event(
                company_id, apt, client, "updated"
            )

        self._log_activity(
            company_id,
            entity_type="appointment",
            entity_id=apt.id,
            action="update",
            actor_name=actor_name,
            details=data,
        )
        self._session.commit()
        return apt, None

    async def cancel_appointment(
        self,
        company_id: UUID,
        appointment_id: UUID,
        actor_name: str = "Utilisateur",
    ) -> bool:
        result = await self.cancel_appointment_detailed(company_id, appointment_id, actor_name)
        return result.appointment is not None and result.calendar_sync != "failed"

    async def cancel_appointment_detailed(
        self,
        company_id: UUID,
        appointment_id: UUID,
        actor_name: str = "Utilisateur",
    ) -> AppointmentMutationResult:
        await self._acquire_appointment_lock(company_id)
        apt = self._session.scalars(
            select(CRMAppointment).where(
                CRMAppointment.id == appointment_id,
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
            )
        ).first()
        if not apt:
            return AppointmentMutationResult(None, "not_found", "Rendez-vous introuvable.")

        if apt.status == "cancelled" and not apt.external_event_id:
            return AppointmentMutationResult(apt, "already_cancelled")

        original_external_event_id = apt.external_event_id
        calendar_connection = self.get_calendar_connection(company_id)
        original_calendar_id = calendar_connection.calendar_id if calendar_connection else None
        apt.status = "cancelled"

        client = self.get_client(company_id, apt.client_id)
        calendar_sync = "not_configured"
        sync_error = None
        if client:
            calendar_sync, sync_error = await self._sync_to_external_calendar(
                company_id, apt, client, action="delete"
            )
            if calendar_sync == "failed":
                self._session.rollback()
                return AppointmentMutationResult(None, calendar_sync, sync_error)
            await CRMNotificationService(self._session).record_appointment_event(
                company_id, apt, client, "cancelled"
            )

        self._log_activity(
            company_id,
            entity_type="appointment",
            entity_id=apt.id,
            action="cancel",
            actor_name=actor_name,
            details={"status": "cancelled", "calendar_sync": calendar_sync,
                     "external_event_id": original_external_event_id, "calendar_id": original_calendar_id},
        )
        self._session.commit()
        return AppointmentMutationResult(apt, calendar_sync, sync_error)

    async def delete_appointment(
        self,
        company_id: UUID,
        appointment_id: UUID,
        actor_name: str = "Utilisateur",
    ) -> AppointmentMutationResult:
        await self._acquire_appointment_lock(company_id)
        apt = self._session.scalars(
            select(CRMAppointment).where(
                CRMAppointment.id == appointment_id,
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
            )
        ).first()
        if not apt:
            return AppointmentMutationResult(None, "not_found", "Rendez-vous introuvable.")

        client = self.get_client(company_id, apt.client_id)
        if client:
            calendar_sync, sync_error = await self._sync_to_external_calendar(
                company_id, apt, client, action="delete"
            )
            if sync_error:
                return AppointmentMutationResult(apt, calendar_sync, sync_error)

        apt.is_deleted = True
        apt.status = "cancelled"
        self._log_activity(
            company_id,
            entity_type="appointment",
            entity_id=apt.id,
            action="delete",
            actor_name=actor_name,
            details={"permanent": True, "calendar_sync": "deleted"},
        )
        self._session.commit()
        return AppointmentMutationResult(apt, "deleted")

    def _record_calendar_sync_state(
        self,
        appointment: CRMAppointment,
        calendar_sync: str,
        sync_error: str | None,
    ) -> None:
        """Record calendar sync on the instance / return path — never in industry_data."""
        setattr(appointment, "_calendar_sync", calendar_sync)
        setattr(appointment, "_calendar_sync_error", sync_error)

    @staticmethod
    def calendar_sync_state(appointment: CRMAppointment) -> tuple[str, str | None]:
        """Dedicated calendar-sync signal. industry_data remains the tenant industry bag."""
        status = getattr(appointment, "_calendar_sync", None)
        if status:
            return str(status), getattr(appointment, "_calendar_sync_error", None)
        if appointment.external_event_id:
            return "synced", None
        return "not_configured", None

    # --- External Calendar Sync Helper ---

    @staticmethod
    def _google_event_datetime(event: dict[str, Any], field: str) -> datetime | None:
        value = (event.get(field) or {}).get("dateTime")
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed

    async def sync_from_google(
        self,
        company_id: UUID,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, int]:
        """Reconcile Google events into tenant CRM records without inventing clients."""
        conn = self._session.scalar(
            select(CRMCalendarConnection).where(
                CRMCalendarConnection.company_id == company_id,
                CRMCalendarConnection.provider == "google",
                CRMCalendarConnection.sync_status.in_(("connected", "syncing", "error")),
            )
        )
        if conn is None or self._cipher is None:
            raise CalendarProviderError("Google Calendar non connecté.")

        now = datetime.now(timezone.utc)
        start_time = start_time or now - timedelta(days=30)
        end_time = end_time or now + timedelta(days=365)
        settings = get_settings()
        provider = GoogleCalendarProvider(
            settings.google_calendar_client_id,
            settings.google_calendar_client_secret,
            settings.google_calendar_redirect_uri,
        )
        credentials = self._cipher.decrypt(conn.encrypted_credentials)
        conn.sync_status = "syncing"
        self._session.commit()
        try:
            try:
                events = await provider.list_events(credentials, start_time, end_time, conn.calendar_id)
            except CalendarProviderError as exc:
                refresh_token = credentials.get("refresh_token")
                if "401" not in str(exc) or not refresh_token:
                    raise
                try:
                    refreshed = await provider.refresh_access_token(str(refresh_token))
                    credentials = {**credentials, **refreshed, "refresh_token": refresh_token}
                    conn.encrypted_credentials = self._cipher.encrypt(credentials)
                    events = await provider.list_events(credentials, start_time, end_time, conn.calendar_id)
                except CalendarTokenRevokedError:
                    conn.sync_status = "error"
                    conn.sync_error = "Google token expired or revoked. Please reconnect."
                    self._session.commit()
                    logger.warning(
                        "Google Calendar token revoked during sync_from_google. Reconnection required.",
                        extra={"company_id": str(company_id), "provider": "google"},
                    )
                    raise

            stats = {"fetched": len(events), "created": 0, "updated": 0, "cancelled": 0, "skipped": 0}
            await self._acquire_appointment_lock(company_id)
            for event in events:
                event_id = str(event.get("id") or "").strip()
                if not event_id:
                    stats["skipped"] += 1
                    continue
                existing = self._session.scalar(
                    select(CRMAppointment).where(
                        CRMAppointment.company_id == company_id,
                        CRMAppointment.calendar_provider == "google",
                        CRMAppointment.external_event_id == event_id,
                    )
                )
                cancelled = event.get("status") == "cancelled"
                if existing is not None:
                    if existing.is_deleted:
                        stats["skipped"] += 1
                        continue
                    if cancelled:
                        if existing.status != "cancelled":
                            existing.status = "cancelled"
                            stats["cancelled"] += 1
                        continue
                    start = self._google_event_datetime(event, "start")
                    end = self._google_event_datetime(event, "end")
                    if start is None or end is None or end <= start:
                        stats["skipped"] += 1
                        continue
                    existing.title = str(event.get("summary") or existing.title)
                    existing.start_time = start
                    existing.end_time = end
                    existing.duration_minutes = max(int((end - start).total_seconds() // 60), 1)
                    existing.notes = event.get("description") or existing.notes
                    existing.status = "confirmed"
                    stats["updated"] += 1
                    continue
                if cancelled:
                    stats["skipped"] += 1
                    continue
                start = self._google_event_datetime(event, "start")
                end = self._google_event_datetime(event, "end")
                if start is None or end is None or end <= start:
                    stats["skipped"] += 1
                    continue
                attendee_emails = {
                    str(attendee.get("email") or "").strip().lower()
                    for attendee in event.get("attendees") or []
                    if attendee.get("email")
                }
                attendee_emails.discard(conn.account_email.strip().lower())
                clients = list(
                    self._session.scalars(
                        select(CRMClient).where(
                            CRMClient.company_id == company_id,
                            CRMClient.is_deleted.is_(False),
                            CRMClient.is_synthetic.is_(False),
                            CRMClient.communications_enabled.is_(True),
                            func.lower(CRMClient.email).in_(attendee_emails),
                        )
                    ).all()
                ) if attendee_emails else []
                unique_clients = {client.id: client for client in clients}
                if len(unique_clients) != 1:
                    stats["skipped"] += 1
                    continue
                client = next(iter(unique_clients.values()))
                self._session.add(CRMAppointment(
                    company_id=company_id,
                    client_id=client.id,
                    title=str(event.get("summary") or "Rendez-vous Google Calendar"),
                    start_time=start,
                    end_time=end,
                    duration_minutes=max(int((end - start).total_seconds() // 60), 1),
                    status="confirmed",
                    notes=event.get("description"),
                    industry_data={},
                    idempotency_key=f"google:{event_id}",
                    calendar_provider="google",
                    external_event_id=event_id,
                ))
                client.appointments_count += 1
                stats["created"] += 1
            conn.sync_status = "connected"
            conn.sync_error = None
            conn.last_synced_at = now
            self._session.commit()
            return stats
        except Exception as exc:
            self._session.rollback()
            conn = self._session.get(CRMCalendarConnection, conn.id)
            if conn is not None:
                conn.sync_status = "error"
                conn.sync_error = "Google token expired or revoked. Please reconnect." if isinstance(exc, CalendarTokenRevokedError) else "Synchronisation Google Calendar impossible."
                self._session.commit()
            raise CalendarProviderError("Synchronisation Google Calendar impossible.") from exc

    async def list_google_events(
        self,
        company_id: UUID,
        *,
        start_time: datetime,
        end_time: datetime,
    ) -> list[dict[str, Any]]:
        """Return sanitized tenant calendar events without persisting unmatched events."""
        conn = self._session.scalar(
            select(CRMCalendarConnection).where(
                CRMCalendarConnection.company_id == company_id,
                CRMCalendarConnection.provider == "google",
                CRMCalendarConnection.sync_status.in_(["connected", "error"]),
            )
        )
        if conn is None or self._cipher is None:
            return []
        if requires_calendar_reconnect(conn.sync_status, conn.sync_error):
            raise CalendarTokenRevokedError("Reconnectez Google Calendar pour reprendre les réservations.")
        settings = get_settings()
        provider = GoogleCalendarProvider(
            settings.google_calendar_client_id,
            settings.google_calendar_client_secret,
            settings.google_calendar_redirect_uri,
        )
        credentials = self._cipher.decrypt(conn.encrypted_credentials)
        try:
            try:
                events = await provider.list_events(credentials, start_time, end_time, conn.calendar_id)
            except CalendarProviderError as exc:
                refresh_token = credentials.get("refresh_token")
                if "401" not in str(exc) or not refresh_token:
                    raise
                refreshed = await provider.refresh_access_token(str(refresh_token))
                credentials = {**credentials, **refreshed, "refresh_token": refresh_token}
                conn.encrypted_credentials = self._cipher.encrypt(credentials)
                events = await provider.list_events(credentials, start_time, end_time, conn.calendar_id)
            conn.sync_status = "connected"
            conn.sync_error = None
            conn.last_synced_at = datetime.now(timezone.utc)
            self._session.commit()
        except CalendarTokenRevokedError:
            self._session.rollback()
            conn.sync_status = "error"
            conn.sync_error = "Google token expired or revoked. Please reconnect."
            self._session.commit()
            raise
        except Exception as exc:
            self._session.rollback()
            raise CalendarProviderError("Lecture Google Calendar impossible.") from exc

        sanitized: list[dict[str, Any]] = []
        for event in events:
            start = self._google_event_datetime(event, "start")
            end = self._google_event_datetime(event, "end")
            if not event.get("id") or start is None or end is None or event.get("status") == "cancelled":
                continue
            sanitized.append({
                "external_event_id": str(event["id"]),
                "title": str(event.get("summary") or "Google Calendar"),
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
                "duration_minutes": max(int((end - start).total_seconds() // 60), 1),
                "location": event.get("location"),
            })
        return sanitized

    async def _sync_to_external_calendar(
        self,
        company_id: UUID,
        appointment: CRMAppointment,
        client: CRMClient,
        action: str = "create",
    ) -> tuple[str, str | None]:
        """Synchronizes appointment action with connected Google Calendar if active."""
        conn = self._session.scalars(
            select(CRMCalendarConnection).where(
                CRMCalendarConnection.company_id == company_id,
                CRMCalendarConnection.sync_status.in_(["connected", "error"]),
            )
        ).first()

        if not conn:
            if action in {"update", "delete"} and appointment.external_event_id:
                return "failed", "Calendrier connecté indisponible : la synchronisation doit être confirmée avant cette action."
            return "not_configured", None

        cipher = self._cipher
        if cipher is None:
            try:
                cipher = ConnectorSecretCipher(get_settings().connector_encryption_keys)
            except Exception:
                return "not_configured", None

        if requires_calendar_reconnect(conn.sync_status, conn.sync_error):
            return "failed", "Reconnectez Google Calendar pour reprendre les réservations."

        settings = get_settings()
        try:
            creds = cipher.decrypt(conn.encrypted_credentials)
            if conn.provider == "google":
                try:
                    provider = GoogleCalendarProvider(
                        settings.google_calendar_client_id,
                        settings.google_calendar_client_secret,
                        settings.google_calendar_redirect_uri,
                    )
                except TypeError:
                    provider = GoogleCalendarProvider()
                event_data = CalendarEventData(
                    title=appointment.title,
                    start_time=appointment.start_time,
                    end_time=appointment.end_time,
                    description=appointment.notes,
                    attendee_email=(
                        client.email.strip().lower()
                        if evaluate_crm_recipient(client, company_id, "email").allowed
                        else None
                    ),
                    client_name=client.full_name,
                )

                async def _perform_op(current_creds: dict[str, Any]):
                    if action == "create":
                        ext_id = await provider.create_event(current_creds, event_data, conn.calendar_id)
                        appointment.calendar_provider = "google"
                        appointment.external_event_id = ext_id
                        return "synced", None
                    elif action == "update" and appointment.external_event_id:
                        await provider.update_event(current_creds, appointment.external_event_id, event_data, conn.calendar_id)
                        return "synced", None
                    elif action == "delete" and appointment.external_event_id:
                        deleted = await provider.delete_event(current_creds, appointment.external_event_id, conn.calendar_id)
                        if not deleted:
                            return "failed", "Google Calendar n'a pas confirmé la suppression de l'événement."
                        appointment.external_event_id = None
                        return "synced", None
                    return "skipped", None

                try:
                    result = await _perform_op(creds)
                    if result[0] == "synced":
                        conn.sync_status = "connected"
                        conn.sync_error = None
                    return result
                except CalendarProviderError as exc:
                    cause = getattr(exc, "__cause__", None)
                    if getattr(cause, "code", None) == 401 and creds.get("refresh_token"):
                        try:
                            refreshed = await provider.refresh_access_token(str(creds["refresh_token"]))
                            creds = {**creds, **refreshed}
                            if hasattr(cipher, "encrypt"):
                                conn.encrypted_credentials = cipher.encrypt(creds)
                            conn.sync_status = "connected"
                            conn.sync_error = None
                            self._session.commit()
                            return await _perform_op(creds)
                        except CalendarTokenRevokedError:
                            conn.sync_status = "error"
                            conn.sync_error = "Google token expired or revoked. Please reconnect."
                            self._session.commit()
                            return "failed", "Synchronisation Google Calendar impossible (token révoqué). Reconnectez Google Calendar pour reprendre les réservations."
                        except Exception as refresh_err:
                            conn.sync_status = "error"
                            conn.sync_error = "Disponibilités externes temporairement inaccessibles."
                            self._session.commit()
                            return "failed", f"Synchronisation Google Calendar impossible: {refresh_err}"
                    raise
            return "skipped", None
        except Exception as exc:

            logger.warning(
                "CRM calendar synchronization failed",
                extra={"company_id": str(company_id), "appointment_id": str(appointment.id), "action": action},
            )
            return "failed", f"Synchronisation Google Calendar impossible: {exc}"

    # --- Services & Employees ---

    def list_services(self, company_id: UUID, published_only: bool = False) -> list[CRMServiceModel]:
        query = select(CRMServiceModel).where(
            CRMServiceModel.company_id == company_id,
            CRMServiceModel.is_active.is_(True),
        )
        if published_only:
            query = query.where(
                CRMServiceModel.is_approved_by_owner.is_(True),
                CRMServiceModel.is_published.is_(True),
            )
        return list(
            self._session.scalars(
                query.order_by(CRMServiceModel.name.asc())
            ).all()
        )

    def create_service(self, company_id: UUID, data: dict[str, Any]) -> CRMServiceModel:
        svc = CRMServiceModel(
            company_id=company_id,
            name=data["name"].strip(),
            description=data.get("description"),
            duration_minutes=data.get("duration_minutes", 60),
            price=data.get("price", 0.0),
            currency=data.get("currency", "CAD"),
            category=data.get("category"),
            color_hex=data.get("color_hex", "#0076FF"),
            buffer_before_minutes=data.get("buffer_before_minutes", 0),
            buffer_after_minutes=data.get("buffer_after_minutes", 0),
            is_approved_by_owner=bool(data.get("is_approved_by_owner", False)),
            is_published=bool(data.get("is_published", False)),
        )
        self._session.add(svc)
        self._session.commit()
        return svc

    def toggle_service_approval(self, company_id: UUID, service_id: UUID) -> CRMServiceModel | None:
        svc = self._session.scalar(
            select(CRMServiceModel).where(
                CRMServiceModel.company_id == company_id,
                CRMServiceModel.id == service_id,
                CRMServiceModel.is_active.is_(True),
            )
        )
        if not svc:
            return None
        current_state = bool(
            getattr(svc, "is_approved_by_owner", False) and getattr(svc, "is_published", False)
        )
        new_state = not current_state
        if hasattr(svc, "is_approved_by_owner"):
            svc.is_approved_by_owner = new_state
        if hasattr(svc, "is_published"):
            svc.is_published = new_state
        self._session.commit()
        return svc

    def list_employees(self, company_id: UUID) -> list[CRMEmployee]:
        return list(
            self._session.scalars(
                select(CRMEmployee)
                .where(CRMEmployee.company_id == company_id, CRMEmployee.is_active.is_(True))
                .order_by(CRMEmployee.name.asc())
            ).all()
        )

    def create_employee(self, company_id: UUID, data: dict[str, Any]) -> CRMEmployee:
        emp = CRMEmployee(
            company_id=company_id,
            name=data["name"].strip(),
            email=data.get("email"),
            phone=data.get("phone"),
            role_title=data.get("role_title"),
            color_hex=data.get("color_hex", "#00D4FF"),
            working_hours=data.get("working_hours", {
                "monday": {"start": "09:00", "end": "17:00"},
                "tuesday": {"start": "09:00", "end": "17:00"},
                "wednesday": {"start": "09:00", "end": "17:00"},
                "thursday": {"start": "09:00", "end": "17:00"},
                "friday": {"start": "09:00", "end": "17:00"},
                "saturday": {"start": "09:00", "end": "16:00"},
            }),
        )
        self._session.add(emp)
        self._session.commit()
        return emp

    # --- Notes ---

    def create_note(self, company_id: UUID, data: dict[str, Any], author_name: str = "Système") -> CRMNote:
        reference_error = self._foreign_reference_error(company_id, data)
        if reference_error:
            raise LookupError(reference_error)
        note = CRMNote(
            company_id=company_id,
            client_id=data.get("client_id"),
            appointment_id=data.get("appointment_id"),
            author_name=author_name,
            content=data["content"].strip(),
            pinned=data.get("pinned", False),
        )
        self._session.add(note)
        self._session.commit()
        return note

    # --- Pipelines ---

    def list_pipelines(self, company_id: UUID) -> list[dict[str, Any]]:
        pipelines = list(
            self._session.scalars(
                select(CRMPipeline).where(CRMPipeline.company_id == company_id)
            ).all()
        )
        if not pipelines:
            # Create default pipeline if none exists
            default_p = CRMPipeline(company_id=company_id, name="Pipeline Commercial", is_default=True)
            self._session.add(default_p)
            self._session.flush()
            stages = [
                CRMPipelineStage(pipeline_id=default_p.id, name="Nouveau Lead", position=0, color_hex="#3B82F6", win_probability=0.1),
                CRMPipelineStage(pipeline_id=default_p.id, name="Contact Établi", position=1, color_hex="#6366F1", win_probability=0.25),
                CRMPipelineStage(pipeline_id=default_p.id, name="Proposition", position=2, color_hex="#8B5CF6", win_probability=0.5),
                CRMPipelineStage(pipeline_id=default_p.id, name="Négociation", position=3, color_hex="#F59E0B", win_probability=0.75),
                CRMPipelineStage(pipeline_id=default_p.id, name="Gagné", position=4, color_hex="#10B981", win_probability=1.0),
                CRMPipelineStage(pipeline_id=default_p.id, name="Perdu", position=5, color_hex="#EF4444", win_probability=0.0),
            ]
            self._session.add_all(stages)
            self._session.commit()
            pipelines = [default_p]

        results = []
        for p in pipelines:
            stages = list(
                self._session.scalars(
                    select(CRMPipelineStage)
                    .where(CRMPipelineStage.pipeline_id == p.id)
                    .order_by(CRMPipelineStage.position.asc())
                ).all()
            )
            opps = list(
                self._session.scalars(
                    select(CRMOpportunity).where(CRMOpportunity.company_id == company_id)
                ).all()
            )
            results.append({
                "id": str(p.id),
                "name": p.name,
                "stages": [
                    {
                        "id": str(s.id),
                        "name": s.name,
                        "position": s.position,
                        "color_hex": s.color_hex,
                        "win_probability": s.win_probability,
                        "opportunities": [
                            {
                                "id": str(o.id),
                                "title": o.title,
                                "company_name": o.company_name,
                                "amount": o.amount,
                                "currency": o.currency,
                                "stage": o.stage,
                                "probability": o.probability,
                            }
                            for o in opps
                            if o.stage.lower() == s.name.lower() or str(getattr(o, "stage_id", "")) == str(s.id)
                        ],
                    }
                    for s in stages
                ],
            })
        return results

    # --- Automations ---

    def list_automations(self, company_id: UUID) -> list[CRMAutomation]:
        autos = list(
            self._session.scalars(
                select(CRMAutomation).where(CRMAutomation.company_id == company_id)
            ).all()
        )
        if not autos:
            # Seed standard default automations
            default_rules = [
                CRMAutomation(
                    company_id=company_id,
                    name="Confirmation immédiate par Email",
                    trigger_type="appointment_created",
                    trigger_config={},
                    action_type="send_email",
                    action_config={"template": "appointment_confirmation"},
                    is_active=True,
                ),
                CRMAutomation(
                    company_id=company_id,
                    name="Rappel SMS 24h avant le rendez-vous",
                    trigger_type="appointment_approaching",
                    trigger_config={"hours_before": 24},
                    action_type="send_sms",
                    action_config={"template": "appointment_reminder"},
                    is_active=True,
                ),
                CRMAutomation(
                    company_id=company_id,
                    name="Relance client inactif depuis 45 jours",
                    trigger_type="client_inactive",
                    trigger_config={"days_inactive": 45},
                    action_type="send_email",
                    action_config={"template": "we_miss_you"},
                    is_active=True,
                ),
            ]
            self._session.add_all(default_rules)
            self._session.commit()
            autos = default_rules
        return autos

    def toggle_automation(self, company_id: UUID, automation_id: UUID) -> bool:
        auto = self._session.scalars(
            select(CRMAutomation).where(
                CRMAutomation.id == automation_id,
                CRMAutomation.company_id == company_id,
            )
        ).first()
        if not auto:
            return False
        auto.is_active = not auto.is_active
        self._session.commit()
        return auto.is_active

    # --- Calendar Connections ---

    def get_calendar_connection(self, company_id: UUID) -> CRMCalendarConnection | None:
        return self._session.scalars(
            select(CRMCalendarConnection).where(CRMCalendarConnection.company_id == company_id)
        ).first()

    def disconnect_calendar(self, company_id: UUID) -> bool:
        conn = self.get_calendar_connection(company_id)
        if not conn:
            return False
        conn.sync_status = "disconnected"
        self._session.commit()
        return True

    # --- Audit Logger ---

    def _log_activity(
        self,
        company_id: UUID,
        entity_type: str,
        entity_id: UUID,
        action: str,
        actor_name: str,
        details: dict[str, Any],
    ) -> None:
        clean_details: dict[str, Any] = {}
        if isinstance(details, dict):
            for k, v in details.items():
                if isinstance(v, (datetime, date)):
                    clean_details[k] = v.isoformat()
                elif isinstance(v, UUID):
                    clean_details[k] = str(v)
                else:
                    clean_details[k] = v
        else:
            clean_details = details or {}

        log = CRMActivityLog(
            company_id=company_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_name=actor_name,
            details=clean_details,
        )
        self._session.add(log)
