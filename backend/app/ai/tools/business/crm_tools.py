"""Outils IA métier pour le module CRM AI (Phase 13 & Production CRM Suite).

Permet à AI Central et à l'assistant conversationnel de planifier des rendez-vous,
vérifier les disponibilités, gérer les clients et analyser les performances CRM sans hallucination.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.ai.tools.base import AITool, ToolArguments
from backend.app.ai.tools.base import CRMAITool, ToolArguments
from backend.app.ai.tools.contracts import ToolExecutionContext, ToolResult
from backend.app.services.crm_availability_service import AvailabilityUnavailable, CRMAvailabilityService
from backend.app.services.crm_intelligence_service import CRMIntelligenceService
from backend.app.services.crm_search_service import CRMSearchService
from backend.app.services.crm_service import CRMService
from backend.app.models.company import Company
from backend.app.models.crm import CRMService as CRMServiceModel


# --- Arguments Schemas ---

class CRMGenericArgs(ToolArguments):
    limit: int = Field(default=5, description="Nombre maximal d'enregistrements à retourner.")


class CRMLeadSearchArgs(ToolArguments):
    prospect_name: str | None = Field(
        default=None,
        description="Nom du prospect, contact ou entreprise pour la recommandation.",
    )


class SearchClientsArgs(ToolArguments):
    query: str = Field(description="Nom, prénom, email, téléphone ou entreprise du client à rechercher.")
    limit: int = Field(default=5, description="Nombre maximal de résultats.")


class GetClientArgs(ToolArguments):
    client_id: str = Field(description="Identifiant UUID du client.")


class SearchAppointmentsArgs(ToolArguments):
    query: str | None = Field(default=None, description="Titre du rendez-vous, nom du client ou notes.")
    status: str | None = Field(default=None, description="Filtrer par statut: confirmed, pending, completed, cancelled, no_show.")
    target_date: date | Literal["today"] | None = Field(
        default=None,
        description="Jour à consulter : date YYYY-MM-DD ou 'today' pour aujourd'hui dans le fuseau de l'entreprise. Ne pas utiliser query pour une date.",
    )
    limit: int = Field(default=10, ge=1, le=100, description="Nombre maximal de rendez-vous.")


class CheckAvailabilityArgs(ToolArguments):
    start_time: str = Field(description="Date et heure de début souhaitée au format ISO (ex: 2026-09-20T14:30:00Z).")
    duration_minutes: int = Field(default=60, description="Durée de la prestation en minutes.")
    employee_id: str | None = Field(default=None, description="UUID optionnel du collaborateur/praticien.")
    service_id: str | None = Field(default=None, description="UUID de la prestation avec ses marges configurées.")
    service_name: str | None = Field(default=None, description="Nom ou intitulé de la prestation souhaitée.")


class ListAvailableSlotsArgs(ToolArguments):
    target_date: str = Field(description="Date cible au format YYYY-MM-DD (ex: 2026-09-20).")
    service_id: str | None = Field(default=None, description="UUID optionnel de la prestation.")
    service_name: str | None = Field(default=None, description="Nom optionnel de la prestation.")
    employee_id: str | None = Field(default=None, description="UUID optionnel du collaborateur/praticien.")


class CreateAppointmentArgs(ToolArguments):
    client_name_or_id: str = Field(description="Nom ou UUID du client.")
    client_email: str | None = Field(default=None, description="Adresse courriel exacte du client si connue.")
    client_phone: str | None = Field(default=None, description="Numéro de téléphone du client si disponible.")
    start_time: str = Field(description="Date et heure de début au format ISO (ex: 2026-09-20T14:30:00Z).")
    title: str = Field(description="Intitulé ou motif du rendez-vous (ex: Changement de pneus, Consultation).")
    duration_minutes: int = Field(default=60, description="Durée en minutes.")
    service_name: str | None = Field(default=None, description="Nom de la prestation.")
    service_id: UUID | None = Field(default=None, description="Identifiant canonique du service CRM autorisé.")
    notes: str | None = Field(default=None, description="Notes ou spécifications (ex: Véhicule, Plaque d'immatriculation).")
    idempotency_key: str | None = Field(default=None, description="Clé stable de l'opération pour éviter les doublons lors d'une nouvelle tentative.")
    confirmed: bool = Field(default=False, description="Vrai uniquement après confirmation explicite de l'utilisateur.")


class UpdateAppointmentArgs(ToolArguments):
    appointment_id: str = Field(description="UUID du rendez-vous à déplacer ou modifier.")
    new_start_time: str | None = Field(default=None, description="Nouvelle date et heure au format ISO.")
    new_duration_minutes: int | None = Field(default=None, description="Nouvelle durée en minutes.")
    notes: str | None = Field(default=None, description="Notes mises à jour.")
    confirmed: bool = Field(default=False, description="Vrai uniquement après confirmation explicite de l'utilisateur.")


class CancelAppointmentArgs(ToolArguments):
    appointment_id: str = Field(description="UUID du rendez-vous à annuler.")
    reason: str | None = Field(default=None, description="Raison de l'annulation.")
    confirmed: bool = Field(default=False, description="Vrai uniquement après confirmation explicite de l'utilisateur.")


# --- Tools ---

class GetCRMOverviewTool(CRMAITool):
    name = "get_crm_overview"
    description = (
        "Fournit la vue d'ensemble du CRM de l'entreprise : nombre total de prospects, "
        "valeur totale du pipeline, valeur pondérée, taux de conversion et tâches en attente."
    )
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        data = self._service.get_crm_summary(context.tenant.company_id)
        return ToolResult(success=True, data=data, source_refs=("crm_summary",))


class GetLeadsToContactTool(CRMAITool):
    name = "get_leads_to_contact"
    description = (
        "Retourne la liste priorisée des prospects à contacter aujourd'hui, avec score IA, "
        "valeur estimée et motif de priorité."
    )
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        leads = self._service.get_leads_to_contact_today(
            context.tenant.company_id, limit=arguments.limit
        )
        return ToolResult(success=True, data={"count": len(leads), "leads_to_contact": leads}, source_refs=("crm_leads",))


class GetRankedLeadsTool(CRMAITool):
    name = "get_ranked_leads"
    description = "Classe les prospects par probabilité de conversion et score prédictif."
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        ranked = self._service.get_leads_ranked_by_conversion(
            context.tenant.company_id, limit=arguments.limit
        )
        return ToolResult(success=True, data={"count": len(ranked), "ranked_leads": ranked}, source_refs=("crm_leads",))


class GetHighRiskCustomersTool(CRMAITool):
    name = "get_high_risk_customers"
    description = "Identifie les clients existants à risque d'attrition / départ (churn risk)."
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        customers = self._service.get_high_risk_customers(
            context.tenant.company_id, limit=arguments.limit
        )
        return ToolResult(success=True, data={"count": len(customers), "high_risk_customers": customers}, source_refs=("crm_contacts",))


class GetTopRevenueDealsTool(CRMAITool):
    name = "get_top_revenue_deals"
    description = "Identifie les opportunités commerciales représentant le plus de revenus potentiels."
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        deals = self._service.get_top_potential_revenue(
            context.tenant.company_id, limit=arguments.limit
        )
        return ToolResult(success=True, data={"count": len(deals), "top_deals": deals}, source_refs=("crm_opportunities",))


class GetFollowUpRecommendationTool(CRMAITool):
    name = "get_follow_up_recommendation"
    description = "Génère une recommandation de suivi et une prochaine action recommandée (Next Best Action)."
    input_schema = CRMLeadSearchArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._service = CRMIntelligenceService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMLeadSearchArgs) -> ToolResult:
        query = arguments.prospect_name or ""
        rec = self._service.generate_follow_up_recommendation(context.tenant.company_id, query=query)
        return ToolResult(success=True, data=rec, source_refs=("crm_leads",))


# --- Action Tools pour la Planification et la Gestion CRM ---

class SearchClientsTool(CRMAITool):
    name = "search_clients"
    description = (
        "Recherche des clients dans la base CRM par nom, prénom, email, téléphone, entreprise ou véhicule. "
        "À utiliser pour identifier un client avant une prise de rendez-vous ou pour consulter sa fiche."
    )
    input_schema = SearchClientsArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: SearchClientsArgs) -> ToolResult:
        clients = self._crm.list_clients(context.tenant.company_id, search=arguments.query, limit=arguments.limit)
        data = [
            {
                "id": str(c.id),
                "full_name": c.full_name,
                "email": c.email,
                "phone": c.phone,
                "company_name": c.company_name,
                "status": c.status,
                "industry_metadata": c.industry_metadata,
            }
            for c in clients
        ]
        return ToolResult(success=True, data={"count": len(data), "clients": data}, source_refs=("crm_clients",))


class GetClientTool(CRMAITool):
    name = "get_client"
    description = "Récupère les détails complets d'un client par son identifiant UUID."
    input_schema = GetClientArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: GetClientArgs) -> ToolResult:
        try:
            cid = UUID(arguments.client_id)
        except ValueError:
            return ToolResult(success=False, data={"error": "Identifiant client invalide."})

        client = self._crm.get_client(context.tenant.company_id, cid)
        if not client:
            return ToolResult(success=False, data={"error": "Client introuvable."})

        return ToolResult(
            success=True,
            data={
                "id": str(client.id),
                "full_name": client.full_name,
                "email": client.email,
                "phone": client.phone,
                "company_name": client.company_name,
                "status": client.status,
                "total_revenue": client.total_revenue,
                "attendance_rate": client.attendance_rate,
                "industry_metadata": client.industry_metadata,
            },
            source_refs=("crm_clients",),
        )


class SearchAppointmentsTool(CRMAITool):
    name = "search_appointments"
    description = (
        "Liste ou recherche les rendez-vous à venir (CRM et Google Calendar connecté). "
        "Pour aujourd'hui, utiliser target_date='today' ; sans date en appel Voice, "
        "retourne les prochains rendez-vous sur 14 jours. "
        "Ne jamais utiliser cet outil pour un appelant public non authentifié."
    )
    input_schema = SearchAppointmentsArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: SearchAppointmentsArgs) -> ToolResult:
        from backend.app.voice.caller_scope import is_public_voice_caller

        # Public customer mode must never receive private calendar contents.
        if is_public_voice_caller(context.permissions):
            return ToolResult(
                success=False,
                error="Les rendez-vous privés ne sont pas accessibles en mode client public.",
                data={"error": "PRIVATE_APPOINTMENTS_FORBIDDEN", "count": 0, "appointments": []},
            )

        timezone_name = self._session.scalar(select(Company.timezone).where(Company.id == context.tenant.company_id))
        try:
            tenant_timezone = ZoneInfo(timezone_name or "UTC")
        except ZoneInfoNotFoundError:
            tenant_timezone = timezone.utc

        start_date = starting_before = None
        target_day = None
        if arguments.target_date is not None:
            target_day = datetime.now(tenant_timezone).date() if arguments.target_date == "today" else arguments.target_date
            local_start = datetime.combine(target_day, datetime.min.time(), tzinfo=tenant_timezone)
            start_date = local_start.astimezone(timezone.utc)
            starting_before = (local_start + timedelta(days=1)).astimezone(timezone.utc)
        elif context.voice_path:
            # Voice "upcoming appointments" without an explicit day → next 14 local days.
            now_local = datetime.now(tenant_timezone)
            start_date = now_local.astimezone(timezone.utc)
            starting_before = (now_local + timedelta(days=14)).astimezone(timezone.utc)

        appts = self._crm.list_appointments(
            context.tenant.company_id,
            start_date=start_date,
            starting_before=starting_before,
            status=arguments.status,
            search=arguments.query,
            limit=arguments.limit,
        )
        data: list[dict[str, Any]] = []
        for a in appts:
            row = {
                key: a[key] for key in (
                    "id", "title", "client_name", "start_time", "end_time",
                    "status", "duration_minutes", "notes",
                )
            }
            row["external_event_id"] = a.get("external_event_id")
            row["source"] = a.get("calendar_provider") or "crm"
            data.append(row)

        source_refs: list[str] = ["crm_appointments"]
        calendar_status = "not_connected"
        google_error = None
        conn = self._crm.get_calendar_connection(context.tenant.company_id)
        if conn is not None and str(getattr(conn, "provider", "")).lower() == "google":
            calendar_status = str(conn.sync_status or "unknown")
            if conn.sync_status in {"connected", "error", "syncing"}:
                window_start = start_date or datetime.now(timezone.utc)
                window_end = starting_before or (window_start + timedelta(days=14))
                try:
                    events = await self._crm.list_google_events(
                        context.tenant.company_id,
                        start_time=window_start,
                        end_time=window_end,
                    )
                    calendar_status = "connected"
                    source_refs.append("google_calendar")
                    known_external = {
                        str(a.get("external_event_id"))
                        for a in appts
                        if a.get("external_event_id")
                    }
                    needle = (arguments.query or "").strip().lower()
                    for event in events:
                        ext_id = str(event.get("external_event_id") or "")
                        if ext_id and ext_id in known_external:
                            continue
                        title = str(event.get("title") or "Google Calendar")
                        if needle and needle not in title.lower():
                            continue
                        if arguments.status and arguments.status not in {"confirmed", "pending"}:
                            continue
                        data.append({
                            "id": ext_id or None,
                            "title": title,
                            "client_name": None,
                            "start_time": event.get("start_time"),
                            "end_time": event.get("end_time"),
                            "status": "confirmed",
                            "duration_minutes": event.get("duration_minutes"),
                            "notes": None,
                            "location": event.get("location"),
                            "source": "google_calendar",
                            "external_event_id": ext_id or None,
                        })
                except Exception as exc:  # noqa: BLE001 — surface reconnect guidance, never crash Voice
                    google_error = str(exc)
                    if "Reconnect" in google_error or "revok" in google_error.lower():
                        calendar_status = "reconnect_required"
                    else:
                        calendar_status = "error"

        data.sort(key=lambda row: str(row.get("start_time") or ""))
        if arguments.limit:
            data = data[: max(1, min(int(arguments.limit), 100))]

        return ToolResult(
            success=True,
            data={
                "count": len(data),
                "appointments": data,
                "date": target_day.isoformat() if target_day else None,
                "calendar_status": calendar_status,
                "calendar_error": google_error,
            },
            source_refs=tuple(source_refs),
        )


class CheckAvailabilityTool(CRMAITool):
    name = "check_availability"
    description = (
        "Vérifie si un créneau horaire précis est disponible (sans conflit) pour un rendez-vous "
        "en tenant compte des rendez-vous existants et des calendriers synchronisés."
    )
    input_schema = CheckAvailabilityArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._avail = CRMAvailabilityService(session)

    async def run(self, context: ToolExecutionContext, arguments: CheckAvailabilityArgs) -> ToolResult:
        try:
            start_dt = datetime.fromisoformat(arguments.start_time.replace("Z", "+00:00"))
        except ValueError:
            return ToolResult(success=False, error="Format d'heure de début invalide.", data={"error": "Format d'heure de début invalide."})

        emp_id = UUID(arguments.employee_id) if arguments.employee_id else None
        service_id = UUID(arguments.service_id) if arguments.service_id else None
        duration_minutes = arguments.duration_minutes
        if context.voice_path:
            from backend.app.services.company_intelligence_service import CompanyIntelligenceService, CompanyOfferingUnavailable
            try:
                offering = CompanyIntelligenceService(self._avail._session).require_service(
                    context.tenant.company_id,
                    service_id=service_id,
                    service_name=arguments.service_name,
                )
                service_id = UUID(offering["id"])
                duration_minutes = offering["duration_minutes"]
            except CompanyOfferingUnavailable as exc:
                profile = CompanyIntelligenceService(self._avail._session).get_profile(context.tenant.company_id)
                if profile.configured_crm_services:
                    services_info = [
                        {"name": s["name"], "duration_minutes": s["duration_minutes"], "price": s.get("price")}
                        for s in profile.configured_crm_services
                    ]
                    return ToolResult(
                        success=True,
                        data={
                            "state": "SERVICE_SELECTION_REQUIRED",
                            "message": "Plusieurs services sont proposés avec des durées différentes. Demandez au client quel service il souhaite réserver.",
                            "available_services": services_info,
                        },
                        source_refs=("crm_services",),
                    )
                return ToolResult(success=False, error=str(exc), data={"state": "UNSUPPORTED_SERVICE"})
        result = await self._avail.check_availability(context.tenant.company_id, start_dt, duration_minutes, emp_id, service_id)
        state = result.get("state")
        reason = result.get("reason", "EXTERNAL_AVAILABILITY_UNAVAILABLE")
        if state == "UNCONFIGURED" or reason == "BUSINESS_HOURS_NOT_CONFIGURED":
            return ToolResult(
                success=True,
                data={
                    **result,
                    "available": False,
                    "state": "UNCONFIGURED",
                    "reason": "BUSINESS_HOURS_NOT_CONFIGURED",
                    "message": "Les horaires d'ouverture de l'entreprise ne sont pas encore configurés. Veuillez d'abord les configurer dans le CRM via le bouton Horaires & Services.",
                },
                error=None,
                source_refs=("crm_appointments", "business_hours"),
            )
        is_ok = state in ("AVAILABLE", "BUSY")
        error_msg = None
        if not is_ok:
            if "GOOGLE_CALENDAR_AUTH_EXPIRED" in str(reason) or "EXTERNAL_CALENDAR_ERROR" in str(reason):
                error_msg = "Le calendrier Google associé nécessite une reconnexion. Veuillez contacter l'administrateur."
            else:
                error_msg = f"Vérification de disponibilité impossible ({reason})."
        return ToolResult(
            success=is_ok,
            data=result,
            error=error_msg,
            source_refs=("crm_appointments", "business_hours", "google_freebusy"),
        )


class ListAvailableSlotsTool(CRMAITool):
    name = "list_available_slots"
    description = (
        "Calcule et retourne la liste des créneaux horaires disponibles sur une journée donnée. "
        "À utiliser pour répondre à 'Trouve-moi un créneau demain après 14h' ou 'Montre-moi mes disponibilités'."
    )
    input_schema = ListAvailableSlotsArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._avail = CRMAvailabilityService(session)

    async def run(self, context: ToolExecutionContext, arguments: ListAvailableSlotsArgs) -> ToolResult:
        target_str = str(arguments.target_date or "").strip()
        zone = self._avail._zone(context.tenant.company_id)
        now_local = datetime.now(timezone.utc).astimezone(zone)

        target_lower = target_str.lower()
        if target_lower in ("demain", "tomorrow"):
            target_date = (now_local + timedelta(days=1)).date()
        elif target_lower in ("aujourd'hui", "aujourdhui", "today", "ce jour"):
            target_date = now_local.date()
        elif target_lower in ("après-demain", "apres-demain", "after-tomorrow"):
            target_date = (now_local + timedelta(days=2)).date()
        else:
            try:
                if "t" in target_lower or " " in target_str:
                    target_date = datetime.fromisoformat(target_str.replace("Z", "+00:00")).astimezone(zone).date()
                else:
                    target_date = date.fromisoformat(target_str)
            except ValueError:
                return ToolResult(success=False, error="Format de date invalide (YYYY-MM-DD attendu).", data={"error": "Format de date invalide (YYYY-MM-DD attendu)."})

        svc_id = UUID(arguments.service_id) if arguments.service_id else None
        if context.voice_path:
            from backend.app.services.company_intelligence_service import CompanyIntelligenceService, CompanyOfferingUnavailable
            try:
                offering = CompanyIntelligenceService(self._avail._session).require_service(
                    context.tenant.company_id,
                    service_id=svc_id,
                    service_name=arguments.service_name,
                )
                svc_id = UUID(offering["id"])
            except CompanyOfferingUnavailable as exc:
                profile = CompanyIntelligenceService(self._avail._session).get_profile(context.tenant.company_id)
                if profile.configured_crm_services:
                    services_info = [
                        {"name": s["name"], "duration_minutes": s["duration_minutes"], "price": s.get("price")}
                        for s in profile.configured_crm_services
                    ]
                    return ToolResult(
                        success=True,
                        data={
                            "state": "SERVICE_SELECTION_REQUIRED",
                            "message": "Plusieurs services sont proposés avec des durées différentes. Demandez au client quel service il souhaite réserver.",
                            "available_services": services_info,
                        },
                        source_refs=("crm_services",),
                    )
                return ToolResult(success=False, error=str(exc), data={"state": "UNSUPPORTED_SERVICE"})
        emp_id = UUID(arguments.employee_id) if arguments.employee_id else None

        try:
            slots = await self._avail.list_available_slots(
                context.tenant.company_id, target_date, service_id=svc_id, employee_id=emp_id
            )
        except AvailabilityUnavailable as exc:
            err_code = str(exc)
            if err_code == "BUSINESS_HOURS_NOT_CONFIGURED":
                return ToolResult(
                    success=True,
                    data={
                        "target_date": target_date.isoformat(),
                        "count": 0,
                        "slots": [],
                        "state": "UNCONFIGURED",
                        "reason": "BUSINESS_HOURS_NOT_CONFIGURED",
                        "message": "Les horaires d'ouverture de l'entreprise ne sont pas encore configurés. Veuillez d'abord les configurer dans le CRM via le bouton Horaires & Services.",
                    },
                    source_refs=("crm_appointments", "business_hours"),
                )
            err_msg = (
                "Le calendrier externe Google nécessite une reconnexion."
                if ("GOOGLE_CALENDAR_AUTH_EXPIRED" in err_code or "EXTERNAL_CALENDAR_ERROR" in err_code)
                else f"Impossible de récupérer les créneaux disponibles ({err_code})."
            )
            return ToolResult(
                success=False,
                error=err_msg,
                data={"state": err_code, "slots": [], "available": False, "error": err_msg},
            )
        return ToolResult(
            success=True,
            data={"target_date": target_date.isoformat(), "count": len(slots), "slots": slots},
            source_refs=("crm_appointments",),
        )


class CreateAppointmentTool(CRMAITool):
    name = "create_appointment"
    description = (
        "Crée un rendez-vous dans le CRM et le synchronise automatiquement avec Google Calendar. "
        "Vérifie au préalable les conflits d'horaire."
    )
    input_schema = CreateAppointmentArgs
    required_permissions = ("ai:use", "crm:appointments:write")
    read_only = False
    mutates = True
    mutation_capabilities = frozenset({"crm.appointment.write", "appointment.create", "calendar.write"})
    confirmation_policy = "explicit_user_confirmation"

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: CreateAppointmentArgs) -> ToolResult:
        # Intent starts a booking conversation, in both Central and Voice.
        # Only the executor may validate consent before a CRM/client mutation.
        if not arguments.confirmed:
            return ToolResult(
                success=False,
                data={"confirmation_required": True},
                error="Confirmez explicitement la création du rendez-vous avant de continuer.",
            )
        try:
            start_dt = datetime.fromisoformat(arguments.start_time.replace("Z", "+00:00"))
        except ValueError:
            return ToolResult(success=False, data={"error": "Format de date/heure invalide."})

        verified_service = None
        if context.voice_path:
            from backend.app.services.company_intelligence_service import CompanyIntelligenceService, CompanyOfferingUnavailable
            try:
                verified_service = CompanyIntelligenceService(self._crm._session).require_service(
                    context.tenant.company_id, service_id=arguments.service_id,
                    service_name=arguments.service_name or arguments.title)
            except CompanyOfferingUnavailable as exc:
                return ToolResult(success=False, error=str(exc), data={"state": "UNSUPPORTED_SERVICE"})

        # Resolve only tenant-scoped exact identity or one unique CRM match.
        requested_name = (arguments.client_name_or_id or "").strip()
        placeholder_names = {"", "vous", "moi", "me", "client", "customer", "un client"}
        if requested_name.casefold() in placeholder_names:
            requested_name = (arguments.title or arguments.service_name or "Client").strip() or "Client"
        try:
            cid = UUID(requested_name)
            client = self._crm.get_client(context.tenant.company_id, cid)
            resolution_error = None if client else "Client introuvable."
        except ValueError:
            client, resolution_error = self._crm.resolve_client_for_appointment(
                context.tenant.company_id,
                requested_name,
                email=arguments.client_email,
            )

        if not client:
            client_phone = getattr(arguments, "client_phone", None)
            client_email = (
                arguments.client_email.strip().lower()
                if (arguments.client_email and self._crm.is_valid_customer_email(arguments.client_email))
                else None
            )
            if client_email or client_phone or requested_name:
                parts = requested_name.split(" ", 1)
                first_name = parts[0]
                last_name = parts[1] if len(parts) > 1 else ""
                client = self._crm.create_client(
                    context.tenant.company_id,
                    {
                        "first_name": first_name or "Client",
                        "last_name": last_name or "",
                        "email": client_email or "",
                        "phone": client_phone or "",
                    },
                    actor_name="IA Voice",
                )
            else:
                return ToolResult(success=False, data={"error": resolution_error or "Impossible de déterminer le client pour ce rendez-vous."})

        if not client.email and not client.phone and not requested_name:
            return ToolResult(
                success=False,
                data={"error": "Indiquez le nom du client, plus un courriel ou un téléphone, pour confirmer le rendez-vous."},
            )

        service_id = UUID(verified_service["id"]) if verified_service else None
        if arguments.service_name and verified_service is None:
            services = self._crm.list_services(context.tenant.company_id, published_only=True)
            matched_svc = next((s for s in services if arguments.service_name.lower() in s.name.lower()), None)
            if matched_svc:
                service_id = matched_svc.id

        apt_data = {
            "client_id": client.id,
            "service_id": service_id,
            "title": arguments.title or arguments.service_name or f"Rendez-vous - {client.full_name}",
            "start_time": start_dt,
            "duration_minutes": verified_service["duration_minutes"] if verified_service else arguments.duration_minutes,
            "notes": arguments.notes,
            "idempotency_key": f"copilot:{context.tenant_id}:{context.request_id}",
        }
        apt, err = await self._crm.create_appointment(
            context.tenant.company_id, apt_data, actor_name="IA Copilot"
        )
        if err or apt is None:
            return ToolResult(success=False, data={"error": err or "Échec de création du rendez-vous."})

        from backend.app.voice.booking import mark_voice_call_booked
        mark_voice_call_booked(
            self._crm._session,
            company_id=context.tenant.company_id,
            appointment_id=apt.id,
            conversation_id=context.conversation_id,
        )

        calendar_sync, sync_error = CRMService.calendar_sync_state(apt)
        calendar_synced = calendar_sync == "synced" or bool(apt.external_event_id)
        data = {
            "id": str(apt.id),
            "title": apt.title,
            "client_name": client.full_name,
            "start_time": apt.start_time.isoformat(),
            "end_time": apt.end_time.isoformat(),
            "status": apt.status,
            "calendar_synced": calendar_synced,
            "calendar_sync": calendar_sync,
        }
        if calendar_sync == "failed" and sync_error:
            data["calendar_sync_error"] = sync_error

        return ToolResult(
            success=True,
            data=data,
            source_refs=("crm_appointments",),
        )


class UpdateAppointmentTool(CRMAITool):
    name = "update_appointment"
    description = (
        "Déplace ou modifie les paramètres d'un rendez-vous existant. "
        "Synchronise automatiquement le changement avec Google Calendar."
    )
    input_schema = UpdateAppointmentArgs
    required_permissions = ("ai:use", "crm:appointments:write")
    read_only = False
    mutates = True
    mutation_capabilities = frozenset({"crm.appointment.write", "appointment.update", "calendar.write"})
    confirmation_policy = "explicit_user_confirmation"

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: UpdateAppointmentArgs) -> ToolResult:
        if not arguments.confirmed:
            return ToolResult(
                success=False,
                data={"confirmation_required": True, "error": "Confirmez explicitement le rendez-vous et la nouvelle date/heure avant le déplacement."},
            )
        try:
            aid = UUID(arguments.appointment_id)
        except ValueError:
            return ToolResult(success=False, data={"error": "Identifiant rendez-vous invalide."})

        patch_data: dict[str, Any] = {}
        if arguments.new_start_time:
            try:
                patch_data["start_time"] = datetime.fromisoformat(arguments.new_start_time.replace("Z", "+00:00"))
            except ValueError:
                return ToolResult(success=False, data={"error": "Format d'heure invalide."})
        if arguments.new_duration_minutes:
            patch_data["duration_minutes"] = arguments.new_duration_minutes
        if arguments.notes:
            patch_data["notes"] = arguments.notes

        apt, err = await self._crm.update_appointment(
            context.tenant.company_id, aid, patch_data, actor_name="IA Copilot"
        )
        if err or apt is None:
            return ToolResult(success=False, data={"error": err or "Rendez-vous introuvable."})

        return ToolResult(
            success=True,
            data={
                "id": str(apt.id),
                "title": apt.title,
                "start_time": apt.start_time.isoformat(),
                "end_time": apt.end_time.isoformat(),
                "status": apt.status,
            },
            source_refs=("crm_appointments",),
        )


class CancelAppointmentTool(CRMAITool):
    name = "cancel_appointment"
    description = "Annule un rendez-vous et supprime l'événement du calendrier synchronisé."
    input_schema = CancelAppointmentArgs
    required_permissions = ("ai:use", "crm:appointments:write")
    read_only = False
    mutates = True
    mutation_capabilities = frozenset({"crm.appointment.write", "appointment.cancel", "calendar.write"})
    confirmation_policy = "explicit_user_confirmation"

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: CancelAppointmentArgs) -> ToolResult:
        if not arguments.confirmed:
            return ToolResult(
                success=False,
                data={"confirmation_required": True, "error": "Confirmez explicitement le rendez-vous avant l'annulation."},
            )
        try:
            aid = UUID(arguments.appointment_id)
        except ValueError:
            return ToolResult(success=False, data={"error": "Identifiant rendez-vous invalide."})

        success = await self._crm.cancel_appointment(
            context.tenant.company_id, aid, actor_name="IA Copilot"
        )
        if not success:
            return ToolResult(success=False, data={"error": "Rendez-vous introuvable."})

        return ToolResult(
            success=True,
            data={"appointment_id": arguments.appointment_id, "status": "cancelled"},
            source_refs=("crm_appointments",),
        )


class GetClientHistoryTool(CRMAITool):
    name = "get_client_history"
    description = "Consulte l'historique complet d'un client (rendez-vous passés, chiffre d'affaires, notes et communications)."
    input_schema = GetClientArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: GetClientArgs) -> ToolResult:
        try:
            cid = UUID(arguments.client_id)
        except ValueError:
            return ToolResult(success=False, data={"error": "Identifiant client invalide."})

        profile = self._crm.get_client_360(context.tenant.company_id, cid)
        if not profile:
            return ToolResult(success=False, data={"error": "Client introuvable."})

        return ToolResult(success=True, data=profile, source_refs=("crm_clients",))


class GetCRMMetricsTool(CRMAITool):
    name = "get_crm_metrics"
    description = "Fournit les KPIs réels du CRM : clients actifs, rendez-vous du mois, taux de présence et chiffre d'affaires généré."
    input_schema = CRMGenericArgs
    required_permissions = ("ai:use",)

    def __init__(self, session: Session) -> None:
        self._crm = CRMService(session)

    async def run(self, context: ToolExecutionContext, arguments: CRMGenericArgs) -> ToolResult:
        kpis = self._crm.get_kpis(context.tenant.company_id)
        return ToolResult(success=True, data=kpis, source_refs=("crm_kpis",))


class GetCrmServicesArgs(ToolArguments):
    search: str | None = Field(default=None, description="Nom ou mot-clé de la prestation/service recherché (ex: consultation, physiothérapie, coupe).")
    category: str | None = Field(default=None, description="Catégorie de services pour filtrer.")
    limit: int = Field(default=20, ge=1, le=100, description="Nombre maximal de services à retourner.")


class GetCrmServicesTool(CRMAITool):
    name = "get_crm_services"
    description = (
        "Consulte la liste officielle des prestations et services réservables configurés par l'entreprise "
        "(nom, durée en minutes, tarif en CAD/USD, catégorie, description). "
        "Utilisez toujours cet outil pour connaître les prestations disponibles avant de proposer ou réserver un créneau."
    )
    input_schema = GetCrmServicesArgs
    required_permissions = ("ai:use", "crm:appointments:read")
    read_only = True
    mutates = False

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: GetCrmServicesArgs) -> ToolResult:
        stmt = select(CRMServiceModel).where(
            CRMServiceModel.company_id == context.tenant.company_id,
            CRMServiceModel.is_active.is_(True),
        )
        if context.voice_path:
            stmt = stmt.where(
                CRMServiceModel.is_published.is_(True),
                CRMServiceModel.is_approved_by_owner.is_(True),
            )
        
        services = list(self._session.scalars(stmt.order_by(CRMServiceModel.name)).all())
        
        if arguments.category:
            cat = arguments.category.strip().casefold()
            services = [s for s in services if s.category and s.category.strip().casefold() == cat]
            
        if arguments.search:
            q = arguments.search.strip().casefold()
            services = [s for s in services if q in s.name.casefold() or (s.description and q in s.description.casefold())]

        services = services[:arguments.limit]
        items = [
            {
                "id": str(s.id),
                "name": s.name,
                "description": s.description or "",
                "duration_minutes": s.duration_minutes,
                "price": s.price,
                "currency": s.currency,
                "category": s.category or "Général",
                "is_published": s.is_published,
                "is_approved_by_owner": s.is_approved_by_owner,
            }
            for s in services
        ]
        return ToolResult(
            success=True,
            data={
                "services": items,
                "count": len(items),
            },
            source_refs=("crm_services",),
        )
