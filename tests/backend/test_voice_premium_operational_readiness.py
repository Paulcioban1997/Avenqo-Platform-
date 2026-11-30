"""Tests de validation P0/P1 : 10 capacités Voice Premium réelles, interrupteurs ON/OFF et ROI Analytics.

Vérifie :
1. Les 10 capacités Voice Premium sont fonctionnelles (`available_count == 10`, `testing_count == 0`, `coming_soon_count == 0`)
   avec calcul dynamique du statut opérationnel (`ready`, `configuration_required`, `disabled`, `dependency_required`, `not_entitled`).
2. Persistance réelle des interrupteurs individuels ON/OFF, `enable_all` et `disable_all` dans PostgreSQL/SQLite.
3. Gestion des dépendances : désactiver `company_knowledge_brain` passe `revenue_growth_copilot` en `dependency_required` ou le désactive.
4. Effet réel à l'exécution :
   - `VoicePremiumService.is_feature_active_at_runtime(...)`
   - Verrouillage strict de la langue unique si `live_multilingual_assistant` est OFF
   - Suspension du transfert automatique si `smart_human_handoff` est OFF
   - Sans jamais contourner les sécurités obligatoires (NIP employé, isolation multi-tenant, source sélectionnée).
5. Calcul honnête du Voice ROI Analytics (zéro valeur simulée lorsque 0 appel existe).
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import Base, BillingAccount, Company, CompanyModule, Module, User
from backend.app.models.base import CompanyModuleStatus, CompanyStatus
from backend.app.models.voice import VoiceBusinessConfig
from backend.app.routers.voice import (
    VoicePremiumFeatureUpdateRequest,
    list_voice_premium_features,
    update_voice_premium_features,
)
from backend.app.services.voice_premium_service import VoicePremiumService
from backend.app.voice.realtime_provider import build_personality_system_prompt


@pytest.fixture
def voice_db(tmp_path):
    db_path = tmp_path / "test_voice_readiness.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    yield session
    session.close()
    engine.dispose()


def _seed_voice_company(
    voice_db: Session,
    *,
    voice_enabled: bool = True,
    subscription_plan: str = "enterprise",
) -> tuple[Company, User, VoiceBusinessConfig]:
    cid = uuid4()
    company = Company(
        id=cid,
        name="Produits Ero Test",
        slug=f"produits-ero-{cid.hex[:8]}",
        email=f"contact-{cid.hex[:6]}@produitsero.com",
        country="Canada",
        timezone="America/Toronto",
        industry="Retail",
        status=CompanyStatus.ACTIVE,
        subscription_plan=subscription_plan,
    )
    voice_db.add(company)
    voice_db.add(
        BillingAccount(
            company_id=company.id,
            plan_code=subscription_plan,
            status="active",
        )
    )
    voice_mod = voice_db.scalar(select(Module).where(Module.code == "voice"))
    if voice_mod is None:
        voice_mod = Module(name="Voice AI", code="voice", is_active=True)
        voice_db.add(voice_mod)
        voice_db.flush()
    voice_db.add(
        CompanyModule(
            company_id=company.id,
            module_id=voice_mod.id,
            activated_at=datetime.now(timezone.utc),
            status=CompanyModuleStatus.ACTIVE,
        )
    )

    user = User(
        id=uuid4(),
        company_id=company.id,
        email=f"founder-{cid.hex[:6]}@ero.com",
        password_hash="hashed_pw_test",
        first_name="Paul",
        last_name="M",
        is_active=True,
    )
    voice_db.add(user)

    config = VoiceBusinessConfig(
        id=uuid4(),
        company_id=company.id,
        business_name="Produits Éro",
        timezone_name="America/Toronto",
        opening_hours={"monday": "9h-17h"},
        services=["vente", "livraison"],
        transfer_phone="+15145551234",
        telnyx_phone_number="+14389536811",
        preferred_language="fr",
        greeting_message="Bonjour, bienvenue chez Produits Éro.",
        voice_api_key_hash="hash_abc123",
        voice_api_key_last4="1234",
        enabled=voice_enabled,
    )
    voice_db.add(config)
    voice_db.commit()
    return company, user, config


def test_voice_premium_operational_readiness_all_10_capabilities(voice_db: Session):
    _, user, _ = _seed_voice_company(voice_db, voice_enabled=True)
    identity = MagicMock()
    identity.user = user

    result = list_voice_premium_features(identity=identity, db=voice_db)
    assert result["available_count"] == 10
    assert result["testing_count"] == 0
    assert result["coming_soon_count"] == 0
    assert len(result["features"]) == 10

    features_by_key = {f["key"]: f for f in result["features"]}

    # Core runtime capabilities ready immediately when Voice & transfer number are configured
    assert features_by_key["ultra_low_latency_voice"]["operational_status"] == "ready"
    assert features_by_key["adaptive_ai_router"]["operational_status"] == "ready"
    assert features_by_key["self_healing_voice"]["operational_status"] == "ready"
    assert features_by_key["live_multilingual_assistant"]["operational_status"] == "ready"
    assert features_by_key["smart_human_handoff"]["operational_status"] == "ready"
    assert features_by_key["employee_performance_coach"]["operational_status"] == "ready"
    assert features_by_key["omnichannel_memory"]["operational_status"] == "ready"
    assert features_by_key["voice_roi_analytics"]["operational_status"] == "ready"

    # Knowledge Brain is ready from verified business profile (services + hours);
    # Revenue Growth Copilot requires a selected commercial dataset/catalog so it honestly reports configuration_required
    assert features_by_key["company_knowledge_brain"]["operational_status"] == "ready"
    assert features_by_key["revenue_growth_copilot"]["operational_status"] == "configuration_required"


def test_voice_premium_switches_persist_enable_disable_and_dependencies(voice_db: Session):
    company, user, _ = _seed_voice_company(voice_db, voice_enabled=True)
    identity = MagicMock()
    identity.user = user

    # 1. Disable all 10 capabilities
    res_off = update_voice_premium_features(
        request=VoicePremiumFeatureUpdateRequest(action="disable_all"),
        identity=identity,
        db=voice_db,
    )
    assert res_off["enabled_count"] == 0
    assert all(f["is_enabled"] is False for f in res_off["features"])
    assert VoicePremiumService(voice_db).is_feature_active_at_runtime(company.id, "ultra_low_latency_voice") is False

    # 2. Try enabling revenue_growth_copilot while company_knowledge_brain is disabled -> dependency auto-check or conflict
    svc = VoicePremiumService(voice_db)
    with pytest.raises((LookupError, ValueError)):
        svc.update_switches(
            company.id,
            user.id,
            feature_key="revenue_growth_copilot",
            enabled=True,
        )

    # 3. Enable company_knowledge_brain first, then revenue_growth_copilot succeeds
    svc.update_switches(company.id, user.id, feature_key="company_knowledge_brain", enabled=True)
    res_single = svc.update_switches(company.id, user.id, feature_key="revenue_growth_copilot", enabled=True)
    by_key = {f["key"]: f for f in res_single["features"]}
    assert by_key["company_knowledge_brain"]["is_enabled"] is True
    assert by_key["revenue_growth_copilot"]["is_enabled"] is True

    # 4. Disabling company_knowledge_brain cascades cleanly to dependent revenue_growth_copilot
    res_cascade = svc.update_switches(company.id, user.id, feature_key="company_knowledge_brain", enabled=False)
    by_key_after = {f["key"]: f for f in res_cascade["features"]}
    assert by_key_after["company_knowledge_brain"]["is_enabled"] is False
    assert by_key_after["revenue_growth_copilot"]["is_enabled"] is False

    # 5. Re-enable all 10 capabilities and verify persistence on fresh read
    res_on = update_voice_premium_features(
        request=VoicePremiumFeatureUpdateRequest(action="enable_all"),
        identity=identity,
        db=voice_db,
    )
    assert res_on["enabled_count"] == 10
    reloaded = list_voice_premium_features(identity=identity, db=voice_db)
    assert reloaded["enabled_count"] == 10
    assert VoicePremiumService(voice_db).is_feature_active_at_runtime(company.id, "smart_human_handoff") is True


def test_voice_premium_runtime_prompt_flags_and_zero_fake_roi(voice_db: Session):
    company, _, _ = _seed_voice_company(voice_db, voice_enabled=True)

    prompt_locked = build_personality_system_prompt(
        company_name="Produits Éro",
        locale="fr-CA",
        allow_multilingual_switching=False,
        allow_human_handoff=False,
    )
    assert "STRICT SINGLE-LANGUAGE LOCK" in prompt_locked
    assert "Automated live call transfer is disabled" in prompt_locked

    roi = VoicePremiumService(voice_db).compute_roi_analytics(company.id)
    assert roi["total_calls"] == 0
    assert roi["measured_cost_usd"] == 0.0
    assert roi["latency_p50_ms"] is None
    assert roi["resolution_rate_pct"] is None
    assert roi["estimated_time_saved_is_estimate"] is True


def test_voice_premium_operational_readiness_with_disabled_config(voice_db: Session):
    _, user, _ = _seed_voice_company(voice_db, voice_enabled=False, subscription_plan="base")
    identity = MagicMock()
    identity.user = user

    result = list_voice_premium_features(identity=identity, db=voice_db)
    features_by_key = {f["key"]: f for f in result["features"]}
    assert features_by_key["ultra_low_latency_voice"]["operational_status"] == "configuration_required"
    assert features_by_key["adaptive_ai_router"]["operational_status"] == "configuration_required"
    assert result["operational_configuration_required_count"] > 0


def test_voice_premium_operational_readiness_no_company(voice_db: Session):
    user = MagicMock()
    user.company_id = None
    identity = MagicMock()
    identity.user = user

    result = list_voice_premium_features(identity=identity, db=voice_db)
    for feature in result["features"]:
        assert feature["operational_status"] == "not_entitled"
        assert feature["operational_status_label_fr"] == "Non inclus"
