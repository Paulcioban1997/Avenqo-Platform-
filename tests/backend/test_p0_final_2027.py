"""Focused unit tests for AVENQO Master 2027 P0 Final enhancements."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

from backend.app.ai.usage.economics import simulate_scale_profitability
from backend.app.services.document_vault_service import scan_upload_payload, validate_upload_header
from backend.app.services.stripe_gateway import StripeGateway
from payments.commercial_margin import FX_CAD_USD, FX_USD_CAD, simulate_2027_scale_matrix


def test_fx_rate_is_unified_across_margin_and_economics() -> None:
    expected_cad_per_usd = Decimal("1.4426")
    assert FX_USD_CAD == expected_cad_per_usd
    assert abs((Decimal("1") / FX_CAD_USD) - expected_cad_per_usd) < Decimal("0.001")
    rows = simulate_scale_profitability()
    assert rows
    # Ensure canonical default matches FX_USD_CAD (1.4426), not stale 1/0.72 (1.3889).
    r10 = next(r for r in rows if r["companies"] == 10)
    expected_cad = round(float(Decimal(str(r10["ai_cost_usd"])) * expected_cad_per_usd), 2)
    assert abs(float(r10["ai_cost_cad"]) - expected_cad) <= 0.15


def test_scale_matrix_covers_all_sizes_profiles_and_shocks() -> None:
    matrix = simulate_2027_scale_matrix()
    # 3 storage providers x 5 company counts x 4 usage profiles x 3 shocks = 180 scenarios
    assert len(matrix) == 180
    assert {r["companies"] for r in matrix} == {10, 50, 100, 500, 1000}
    assert {r["usage_profile"] for r in matrix} == {"low", "medium", "high", "maximum"}
    assert {r["cost_shock_pct"] for r in matrix} == {0, 20, 30}
    assert all(r["evidence_status"] == "scenario_only" for r in matrix)
    assert all(r["other_direct_status"] == "simulation_assumption_unverified" for r in matrix)


def test_eicar_signature_is_quarantined() -> None:
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    assert scan_upload_payload(eicar) == "quarantined"
    try:
        validate_upload_header("invoice.pdf", "application/pdf", eicar)
    except ValueError as exc:
        assert "quarantaine" in str(exc).lower()
    else:
        raise AssertionError("EICAR payload must be rejected")
    assert scan_upload_payload(b"%PDF-1.7\nhello world") == "clean"


def test_stripe_pmc_excludes_bnpl_and_unsupported_wallets() -> None:
    gw = StripeGateway("sk_test_dummy", automatic_tax_enabled=False)
    fake_pmc = MagicMock()
    fake_pmc.active = True
    fake_pmc.id = "pmc_test_123"
    fake_pmc.to_dict_recursive.return_value = {
        "card": {"available": True},
        "apple_pay": {"available": True},
        "google_pay": {"available": False},
        "link": {"available": True},
        "affirm": {"available": True},
        "klarna": {"available": True},
    }
    fake_list = MagicMock()
    fake_list.data = [fake_pmc]
    with patch("backend.app.services.stripe_gateway.stripe.StripeClient") as mock_client:
        mock_client.return_value.v1.payment_method_configurations.list.return_value = fake_list
        res = gw.list_setup_eligible_payment_methods()

    eligible_codes = {m["code"] for m in res["eligible_methods"]}
    excluded_codes = {m["code"] for m in res["excluded_methods"]}
    assert eligible_codes == {"card", "apple_pay", "link"}
    assert {"google_pay", "samsung_pay", "affirm", "klarna"}.issubset(excluded_codes)


def test_detach_trial_pm_refuses_when_used_by_active_sub() -> None:
    gw = StripeGateway("sk_test_dummy", automatic_tax_enabled=False)
    active_sub = MagicMock()
    active_sub.to_dict_recursive.return_value = {
        "id": "sub_active_other",
        "status": "active",
        "default_payment_method": "pm_shared_123",
    }
    subs_list = MagicMock()
    subs_list.data = [active_sub]
    with patch("backend.app.services.stripe_gateway.stripe.StripeClient") as mock_client:
        mock_client.return_value.v1.subscriptions.list.return_value = subs_list
        res = gw.detach_trial_payment_method_safely(
            "cus_123",
            "pm_shared_123",
            exclude_subscription_id="sub_trial_1",
        )
        assert res["detached"] is False
        assert res["reason"] == "used_by_active_subscription"
        mock_client.return_value.v1.payment_methods.detach.assert_not_called()


def test_detach_trial_pm_succeeds_when_exclusive_to_trial() -> None:
    gw = StripeGateway("sk_test_dummy", automatic_tax_enabled=False)
    trial_sub = MagicMock()
    trial_sub.to_dict_recursive.return_value = {
        "id": "sub_trial_1",
        "status": "canceled",
        "default_payment_method": "pm_trial_only",
    }
    subs_list = MagicMock()
    subs_list.data = [trial_sub]
    with patch("backend.app.services.stripe_gateway.stripe.StripeClient") as mock_client:
        mock_client.return_value.v1.subscriptions.list.return_value = subs_list
        res = gw.detach_trial_payment_method_safely(
            "cus_123",
            "pm_trial_only",
            exclude_subscription_id="sub_trial_1",
        )
        assert res["detached"] is True
        mock_client.return_value.v1.payment_methods.detach.assert_called_once_with("pm_trial_only")
