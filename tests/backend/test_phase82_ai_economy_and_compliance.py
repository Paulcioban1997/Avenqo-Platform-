"""Phase 8.2 comprehensive unit tests: profitability, 18+ eligibility, sensitive compliance, workflow retirement, 80mm PDF alias."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.ai.usage.economics import simulate_scale_profitability
from backend.app.dependencies.ai_authorization import get_active_ai_membership
from backend.app.services.age_eligibility_service import (
    AgeEligibilityService,
    evaluate_age_from_birth_year,
    minor_exception_enabled,
)
from backend.app.services.sensitive_compliance import (
    get_domain_policy,
    is_autonomous_action_blocked,
    list_all_policies,
)


def test_scale_profitability_simulator_covers_10_to_10000():
    rows = simulate_scale_profitability(
        provider_cost_per_credit_usd=Decimal("0.00030"),
        utilization_rate=Decimal("1.0"),
    )
    assert [r["companies"] for r in rows] == [10, 100, 1_000, 10_000]
    for r in rows:
        assert r["revenue_cad"] > 0
        assert r["ai_cost_usd"] > 0
        assert r["stripe_fees_cad"] > 0
        assert r["infra_and_storage_cad"] > 0
        assert "pas un bénéfice net" in str(r["label_note"])


def test_age_eligibility_default_policy_and_minor_gate_off(monkeypatch):
    monkeypatch.delenv("MINOR_ENTREPRENEUR_EXCEPTION_ENABLED", raising=False)
    assert minor_exception_enabled() is False

    is_adult, age = evaluate_age_from_birth_year(2000, current_year=2026)
    assert is_adult is True and age == 26
    is_adult_minor, minor_age = evaluate_age_from_birth_year(2012, current_year=2026)
    assert is_adult_minor is False and minor_age == 14

    svc = AgeEligibilityService(MagicMock())
    with pytest.raises(PermissionError):
        svc.submit_minor_application(
            applicant_email="minor@qa.avenqo.ca",
            country_code="CA",
            birth_year=2011,
            business_registry_ref="REQ-123",
        )


def test_minor_restricted_user_blocked_from_ai_endpoints():
    identity = SimpleNamespace(
        user=SimpleNamespace(
            id=uuid4(),
            company_id=uuid4(),
            is_platform_admin=False,
            platform_role=None,
            is_minor_restricted=True,
            minor_ai_blocked=True,
        )
    )
    with pytest.raises(HTTPException) as exc:
        get_active_ai_membership(identity=identity, db=MagicMock())
    assert exc.value.status_code == 403
    assert "MINOR_AI_POLICY_RESTRICTED" in str(exc.value.detail)


def test_sensitive_compliance_blocks_autonomous_high_impact_actions():
    assert len(list_all_policies()) >= 5
    assert is_autonomous_action_blocked("medical", "clinical_diagnosis") is True
    assert is_autonomous_action_blocked("medical", "calculate_dosage") is True
    assert is_autonomous_action_blocked("trading", "execute_live_trade_order") is True
    assert is_autonomous_action_blocked("hr", "autonomous_termination_decision") is True
    assert is_autonomous_action_blocked("accounting", "file_tax_return_autonomously") is True
    assert is_autonomous_action_blocked("legal", "sign_legal_contract_autonomously") is True
    policy = get_domain_policy("accounting")
    assert policy is not None
    assert policy["advisory_classification"] == "informational_only"
    assert policy["requires_qualified_human_review"] is True


def test_alembic_apply_force_rls_policies_never_passed_bare_string():
    import ast
    from pathlib import Path

    versions_dir = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    offenders: list[str] = []
    for py_file in sorted(versions_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "apply_force_rls_policies"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)
            ):
                offenders.append(f"{py_file.name}:{node.lineno}")
    assert offenders == [], f"apply_force_rls_policies called with bare string: {offenders}"

