"""Voice Master answers only from the company's selected sources. Fiscal tools stay denied."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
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
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.voice_premium_service import CANONICAL_10_VOICE_FEATURES, VoicePremiumService
from backend.app.voice.tool_registry import VoiceToolRegistryService
from backend.app.voice.direct_answers import resolve_direct_voice_answer
from backend.app.voice.language_resolver import CallLanguageSession
from backend.app.voice.realtime_provider import VoiceArchitectureMode, resolve_voice_architecture_mode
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


def _voice_config(session: Session, company: Company, *, language: str) -> None:
    session.add(VoiceBusinessConfig(
        company_id=company.id,
        business_name=company.name,
        timezone_name="America/Montreal",
        preferred_language=language,
        greeting_message="Bonjour.",
        voice_api_key_hash=uuid4().hex,
        voice_api_key_last4="9f3a",
        enabled=True,
        call_policy={"premium_features": {}},
    ))
    session.commit()


def test_all_ten_premium_switches_stay_inside_one_company(db_session: Session):
    first = _company(db_session, "voice-premium-a")
    second = _company(db_session, "voice-premium-b")
    second.industry = "Clinic"
    second.preferred_language = "en"
    owner_a = _user(db_session, first)
    owner_b = _user(db_session, second)
    _voice_config(db_session, first, language="fr")
    _voice_config(db_session, second, language="en")
    expected = {
        "ultra_low_latency_voice": False,
        "adaptive_ai_router": True,
        "company_knowledge_brain": True,
        "revenue_growth_copilot": False,
        "employee_performance_coach": False,
        "omnichannel_memory": True,
        "live_multilingual_assistant": False,
        "smart_human_handoff": True,
        "self_healing_voice": False,
        "voice_roi_analytics": True,
    }
    assert set(expected) == {item["key"] for item in CANONICAL_10_VOICE_FEATURES}
    service = VoicePremiumService(db_session)
    for key, enabled in expected.items():
        service.update_switches(first.id, owner_a.id, feature_key=key, enabled=enabled)
    with pytest.raises(ValueError):
        service.update_switches(first.id, owner_a.id, feature_key="switch_c", enabled=True)
    db_session.expire_all()
    saved_a = db_session.scalar(select(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == first.id))
    saved_b = db_session.scalar(select(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == second.id))
    stored = saved_a.call_policy["premium_features"]
    assert {key: stored[key]["enabled"] for key in expected} == expected
    assert saved_b.call_policy["premium_features"] == {}
    assert saved_b.preferred_language == "en"
    assert db_session.get(Company, second.id).industry == "Clinic"
    assert all(service.is_switch_enabled(second.id, key) is True for key in expected)
    assert service.is_feature_active_at_runtime(first.id, "employee_performance_coach") is False
    assert owner_b.company_id == second.id


def test_architecture_modes_are_only_a_b_and_hybrid():
    assert {mode.value for mode in VoiceArchitectureMode} == {
        "architecture_a_s2s",
        "architecture_b_modular",
        "hybrid_realtime_central",
    }
    sandbox = SimpleNamespace(voice_architecture_mode="", environment="sandbox")
    cases = {
        "a": VoiceArchitectureMode.ARCHITECTURE_A_S2S,
        "architecture_b_modular": VoiceArchitectureMode.ARCHITECTURE_B_MODULAR,
        "hybrid": VoiceArchitectureMode.HYBRID_REALTIME_CENTRAL,
        "c": VoiceArchitectureMode.HYBRID_REALTIME_CENTRAL,
        "d": VoiceArchitectureMode.HYBRID_REALTIME_CENTRAL,
        "e": VoiceArchitectureMode.HYBRID_REALTIME_CENTRAL,
    }
    for raw, expected in cases.items():
        config = SimpleNamespace(call_policy={"voice_architecture": raw})
        assert resolve_voice_architecture_mode(config, sandbox) == expected
    production = SimpleNamespace(voice_architecture_mode="", environment="production")
    experimental = SimpleNamespace(call_policy={"voice_architecture": "architecture_a_s2s"})
    assert resolve_voice_architecture_mode(experimental, production) == VoiceArchitectureMode.HYBRID_REALTIME_CENTRAL
    certified = SimpleNamespace(call_policy={"voice_architecture": "architecture_a_s2s", "s2s_production_certified": True})
    assert resolve_voice_architecture_mode(certified, production) == VoiceArchitectureMode.ARCHITECTURE_A_S2S


def test_spoken_sections_follow_the_question(db_session: Session):
    company = _company(db_session, "voice-spoken")
    db_session.commit()
    identity = resolve_direct_voice_answer(
        db_session, company_id=company.id, transcript="Qui suis-je ?",
        authenticated_staff=False, locale="fr-CA",
    )
    tasks = resolve_direct_voice_answer(
        db_session, company_id=company.id, transcript="Quelles sont mes tâches ?",
        authenticated_staff=False, locale="fr-CA",
    )
    modules = resolve_direct_voice_answer(
        db_session, company_id=company.id, transcript="Quels modules sont actifs ?",
        authenticated_staff=False, locale="fr-CA",
    )
    appointment = resolve_direct_voice_answer(
        db_session, company_id=company.id, transcript="Je veux un rendez-vous demain à 14 heures",
        authenticated_staff=False, locale="fr-CA",
    )
    assert identity and "NIP" in identity and "employés" in identity
    assert tasks and "coaching" in tasks.casefold() and tasks != identity
    assert modules and "modules" not in modules.casefold()
    assert modules == identity
    assert appointment is None


def test_voice_denies_modules_the_company_did_not_activate(db_session: Session):
    company = _company(db_session, "voice-modules")
    user = _user(db_session, company)
    db_session.commit()
    tenant = TenantContext(company.id, user_id=user.id)
    ModuleEntitlementService(db_session).activate_module(tenant, "voice")
    db_session.commit()
    guard = VoiceToolGuard(db_session)
    perms = permissions_for(UserRole.OWNER)
    with pytest.raises(VoiceToolDenied, match="Retail"):
        guard.authorize(tenant, "search_products", perms, user_id=user.id)
    with pytest.raises(VoiceToolDenied, match="not active"):
        guard.authorize(tenant, "get_financial_overview", perms, user_id=user.id)
    with pytest.raises(VoiceToolDenied, match="fiscal_documents_forbidden"):
        guard.authorize(tenant, "list_fiscal_documents", perms, user_id=user.id)
