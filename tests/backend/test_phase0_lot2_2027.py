"""Phase 0 Lot 2 (2027): Commercial Catalog, Multipart Vault, AI Pricing V2 & Profitability."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.ai.llm.model_registry import LLMRateCard, model_spec
from backend.app.ai.llm.schemas import LLMUsage
from backend.app.models import Base, Company, CompanyVaultDocument, PlatformCompanyClassification, User, UserRole
from backend.app.services.document_vault_service import DocumentVaultService, StorageLimitExceededError
from backend.app.services.platform_profitability import build_platform_profitability
from payments.commercial_margin import simulate_2027_offer_matrix


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()


def test_2027_offer_matrix_flags_tigris_vs_backblaze_b2_honestly():
    rows = simulate_2027_offer_matrix()
    # 3 providers x 3 offers x 2 intervals x 3 utilization levels x 2 cost shock levels = 108 rows
    assert len(rows) == 108
    b2_ent = next(
        r for r in rows
        if r["storage_provider"] == "backblaze_b2"
        and r["offer"] == "enterprise"
        and r["interval"] == "year"
        and r["utilization_pct"] == 100
        and r["cost_shock_pct"] == 0
    )
    tigris_ent = next(
        r for r in rows
        if r["storage_provider"] == "tigris"
        and r["offer"] == "enterprise"
        and r["interval"] == "year"
        and r["utilization_pct"] == 100
        and r["cost_shock_pct"] == 0
    )
    assert b2_ent["target_70_met"] is True
    assert tigris_ent["target_70_met"] is False
    assert b2_ent["evidence_status"] == "scenario_only"
    assert tigris_ent["evidence_status"] == "scenario_only"


def test_ai_pricing_2027_rates_long_context_no_reasoning_double_count_and_fail_closed():
    grok = model_spec("xai", "grok-4.7")
    assert grok.input_cost_per_million_usd == Decimal("2.00")
    assert grok.cached_input_cost_per_million_usd == Decimal("0.50")
    assert grok.output_cost_per_million_usd == Decimal("6.00")
    assert grok.long_context_threshold_tokens == 200_000
    assert grok.long_context_multiplier == Decimal("2")

    opus = model_spec("anthropic", "claude-opus-5-6")
    assert opus.input_cost_per_million_usd == Decimal("4.00")
    assert opus.cached_input_cost_per_million_usd == Decimal("0.20")
    assert opus.output_cost_per_million_usd == Decimal("20.00")

    haiku = model_spec("anthropic", "claude-haiku-5-5")
    assert haiku.cached_input_cost_per_million_usd == Decimal("0.01")

    card = LLMRateCard.from_specs([grok, opus, haiku])
    # Short context (<200k): standard rate; reasoning_tokens NOT double-counted
    short_cost = card.cost_for(LLMUsage(
        provider="xai", model="grok-4.7",
        input_tokens=100_000, cached_input_tokens=0, output_tokens=10_000, reasoning_tokens=5_000,
    ))
    assert short_cost == Decimal("0.26")
    # Long context (>=200k): 2x multiplier applied cleanly
    long_cost = card.cost_for(LLMUsage(
        provider="xai", model="grok-4.7",
        input_tokens=200_000, cached_input_tokens=0, output_tokens=10_000, reasoning_tokens=5_000,
    ))
    assert long_cost == Decimal("0.92")

    # Fail closed on paid provider with zero pricing
    with pytest.raises(ValueError, match="positive input and output pricing"):
        model_spec(
            "openai",
            "gpt-unknown-free-check",
            overrides={"openai:gpt-unknown-free-check": {"input_cost_per_million_usd": "0", "output_cost_per_million_usd": "0"}},
            metadata={"capabilities": ["text"], "context_window": 4096, "max_output_tokens": 1024},
        )


def test_multipart_upload_reservation_dedup_quarantine_and_tenant_isolation(db_session):
    c1 = Company(id=uuid4(), name="Alpha Corp", slug="alpha-corp-lot2", email="alpha@test.local", timezone="America/Toronto", subscription_plan="base", country="CA", industry="retail")
    c2 = Company(id=uuid4(), name="Beta Corp", slug="beta-corp-lot2", email="beta@test.local", timezone="America/Toronto", subscription_plan="base", country="CA", industry="retail")
    u1 = User(id=uuid4(), company_id=c1.id, first_name="A", last_name="One", email="a1@test.local", password_hash="x", role=UserRole.OWNER, is_active=True)
    u2 = User(id=uuid4(), company_id=c2.id, first_name="B", last_name="Two", email="b2@test.local", password_hash="x", role=UserRole.OWNER, is_active=True)
    db_session.add_all([c1, c2, u1, u2])
    db_session.commit()

    svc = DocumentVaultService(db_session)
    # Init reserves quota without appearing in active list
    init = svc.init_multipart_upload(
        company_id=c1.id,
        filename="contract.pdf",
        mime_type="application/pdf",
        expected_bytes=10_000,
        title="Contrat Alpha",
        sha256_hex="a" * 64,
        uploaded_by_user_id=u1.id,
    )
    assert init["ai_credits_consumed"] == 0
    assert init["deduplicated"] is False
    quota_mid = svc.storage_quota(c1.id)
    assert quota_mid["reserved_bytes"] == 10_000
    assert quota_mid["documents_count"] == 0
    assert quota_mid["trash_count"] == 0

    # Oversize (>1 GB Base limit) rejected
    with pytest.raises(StorageLimitExceededError):
        svc.init_multipart_upload(
            company_id=c1.id,
            filename="huge.pdf",
            mime_type="application/pdf",
            expected_bytes=2 * 10**9,
        )

    # Part URL strictly bound to owning company
    from uuid import UUID
    sid = UUID(init["session_id"])
    with pytest.raises(FileNotFoundError):
        svc.presign_multipart_part(company_id=c2.id, session_id=sid, part_number=1)
    part_url = svc.presign_multipart_part(company_id=c1.id, session_id=sid, part_number=1)
    assert part_url["ai_credits_consumed"] == 0

    # Complete with quarantined status blocks download
    done = svc.complete_multipart_upload(
        company_id=c1.id,
        session_id=sid,
        parts=[{"part_number": 1, "etag": "etag-1"}],
        actual_bytes_override=10_000,
        scan_status="quarantined",
    )
    assert done["deduplicated"] is False
    assert svc.storage_quota(c1.id)["reserved_bytes"] == 0
    assert svc.storage_quota(c1.id)["used_bytes"] == 10_000
    doc_id = UUID(done["document"]["id"])
    with pytest.raises(PermissionError, match="quarantaine"):
        svc.get_document_bytes(u1, doc_id)

    # Same SHA-256 in SAME company deduplicates
    dedup = svc.init_multipart_upload(
        company_id=c1.id,
        filename="contract-copy.pdf",
        mime_type="application/pdf",
        expected_bytes=10_000,
        sha256_hex="a" * 64,
    )
    assert dedup["deduplicated"] is True

    # Same SHA-256 in DIFFERENT company NEVER deduplicates cross-tenant
    other = svc.init_multipart_upload(
        company_id=c2.id,
        filename="contract-beta.pdf",
        mime_type="application/pdf",
        expected_bytes=10_000,
        sha256_hex="a" * 64,
    )
    assert other["deduplicated"] is False
    # Abort releases reservation cleanly
    aborted = svc.abort_multipart_upload(company_id=c2.id, session_id=UUID(other["session_id"]))
    assert aborted["aborted"] is True
    assert svc.storage_quota(c2.id)["reserved_bytes"] == 0


def test_platform_profitability_exposes_pnl_cost_centers_and_vendor_checklist(db_session):
    c = Company(id=uuid4(), name="Acme Ent", slug="acme-ent-lot2", email="acme@test.local", timezone="America/Toronto", subscription_plan="enterprise", country="CA", industry="retail")
    db_session.add(c)
    db_session.add(PlatformCompanyClassification(company_id=c.id, classification="commercial"))
    db_session.commit()

    payload = build_platform_profitability(db_session)
    assert payload["scope"] == "platform_metadata_only"
    assert payload["business_access"] is False
    assert payload["impersonation"] is False
    assert set(payload["pnl"].keys()) >= {"revenue", "direct_cogs", "gross_margin", "opex", "operating_income_ebit", "net_income"}
    assert [cc["product"] for cc in payload["cost_centers"]] == ["AVENQO", "FISQORA", "JAVENO", "PMC AI ENGINEERING"]
    assert any(v["vendor"] == "Railway" and v["status"] == "unavailable_invoice_required" for v in payload["vendor_invoice_checklist"])
    assert payload["companies"][0]["included_monthly_credits"] == 100_000
    assert payload["forecast"]["status"] == "simulation_only"
    assert payload["forecast"]["scenarios_2027_count"] == 108
