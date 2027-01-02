"""Append-only, idempotent provider invoice import and AVENQO cost projection.

A finance operator must identify both the invoice line and its accounting basis.
Unallocated cash purchases are not automatically operating costs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.app.models.platform_infrastructure_cost import PlatformInfrastructureCost

CostBasis = Literal["operating_invoice", "prepaid_credit", "development", "unallocated"]
ProductCenter = Literal["AVENQO", "FISQORA", "JAVENO", "PMC AI ENGINEERING"]
CENTERS = ("AVENQO", "FISQORA", "JAVENO", "PMC AI ENGINEERING")


def _digest(values: list[Any]) -> str:
    data = json.dumps(values, ensure_ascii=True, separators=(",", ":"))
    return sha256(data.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class VendorInvoiceLine:
    period: str
    provider: str
    category: str
    currency: str
    amount_minor: int
    product_center: ProductCenter
    invoice_reference: str
    invoice_line_reference: str
    cost_basis: CostBasis
    note: str | None = None

    def __post_init__(self) -> None:
        if self.invoice_line_reference.casefold() == "whole":
            object.__setattr__(self, "invoice_line_reference", "whole")

    @property
    def group_key(self) -> str:
        return _digest(["v1", self.product_center, self.provider.strip().lower(), self.invoice_reference])

    @property
    def key(self) -> str:
        # Period, amount, currency and classification must NOT be part of the
        # identity: changing them on replay is a conflict, not another invoice.
        return _digest([
            "v1", self.product_center, self.provider.strip().lower(),
            self.invoice_reference, self.invoice_line_reference,
        ])

    @property
    def payload_hash(self) -> str:
        return _digest([
            self.key, self.period, self.category.strip().lower(),
            self.currency.upper(), self.amount_minor, self.cost_basis,
        ])


class VendorInvoiceConflict(ValueError):
    """A replay differs from the stored line or a legacy line needs review."""


@dataclass(frozen=True)
class VendorInvoiceResult:
    id: UUID
    created: bool


def append_invoice_line(
    db: Session, line: VendorInvoiceLine, actor_id: UUID
) -> VendorInvoiceResult:
    """Atomically persist one immutable line; caller commits the complete batch."""
    table = PlatformInfrastructureCost
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        # Serialize the invoice group, including whole-versus-line validation.
        # Bulk callers acquire these locks in sorted group order.
        lock_id = int.from_bytes(bytes.fromhex(line.group_key[:16]), "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})
    elif dialect != "sqlite":
        raise RuntimeError("unsupported_invoice_ledger_database")
    existing_lines = db.scalars(
        select(table.invoice_line_reference).where(
            table.product_center == line.product_center,
            func.lower(func.trim(table.provider)) == line.provider.strip().lower(),
            table.invoice_reference == line.invoice_reference,
            table.import_key.is_not(None),
        )
    ).all()
    if (line.invoice_line_reference == "whole" and any(ref != "whole" for ref in existing_lines)) or (
        line.invoice_line_reference != "whole" and "whole" in existing_lines
    ):
        raise VendorInvoiceConflict("invoice_whole_and_lines_conflict")
    legacy_prefix = f"[{line.product_center}] ref:{line.invoice_reference}"
    legacy_id = db.scalar(
        select(table.id).where(
            table.import_key.is_(None),
            func.lower(func.trim(table.provider)) == line.provider.strip().lower(),
            or_(table.note == legacy_prefix, table.note.startswith(legacy_prefix + " ", autoescape=True)),
        ).limit(1)
    )
    if legacy_id is not None:
        # Never reinterpret or overwrite a previously stored unstructured entry.
        raise VendorInvoiceConflict("legacy_invoice_requires_reconciliation")

    values = dict(
        id=uuid4(),
        period=line.period,
        provider=line.provider.strip(),
        category=line.category.strip(),
        currency=line.currency.upper(),
        amount_minor=line.amount_minor,
        note=line.note.strip() if line.note else None,
        recorded_by=actor_id,
        created_at=datetime.now(timezone.utc),
        product_center=line.product_center,
        invoice_reference=line.invoice_reference,
        invoice_line_reference=line.invoice_line_reference,
        cost_basis=line.cost_basis,
        import_key=line.key,
        import_payload_hash=line.payload_hash,
    )
    if dialect == "postgresql":
        stmt = pg_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=[table.import_key]
        ).returning(table.id)
        created_id = db.execute(stmt).scalar_one_or_none()
    elif dialect == "sqlite":
        sqlite_stmt = sqlite_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=[table.import_key]
        ).returning(table.id)
        created_id = db.execute(sqlite_stmt).scalar_one_or_none()
    else:
        raise RuntimeError("unsupported_invoice_ledger_database")

    if created_id is not None:
        return VendorInvoiceResult(created_id, True)
    existing = db.execute(
        select(table.id, table.import_payload_hash).where(table.import_key == line.key)
    ).one_or_none()
    if existing is None or existing.import_payload_hash != line.payload_hash:
        raise VendorInvoiceConflict("invoice_line_payload_conflict")
    return VendorInvoiceResult(existing.id, False)


def _legacy_center(note: str | None) -> str | None:
    if not note:
        return None
    for center in CENTERS:
        if note.startswith(f"[{center}]"):
            return center
    return None


def project_avenqo_operating_costs(
    rows: list[Any], current_period: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Sum distinct verified invoice lines; do not mix product or cost bases.

    Legacy untagged manual monthly totals retain their latest-record semantics.
    A typed invoice group takes precedence over a manual total for that same
    month/provider/category/currency; the overlap is exposed for reconciliation.
    """
    invoices: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    legacy: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    audit: dict[str, Any] = {
        "operating_invoice_lines": 0,
        "legacy_manual_groups": 0,
        "legacy_overlap_groups": 0,
        "excluded_non_operating": 0,
        "excluded_legacy_tagged": 0,
        "excluded_other_centers": 0,
        "current_period_operating_vendors": [],
    }
    seen_vendors: set[str] = set()
    for row in rows:
        center = row.product_center or _legacy_center(row.note)
        if center is not None and center != "AVENQO":
            audit["excluded_other_centers"] += 1
            continue
        key = (row.period, row.provider.strip().lower(), row.category.strip().lower(), row.currency.upper())
        entry = {
            "period": row.period, "provider": row.provider,
            "category": row.category, "currency": row.currency.upper(),
            "amount_minor": int(row.amount_minor),
        }
        if row.import_key:
            if row.product_center != "AVENQO" or row.cost_basis != "operating_invoice":
                audit["excluded_non_operating"] += 1
                continue
            audit["operating_invoice_lines"] += 1
            if row.period == current_period:
                seen_vendors.add(row.provider.strip().lower())
            if key in invoices:
                invoices[key]["amount_minor"] += entry["amount_minor"]
            else:
                invoices[key] = entry
        elif center is not None:
            # Earlier bulk import had free-text provenance with no replay key:
            # do not silently certify a potentially duplicated invoice.
            audit["excluded_legacy_tagged"] += 1
        else:
            legacy[key] = entry

    audit["legacy_manual_groups"] = len(legacy)
    audit["legacy_overlap_groups"] = len(invoices.keys() & legacy.keys())
    audit["current_period_operating_vendors"] = sorted(seen_vendors)
    return list({**legacy, **invoices}.values()), audit

