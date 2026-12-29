"""Master ERP consolidation tests: Procurement, Projects, Manufacturing & Autonomous ERP governance."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.permission_grants import effective_permissions
from backend.app.models import Base, Company, CompanyStatus, User, UserRole
from backend.app.models.erp_modules import ErpAgentApproval
from backend.app.services.autonomous_erp_service import (
    AutonomousErpError,
    AutonomousErpService,
    EmergencyStopActiveError,
)
from backend.app.services.manufacturing_service import ManufacturingError, ManufacturingService
from backend.app.services.procurement_service import ProcurementError, ProcurementService
from backend.app.services.projects_service import ProjectsService
from modules.registry import BUSINESS_MODULE_REGISTRY, BUSINESS_MODULES_BY_KEY
from payments.master_catalog import OFFERS_BY_CODE
from shared.ai_engine.contracts import TenantContext


@pytest.fixture()
def db_ctx():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    c1 = Company(id=uuid4(), name="Alpha Corp", slug="alpha-corp", email="alpha@alpha.test", country="CA", timezone="America/Toronto", industry="manufacturing", status=CompanyStatus.ACTIVE, subscription_plan="enterprise")
    c2 = Company(id=uuid4(), name="Beta Corp", slug="beta-corp", email="beta@beta.test", country="CA", timezone="America/Toronto", industry="retail", status=CompanyStatus.ACTIVE, subscription_plan="enterprise")
    u1 = User(id=uuid4(), company_id=c1.id, email="owner@alpha.test", first_name="Alice", last_name="Alpha", password_hash="x", role=UserRole.OWNER, is_active=True)
    u2 = User(id=uuid4(), company_id=c2.id, email="owner@beta.test", first_name="Bob", last_name="Beta", password_hash="x", role=UserRole.OWNER, is_active=True)
    db.add_all([c1, c2, u1, u2])
    db.commit()
    try:
        yield db, TenantContext(c1.id), TenantContext(c2.id), u1, u2
    finally:
        db.close()


def test_eleven_official_erp_modules_catalog_without_avenqo_prefix():
    expected = ("crm", "accounting", "retail", "procurement", "hr", "projects", "marketing", "manufacturing", "ocr", "voice", "trading")
    for key in expected:
        mod = BUSINESS_MODULES_BY_KEY[key]
        assert mod.is_available
        assert not mod.display_name.lower().startswith("avenqo")
    assert not BUSINESS_MODULES_BY_KEY["workflow"].is_available
    assert not BUSINESS_MODULES_BY_KEY["ai_agents"].is_available
    assert OFFERS_BY_CODE["base"].modules == 2
    assert OFFERS_BY_CODE["professional"].modules == 5
    assert OFFERS_BY_CODE["enterprise"].modules == 11
    assert (OFFERS_BY_CODE["base"].monthly_cad_cents, OFFERS_BY_CODE["base"].annual_cad_cents) == (6999, 74999)
    assert (OFFERS_BY_CODE["professional"].monthly_cad_cents, OFFERS_BY_CODE["professional"].annual_cad_cents) == (19999, 214999)
    assert (OFFERS_BY_CODE["enterprise"].monthly_cad_cents, OFFERS_BY_CODE["enterprise"].annual_cad_cents) == (44999, 479999)


def test_procurement_lifecycle_idempotent_receipt_and_tenant_isolation(db_ctx):
    db, t1, t2, u1, _ = db_ctx
    svc = ProcurementService(db)
    sup = svc.create_supplier(t1, {"name": "Acier Nord", "currency": "CAD", "lead_time_days": 5})
    assert svc.list_suppliers(t2) == []

    po = svc.create_purchase_order(t1, u1.id, {
        "supplier_id": sup["id"],
        "tax_cents": 1500,
        "lines": [{"sku": "STL-10", "description": "Acier 10mm", "quantity_ordered": 10, "unit_cost_cents": 1000}],
    })
    assert po["total_cents"] == 11500
    assert po["status"] == "draft"

    with pytest.raises(ProcurementError):
        svc.transition_po(t1, __import__("uuid").UUID(po["id"]), "received", actor_user_id=u1.id)  # cannot skip approval

    svc.transition_po(t1, __import__("uuid").UUID(po["id"]), "pending_approval", actor_user_id=u1.id)
    svc.transition_po(t1, __import__("uuid").UUID(po["id"]), "approved", actor_user_id=u1.id)
    # Cross-tenant read denied
    with pytest.raises(LookupError):
        svc.get_purchase_order(t2, __import__("uuid").UUID(po["id"]))

    r1 = svc.receive_goods(t1, __import__("uuid").UUID(po["id"]), u1.id, {"idempotency_key": "idem-po-1", "warehouse_location": "MTL-A1"})
    r2 = svc.receive_goods(t1, __import__("uuid").UUID(po["id"]), u1.id, {"idempotency_key": "idem-po-1", "warehouse_location": "MTL-A1"})
    assert r1["idempotent_replay"] is False
    assert r2["idempotent_replay"] is True
    assert r2["receipt_number"] == r1["receipt_number"]
    assert r1["purchase_order"]["status"] == "received"
    assert svc.overview(t1)["goods_receipts_count"] == 1


def test_projects_tasks_time_tracking_and_cost_rollup(db_ctx):
    db, t1, t2, u1, _ = db_ctx
    svc = ProjectsService(db)
    proj = svc.create_project(t1, u1.id, {"name": "Migration ERP", "budget_cents": 500000, "currency": "CAD"})
    pid = __import__("uuid").UUID(proj["id"])
    task = svc.create_task(t1, pid, {"title": "Importer données", "estimated_hours": 4})
    tid = __import__("uuid").UUID(task["id"])
    svc.update_task_status(t1, tid, "in_progress")
    updated = svc.log_time(t1, pid, u1.id, {"task_id": task["id"], "hours": 2.5, "hourly_rate_cents": 10000})
    assert updated["actual_cost_cents"] == 25000
    assert updated["tasks"][0]["logged_hours"] == 2.5
    assert svc.list_projects(t2) == []


def test_manufacturing_bom_work_order_requires_human_qc(db_ctx):
    db, t1, t2, u1, _ = db_ctx
    svc = ManufacturingService(db)
    bom = svc.create_bom(t1, {
        "product_name": "Capteur Thermique X1",
        "sku": "CTX-1",
        "components": [{"component_sku": "MCU-1", "component_name": "Microcontrôleur", "quantity_required": 2, "unit_cost_cents": 500}],
    })
    assert bom["estimated_component_cost_cents"] == 1000
    wo = svc.create_work_order(t1, {"bom_id": bom["id"], "quantity_planned": 50})
    wid = __import__("uuid").UUID(wo["id"])
    svc.transition_wo(t1, wid, "in_progress")
    svc.record_output(t1, wid, {"quantity_produced": 48, "quantity_scrapped": 2})
    svc.transition_wo(t1, wid, "qc_pending")
    # Completion blocked without human QC pass
    with pytest.raises(ManufacturingError):
        svc.transition_wo(t1, wid, "completed")
    svc.add_quality_check(t1, wid, u1.id, {"checkpoint_name": "Test étanchéité", "result": "pass", "measured_value": "OK"})
    done = svc.transition_wo(t1, wid, "completed")
    assert done["status"] == "completed"
    assert done["quantity_produced"] == 48.0
    assert svc.list_work_orders(t2) == []


def test_autonomous_erp_approvals_hash_binding_expiry_and_kill_switch(db_ctx):
    db, t1, t2, u1, _ = db_ctx
    svc = AutonomousErpService(db)
    pol = svc.upsert_policy(t1, u1.id, "procurement", {"execution_level": "approval_required", "max_credits_per_day": 500})
    assert pol["revision_number"] == 1
    ap = svc.create_approval_request(
        t1, u1.id,
        agent_slug="procurement",
        operation_name="create_po_draft",
        module_code="procurement",
        payload={"supplier": "Acier Nord", "total_cents": 15000},
        ttl_minutes=30,
        idempotency_key="req-1",
    )
    from uuid import UUID as _U
    # Cross-tenant cannot see or approve
    assert svc.list_approvals(t2) == []
    with pytest.raises(LookupError):
        svc.decide_approval(t2, _U(ap["id"]), u1.id, approve=True)

    # Emergency stop blocks approval fail-closed
    svc.set_emergency_stop(t1, u1.id, stopped=True, note="QA test")
    with pytest.raises(EmergencyStopActiveError):
        svc.decide_approval(t1, _U(ap["id"]), u1.id, approve=True, expected_payload_sha256=ap["payload_sha256"])

    svc.set_emergency_stop(t1, u1.id, stopped=False, note="QA resume")
    decided = svc.decide_approval(t1, _U(ap["id"]), u1.id, approve=True, expected_payload_sha256=ap["payload_sha256"])
    assert decided["status"] == "approved"
    # Non-replayable
    with pytest.raises(AutonomousErpError):
        svc.decide_approval(t1, _U(ap["id"]), u1.id, approve=True, expected_payload_sha256=ap["payload_sha256"])

    # Tampered payload hash revokes approval
    ap2 = svc.create_approval_request(
        t1, u1.id, agent_slug="procurement", operation_name="create_po_draft",
        module_code="procurement", payload={"amount": 10}, idempotency_key="req-2",
    )
    with pytest.raises(AutonomousErpError):
        svc.decide_approval(t1, _U(ap2["id"]), u1.id, approve=True, expected_payload_sha256="0" * 64)
    assert db.get(ErpAgentApproval, _U(ap2["id"])).status == "revoked"

    # Expired approval rejected
    ap3 = svc.create_approval_request(
        t1, u1.id, agent_slug="procurement", operation_name="create_po_draft",
        module_code="procurement", payload={"amount": 5}, idempotency_key="req-3",
    )
    row3 = db.get(ErpAgentApproval, _U(ap3["id"]))
    row3.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    with pytest.raises(AutonomousErpError):
        svc.decide_approval(t1, _U(ap3["id"]), u1.id, approve=True)

    # Immutable audit trail captured everything
    actions = {a["action"] for a in svc.list_audit_logs(t1)}
    assert {"policy_updated", "approval_requested", "emergency_stop_enabled", "approval_blocked_emergency_stop", "emergency_stop_released", "approval_approved", "approval_hash_mismatch", "approval_expired"} <= actions

    # Permissions check
    assert "agents:manage" in effective_permissions(u1)
    assert "procurement:approve" in effective_permissions(u1)
    assert "manufacturing:qc" in effective_permissions(u1)
