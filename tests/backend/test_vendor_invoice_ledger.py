"""Actual SQLAlchemy/SQLite invoice ledger, replay and cost-center tests."""
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.app.models.platform_infrastructure_cost import PlatformInfrastructureCost
from backend.app.services.vendor_invoice_ledger import (
    VendorInvoiceConflict,
    VendorInvoiceLine,
    append_invoice_line,
    project_avenqo_operating_costs,
)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'vendor-costs.db'}")
    PlatformInfrastructureCost.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def line(**changes):
    return replace(VendorInvoiceLine(
        period="2026-12", provider="Railway", category="Hosting",
        currency="USD", amount_minor=1200, product_center="AVENQO",
        invoice_reference="INV-001", invoice_line_reference="whole",
        cost_basis="operating_invoice",
    ), **changes)


def test_replay_is_immutable_and_case_normalized(db):
    actor = uuid4()
    first = append_invoice_line(db, line(), actor)
    db.commit()
    second = append_invoice_line(db, line(provider="RAILWAY", note="different note"), actor)
    db.commit()
    assert first.created and not second.created and first.id == second.id
    assert len(db.scalars(select(PlatformInfrastructureCost)).all()) == 1


def test_whole_reference_case_cannot_bypass_split_rule(db):
    actor = uuid4()
    first = append_invoice_line(db, line(invoice_line_reference="WHOLE"), actor)
    db.commit()
    second = append_invoice_line(db, line(invoice_line_reference="whole"), actor)
    db.commit()
    assert first.id == second.id and not second.created
    with pytest.raises(VendorInvoiceConflict, match="invoice_whole_and_lines_conflict"):
        append_invoice_line(db, line(invoice_line_reference="line-1"), actor)


@pytest.mark.parametrize("changes", [
    {"amount_minor": 1300}, {"currency": "CAD"}, {"period": "2027-01"},
    {"category": "Development"}, {"cost_basis": "prepaid_credit"},
])
def test_changed_payload_is_not_second_invoice(db, changes):
    actor = uuid4()
    append_invoice_line(db, line(), actor)
    db.commit()
    with pytest.raises(VendorInvoiceConflict, match="invoice_line_payload_conflict"):
        append_invoice_line(db, line(**changes), actor)
    db.rollback()
    assert len(db.scalars(select(PlatformInfrastructureCost)).all()) == 1


def test_replay_conflict_aborts_entire_batch(db):
    actor = uuid4()
    append_invoice_line(db, line(), actor)
    db.commit()
    append_invoice_line(db, line(invoice_reference="INV-NEW"), actor)
    with pytest.raises(VendorInvoiceConflict):
        append_invoice_line(db, line(amount_minor=450), actor)
    db.rollback()
    rows = db.scalars(select(PlatformInfrastructureCost)).all()
    assert [r.invoice_reference for r in rows] == ["INV-001"]


@pytest.mark.parametrize("refs", [("whole", "line-1"), ("line-1", "whole")])
def test_whole_and_split_line_cannot_overlap(db, refs):
    actor = uuid4()
    append_invoice_line(db, line(invoice_line_reference=refs[0]), actor)
    db.commit()
    with pytest.raises(VendorInvoiceConflict, match="invoice_whole_and_lines_conflict"):
        append_invoice_line(db, line(invoice_line_reference=refs[1]), actor)


def _legacy(db, note, amount):
    db.add(PlatformInfrastructureCost(
        period="2026-12", provider="Railway", category="Hosting",
        currency="USD", amount_minor=amount, note=note, recorded_by=uuid4(),
        created_at=datetime.now(timezone.utc),
    ))


def test_legacy_reference_requires_review_without_overwriting(db):
    _legacy(db, "[AVENQO] ref:INV-001 previous invoice", 100)
    db.commit()
    with pytest.raises(VendorInvoiceConflict, match="legacy_invoice_requires_reconciliation"):
        append_invoice_line(db, line(), uuid4())
    db.rollback()
    assert len(db.scalars(select(PlatformInfrastructureCost)).all()) == 1


def test_multiple_invoices_sum_only_avenqo_operating_costs(db):
    actor = uuid4()
    _legacy(db, None, 900)
    _legacy(db, "[FISQORA] ref:LEGACY", 10000)
    _legacy(db, "[AVENQO] ref:LEGACY", 50000)
    for entry in [
        line(), line(invoice_reference="INV-002", amount_minor=300),
        line(invoice_reference="INV-003", invoice_line_reference="1", amount_minor=20),
        line(invoice_reference="INV-003", invoice_line_reference="2", amount_minor=30),
        line(invoice_reference="INV-004", cost_basis="prepaid_credit", amount_minor=9000),
        line(invoice_reference="INV-005", cost_basis="development", amount_minor=8000),
        line(invoice_reference="INV-006", cost_basis="unallocated", amount_minor=7000),
        line(invoice_reference="INV-007", product_center="FISQORA", amount_minor=6000),
    ]:
        append_invoice_line(db, entry, actor)
    db.commit()
    rows = list(db.scalars(select(PlatformInfrastructureCost).order_by(PlatformInfrastructureCost.created_at)).all())
    costs, audit = project_avenqo_operating_costs(rows, "2026-12")
    assert len(costs) == 1 and costs[0]["amount_minor"] == 1550
    assert audit["operating_invoice_lines"] == 4
    assert audit["excluded_other_centers"] == 2
    assert audit["excluded_non_operating"] == 3
    assert audit["excluded_legacy_tagged"] == 1
    assert audit["legacy_overlap_groups"] == 1
    assert audit["current_period_operating_vendors"] == ["railway"]
    _, other_period = project_avenqo_operating_costs(rows, "2027-01")
    assert other_period["current_period_operating_vendors"] == []

