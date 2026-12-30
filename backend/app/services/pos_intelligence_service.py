"""Universal POS & Restaurant Intelligence Service.

Strict guarantees:
- Zero fabricated business figures (empty state returns nulls/zeros with explicit count).
- Strict multi-currency separation (never sums CAD + USD + EUR without explicit conversion).
- Server-side role scoping (waiter/server sees only assigned external_staff_id orders).
- Multi-tenant isolation via company_id filter + PostgreSQL FORCE RLS.
- Strict PCI hygiene (zero card PAN / CVV / bank secrets).
- Idempotent order/payment/webhook ingestion with duplicate tracking.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from backend.app.connectors.pos.base import NormalizedPosLocation, NormalizedPosOrder, NormalizedPosPayment
from backend.app.connectors.pos.generic_import import parse_pos_upload
from backend.app.connectors.pos.registry import POS_PROVIDERS_BY_KEY, list_pos_catalog
from backend.app.connectors.pos.square import SquarePosAdapter
from backend.app.models.commercial_documents import CommercialSale, CommercialSalePayment
from backend.app.models.company import Company
from backend.app.models.pos_connector import (
    PosConnection,
    PosLocation,
    PosOrder,
    PosPayment,
    PosStaffMapping,
    PosSyncLog,
)

# 13 official restaurant roles supported by AVENQO workspace customization
RESTAURANT_ROLES = (
    "owner",
    "general_manager",
    "restaurant_manager",
    "regional_manager",
    "accountant",
    "server",
    "cashier",
    "head_chef",
    "inventory_manager",
    "procurement_manager",
    "hr_manager",
    "marketing_manager",
    "it_manager",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PosIntelligenceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def catalog(self) -> list[dict[str, Any]]:
        return list_pos_catalog()

    def list_connections(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = list(
            self._session.scalars(
                select(PosConnection)
                .where(PosConnection.company_id == company_id)
                .order_by(PosConnection.created_at.desc())
            )
        )
        return [self._serialize_connection(c) for c in rows]

    def create_connection(
        self,
        *,
        company_id: UUID,
        provider: str,
        display_name: str,
        environment: str = "sandbox",
        external_merchant_id: str | None = None,
        created_by_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        key = provider.strip().lower()
        if key not in POS_PROVIDERS_BY_KEY:
            raise ValueError(f"Unknown POS provider: {key}")
        meta = POS_PROVIDERS_BY_KEY[key]
        status = "connected" if key == "generic_pos_import" else meta["status"]
        merchant_id = (external_merchant_id or f"{key}-{company_id}").strip()[:160]
        existing = self._session.scalar(
            select(PosConnection).where(
                PosConnection.company_id == company_id,
                PosConnection.provider == key,
                PosConnection.external_merchant_id == merchant_id,
            )
        )
        if existing:
            return self._serialize_connection(existing)
        conn = PosConnection(
            id=uuid4(),
            company_id=company_id,
            provider=key,
            display_name=display_name.strip()[:160],
            environment="production" if environment == "production" else "sandbox",
            auth_mode=str(meta["auth_mode"]),
            status=status,
            external_merchant_id=merchant_id,
            read_only=True,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(conn)
        self._session.commit()
        self._session.refresh(conn)
        return self._serialize_connection(conn)

    def upsert_location(
        self,
        *,
        company_id: UUID,
        connection_id: UUID,
        loc: NormalizedPosLocation,
    ) -> PosLocation:
        existing = self._session.scalar(
            select(PosLocation).where(
                PosLocation.company_id == company_id,
                PosLocation.connection_id == connection_id,
                PosLocation.external_location_id == loc.external_location_id,
            )
        )
        if existing:
            existing.name = loc.name
            existing.address = loc.address
            existing.city = loc.city
            existing.region = loc.region
            existing.country_code = loc.country_code
            existing.timezone = loc.timezone
            existing.currency = loc.currency
            existing.latitude = loc.latitude
            existing.longitude = loc.longitude
            existing.is_active = loc.is_active
            return existing
        row = PosLocation(
            id=uuid4(),
            company_id=company_id,
            connection_id=connection_id,
            external_location_id=loc.external_location_id,
            name=loc.name,
            address=loc.address,
            city=loc.city,
            region=loc.region,
            country_code=loc.country_code,
            timezone=loc.timezone,
            currency=loc.currency,
            latitude=loc.latitude,
            longitude=loc.longitude,
            is_active=loc.is_active,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def ingest_normalized_batch(
        self,
        *,
        company_id: UUID,
        connection: PosConnection,
        orders: list[NormalizedPosOrder],
        payments: list[NormalizedPosPayment],
        event_kind: str,
        idempotency_key: str,
        source_mode: str = "sandbox",
    ) -> dict[str, Any]:
        """Idempotently ingest POS orders & payments with strict deduplication."""
        existing_log = self._session.scalar(
            select(PosSyncLog).where(
                PosSyncLog.company_id == company_id,
                PosSyncLog.provider == connection.provider,
                PosSyncLog.idempotency_key == idempotency_key,
            )
        )
        if existing_log:
            return {
                "idempotent_replay": True,
                "ingested": 0,
                "duplicates_skipped": len(orders) + len(payments),
                "sync_log_id": str(existing_log.id),
            }

        loc_map: dict[str, UUID] = {
            l.external_location_id: l.id
            for l in self._session.scalars(
                select(PosLocation).where(
                    PosLocation.company_id == company_id,
                    PosLocation.connection_id == connection.id,
                )
            )
        }

        ingested = 0
        duplicates = 0
        order_id_map: dict[str, PosOrder] = {}

        for o in orders:
            existing_order = self._session.scalar(
                select(PosOrder).where(
                    PosOrder.company_id == company_id,
                    PosOrder.provider == connection.provider,
                    PosOrder.external_order_id == o.external_order_id,
                )
            )
            if existing_order:
                order_id_map[o.external_order_id] = existing_order
                duplicates += 1
                continue
            row = PosOrder(
                id=uuid4(),
                company_id=company_id,
                connection_id=connection.id,
                location_id=loc_map.get(o.external_location_id) if o.external_location_id else None,
                provider=connection.provider,
                external_order_id=o.external_order_id,
                source_mode=source_mode,
                channel=o.channel,
                order_state=o.order_state,
                table_label=o.table_label,
                register_id=o.register_id,
                external_staff_id=o.external_staff_id,
                customer_name=o.customer_name,
                currency=o.currency,
                gross_sales_minor=o.gross_sales_minor,
                discount_minor=o.discount_minor,
                tax_minor=o.tax_minor,
                tip_minor=o.tip_minor,
                refunded_minor=o.refunded_minor,
                net_sales_minor=o.net_sales_minor,
                total_minor=o.total_minor,
                ingredient_cost_minor=o.ingredient_cost_minor,
                items_json=o.items,
                taxes_json=o.taxes,
                occurred_at=o.occurred_at,
                timezone=o.timezone,
            )
            self._session.add(row)
            self._session.flush()
            order_id_map[o.external_order_id] = row
            ingested += 1

        for p in payments:
            existing_pay = self._session.scalar(
                select(PosPayment).where(
                    PosPayment.company_id == company_id,
                    PosPayment.provider == connection.provider,
                    PosPayment.external_payment_id == p.external_payment_id,
                )
            )
            if existing_pay:
                duplicates += 1
                continue
            parent = order_id_map.get(p.external_order_id)
            if parent is None:
                parent = self._session.scalar(
                    select(PosOrder).where(
                        PosOrder.company_id == company_id,
                        PosOrder.provider == connection.provider,
                        PosOrder.external_order_id == p.external_order_id,
                    )
                )
            if parent is None:
                continue
            pay_row = PosPayment(
                id=uuid4(),
                company_id=company_id,
                connection_id=connection.id,
                order_id=parent.id,
                provider=connection.provider,
                external_payment_id=p.external_payment_id,
                payment_type=p.payment_type,
                entry_kind=p.entry_kind,
                status=p.status,
                currency=p.currency,
                amount_minor=p.amount_minor,
                tip_minor=p.tip_minor,
                provider_fee_minor=p.provider_fee_minor,
                card_brand=p.card_brand,
                card_last4=p.card_last4,
                payout_reference=p.payout_reference,
                paid_at=p.paid_at,
            )
            self._session.add(pay_row)
            if p.entry_kind == "refund" and p.status == "completed":
                parent.refunded_minor = min(parent.total_minor, parent.refunded_minor + p.amount_minor)
                parent.net_sales_minor = max(parent.gross_sales_minor - parent.discount_minor - parent.refunded_minor, 0)
                if parent.refunded_minor >= parent.gross_sales_minor and parent.gross_sales_minor > 0:
                    parent.order_state = "refunded"
            ingested += 1

        now = _utcnow()
        connection.last_sync_at = now
        connection.records_synced = int(connection.records_synced or 0) + ingested
        connection.last_error = None
        if connection.status in ("pending", "error"):
            connection.status = "connected"

        sync_log = PosSyncLog(
            id=uuid4(),
            company_id=company_id,
            connection_id=connection.id,
            provider=connection.provider,
            event_kind=event_kind,
            idempotency_key=idempotency_key[:160],
            status="ok",
            records_ingested=ingested,
            duplicates_skipped=duplicates,
            safe_metadata={"orders_received": len(orders), "payments_received": len(payments)},
        )
        self._session.add(sync_log)
        self._session.commit()
        return {
            "idempotent_replay": False,
            "ingested": ingested,
            "duplicates_skipped": duplicates,
            "sync_log_id": str(sync_log.id),
        }

    def import_file(
        self,
        *,
        company_id: UUID,
        connection_id: UUID,
        filename: str,
        content: bytes,
    ) -> dict[str, Any]:
        conn = self._get_connection(company_id, connection_id)
        orders, payments = parse_pos_upload(filename, content)
        digest = hashlib.sha256(content).hexdigest()[:24]
        return self.ingest_normalized_batch(
            company_id=company_id,
            connection=conn,
            orders=orders,
            payments=payments,
            event_kind="file_import",
            idempotency_key=f"import:{digest}:{filename[:60]}",
            source_mode=conn.environment,
        )

    def reconcile_to_commercial_sales(self, *, company_id: UUID, connection_id: UUID | None = None) -> dict[str, Any]:
        """Bridge unreconciled POS orders into commercial_sales for receipts (A4/58mm/80mm) & Finance."""
        company = self._session.get(Company, company_id)
        identity_snap = {
            "legal_name": company.name if company else "",
            "trade_name": company.name if company else "",
        }
        filters = [PosOrder.company_id == company_id, PosOrder.reconciled.is_(False)]
        if connection_id is not None:
            filters.append(PosOrder.connection_id == connection_id)
        orders = list(self._session.scalars(select(PosOrder).where(and_(*filters))))
        reconciled_count = 0
        now = _utcnow()
        for o in orders:
            existing_sale = self._session.scalar(
                select(CommercialSale).where(
                    CommercialSale.company_id == company_id,
                    CommercialSale.source_provider == o.provider,
                    CommercialSale.external_sale_id == o.external_order_id,
                )
            )
            if existing_sale is None:
                loc = self._session.get(PosLocation, o.location_id) if o.location_id else None
                sale = CommercialSale(
                    id=uuid4(),
                    company_id=company_id,
                    source_provider=o.provider,
                    external_sale_id=o.external_order_id,
                    invoice_number=f"POS-{o.external_order_id[:20]}",
                    source_mode=o.source_mode,
                    channel=o.channel,
                    establishment_name=loc.name if loc else None,
                    cashier_register=o.register_id,
                    customer_name=o.customer_name,
                    currency=o.currency,
                    subtotal_minor=o.gross_sales_minor,
                    discount_minor=o.discount_minor,
                    shipping_minor=0,
                    tax_total_minor=o.tax_minor,
                    tip_minor=o.tip_minor,
                    total_minor=o.total_minor,
                    refunded_minor=o.refunded_minor,
                    status=o.order_state,
                    items_json=o.items_json or [],
                    taxes_json=o.taxes_json or [],
                    company_identity_snapshot_json=identity_snap,
                    sector_code="restaurant",
                    occurred_at=o.occurred_at,
                )
                self._session.add(sale)
                self._session.flush()
                pos_pays = list(self._session.scalars(select(PosPayment).where(PosPayment.order_id == o.id)))
                for pp in pos_pays:
                    self._session.add(
                        CommercialSalePayment(
                            id=uuid4(),
                            company_id=company_id,
                            sale_id=sale.id,
                            method=pp.payment_type,
                            amount_minor=pp.amount_minor if pp.entry_kind != "refund" else -abs(pp.amount_minor),
                            currency=pp.currency,
                            payment_status="refunded" if pp.entry_kind == "refund" else "received",
                            card_brand=pp.card_brand,
                            card_last4=pp.card_last4,
                            paid_at=pp.paid_at,
                        )
                    )
                o.commercial_sale_id = sale.id
            else:
                o.commercial_sale_id = existing_sale.id
            o.reconciled = True
            o.reconciled_at = now
            reconciled_count += 1
        self._session.commit()
        return {"reconciled_orders": reconciled_count}

    def restaurant_dashboard(
        self,
        *,
        company_id: UUID,
        user_id: UUID | None = None,
        user_role: str = "owner",
        location_id: UUID | None = None,
        currency: str | None = None,
        days: int = 30,
    ) -> dict[str, Any]:
        """Compute real, strictly currency-separated Restaurant KPIs with server-side role scoping."""
        since = _utcnow() - timedelta(days=max(1, min(days, 365)))
        filters = [PosOrder.company_id == company_id, PosOrder.occurred_at >= since]
        if location_id is not None:
            filters.append(PosOrder.location_id == location_id)

        # Role scoping: waiters/servers see ONLY their own assigned external_staff_id orders
        scoped_staff_id: str | None = None
        if user_role.lower() in ("server", "waiter", "serveur", "cashier", "caissier") and user_id is not None:
            staff = self._session.scalar(
                select(PosStaffMapping).where(
                    PosStaffMapping.company_id == company_id,
                    PosStaffMapping.user_id == user_id,
                    PosStaffMapping.active.is_(True),
                )
            )
            scoped_staff_id = staff.external_staff_id if staff else "__NO_ASSIGNED_STAFF_ID__"
            filters.append(PosOrder.external_staff_id == scoped_staff_id)

        orders = list(self._session.scalars(select(PosOrder).where(and_(*filters)).order_by(PosOrder.occurred_at.desc())))
        locations = list(self._session.scalars(select(PosLocation).where(PosLocation.company_id == company_id)))
        loc_by_id = {l.id: l for l in locations}

        # Strict currency separation — pick requested currency or primary currency, expose all found
        currencies_present = sorted({o.currency for o in orders})
        selected_currency = (currency.upper() if currency else (currencies_present[0] if currencies_present else "CAD"))
        cur_orders = [o for o in orders if o.currency == selected_currency]

        tx_count = len(cur_orders)
        gross = sum(o.gross_sales_minor for o in cur_orders)
        discounts = sum(o.discount_minor for o in cur_orders)
        refunds = sum(o.refunded_minor for o in cur_orders)
        net = sum(o.net_sales_minor for o in cur_orders)
        tips = sum(o.tip_minor for o in cur_orders)
        taxes = sum(o.tax_minor for o in cur_orders)
        total = sum(o.total_minor for o in cur_orders)
        ing_costs = [o.ingredient_cost_minor for o in cur_orders if o.ingredient_cost_minor is not None]
        total_ing_cost = sum(ing_costs) if ing_costs else None
        avg_check = (total // tx_count) if tx_count else None
        gross_margin_pct = (
            round(((net - total_ing_cost) / net) * 100, 2)
            if (total_ing_cost is not None and net > 0)
            else None
        )

        hourly: dict[int, int] = defaultdict(int)
        by_location: dict[str, dict[str, Any]] = {}
        top_items_map: dict[str, dict[str, Any]] = {}
        for o in cur_orders:
            hourly[o.occurred_at.hour] += o.net_sales_minor
            loc_key = str(o.location_id) if o.location_id else "unassigned"
            loc_obj = loc_by_id.get(o.location_id) if o.location_id else None
            bucket = by_location.setdefault(
                loc_key,
                {
                    "location_id": loc_key,
                    "name": loc_obj.name if loc_obj else "Non assigné",
                    "city": loc_obj.city if loc_obj else None,
                    "country_code": loc_obj.country_code if loc_obj else None,
                    "timezone": loc_obj.timezone if loc_obj else o.timezone,
                    "latitude": loc_obj.latitude if loc_obj else None,
                    "longitude": loc_obj.longitude if loc_obj else None,
                    "transactions": 0,
                    "net_sales_minor": 0,
                    "tips_minor": 0,
                },
            )
            bucket["transactions"] += 1
            bucket["net_sales_minor"] += o.net_sales_minor
            bucket["tips_minor"] += o.tip_minor
            for item in o.items_json or []:
                nm = str(item.get("name") or "Item")
                it_b = top_items_map.setdefault(nm, {"name": nm, "qty": 0.0, "revenue_minor": 0})
                it_b["qty"] += float(item.get("quantity") or 1)
                it_b["revenue_minor"] += int(item.get("total_minor") or 0)

        reconciled_cnt = sum(1 for o in cur_orders if o.reconciled)
        alerts: list[dict[str, str]] = []
        if tx_count == 0:
            alerts.append({"severity": "info", "code": "no_pos_data", "message": "Aucune transaction POS synchronisée pour cette période."})
        if tx_count > 0 and reconciled_cnt < tx_count:
            alerts.append({
                "severity": "warning",
                "code": "unreconciled_orders",
                "message": f"{tx_count - reconciled_cnt} transaction(s) en attente de rapprochement comptable.",
            })
        if refunds > 0 and gross > 0 and (refunds / gross) >= 0.05:
            alerts.append({
                "severity": "warning",
                "code": "high_refund_rate",
                "message": f"Taux de remboursement élevé ({round(refunds / gross * 100, 1)} %).",
            })

        return {
            "currency": selected_currency,
            "currencies_present": currencies_present,
            "days": days,
            "role_scoped_staff_id": scoped_staff_id,
            "kpis": {
                "revenue_total_minor": total,
                "gross_sales_minor": gross,
                "discounts_minor": discounts,
                "refunds_minor": refunds,
                "net_sales_minor": net,
                "tips_minor": tips,
                "taxes_minor": taxes,
                "transactions_count": tx_count,
                "average_check_minor": avg_check,
                "ingredient_cost_minor": total_ing_cost,
                "gross_margin_pct": gross_margin_pct,
                "reconciled_count": reconciled_cnt,
                "unreconciled_count": tx_count - reconciled_cnt,
            },
            "hourly_sales": [{"hour": h, "net_sales_minor": hourly.get(h, 0)} for h in range(24)],
            "by_location": sorted(by_location.values(), key=lambda x: -x["net_sales_minor"]),
            "top_items": sorted(top_items_map.values(), key=lambda x: -x["revenue_minor"])[:10],
            "recent_orders": [
                {
                    "id": str(o.id),
                    "external_order_id": o.external_order_id,
                    "table_label": o.table_label,
                    "channel": o.channel,
                    "order_state": o.order_state,
                    "currency": o.currency,
                    "total_minor": o.total_minor,
                    "tip_minor": o.tip_minor,
                    "net_sales_minor": o.net_sales_minor,
                    "reconciled": o.reconciled,
                    "commercial_sale_id": str(o.commercial_sale_id) if o.commercial_sale_id else None,
                    "occurred_at": o.occurred_at.isoformat(),
                    "items_summary": ", ".join(str(i.get("name") or "") for i in (o.items_json or [])[:3]),
                }
                for o in cur_orders[:25]
            ],
            "alerts": alerts,
            "source_status": "verified_pos_data" if tx_count > 0 else "empty",
        }

    def _get_connection(self, company_id: UUID, connection_id: UUID) -> PosConnection:
        conn = self._session.scalar(
            select(PosConnection).where(
                PosConnection.id == connection_id,
                PosConnection.company_id == company_id,
            )
        )
        if conn is None:
            raise LookupError("POS connection not found")
        return conn

    def _serialize_connection(self, c: PosConnection) -> dict[str, Any]:
        return {
            "id": str(c.id),
            "provider": c.provider,
            "display_name": c.display_name,
            "environment": c.environment,
            "auth_mode": c.auth_mode,
            "status": c.status,
            "external_merchant_id": c.external_merchant_id,
            "read_only": c.read_only,
            "records_synced": c.records_synced,
            "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
            "last_error": c.last_error,
        }
