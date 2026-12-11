"""Voice Master answers only from the company's selected sources. Fiscal tools stay denied."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    CompanyMembership,
    Dataset,
    DatasetStatus,
    Mapping,
    TaxPreparation,
    User,
    UserRole,
)
from backend.app.models.base import CompanyStatus
from backend.app.models.voice import VoiceBusinessConfig
from backend.app.core.permissions import permissions_for
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.voice_premium_service import CANONICAL_10_VOICE_FEATURES, VoicePremiumService
from backend.app.voice.tool_registry import VoiceToolRegistryService
from backend.app.voice.language_resolver import CallLanguageSession
from backend.app.voice.selected_source_intelligence import (
    assert_tool_allowed_for_selected_sources,
    classify_voice_data_intent,
    resolve_authorized_selected_sources,
    voice_master_answer_scope,
)
from backend.app.voice.tool_guard import VoiceToolDenied, VoiceToolGuard
from shared.ai_engine.contracts import TenantContext

PERSISTED_SWITCHES = tuple(item["key"] for item in CANONICAL_10_VOICE_FEATURES[:5])


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'voice-access.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session: Session, slug: str) -> Company:
    company = Company(
        name=f"Co {slug}",
        slug=slug,
        email=f"{slug}@example.test",
        country="CA",
        timezone="America/Montreal",
        industry="Retail",
        subscription_plan="professional",
        status=CompanyStatus.ACTIVE,
        preferred_language="fr",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
    session.flush()
    return company


def _user(session: Session, company: Company) -> User:
    user = User(
        company_id=company.id,
        first_name="Pat",
        last_name="Owner",
        email=f"owner-{uuid4().hex[:8]}@example.test",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
    )
    session.add(user)
    session.flush()
    session.add(CompanyMembership(company_id=company.id, user_id=user.id, role=UserRole.OWNER, is_active=True))
    session.flush()
    return user


def _dataset(session: Session, company: Company, name: str) -> Dataset:
    dataset = Dataset(
        company_id=company.id,
        name=name,
        type="csv",
        source=str(Path(name)),
        status=DatasetStatus.READY,
        uploaded_at=datetime.now(timezone.utc),
        columns_count=4,
        rows_count=12,
    )
    dataset.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1, approved=True)
    session.add(dataset)
    session.flush()
    return dataset


def _select(session: Session, company: Company, dataset_ids: list) -> None:
    RetailSourceService(session).set_workspace_selection(
        TenantContext(company.id),
        mode="SINGLE" if dataset_ids else "NONE",
        selected_source_ids=dataset_ids,
    )


def test_changing_selected_sources_changes_what_voice_may_answer(db_session: Session):
    company = _company(db_session, "voice-scope")
    other = _company(db_session, "voice-other")
    user = _user(db_session, company)
    first = _dataset(db_session, company, "ventes-alpha.csv")
    second = _dataset(db_session, company, "stocks-beta.csv")
    foreign = _dataset(db_session, other, "confidentiel-autre.csv")
    db_session.add(TaxPreparation(
        company_id=company.id,
        fiscal_year=2026,
        country_code="CA",
        authority="CRA",
        form_code="FORM-FISCAL-HIDDEN",
        form_category="federal",
        status="draft_generated",
        summary_json={"sin": "SIN-RAW-998877"},
    ))
    db_session.commit()
    tenant = TenantContext(company.id, user_id=user.id)
    file_intent = classify_voice_data_intent("contenu du fichier", has_selected_dataset=True)

    _select(db_session, company, [first.id])
    alpha = voice_master_answer_scope(db_session, tenant, locale="fr-CA")
    assert alpha["allowed"] is True
    assert alpha["names"] == ["ventes-alpha.csv"]
    assert str(first.id) in alpha["dataset_ids"]
    assert "ventes-alpha.csv" in alpha["answer"]
    assert "stocks-beta.csv" not in alpha["answer"]
    assert foreign.name not in alpha["answer"]
    assert "FORM-FISCAL-HIDDEN" not in alpha["answer"]
    assert "SIN-RAW-998877" not in alpha["answer"]
    assert "rendez-vous" not in alpha["answer"].casefold()
    assert_tool_allowed_for_selected_sources(
        tool_name="get_sales_summary",
        resolution=resolve_authorized_selected_sources(db_session, tenant, require_data_read=True),
        intent=file_intent,
    )

    _select(db_session, company, [second.id])
    beta = voice_master_answer_scope(db_session, tenant, locale="fr-CA")
    assert beta["allowed"] is True
    assert beta["names"] == ["stocks-beta.csv"]
    assert beta["dataset_ids"] != alpha["dataset_ids"]
    assert beta["source_ids"] != alpha["source_ids"]
    assert "stocks-beta.csv" in beta["answer"]
    assert "ventes-alpha.csv" not in beta["answer"]
    assert foreign.name not in beta["answer"]

    _select(db_session, company, [])
    refused = voice_master_answer_scope(db_session, tenant, locale="fr-CA")
    assert refused["allowed"] is False
    assert refused["names"] == []
    assert "inventer" in refused["answer"].casefold()
    with pytest.raises(VoiceToolDenied):
        assert_tool_allowed_for_selected_sources(
            tool_name="get_sales_summary",
            resolution=resolve_authorized_selected_sources(db_session, tenant, require_data_read=True),
            intent=classify_voice_data_intent("ventes du fichier", has_selected_dataset=False),
        )


class _Agent:
    def __init__(self, names: tuple[str, ...]) -> None:
        self.category = "business"
        self.slug = "accounting"
        self.agent_id = "accounting"
        self.allowed_tool_names = names


class _Agents:
    def list_authorized(self, active):
        return [_Agent(("get_financial_overview", "list_fiscal_documents"))]


def test_selected_sources_change_advertised_tools_and_fiscal_stays_hidden(db_session: Session):
    company = _company(db_session, "voice-registry")
    user = _user(db_session, company)
    ledger = _dataset(db_session, company, "grand-livre.csv")
    other = _dataset(db_session, company, "stocks.csv")
    db_session.commit()
    tenant = TenantContext(company.id, user_id=user.id)
    registry = VoiceToolRegistryService(db_session, _Agents())
    granted = frozenset({"get_financial_overview", "list_fiscal_documents"})
    perms = permissions_for(UserRole.OWNER)

    hidden, _ = registry.allowed_tools(
        tenant, perms, granted_voice_tools=granted, active_modules=frozenset({"voice"})
    )
    assert "get_financial_overview" not in hidden
    assert "list_fiscal_documents" not in hidden

    _select(db_session, company, [ledger.id])
    chosen, _ = registry.allowed_tools(
        tenant, perms, granted_voice_tools=granted, active_modules=frozenset({"voice"})
    )
    assert "get_financial_overview" in chosen
    assert "list_fiscal_documents" not in chosen

    _select(db_session, company, [other.id])
    switched, _ = registry.allowed_tools(
        tenant, perms, granted_voice_tools=granted, active_modules=frozenset({"voice"})
    )
    assert "get_financial_overview" in switched
    scope = voice_master_answer_scope(db_session, tenant, locale="fr-CA")
    assert scope["names"] == ["stocks.csv"]
    assert "grand-livre.csv" not in scope["answer"]


def test_fiscal_tools_stay_denied_for_voice_even_when_a_source_is_selected(db_session: Session):
    company = _company(db_session, "voice-fiscal")
    user = _user(db_session, company)
    chosen = _dataset(db_session, company, "grand-livre.csv")
    db_session.commit()
    tenant = TenantContext(company.id, user_id=user.id)
    _select(db_session, company, [chosen.id])
    scope = voice_master_answer_scope(db_session, tenant)
    assert scope["allowed"] is True

    for tool_name in ("list_fiscal_documents", "get_tax_overview", "export_tax_preparation"):
        with pytest.raises(VoiceToolDenied, match="fiscal_documents_forbidden"):
            VoiceToolGuard(db_session).authorize(
                tenant,
                tool_name,
                {"tax:read", "data:read", "ai:use"},
                user_id=user.id,
            )


def test_french_stays_french_and_premium_switches_persist(db_session: Session):
    session = CallLanguageSession(
        tenant_id=uuid4(),
        call_session_id="call-fr",
        primary_locale="fr-CA",
        active_locale="fr-CA",
        allowed_locales=("fr-CA", "en-US"),
        strict_lock=True,
    )
    assert session.process_utterance("Hola, quisiera saber los horarios de atencion por favor ahora") == "fr-CA"
    assert session.process_utterance("Les ventes du fichier sélectionné") == "fr-CA"

    company = _company(db_session, "voice-switches")
    user = _user(db_session, company)
    config = VoiceBusinessConfig(
        company_id=company.id,
        business_name="Atelier Local",
        timezone_name="America/Montreal",
        preferred_language="fr",
        greeting_message="Bonjour.",
        voice_api_key_hash=uuid4().hex,
        voice_api_key_last4="9f3a",
        enabled=True,
        call_policy={"premium_features": {}},
    )
    db_session.add(config)
    db_session.commit()

    service = VoicePremiumService(db_session)
    for key in PERSISTED_SWITCHES:
        if key == "revenue_growth_copilot":
            continue
        service.update_switches(company.id, user.id, feature_key=key, enabled=False)
    service.update_switches(company.id, user.id, feature_key="company_knowledge_brain", enabled=True)
    service.update_switches(company.id, user.id, feature_key="revenue_growth_copilot", enabled=False)
    db_session.expire_all()
    stored = db_session.scalar(select(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == company.id))
    saved = stored.call_policy["premium_features"]
    assert set(PERSISTED_SWITCHES).issubset(saved)
    assert saved["ultra_low_latency_voice"]["enabled"] is False
    assert saved["adaptive_ai_router"]["enabled"] is False
    assert saved["company_knowledge_brain"]["enabled"] is True
    assert saved["revenue_growth_copilot"]["enabled"] is False
    assert saved["employee_performance_coach"]["enabled"] is False
    assert stored.preferred_language == "fr"
    assert stored.ai_coach_enabled is False
