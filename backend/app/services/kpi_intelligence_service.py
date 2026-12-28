"""Module-Specific KPI Intelligence Service (Zero Fabrication, Zero AI Credits).

Computes real, strictly tenant-scoped KPIs adapted to each module and company sector.
Clearly distinguishes:
- ``computed``: non-zero verified calculation from canonical records
- ``zero``: genuinely measured zero from an active source
- ``unavailable``: missing source records or undefined denominator (never replaced by fake ``0``)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.billing import BillingAccount
from backend.app.models.commerce_connection import CommerceConnection
from backend.app.models.company import Company
from backend.app.models.company_contract import CompanyContract
from backend.app.models.crm import CRMAppointment, CRMClient, CRMLead, CRMOpportunity
from backend.app.models.dataset import Dataset
from backend.app.models.live_intelligence import LiveBusinessEvent, LiveDataSource
from backend.app.models.user import User
from backend.app.models.voice import VoiceCall
from backend.app.models.workspace import EmployeeInvitation, EmployeeLeave, TenantDocument
from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
from payments.plans import get_plan

PERIOD_DAYS: dict[str, int | None] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "all": None,
}


def _kpi(
    *,
    key: str,
    label_fr: str,
    label_en: str,
    value: float | int | None,
    unit: str,
    currency: str | None = None,
    reason_fr: str | None = None,
    reason_en: str | None = None,
    drilldown_route: str | None = None,
    comparison_delta: float | None = None,
) -> dict[str, Any]:
    if value is None:
        status = "unavailable"
    elif value == 0:
        status = "zero"
    else:
        status = "computed"
    return {
        "key": key,
        "label_fr": label_fr,
        "label_en": label_en,
        "value": value,
        "unit": unit,
        "currency": currency,
        "status": status,
        "reason_fr": reason_fr if status == "unavailable" else None,
        "reason_en": reason_en if status == "unavailable" else None,
        "comparison_delta": comparison_delta,
        "drilldown_route": drilldown_route,
    }


def _cutoff(period: str) -> datetime | None:
    days = PERIOD_DAYS.get(period, 30)
    if days is None:
        return None
    return datetime.now(timezone.utc) - timedelta(days=days)


class KPIIntelligenceService:
    """Builds canonical, customizable KPI snapshots for each AVENQO module."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def build_snapshot(
        self,
        company_id: UUID,
        user_id: UUID,
        module_name: str,
        *,
        period: str = "30d",
    ) -> dict[str, Any]:
        norm_period = period if period in PERIOD_DAYS else "30d"
        since = _cutoff(norm_period)
        company = self._db.get(Company, company_id)
        currency = (company.display_currency or company.currency_code) if company else "CAD"
        sector_code = company.sector_code if company else None

        builder = getattr(self, f"_build_{module_name}", None)
        if builder is None:
            builder = self._build_dashboard
        raw_kpis: list[dict[str, Any]] = builder(company_id, currency=currency, since=since)

        prefs = KPIPreferencesService(self._db).get_preferences(company_id, user_id, module_name)
        enabled_set = set(prefs.get("enabled_keys") or [])
        disabled_set = set(prefs.get("disabled_keys") or [])
        order_list: list[str] = list(prefs.get("order") or [])

        for item in raw_kpis:
            key = item["key"]
            if key in disabled_set:
                item["enabled"] = False
            elif enabled_set:
                item["enabled"] = key in enabled_set or key not in disabled_set
            else:
                item["enabled"] = True

        if order_list:
            pos = {k: i for i, k in enumerate(order_list)}
            raw_kpis.sort(key=lambda item: pos.get(item["key"], len(pos) + 100))

        return {
            "module": module_name,
            "period": norm_period,
            "currency": currency,
            "sector_code": sector_code,
            "computed_at": datetime.now(timezone.utc).isoformat(),
            "ai_credits_consumed": 0,
            "kpis": raw_kpis,
        }

    def _event_filters(self, company_id: UUID, since: datetime | None) -> list[Any]:
        filters = [LiveBusinessEvent.company_id == company_id]
        if since is not None:
            filters.append(LiveBusinessEvent.occurred_at >= since)
        return filters

    def _build_global(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        events = self._db.scalars(select(LiveBusinessEvent).where(*self._event_filters(company_id, since))).all()
        countries = {
            str(e.payload_json.get("country") or "").strip().upper()
            for e in events
            if isinstance(e.payload_json, dict) and e.payload_json.get("country")
        }
        cities = {
            str(e.payload_json.get("city") or "").strip().lower()
            for e in events
            if isinstance(e.payload_json, dict) and e.payload_json.get("city")
        }
        regions = {
            str(e.payload_json.get("region") or "").strip().lower()
            for e in events
            if isinstance(e.payload_json, dict) and e.payload_json.get("region")
        }
        revenue = sum(float(e.amount or 0) for e in events if e.amount is not None and e.event_type in {"SaleCreated", "PaymentReceived", "OrderCreated"})
        has_geo_revenue = any(e.amount is not None for e in events)
        return [
            _kpi(
                key="global_revenue",
                label_fr="Chiffre d'affaires géolocalisé",
                label_en="Geolocated revenue",
                value=round(revenue, 2) if has_geo_revenue else None,
                unit="currency",
                currency=currency,
                reason_fr="Aucun montant enregistré sur la période.",
                reason_en="No revenue amounts recorded in this period.",
                drilldown_route="/dashboard?mode=global",
            ),
            _kpi(
                key="active_countries",
                label_fr="Pays actifs",
                label_en="Active countries",
                value=len(countries),
                unit="count",
                drilldown_route="/dashboard?mode=global",
            ),
            _kpi(
                key="active_cities",
                label_fr="Villes actives",
                label_en="Active cities",
                value=len(cities),
                unit="count",
                drilldown_route="/dashboard?mode=global",
            ),
            _kpi(
                key="active_regions",
                label_fr="Régions couvertes",
                label_en="Covered regions",
                value=len(regions),
                unit="count",
                drilldown_route="/dashboard?mode=global",
            ),
        ]

    def _build_live(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        events = self._db.scalars(select(LiveBusinessEvent).where(*self._event_filters(company_id, since))).all()
        tx_count = len(events)
        sales_amt = sum(float(e.amount or 0) for e in events if e.event_type in {"SaleCreated", "PaymentReceived"} and e.amount is not None)
        refund_amt = sum(float(e.amount or 0) for e in events if e.event_type in {"RefundIssued", "SaleRefunded"} and e.amount is not None)
        pending = sum(1 for e in events if str(e.status).lower() in {"pending", "processing"})
        has_sales = any(e.event_type in {"SaleCreated", "PaymentReceived"} and e.amount is not None for e in events)
        return [
            _kpi(key="live_transactions", label_fr="Transactions", label_en="Transactions", value=tx_count, unit="count", drilldown_route="/dashboard?mode=live"),
            _kpi(
                key="live_revenue",
                label_fr="Revenus",
                label_en="Revenue",
                value=round(sales_amt, 2) if has_sales else None,
                unit="currency",
                currency=currency,
                reason_fr="Aucune vente reçue sur la période.",
                reason_en="No sales received in this period.",
                drilldown_route="/dashboard?mode=live",
            ),
            _kpi(key="live_refunds", label_fr="Remboursements", label_en="Refunds", value=round(refund_amt, 2), unit="currency", currency=currency, drilldown_route="/dashboard?mode=live"),
            _kpi(key="live_pending", label_fr="Opérations en cours", label_en="In progress", value=pending, unit="count", drilldown_route="/dashboard?mode=live"),
        ]

    def _build_dashboard(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        return self._build_live(company_id, currency=currency, since=since)

    def _build_retail(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        events = self._db.scalars(select(LiveBusinessEvent).where(*self._event_filters(company_id, since))).all()
        sales = [e for e in events if e.event_type in {"SaleCreated", "OrderCreated"} and e.amount is not None]
        total_sales = sum(float(e.amount or 0) for e in sales)
        avg_basket = round(total_sales / len(sales), 2) if sales else None
        units = sum(
            int(e.payload_json.get("quantity") or 0)
            for e in sales
            if isinstance(e.payload_json, dict) and str(e.payload_json.get("quantity") or "").isdigit()
        )
        stock_events = [e for e in events if e.event_type in {"InventoryAdjusted", "StockUpdated"}]
        return [
            _kpi(
                key="retail_sales",
                label_fr="Ventes",
                label_en="Sales",
                value=round(total_sales, 2) if sales else None,
                unit="currency",
                currency=currency,
                reason_fr="Aucune vente enregistrée sur la période.",
                reason_en="No sales recorded in this period.",
                drilldown_route="/retail",
            ),
            _kpi(
                key="retail_avg_basket",
                label_fr="Panier moyen",
                label_en="Average basket",
                value=avg_basket,
                unit="currency",
                currency=currency,
                reason_fr="Nécessite au moins une vente chiffrée.",
                reason_en="Requires at least one priced sale.",
                drilldown_route="/retail",
            ),
            _kpi(
                key="retail_units_sold",
                label_fr="Produits vendus",
                label_en="Items sold",
                value=units if units > 0 or sales else None,
                unit="count",
                reason_fr="Quantités absentes des événements.",
                reason_en="Quantities not present in events.",
                drilldown_route="/retail",
            ),
            _kpi(
                key="retail_stock_updates",
                label_fr="Mouvements de stock",
                label_en="Stock updates",
                value=len(stock_events),
                unit="count",
                drilldown_route="/retail",
            ),
        ]

    def _build_accounting(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        tx_q = select(AccountingTransaction).where(AccountingTransaction.company_id == company_id)
        inv_q = select(AccountingInvoice).where(AccountingInvoice.company_id == company_id)
        if since is not None:
            tx_q = tx_q.where(AccountingTransaction.created_at >= since)
            inv_q = inv_q.where(AccountingInvoice.created_at >= since)
        txs = self._db.scalars(tx_q).all()
        invs = self._db.scalars(inv_q).all()

        posted = [t for t in txs if getattr(t, "accounting_status", "posted") == "posted"]
        revenue = sum(float(t.amount) for t in posted if float(t.amount) > 0)
        expenses = sum(abs(float(t.amount)) for t in posted if float(t.amount) < 0)
        profit = revenue - expenses if posted else None
        receivable = sum(float(i.remaining_amount) for i in invs if str(i.direction or "").lower() in {"receivable", "sale", "outbound"})
        payable = sum(float(i.remaining_amount) for i in invs if str(i.direction or "").lower() in {"payable", "purchase", "inbound"})
        taxes = sum(float(t.tax_amount or 0) for t in posted)
        return [
            _kpi(key="acct_revenue", label_fr="Revenus", label_en="Revenue", value=round(revenue, 2) if posted else None, unit="currency", currency=currency, reason_fr="Aucune écriture validée.", reason_en="No posted entries.", drilldown_route="/accounting"),
            _kpi(key="acct_expenses", label_fr="Dépenses", label_en="Expenses", value=round(expenses, 2) if posted else None, unit="currency", currency=currency, reason_fr="Aucune écriture validée.", reason_en="No posted entries.", drilldown_route="/accounting"),
            _kpi(key="acct_profit", label_fr="Bénéfice net", label_en="Net profit", value=round(profit, 2) if profit is not None else None, unit="currency", currency=currency, reason_fr="Nécessite des écritures validées.", reason_en="Requires posted entries.", drilldown_route="/accounting"),
            _kpi(key="acct_receivable", label_fr="Créances", label_en="Receivables", value=round(receivable, 2), unit="currency", currency=currency, drilldown_route="/accounting"),
            _kpi(key="acct_payable", label_fr="Dettes", label_en="Payables", value=round(payable, 2), unit="currency", currency=currency, drilldown_route="/accounting"),
            _kpi(key="acct_taxes", label_fr="Taxes", label_en="Taxes", value=round(taxes, 2) if posted else None, unit="currency", currency=currency, reason_fr="Aucune écriture validée.", reason_en="No posted entries.", drilldown_route="/accounting"),
        ]

    def _build_hr(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        active_users = int(self._db.scalar(select(func.count(User.id)).where(User.company_id == company_id, User.is_active.is_(True))) or 0)
        pending_leaves = int(self._db.scalar(select(func.count(EmployeeLeave.id)).where(EmployeeLeave.company_id == company_id, EmployeeLeave.status == "pending")) or 0)
        approved_leaves = int(self._db.scalar(select(func.count(EmployeeLeave.id)).where(EmployeeLeave.company_id == company_id, EmployeeLeave.status == "approved")) or 0)
        return [
            _kpi(key="hr_headcount", label_fr="Effectif actif", label_en="Active headcount", value=active_users, unit="count", drilldown_route="/hr"),
            _kpi(key="hr_pending_leaves", label_fr="Congés en attente", label_en="Pending leaves", value=pending_leaves, unit="count", drilldown_route="/hr"),
            _kpi(key="hr_approved_leaves", label_fr="Congés approuvés", label_en="Approved leaves", value=approved_leaves, unit="count", drilldown_route="/hr"),
            _kpi(
                key="hr_hours_worked",
                label_fr="Heures travaillées",
                label_en="Hours worked",
                value=None,
                unit="duration",
                reason_fr="Connecteur de paie ou feuille de temps requis.",
                reason_en="Payroll or timesheet connector required.",
                drilldown_route="/hr",
            ),
        ]

    def _build_crm(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        clients = int(self._db.scalar(select(func.count(CRMClient.id)).where(CRMClient.company_id == company_id)) or 0)
        leads = int(self._db.scalar(select(func.count(CRMLead.id)).where(CRMLead.company_id == company_id)) or 0)
        opps = int(self._db.scalar(select(func.count(CRMOpportunity.id)).where(CRMOpportunity.company_id == company_id)) or 0)
        appts = int(self._db.scalar(select(func.count(CRMAppointment.id)).where(CRMAppointment.company_id == company_id)) or 0)
        conv = round((opps / leads) * 100.0, 1) if leads > 0 else None
        return [
            _kpi(key="crm_clients", label_fr="Clients actifs", label_en="Active clients", value=clients, unit="count", drilldown_route="/crm"),
            _kpi(key="crm_leads", label_fr="Prospects", label_en="Leads", value=leads, unit="count", drilldown_route="/crm"),
            _kpi(
                key="crm_conversion",
                label_fr="Taux de conversion",
                label_en="Conversion rate",
                value=conv,
                unit="percent",
                reason_fr="Aucun prospect enregistré pour calculer le taux.",
                reason_en="No leads recorded to compute conversion rate.",
                drilldown_route="/crm",
            ),
            _kpi(key="crm_appointments", label_fr="Rendez-vous", label_en="Appointments", value=appts, unit="count", drilldown_route="/crm"),
        ]

    def _build_marketing(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        events = self._db.scalars(select(LiveBusinessEvent).where(*self._event_filters(company_id, since))).all()
        mkt_events = [e for e in events if e.event_type in {"CampaignLaunched", "ConversionTracked", "AdSpendRecorded"}]
        conversions = sum(1 for e in mkt_events if e.event_type == "ConversionTracked")
        spend = sum(float(e.amount or 0) for e in mkt_events if e.event_type == "AdSpendRecorded" and e.amount is not None)
        return [
            _kpi(key="mkt_engagement", label_fr="Engagement", label_en="Engagement", value=None, unit="percent", reason_fr="Connecteur publicitaire ou social requis.", reason_en="Advertising or social connector required.", drilldown_route="/marketing"),
            _kpi(key="mkt_conversions", label_fr="Conversions", label_en="Conversions", value=conversions, unit="count", drilldown_route="/marketing"),
            _kpi(key="mkt_reach", label_fr="Portée", label_en="Reach", value=None, unit="count", reason_fr="Aucune donnée d'impression synchronisée.", reason_en="No impression data synced.", drilldown_route="/marketing"),
            _kpi(key="mkt_roas", label_fr="Retour sur investissement (ROAS)", label_en="ROAS", value=None if spend <= 0 else None, unit="percent", reason_fr="Nécessite dépenses et revenus attribués.", reason_en="Requires attributed spend and revenue.", drilldown_route="/marketing"),
        ]

    def _build_voice(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        q = select(VoiceCall).where(VoiceCall.company_id == company_id)
        if since is not None:
            q = q.where(VoiceCall.created_at >= since)
        calls = self._db.scalars(q).all()
        handled = sum(1 for c in calls if str(c.status).lower() in {"completed", "ended", "handled"})
        appts = sum(1 for c in calls if c.appointment_id is not None)
        return [
            _kpi(key="voice_received", label_fr="Appels reçus", label_en="Calls received", value=len(calls), unit="count", drilldown_route="/voice"),
            _kpi(key="voice_handled", label_fr="Appels traités", label_en="Calls handled", value=handled, unit="count", drilldown_route="/voice"),
            _kpi(key="voice_avg_duration", label_fr="Durée moyenne", label_en="Average duration", value=None, unit="duration", reason_fr="Durées détaillées indisponibles.", reason_en="Detailed durations unavailable.", drilldown_route="/voice"),
            _kpi(key="voice_appointments", label_fr="Rendez-vous générés", label_en="Appointments booked", value=appts, unit="count", drilldown_route="/voice"),
        ]

    def _build_ocr(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        total_all = int(
            self._db.scalar(
                select(func.count(TenantDocument.id)).where(
                    TenantDocument.company_id == company_id, TenantDocument.kind == "ocr"
                )
            )
            or 0
        )
        q = select(TenantDocument).where(TenantDocument.company_id == company_id, TenantDocument.kind == "ocr")
        if since is not None:
            q = q.where(TenantDocument.created_at >= since)
        docs = self._db.scalars(q).all()
        to_verify = 0
        pending = 0
        for doc in docs:
            text = (doc.extracted_text or "").strip()
            if not text:
                pending += 1
            elif not (doc.analysis_json or "").strip():
                to_verify += 1
        period_note_fr = f"{total_all} document(s) au total (hors période sélectionnée)" if since is not None and len(docs) == 0 and total_all > 0 else None
        period_note_en = f"{total_all} total document(s) (outside selected period)" if since is not None and len(docs) == 0 and total_all > 0 else None
        return [
            _kpi(
                key="ocr_processed",
                label_fr="Documents traités",
                label_en="Processed documents",
                value=len(docs),
                unit="count",
                reason_fr=period_note_fr,
                reason_en=period_note_en,
                drilldown_route="/ocr",
            ),
            _kpi(key="ocr_to_verify", label_fr="Champs à vérifier", label_en="Fields to verify", value=to_verify, unit="count", drilldown_route="/ocr"),
            _kpi(key="ocr_pending", label_fr="Documents en attente", label_en="Pending documents", value=pending, unit="count", drilldown_route="/ocr"),
        ]

    def _build_team(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        used = int(self._db.scalar(select(func.count(User.id)).where(User.company_id == company_id, User.is_active.is_(True))) or 0)
        pending_inv = int(
            self._db.scalar(
                select(func.count(EmployeeInvitation.id)).where(
                    EmployeeInvitation.company_id == company_id,
                    EmployeeInvitation.accepted_at.is_(None),
                    EmployeeInvitation.revoked_at.is_(None),
                )
            )
            or 0
        )
        billing = self._db.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        plan_code = billing.plan_code if billing else "base"
        plan = get_plan(plan_code)
        max_users = getattr(plan, "max_users", None) if plan else None
        available = max(max_users - used - pending_inv, 0) if isinstance(max_users, int) else None
        return [
            _kpi(key="team_used", label_fr="Places utilisées", label_en="Seats used", value=used, unit="count", drilldown_route="/employees"),
            _kpi(
                key="team_available",
                label_fr="Places disponibles",
                label_en="Seats available",
                value=available,
                unit="count",
                reason_fr="Utilisateurs inclus sans plafond commercial.",
                reason_en="Employee accounts included without a commercial seat cap.",
                drilldown_route="/employees",
            ),
            _kpi(key="team_pending", label_fr="Invitations en attente", label_en="Pending invitations", value=pending_inv, unit="count", drilldown_route="/employees"),
        ]

    def _build_contracts(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        contracts = self._db.scalars(select(CompanyContract).where(CompanyContract.company_id == company_id)).all()
        signed = sum(1 for c in contracts if str(c.status).lower() in {"signed", "executed", "active", "verified"})
        pending = sum(1 for c in contracts if str(c.status).lower() in {"draft", "pending", "pending_signature", "awaiting_review", "in_review"})
        to_renew = sum(1 for c in contracts if str(c.status).lower() in {"expiring", "renewal_due", "expired"})
        return [
            _kpi(key="contracts_signed", label_fr="Contrats signés", label_en="Signed contracts", value=signed, unit="count", drilldown_route="/settings/contracts"),
            _kpi(key="contracts_pending", label_fr="En attente", label_en="Pending", value=pending, unit="count", drilldown_route="/settings/contracts"),
            _kpi(key="contracts_renew", label_fr="À renouveler", label_en="To renew", value=to_renew, unit="count", drilldown_route="/settings/contracts"),
        ]

    def _build_connections(self, company_id: UUID, *, currency: str, since: datetime | None) -> list[dict[str, Any]]:
        live_sources = self._db.scalars(select(LiveDataSource).where(LiveDataSource.company_id == company_id)).all()
        commerce = self._db.scalars(select(CommerceConnection).where(CommerceConnection.company_id == company_id)).all()
        datasets = int(self._db.scalar(select(func.count(Dataset.id)).where(Dataset.company_id == company_id)) or 0)
        active = sum(1 for s in live_sources if str(s.connection_status).lower() in {"active", "connected", "live", "synced"}) + sum(
            1 for c in commerce if str(c.status).lower() in {"active", "connected", "synced"}
        )
        errors = sum(1 for s in live_sources if str(s.connection_status).lower() in {"error", "failed", "disconnected"}) + sum(
            1 for c in commerce if str(c.status).lower() in {"error", "failed", "disconnected"}
        )
        return [
            _kpi(key="conn_active", label_fr="Sources actives", label_en="Active sources", value=active, unit="count", drilldown_route="/connections"),
            _kpi(key="conn_datasets", label_fr="Fichiers importés", label_en="Imported files", value=datasets, unit="count", drilldown_route="/connections"),
            _kpi(key="conn_errors", label_fr="Erreurs", label_en="Errors", value=errors, unit="count", drilldown_route="/connections"),
        ]


__all__ = ["KPIIntelligenceService"]
