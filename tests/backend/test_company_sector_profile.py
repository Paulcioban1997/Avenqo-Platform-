"""Company sector profile: canonical taxonomy, declarations, source evidence, usage.

The declared sector drives recommendations, empty-state guidance and IA Central
context. Sectors detected in sources are suggestions only, and the selected
source still decides its own KPIs (#199).
"""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.security import hash_password
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import (
    AuditLogEntry,
    Base,
    Company,
    CompanyMembership,
    CompanyOnboarding,
    CompanySectorEvidence,
    LiveIndustryProfile,
    User,
    UserRole,
)
from backend.app.services.company_sector_dashboard import apply_company_sector_dashboard
from backend.app.services.company_sector_profile import (
    CompanySectorError,
    company_sector_profile,
    declare_company_sectors,
)
from backend.app.services.industry_intelligence_catalog import INDUSTRY_SECTOR_MAP, resolve_sector_from_text
from backend.main import create_application
from modules.registry import BUSINESS_MODULES_BY_KEY
from shared.ai_engine.contracts import TenantContext
from shared.company_sectors import (
    COMPANY_SECTORS,
    ENGINE_SECTOR_DEFAULT_CODE,
    load_taxonomy,
    resolve_company_sector_code,
)

ROOT = Path(__file__).resolve().parents[2]
LOCALES = [entry["code"] for entry in json.loads((ROOT / "shared/locales/canonical_locales.json").read_text(encoding="utf-8"))]


class MockNotifier:
    email_delivery_configured = True

    def __init__(self) -> None:
        self.verification_tokens: dict[str, str] = {}

    def send_email_verification(self, email: str, token: str) -> None:
        self.verification_tokens[email] = token

    def send_password_reset(self, email: str, token: str) -> None:
        pass


@pytest.fixture
def api(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session], MockNotifier], None, None]:
    engine = create_engine(f"sqlite:///{tmp_path / 'sector.db'}", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    notifier = MockNotifier()
    app = create_application()

    def override_db() -> Generator[Session, None, None]:
        session = sessions()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_account_notifier] = lambda: notifier
    with TestClient(app) as client:
        yield client, sessions, notifier


def _register(client: TestClient, notifier: MockNotifier, email: str, **extra) -> tuple[int, str | None]:
    body = {
        "company_name": "Entreprise " + email.split("@")[0],
        "company_email": f"billing_{email}",
        "first_name": "Owner",
        "last_name": "Test",
        "email": email,
        "password": "Password123!",
        "country": "Canada",
        "timezone": "America/Toronto",
        "industry": "Commerce",
        "preferred_language": "fr",
        **extra,
    }
    res = client.post("/api/v1/auth/register", json=body)
    if res.status_code != 201:
        return res.status_code, None
    token = notifier.verification_tokens[email]
    assert client.post("/api/v1/auth/email/verify", json={"token": token}).status_code == 200
    return 201, _login(client, email)


