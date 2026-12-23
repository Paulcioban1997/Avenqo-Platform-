"""Transport & Logistics Intelligence Service (HOS/ELD read-only, Dispatch Center, BOL/POD).

COMPLIANCE GUARANTEES:
- Never substitutes for certified ELDs; never modifies official HOS hours.
- Stale (> 15 min) or missing synced_at forces availability_verified=False ("À vérifier").
- Final assignment decision always belongs to a human dispatcher.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.sector_engine import TransportDispatch, TransportDocument, TransportEldSnapshot

ELD_STALE_SECONDS = 900  # 15 minutes


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _eld_freshness(synced_at: datetime | None, now: datetime) -> tuple[bool, int | None]:
    ts = _as_utc(synced_at)
    if ts is None:
        return False, None
    age = int((now - ts).total_seconds())
    return (0 <= age <= ELD_STALE_SECONDS), max(0, age)


class TransportIntelligenceService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def upsert_eld_snapshot(
        self,
        company_id: UUID,
        *,
        driver_name: str,
        vehicle_code: str,
        duty_status: str,
        driving_remaining_minutes: int | None,
        on_duty_remaining_minutes: int | None,
        break_remaining_minutes: int | None,
        cycle_remaining_minutes: int | None,
        rest_period_minutes: int | None = None,
        next_available_at: datetime | None = None,
        regulatory_regime: str = "CA_SOUTH_70H_7D",
        source_provider: str = "manual_snapshot",
        synced_at: datetime | None = None,
        driver_user_id: UUID | None = None,
        daily_history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        snap = TransportEldSnapshot(
            company_id=company_id,
            driver_user_id=driver_user_id,
            driver_name=driver_name.strip(),
            vehicle_code=vehicle_code.strip(),
            duty_status=duty_status.upper(),
            driving_remaining_minutes=driving_remaining_minutes,
            on_duty_remaining_minutes=on_duty_remaining_minutes,
            break_remaining_minutes=break_remaining_minutes,
            cycle_remaining_minutes=cycle_remaining_minutes,
            rest_period_minutes=rest_period_minutes,
            next_available_at=next_available_at,
            regulatory_regime=regulatory_regime,
            source_provider=source_provider,
            synced_at=synced_at,
            daily_history_json=list(daily_history or []),
        )
        self._db.add(snap)
        self._db.commit()
        return self._serialize_eld(snap, datetime.now(timezone.utc))

    def _serialize_eld(self, snap: TransportEldSnapshot, now: datetime) -> dict[str, Any]:
        fresh, age_sec = _eld_freshness(snap.synced_at, now)
        has_hours = snap.driving_remaining_minutes is not None
        verified = fresh and has_hours
        if not verified:
            display_status = "À vérifier"
        elif snap.duty_status == "D":
            display_status = "En mission"
        elif snap.duty_status in {"OFF", "SB"}:
            display_status = "En repos" if (snap.driving_remaining_minutes or 0) <= 0 else "Disponible"
        else:
            display_status = "En service"
        return {
            "id": str(snap.id),
            "driver_user_id": str(snap.driver_user_id) if snap.driver_user_id else None,
            "driver_name": snap.driver_name,
            "vehicle_code": snap.vehicle_code,
            "duty_status": snap.duty_status,
            "display_status": display_status,
            "driving_remaining_minutes": snap.driving_remaining_minutes,
            "on_duty_remaining_minutes": snap.on_duty_remaining_minutes,
            "break_remaining_minutes": snap.break_remaining_minutes,
            "cycle_remaining_minutes": snap.cycle_remaining_minutes,
            "rest_period_minutes": snap.rest_period_minutes,
            "next_available_at": snap.next_available_at.isoformat() if snap.next_available_at else None,
            "regulatory_regime": snap.regulatory_regime,
            "source_provider": snap.source_provider,
            "synced_at": snap.synced_at.isoformat() if snap.synced_at else None,
            "age_seconds": age_sec,
            "availability_verified": verified,
            "recommended_for_dispatch": bool(verified and (snap.driving_remaining_minutes or 0) >= 60 and snap.duty_status != "D"),
            "compliance_notice": "Lecture seule — ne remplace pas l'ELD certifié (Transports Canada).",
            "daily_history": list(snap.daily_history_json or []),
        }

    def list_fleet_board(self, company_id: UUID) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        snaps = list(
            self._db.scalars(
                select(TransportEldSnapshot)
                .where(TransportEldSnapshot.company_id == company_id)
                .order_by(TransportEldSnapshot.created_at.desc())
            ).all()
        )
        serialized = [self._serialize_eld(s, now) for s in snaps]
        dispatches = self.list_dispatches(company_id)
        documents = self.list_documents(company_id)
        return {
            "summary": {
                "drivers_count": len(serialized),
                "on_mission_count": sum(1 for r in serialized if r["display_status"] == "En mission"),
                "resting_count": sum(1 for r in serialized if r["display_status"] == "En repos"),
                "to_verify_count": sum(1 for r in serialized if not r["availability_verified"]),
                "available_count": sum(1 for r in serialized if r["recommended_for_dispatch"]),
            },
            "drivers": serialized,
            "dispatches": dispatches,
            "documents": documents,
            "eld_disclaimer": "AVENQO ne remplace jamais les dispositifs électroniques de consignation (ELD) certifiés.",
            "connectors": [
                {"provider": "samsara", "status": "configuration_required"},
                {"provider": "isaac_instruments", "status": "partner_approval_pending"},
                {"provider": "geotab", "status": "partner_approval_pending"},
            ],
        }

    def driver_self_view(self, company_id: UUID, user_id: UUID) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        snap = self._db.scalar(
            select(TransportEldSnapshot)
            .where(TransportEldSnapshot.company_id == company_id, TransportEldSnapshot.driver_user_id == user_id)
            .order_by(TransportEldSnapshot.created_at.desc())
        )
        missions = list(
            self._db.scalars(
                select(TransportDispatch)
                .where(TransportDispatch.company_id == company_id, TransportDispatch.driver_user_id == user_id)
                .order_by(TransportDispatch.created_at.desc())
            ).all()
        )
        mission_ids = [m.id for m in missions]
        docs = (
            list(
                self._db.scalars(
                    select(TransportDocument).where(
                        TransportDocument.company_id == company_id,
                        TransportDocument.dispatch_id.in_(mission_ids),
                    )
                ).all()
            )
            if mission_ids
            else []
        )
        return {
            "eld": self._serialize_eld(snap, now) if snap else None,
            "missions": [self._serialize_dispatch(m) for m in missions],
            "documents": [self._serialize_document(d) for d in docs],
            "driving_safety_notice": "Aucune interaction distrayante pendant la conduite. Consultez les documents à l'arrêt.",
        }

    def create_dispatch(
        self,
        company_id: UUID,
        *,
        actor_user_id: UUID,
        reference: str,
        vehicle_code: str,
        origin_city: str,
        destination_city: str,
        driver_user_id: UUID | None = None,
        driver_name: str | None = None,
        trailer_code: str | None = None,
        origin_lat: float | None = None,
        origin_lng: float | None = None,
        destination_lat: float | None = None,
        destination_lng: float | None = None,
        instructions: str | None = None,
    ) -> dict[str, Any]:
        row = TransportDispatch(
            company_id=company_id,
            reference=reference.strip(),
            driver_user_id=driver_user_id,
            driver_name=driver_name.strip() if driver_name else None,
            vehicle_code=vehicle_code.strip(),
            trailer_code=trailer_code.strip() if trailer_code else None,
            origin_city=origin_city.strip(),
            origin_lat=origin_lat,
            origin_lng=origin_lng,
            destination_city=destination_city.strip(),
            destination_lat=destination_lat,
            destination_lng=destination_lng,
            status="assigned" if (driver_user_id or driver_name) else "planned",
            instructions=instructions,
            assigned_by_user_id=actor_user_id,
        )
        self._db.add(row)
        self._db.commit()
        return self._serialize_dispatch(row)

    def list_dispatches(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(TransportDispatch)
            .where(TransportDispatch.company_id == company_id)
            .order_by(TransportDispatch.created_at.desc())
        ).all()
        return [self._serialize_dispatch(r) for r in rows]

    def _serialize_dispatch(self, row: TransportDispatch) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "reference": row.reference,
            "driver_user_id": str(row.driver_user_id) if row.driver_user_id else None,
            "driver_name": row.driver_name,
            "vehicle_code": row.vehicle_code,
            "trailer_code": row.trailer_code,
            "origin_city": row.origin_city,
            "destination_city": row.destination_city,
            "status": row.status,
            "instructions": row.instructions,
            "eta_at": row.eta_at.isoformat() if row.eta_at else None,
        }

    def attach_document(
        self,
        company_id: UUID,
        *,
        dispatch_id: UUID,
        doc_type: str,
        file_name: str,
        signed_by: str | None = None,
        accounting_entry_ref: str | None = None,
    ) -> dict[str, Any]:
        dispatch = self._db.scalar(
            select(TransportDispatch).where(TransportDispatch.id == dispatch_id, TransportDispatch.company_id == company_id)
        )
        if dispatch is None:
            raise ValueError("Expédition introuvable")
        kind = doc_type.strip().upper()
        if kind not in {"BOL", "POD"}:
            raise ValueError("Type de document invalide (BOL ou POD)")
        doc = TransportDocument(
            company_id=company_id,
            dispatch_id=dispatch_id,
            doc_type=kind,
            file_name=file_name.strip(),
            signed_by=signed_by.strip() if signed_by else None,
            signed_at=datetime.now(timezone.utc) if signed_by else None,
            ocr_status="queued",
            accounting_reconciled=bool(accounting_entry_ref),
            accounting_entry_ref=accounting_entry_ref,
        )
        self._db.add(doc)
        self._db.commit()
        return self._serialize_document(doc)

    def list_documents(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(TransportDocument)
            .where(TransportDocument.company_id == company_id)
            .order_by(TransportDocument.created_at.desc())
        ).all()
        return [self._serialize_document(r) for r in rows]

    def _serialize_document(self, doc: TransportDocument) -> dict[str, Any]:
        return {
            "id": str(doc.id),
            "dispatch_id": str(doc.dispatch_id),
            "doc_type": doc.doc_type,
            "file_name": doc.file_name,
            "signed_by": doc.signed_by,
            "signed_at": doc.signed_at.isoformat() if doc.signed_at else None,
            "ocr_status": doc.ocr_status,
            "accounting_reconciled": doc.accounting_reconciled,
            "accounting_entry_ref": doc.accounting_entry_ref,
        }
