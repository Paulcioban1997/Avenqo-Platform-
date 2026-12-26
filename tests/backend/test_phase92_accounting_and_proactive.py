"""Phase 9.2 tests: Proactive BI, currency inference, accounting 403 module_inactive, and opt-in AI synthesis."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from backend.app.services.dynamic_kpi_engine import SemanticDatasetFinancialAnalyzer
from backend.app.services.proactive_intelligence_service import (
    MODULE_DIMENSION_MATRIX,
    ProactiveIntelligenceService,
)
from shared.ai_engine.contracts import TenantContext


def test_detect_currency_infers_usd_from_us_country_column():
    rows = [
        {"Order ID": "CA-1", "Country": "United States", "Sales": "261.96", "Profit": "41.91"},
        {"Order ID": "CA-2", "Country": "United States", "Sales": "731.94", "Profit": "219.58"},
    ]
    curr, confirmed, prov, found = SemanticDatasetFinancialAnalyzer.detect_currency(
        {"sales_amount": "Sales", "profit_amount": "Profit"},
        rows,
        "CAD",
    )
    assert curr == "USD"
    assert confirmed is False
    assert prov == "inferred_from_country_unconfirmed"
    assert found == ["USD"]


def test_superstore_cleaned_analysis_computes_accurate_totals_and_margin():
    rows = [
        {
            "Order ID": "CA-2016-1",
            "Order Date": "2016-11-08",
            "Ship Date": "2016-11-11",
            "Country": "United States",
            "Product Name": "Chair A",
            "Sales": "1000.00",
            "Profit": "250.00",
            "Quantity": "2",
        },
        {
            "Order ID": "CA-2016-2",
            "Order Date": "2016-11-09",
            "Ship Date": "2016-11-16",
            "Country": "United States",
            "Product Name": "Table Loss",
            "Sales": "500.00",
            "Profit": "-125.00",
            "Quantity": "1",
        },
    ]
    analysis = SemanticDatasetFinancialAnalyzer.analyze_rows(
        dataset_id=str(uuid4()),
        dataset_name="Superstore-utf8-cleaned.csv",
        source_format="csv",
        columns=list(rows[0].keys()),
        rows=rows,
        company_default_currency="CAD",
    )
    assert float(analysis.sales_total or 0) == pytest.approx(1500.0)
    assert float(analysis.profit_total or 0) == pytest.approx(125.0)
    assert analysis.currency == "USD"
    assert analysis.currency_confirmed is False
    assert analysis.currency_provenance == "inferred_from_country_unconfirmed"


def test_proactive_briefing_detects_sales_drop_losses_and_never_fakes_cash(monkeypatch):
    cid = uuid4()
    uid = uuid4()
    tenant = TenantContext(company_id=cid, user_id=uid)
    user = SimpleNamespace(
        id=uid,
        company_id=cid,
        role=SimpleNamespace(value="owner"),
        job_title="Propriétaire",
        is_platform_admin=False,
        permission_grants=None,
    )
    company = SimpleNamespace(
        id=cid,
        currency_code="CAD",
        timezone="UTC",
        subscription_plan="professional",
        industry="Retail",
    )

    # 60+ days span where recent 30d dropped sharply vs prior 30d, plus a loss-making product & delayed shipment
    now = datetime.now(timezone.utc)
    d_early = (now - timedelta(days=75)).date().isoformat()
    d_prev = (now - timedelta(days=45)).date().isoformat()
    d_curr = (now - timedelta(days=5)).date().isoformat()
    d_curr_ship = (now - timedelta(days=-2)).date().isoformat()
    rows = [
        {
            "Order ID": "O-0",
            "Order Date": d_early,
            "Ship Date": d_early,
            "Country": "United States",
            "Product Name": "Good Item",
            "Sales": "100.00",
            "Profit": "20.00",
            "Region": "West",
        },
        {
            "Order ID": "O-1",
            "Order Date": d_prev,
            "Ship Date": d_prev,
            "Country": "United States",
            "Product Name": "Good Item",
            "Sales": "1000.00",
            "Profit": "300.00",
            "Region": "West",
        },
        {
            "Order ID": "O-2",
            "Order Date": d_curr,
            "Ship Date": d_curr_ship,
            "Country": "United States",
            "Product Name": "Loss Item",
            "Sales": "400.00",
            "Profit": "-150.00",
            "Region": "West",
        },
    ]
    prep = SimpleNamespace(
        company_id=cid,
        dataset_id=uuid4(),
        version=1,
        rows=tuple(rows),
        canonical_columns={
            "Order ID": "order_id",
            "Order Date": "order_timestamp",
            "Sales": "revenue",
            "Product Name": "product_name",
        },
        profile={},
        mapping={},
        cleaning_report={},
        quality={},
        capability_readiness={},
    )
    fake_snapshot = SimpleNamespace(
        company=company,
        currency="CAD",
        active_source_name="Superstore-utf8-cleaned.csv",
        active_source_type="dataset",
        prepared=(prep,),
        datasets=(SimpleNamespace(id=prep.dataset_id, name="Superstore-utf8-cleaned.csv", type="csv", uploaded_at=now),),
        source_for=lambda _fields: prep,
    )

    db = MagicMock()
    db.get.return_value = company
    db.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))
    db.get_bind.return_value = db.bind

    monkeypatch.setattr(
        "backend.app.services.proactive_intelligence_service.apply_tenant_rls",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "backend.app.services.proactive_intelligence_service.primary_company_sector_code",
        lambda *_a, **_kw: "retail",
    )
    monkeypatch.setattr(
        "backend.app.services.proactive_intelligence_service.effective_permissions",
        lambda _u: ["data:read", "accounting:read"],
    )
    monkeypatch.setattr(
        "backend.app.services.proactive_intelligence_service.ModuleEntitlementService.can_use_module",
        lambda _self, _t, mod: False,
    )
    fake_analytics = MagicMock()
    fake_analytics.load_for_dashboard.return_value = fake_snapshot

    result = ProactiveIntelligenceService(db, analytics=fake_analytics).build_briefing(tenant, user)

    assert result["ai_credits_consumed"] == 0
    assert result["currency"] == "USD"
    assert result["source_context"]["is_realtime"] is False
    assert result["source_context"]["source_type"] == "imported"
    assert result["data_dimensions"]["module_matrix"] == MODULE_DIMENSION_MATRIX

    kpis = {k["key"]: k for k in result["headline_kpis"]}
    assert kpis["revenue"]["value"] == pytest.approx(1500.0)
    # Accounting is inactive: cash_available MUST be unavailable (None), NEVER fake 0
    assert kpis["cash_available"]["available"] is False
    assert kpis["cash_available"]["value"] is None

    alert_ids = {a["id"] for a in result["proactive_items"]}
    assert "sales-drop-comparable" in alert_ids
    assert "margin-leakage-products" in alert_ids
    assert "accounting-module-inactive-hint" in alert_ids
    assert len(result["executive_questions"]) == 5


def test_proactive_synthesize_is_opt_in_and_meters_credits(monkeypatch):
    cid = uuid4()
    uid = uuid4()
    tenant = TenantContext(company_id=cid, user_id=uid)
    user = SimpleNamespace(
        id=uid,
        company_id=cid,
        role=SimpleNamespace(value="owner"),
        job_title="Propriétaire",
        is_platform_admin=False,
        permission_grants=None,
    )
    company = SimpleNamespace(id=cid, currency_code="CAD", subscription_plan="professional")
    db = MagicMock()
    db.get.return_value = company

    svc = ProactiveIntelligenceService(db)
    monkeypatch.setattr(
        svc,
        "build_briefing",
        lambda _t, _u: {
            "sector_code": "retail",
            "role_lens": "executive",
            "currency": "USD",
            "source_context": {"source_name": "Superstore-utf8-cleaned.csv", "source_type": "imported"},
            "headline_kpis": [{"key": "revenue", "value": 1400.0, "change_percent": -60.0, "available": True}],
            "proactive_items": [{"category": "risk", "title_fr": "Baisse", "detail_fr": "-60 %", "title_en": "Drop", "detail_en": "-60%"}],
        },
    )

    fake_gateway = MagicMock()

    async def _fake_generate(*, system_instruction: str, prompt: str):
        assert "NEVER invent numbers" in system_instruction
        assert "Superstore-utf8-cleaned.csv" in prompt
        return SimpleNamespace(
            content='{"summary": "Ventes en baisse de 60 %.", "priorities": ["Analyser les remises"]}',
            provider="openai",
            model="gpt-4o-mini",
            token_usage={"total_tokens": 120},
            attempts=(),
        )

    fake_gateway.generate = _fake_generate

    usage = MagicMock()
    usage.settle_reservation.return_value = SimpleNamespace(actual_credits=2)

    out = asyncio.run(svc.synthesize_briefing(tenant, user, locale="fr", gateway=fake_gateway, usage_service=usage))
    assert out["summary"] == "Ventes en baisse de 60 %."
    assert out["priorities"] == ["Analyser les remises"]
    assert out["ai_credits_consumed"] == 2
    assert out["provider"] == "openai"
    usage.reserve_credits.assert_called_once()
    usage.settle_reservation.assert_called_once()
    usage.release_reservation.assert_not_called()