def _login(client: TestClient, email: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    assert res.status_code == 200, res.text
    client.cookies.clear()
    return res.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _company_for(sessions, email: str) -> Company:
    with sessions() as session:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        company = session.get(Company, user.company_id)
        assert company is not None
        return company


# --- Canonical taxonomy -----------------------------------------------------


def test_taxonomy_has_expanded_sectors_with_locale_fallbacks() -> None:
    taxonomy = load_taxonomy()
    assert len(LOCALES) == 44 and taxonomy["locales"] == LOCALES
    assert [entry["code"] for entry in taxonomy["sectors"]] == [sector.code for sector in COMPANY_SECTORS]
    assert len(taxonomy["sectors"]) >= 54
    for entry in taxonomy["sectors"]:
        assert set(entry["labels"]) == set(LOCALES)
        assert all(label.strip() for label in entry["labels"].values()), entry["code"]
    for locale in LOCALES:
        assert all(value.strip() for value in taxonomy["ui"][locale].values()), locale
    assert taxonomy["ui"]["ar"]["title"] != taxonomy["ui"]["en"]["title"]
    assert taxonomy["version"] == 2
    for entry in taxonomy["sectors"]:
        nested = entry.get("subsectors") or []
        assert nested, entry["code"]
        for item in nested:
            assert item["sector_code"] == entry["code"]
            assert item["code"].startswith(f"{entry['code']}.")
            assert set(item["labels"]) == set(LOCALES)
            assert all(label.strip() for label in item["labels"].values()), item["code"]


def test_generated_taxonomy_is_identical_for_backend_web_and_flutter() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_taxonomy", ROOT / "scripts/build_company_sector_taxonomy.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for path, expected in module.outputs().items():
        assert path.read_text(encoding="utf-8") == expected, f"{path} is stale: run scripts/build_company_sector_taxonomy.py"


def test_every_sector_maps_to_an_existing_engine_sector_and_real_modules() -> None:
    for sector in COMPANY_SECTORS:
        assert sector.engine_sector in INDUSTRY_SECTOR_MAP, sector.code
        for module in sector.recommended_modules:
            definition = BUSINESS_MODULES_BY_KEY.get(module)
            assert definition is not None and definition.is_available, (sector.code, module)
    assert set(ENGINE_SECTOR_DEFAULT_CODE) == set(INDUSTRY_SECTOR_MAP)


@pytest.mark.parametrize("text, expected", [
    ("Automobile / Pièces", "auto"),
    ("Commerce", "retail"),
    ("Technologie", "it_services"),
    ("Santé", "medical"),
    ("Retail", "retail"),
    ("E-commerce", "retail"),
    ("Professional Services", "consulting"),
    ("Healthcare", "medical"),
    ("Autre", "custom"),
    ("Farmacia / Parafarmacia", "pharmacy"),
    ("Fitness", "fitness_gym"),
    ("IT services", "it_services"),
    ("Services TI", "it_services"),
])
def test_existing_free_text_values_resolve_to_canonical_codes(text: str, expected: str) -> None:
    assert resolve_company_sector_code(text)[0] == expected


@pytest.mark.parametrize("text, forbidden", [
    ("Fitness", "tech_saas"),
    ("Hospitality", "tech_saas"),
    ("Kitchen design studio", "tech_saas"),
    ("Item rental", "tech_saas"),
    ("Spatial imaging", "wellness_beauty"),
    ("Banquet hall", "professional_services"),
    ("Agence de publicité", "custom"),
    ("Self storage", "retail"),
    ("Farmacia", "agriculture"),
])
def test_short_tokens_never_match_inside_other_words(text: str, forbidden: str) -> None:
    assert resolve_sector_from_text(text).sector_code != forbidden


def test_engine_resolver_keeps_specific_engine_sectors() -> None:
    assert resolve_sector_from_text("Salon de coiffure").sector_code == "hair_barbershop"
    assert resolve_sector_from_text("Boutique Shopify").sector_code == "ecommerce"
    assert resolve_sector_from_text("Transport routier").sector_code == "transport_logistics"
    assert resolve_sector_from_text("Clinique").sector_code == "healthcare_services"
    assert resolve_sector_from_text("IT").sector_code == "tech_saas"
    assert resolve_sector_from_text("Fitness").sector_code == "wellness_beauty"


# --- Declaration at signup and by company admins ----------------------------


def test_signup_declares_the_canonical_sector_and_rejects_unknown_codes(api) -> None:
    client, sessions, notifier = api
    status_code, token = _register(client, notifier, "garage@sector.ca", industry="Garage Laval", sector_code="auto")
    assert status_code == 201 and token
    profile = client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()
    assert profile["primary"]["code"] == "auto"
    assert profile["primary"]["declared_source"] == "signup"
    assert profile["needs_confirmation"] is False
    assert profile["can_edit"] is True
    assert profile["taxonomy_version"] == 2
    assert profile["subsector"] is None
    assert profile["config_pack"]["activates_unsubscribed_modules"] is False
    assert profile["config_pack"]["taxonomy_version"] == 2
    assert profile["primary"]["label"] == load_taxonomy()["sectors"][0]["labels"]["fr"]
    company = _company_for(sessions, "garage@sector.ca")
    assert company.sector_code == "auto"
    assert company.industry == "Garage Laval"

    legacy_status, legacy_token = _register(client, notifier, "legacy@sector.ca", industry="Technologie")
    assert legacy_status == 201 and legacy_token
    assert client.get("/api/v1/company/sector-profile", headers=_auth(legacy_token)).json()["primary"]["code"] == "it_services"

    bad_status, _ = _register(client, notifier, "bad@sector.ca", sector_code="lingerie_spatiale")
    assert bad_status == 422

    unknown_status, unknown_token = _register(client, notifier, "unknown@sector.ca", industry="Atelier lunaire XYZ")
    assert unknown_status == 201 and unknown_token
    unknown_profile = client.get("/api/v1/company/sector-profile", headers=_auth(unknown_token)).json()
    assert unknown_profile["needs_confirmation"] is True
    assert unknown_profile["primary"]["declared_source"] == "inferred"
    assert _company_for(sessions, "unknown@sector.ca").sector_code is None
    assert _company_for(sessions, "unknown@sector.ca").subsector_code is None


def test_signup_persists_a_matching_subsector_and_rejects_a_mismatch(api) -> None:
    client, sessions, notifier = api
    status_code, token = _register(
        client, notifier, "store@sector.ca", industry="Commerce", sector_code="retail", subsector_code="retail.store",
    )
    assert status_code == 201 and token
    profile = client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()
    assert profile["subsector"]["code"] == "retail.store"
    assert profile["subsector"]["sector_code"] == "retail"
    assert _company_for(sessions, "store@sector.ca").subsector_code == "retail.store"

    mismatch, _ = _register(
        client, notifier, "mismatch@sector.ca", sector_code="retail", subsector_code="auto.dealership",
    )
    assert mismatch == 422


def test_company_admin_edits_sectors_and_members_cannot(api) -> None:
    client, sessions, notifier = api
    _, token = _register(client, notifier, "owner@sector.ca", sector_code="retail")
    assert token
    res = client.put(
        "/api/v1/company/sector-profile",
        headers=_auth(token),
        json={"primary_code": "wholesale", "secondary_codes": ["transport", "delivery_courier", "medical"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["primary"]["code"] == "wholesale"
    # delivery_courier shares the transport engine sector, so only one is kept.
    assert sorted(item["code"] for item in body["secondary"]) == ["medical", "transport"]
    assert body["recommended_modules"][:4] == ["retail", "crm", "ocr", "accounting"]
    assert "hr" in body["recommended_modules"]
    assert {item["key"] for item in body["suggested_kpis"]} >= {"deliveries_completed", "appointments_completed"}
    company = _company_for(sessions, "owner@sector.ca")
    assert company.sector_code == "wholesale"
    with sessions() as session:
        audits = session.scalars(select(AuditLogEntry).where(AuditLogEntry.company_id == company.id)).all()
        assert [(entry.action, entry.safe_metadata["source"]) for entry in audits] == [
            ("company.sector_profile_updated", "settings"),
        ]

    assert client.put(
        "/api/v1/company/sector-profile", headers=_auth(token), json={"primary_code": "lingerie_spatiale"},
    ).status_code == 422

    with sessions() as session:
        member = User(
            company_id=company.id, first_name="Membre", last_name="Equipe", email="member@sector.ca",
            password_hash=hash_password("Password123!"), role=UserRole.USER, is_active=True,
            email_verified_at=datetime.now(timezone.utc),
        )
        session.add(member)
        session.flush()
        session.add(CompanyMembership(user_id=member.id, company_id=company.id, role=UserRole.USER, is_active=True))
        session.commit()
    member_token = _login(client, "member@sector.ca")
    assert client.get("/api/v1/company/sector-profile", headers=_auth(member_token)).json()["can_edit"] is False
    assert client.put(
        "/api/v1/company/sector-profile", headers=_auth(member_token), json={"primary_code": "medical"},
    ).status_code == 403


def test_sector_profile_is_bound_to_the_token_tenant(api) -> None:
    client, sessions, notifier = api
    _, token_a = _register(client, notifier, "a@sector.ca", sector_code="medical")
    _, token_b = _register(client, notifier, "b@sector.ca", sector_code="construction")
    assert token_a and token_b
    company_b = _company_for(sessions, "b@sector.ca")
    with sessions() as session:
        session.add(CompanySectorEvidence(
            company_id=company_b.id, source_key="ds-b", source_name="Livraisons B.csv",
            sector_code="transport_logistics", industry_code="transport", confidence=0.9,
        ))
        session.commit()
        evidence_b = session.scalar(select(CompanySectorEvidence.id))
    profile_a = client.get(f"/api/v1/company/sector-profile?company_id={company_b.id}", headers=_auth(token_a)).json()
    assert profile_a["primary"]["code"] == "medical"
    assert profile_a["suggestions"] == []
    assert client.post(
        f"/api/v1/company/sector-profile/suggestions/{evidence_b}/accept", headers=_auth(token_a),
    ).status_code == 404
    with sessions() as session:
        assert session.get(CompanySectorEvidence, evidence_b).status == "suggested"
    assert client.get("/api/v1/company/sector-profile").status_code == 401


def test_onboarding_updates_the_declared_sector(api) -> None:
    client, sessions, notifier = api
    _, token = _register(client, notifier, "onboard@sector.ca", sector_code="retail")
    assert token
    res = client.put(
        "/api/v1/onboarding/step/company",
        headers=_auth(token),
        json={"company_info": {"industry": "Centres sportifs / Gym", "sector_code": "fitness_gym", "subsector_code": "fitness_gym.gym"}},
    )
    assert res.status_code == 200, res.text
    profile = client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()
    assert profile["primary"]["code"] == "fitness_gym"
    assert profile["primary"]["declared_source"] == "onboarding"
    state = client.get("/api/v1/onboarding/state", headers=_auth(token)).json()
    assert state["company_info"]["sector_code"] == "fitness_gym"
    assert state["company_info"]["subsector_code"] == "fitness_gym.gym"
    assert profile["subsector"]["code"] == "fitness_gym.gym"

    inferred = client.put(
        "/api/v1/onboarding/step/company",
        headers=_auth(token),
        json={"company_info": {"industry": "Boutique Shopify"}},
    )
    assert inferred.status_code == 200, inferred.text
    assert client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()["primary"]["code"] == "fitness_gym"


# --- Source evidence never overrides the declaration -------------------------


def _source_profile(dataset_id: str, sector_code: str, roles: dict[str, str], indicators: tuple[str, ...]):
    return SimpleNamespace(
        dataset_id=dataset_id, source_name="Livraisons.csv", sector_code=sector_code, roles=roles,
        business_indicators=indicators, row_count=4,
    )


def test_detected_sector_is_suggested_then_accepted_or_dismissed(api) -> None:
    from backend.app.services.company_sector_profile import record_source_evidence

    client, sessions, notifier = api
    _, token = _register(client, notifier, "evidence@sector.ca", sector_code="retail")
    assert token
    company = _company_for(sessions, "evidence@sector.ca")
    delivery = _source_profile(
        "ds-delivery", "transport_logistics",
        {"driver": "Chauffeur", "delivery_id": "No livraison", "delivery_status": "Statut", "distance": "Km"},
        ("deliveries_total",),
    )
    with sessions() as session:
        assert record_source_evidence(session, company.id, [delivery]) is True
        assert record_source_evidence(session, company.id, [delivery]) is False
        session.commit()

    profile = client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()
    assert profile["primary"]["code"] == "retail"
    assert len(profile["suggestions"]) == 1
    suggestion = profile["suggestions"][0]
    assert suggestion["code"] == "transport" and suggestion["engine_sector"] == "transport_logistics"
    assert 0.5 < suggestion["confidence"] <= 1
    assert suggestion["sources"][0]["provenance"]["adapter"] == "source_business_profile"
    assert "Chauffeur" in suggestion["sources"][0]["provenance"]["columns"]

    accepted = client.post(
        f"/api/v1/company/sector-profile/suggestions/{suggestion['id']}/accept", headers=_auth(token),
    ).json()
    assert accepted["primary"]["code"] == "retail"
    assert [item["code"] for item in accepted["secondary"]] == ["transport"]
    assert accepted["secondary"][0]["declared_source"] == "suggestion_accepted"
    assert accepted["suggestions"] == []

    retail_source = _source_profile("ds-sales", "retail", {"product": "Produit"}, ("revenue", "orders"))
    with sessions() as session:
        record_source_evidence(session, company.id, [retail_source])
        session.commit()
    # A sector the company already declared is never suggested again.
    assert client.get("/api/v1/company/sector-profile", headers=_auth(token)).json()["suggestions"] == []


def test_dismissing_a_suggestion_keeps_the_declaration(api) -> None:
    from backend.app.services.company_sector_profile import record_source_evidence

    client, sessions, notifier = api
    _, token = _register(client, notifier, "dismiss@sector.ca", sector_code="medical")
    assert token
    company = _company_for(sessions, "dismiss@sector.ca")
    with sessions() as session:
        record_source_evidence(session, company.id, [_source_profile("ds-1", "retail", {}, ("revenue",))])
        session.commit()
        evidence_id = session.scalar(select(CompanySectorEvidence.id))
    body = client.post(
        f"/api/v1/company/sector-profile/suggestions/{evidence_id}/dismiss", headers=_auth(token),
    ).json()
    assert body["primary"]["code"] == "medical" and body["secondary"] == [] and body["suggestions"] == []


# --- Usage: dashboard, empty state, IA Central -------------------------------


def _bare_company(session: Session, industry: str) -> Company:
    company = Company(
        name="Legacy " + industry, slug=f"legacy-{uuid4().hex[:8]}", email=f"{uuid4().hex}@example.com",
        country="Canada", timezone="America/Toronto", industry=industry, subscription_plan="base",
        currency_code="CAD",
    )
    session.add(company)
    session.commit()
    return company


def test_company_without_sources_gets_sector_guidance_without_values(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'guidance.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _bare_company(session, "Clinique dentaire")
        payload = apply_company_sector_dashboard(
            {"kpis": [], "visible_kpis": [], "kpi_library": []}, session, TenantContext(company.id),
        )
        summary = payload["company_sector_profile"]
        assert summary["primary"] == "medical"
        assert summary["needs_confirmation"] is True
        guidance = summary["guidance"]
        assert guidance["recommended_modules"][:3] == ["crm", "voice", "ocr"]
        keys = {item["key"] for item in guidance["suggested_kpis"]}
        assert keys == {item["key"] for item in INDUSTRY_SECTOR_MAP["healthcare_services"].kpi_definitions}
        assert all("value" not in item for item in guidance["suggested_kpis"])
        assert payload["sector"]["sector_code"] == "healthcare_services"
        # Reading the dashboard never persists a guessed declaration.
        assert session.scalar(select(LiveIndustryProfile).where(LiveIndustryProfile.company_id == company.id)) is None


def test_declared_sector_defines_the_default_dashboard_sector(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'default.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _bare_company(session, "Commerce")
        declare_company_sectors(session, company.id, primary_code="delivery_courier", source="settings")
        session.commit()
        payload = apply_company_sector_dashboard(
            {"kpis": [], "visible_kpis": [], "kpi_library": []}, session, TenantContext(company.id),
        )
        assert payload["sector"]["sector_code"] == "transport_logistics"
        assert payload["sector"]["retail_metrics"] is False
        with pytest.raises(CompanySectorError):
            declare_company_sectors(session, company.id, primary_code="unknown", source="settings")
        with pytest.raises(CompanySectorError):
            declare_company_sectors(session, company.id, primary_code="retail", source="request_body")


def test_ia_central_context_carries_declared_sectors_only(tmp_path: Path) -> None:
    from backend.app.services.company_intelligence_service import CompanyIntelligenceService
    from backend.app.services.company_sector_profile import record_source_evidence

    engine = create_engine(f"sqlite:///{tmp_path / 'central.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _bare_company(session, "Restaurant")
        declare_company_sectors(session, company.id, primary_code="restaurant", secondary_codes=["events"], source="settings")
        record_source_evidence(session, company.id, [_source_profile("ds-1", "transport_logistics", {"driver": "D"}, ())])
        session.commit()
        context = CompanyIntelligenceService(session).get_profile(company.id).as_context()
        sector = context["sector_profile"]
        assert sector["primary"]["code"] == "restaurant"
        assert [item["code"] for item in sector["secondary"]] == ["events"]
        assert "transport" not in json.dumps(sector)
        assert sector["declared_by_company"] is True
        public = CompanyIntelligenceService(session).get_profile(company.id).as_context(public=True)
        assert public["sector_profile"]["primary"]["code"] == "restaurant"


def test_profile_for_unknown_company_text_keeps_the_wording(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'custom.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _bare_company(session, "Fabrique de bougies")
        profile = company_sector_profile(session, company.id)
        assert profile["primary"]["code"] == "custom"
        assert profile["primary"]["custom_name"] == "Fabrique de bougies"
        assert profile["primary"]["declared_source"] == "inferred"



def test_signup_custom_sector_without_subsector_persists_private_description(api) -> None:
    client, sessions, notifier = api
    status, token = _register(
        client, notifier, "apiary@sector.ca",
        industry="Apiculture biologique", sector_code="custom",
        business_description="Gestion des ruches et récoltes saisonnières",
    )
    assert status == 201 and token
    company = _company_for(sessions, "apiary@sector.ca")
    assert company.sector_code == "custom"
    assert company.subsector_code is None
    assert company.industry == "Apiculture biologique"
    assert company.business_description == "Gestion des ruches et récoltes saisonnières"
    state = client.get("/api/v1/onboarding/state", headers=_auth(token)).json()
    assert state["company_info"]["description"] == company.business_description
    assert state["company_info"]["subsector_code"] is None
    bad, _ = _register(client, notifier, "placeholder@sector.ca", industry="Autre", sector_code="custom")
    assert bad == 422


def test_optional_subsector_can_be_cleared_and_resume(api) -> None:
    client, sessions, notifier = api
    status, token = _register(client, notifier, "clear@sector.ca", industry="Commerce", sector_code="retail", subsector_code="retail.store")
    assert status == 201 and token
    saved = client.put("/api/v1/onboarding/step/company", headers=_auth(token), json={
        "industry": "Commerce", "sector_code": "retail", "subsector_code": "",
    })
    assert saved.status_code == 200, saved.text
    assert _company_for(sessions, "clear@sector.ca").subsector_code is None
    resumed = client.get("/api/v1/onboarding/state", headers=_auth(token)).json()
    assert resumed["company_info"]["subsector_code"] is None
    assert "account" in resumed["completed_steps"]

def test_description_update_preserves_business_goals(api) -> None:
    client, sessions, notifier = api
    status, token = _register(client, notifier, "goals@sector.ca", sector_code="retail")
    assert status == 201 and token
    company = _company_for(sessions, "goals@sector.ca")
    initial = client.put("/api/v1/onboarding/step/company", headers=_auth(token), json={"description": "Initial description"})
    assert initial.status_code == 200, initial.text
    with sessions() as session:
        record = session.get(CompanyOnboarding, company.id)
        assert record is not None
        record.business_goals = ["Improve customer retention"]
        session.commit()
    for description in ("  Seasonal distribution  ", ""):
        saved = client.put("/api/v1/onboarding/step/company", headers=_auth(token), json={"description": description})
        assert saved.status_code == 200, saved.text
        assert saved.json()["company_info"]["description"] == description.strip()
        with sessions() as session:
            record = session.get(CompanyOnboarding, company.id)
            assert record is not None
            assert record.business_goals == ["Improve customer retention"]
        assert _company_for(sessions, "goals@sector.ca").business_description == (description.strip() or None)

def test_extended_sector_labels_have_explicit_translation_for_every_locale() -> None:
    from shared.company_sector_extensions import EXTENDED_SECTORS, extension_labels

    for code, *_ in EXTENDED_SECTORS:
        sector_labels = extension_labels(code)
        assert set(sector_labels) == set(LOCALES)
        assert all(sector_labels[locale] != sector_labels["en"] for locale in LOCALES if locale not in {"en", "en-GB"})
        for index in range(2):
            assert set(extension_labels(code, index)) == set(LOCALES)
