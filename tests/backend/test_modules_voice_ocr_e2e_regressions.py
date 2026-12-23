"""Regressions found while running the Voice / OCR / Legal / Connectors journeys end to end."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    CompanyMembership,
    CompanyOnboarding,
    Dataset,
    DatasetStatus,
    Mapping,
    User,
    UserRole,
)
from tests.backend.test_auth import auth_environment, registration_payload, verify_and_login  # noqa: F401
from backend.app.services.onboarding_service import OnboardingService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.voice.selected_source_intelligence import (
    resolve_authorized_selected_sources,
    voice_master_answer_scope,
)
from backend.app.voice.service import resolve_voice_source_context
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'e2e-regressions.db'}")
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
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
    session.flush()
    return company


def _owner(session: Session, company: Company) -> User:
    user = User(
        company_id=company.id,
        first_name="Pat",
        last_name="Owner",
        email=f"owner-{uuid4().hex[:8]}@example.test",
        password_hash="x",
        role=UserRole.OWNER,
    )
    session.add(user)
    session.flush()
    session.add(CompanyMembership(company_id=company.id, user_id=user.id, role=UserRole.OWNER, is_active=True))
    session.flush()
    return user


def _dataset(session: Session, company: Company, name: str, rows: int) -> Dataset:
    dataset = Dataset(
        company_id=company.id,
        name=name,
        type="csv",
        source=str(Path(name)),
        status=DatasetStatus.READY,
        uploaded_at=datetime.now(timezone.utc),
        columns_count=5,
        rows_count=rows,
    )
    dataset.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1, approved=True)
    session.add(dataset)
    session.flush()
    return dataset


def test_user_selection_overrides_company_default_for_voice_context(db_session: Session):
    company = _company(db_session, "user-select")
    owner = _owner(db_session, company)
    company_default = _dataset(db_session, company, "superstore.csv", 120)
    chosen = _dataset(db_session, company, "delivery_jl.csv", 80)
    service = RetailSourceService(db_session)
    service.set_workspace_selection(
        TenantContext(company.id), mode="SINGLE", selected_source_ids=[company_default.id]
    )
    tenant = TenantContext(company.id, user_id=owner.id)

    service.select_source(tenant, source_type="dataset", source_id=chosen.id)

    sources = {item.display_name: item for item in service.list_sources(tenant)}
    assert sources["delivery_jl.csv"].active is True
    assert sources["delivery_jl.csv"].enabled is True
    assert sources["superstore.csv"].active is False

    ctx = resolve_voice_source_context(db_session, tenant)
    assert ctx["state"] == "READY"
    assert ctx["selected_source_ids"] == [str(chosen.id)]
    assert [item["name"] for item in ctx["sources"]] == ["delivery_jl.csv"]
    resolution = resolve_authorized_selected_sources(db_session, tenant, require_data_read=True)
    assert resolution.state == "READY"
    scope = voice_master_answer_scope(db_session, tenant)
    assert scope["allowed"] is True
    assert scope["names"] == ["delivery_jl.csv"]

    service.select_source(tenant, source_type="dataset", source_id=company_default.id)
    ctx_back = resolve_voice_source_context(db_session, tenant)
    assert [item["name"] for item in ctx_back["sources"]] == ["superstore.csv"]


def test_user_selection_in_one_company_never_leaks_to_another(db_session: Session):
    alpha = _company(db_session, "iso-alpha")
    beta = _company(db_session, "iso-beta")
    owner_a = _owner(db_session, alpha)
    owner_b = _owner(db_session, beta)
    _dataset(db_session, alpha, "alpha-a.csv", 10)
    alpha_b = _dataset(db_session, alpha, "alpha-b.csv", 20)
    beta_only = _dataset(db_session, beta, "beta-only.csv", 30)
    tenant_a = TenantContext(alpha.id, user_id=owner_a.id)
    tenant_b = TenantContext(beta.id, user_id=owner_b.id)
    service = RetailSourceService(db_session)
    service.set_workspace_selection(TenantContext(beta.id), mode="SINGLE", selected_source_ids=[beta_only.id])

    service.select_source(tenant_a, source_type="dataset", source_id=alpha_b.id)

    ctx_b = resolve_voice_source_context(db_session, tenant_b)
    assert [item["name"] for item in ctx_b["sources"]] == ["beta-only.csv"]
    ctx_a = resolve_voice_source_context(db_session, tenant_a)
    assert [item["name"] for item in ctx_a["sources"]] == ["alpha-b.csv"]


def test_onboarding_get_or_create_tolerates_concurrent_first_creation(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'onboarding-race.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as seed:
        company = _company(seed, "onb-race")
        seed.commit()
        tenant = TenantContext(company.id)

    with factory() as winner:
        OnboardingService(winner)._get_or_create(tenant)
        winner.commit()

    with factory() as loser:
        real_get = loser.get
        calls = {"count": 0}

        def stale_first_read(entity, ident, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return None
            return real_get(entity, ident, **kwargs)

        loser.get = stale_first_read  # type: ignore[method-assign]
        record = OnboardingService(loser)._get_or_create(tenant)
        assert record.company_id == tenant.company_id
        loser.commit()
    engine.dispose()


def _register(client, notifier, email: str, company: str, **extra) -> dict[str, str]:
    payload = {**registration_payload(email, company), **extra}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    login = verify_and_login(client, notifier, email)
    return {"Authorization": "Bearer " + str(login["access_token"])}


def test_dataset_rows_of_another_company_is_404_not_500(auth_environment):
    client, factory, notifier = auth_environment
    headers_a = _register(client, notifier, "rows-a@example.ca", "Rows A")
    headers_b = _register(client, notifier, "rows-b@example.ca", "Rows B")
    with factory() as db:
        company_a = db.scalar(select(User).where(User.email == "rows-a@example.ca")).company_id
        dataset = Dataset(
            company_id=company_a,
            name="a.csv",
            type="csv",
            source="a.csv",
            status=DatasetStatus.READY,
            uploaded_at=datetime.now(timezone.utc),
            columns_count=1,
            rows_count=1,
        )
        db.add(dataset)
        db.commit()
        dataset_id = str(dataset.id)

    assert client.get(f"/api/v1/datasets/{dataset_id}/rows", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{uuid4()}/rows", headers=headers_a).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/rows", headers=headers_a).status_code == 200


def test_voice_config_update_rejects_unknown_language_with_422_not_500(auth_environment):
    client, _factory, notifier = auth_environment
    headers = _register(client, notifier, "voice-lang@example.ca", "Voice Lang", selected_modules=["voice"])
    bad = client.put(
        "/api/v1/voice/config",
        headers=headers,
        json={"business_name": "Voice Lang", "preferred_language": "xx"},
    )
    assert bad.status_code == 422, bad.text
    good = client.put(
        "/api/v1/voice/config",
        headers=headers,
        json={"business_name": "Voice Lang", "preferred_language": "es"},
    )
    assert good.status_code == 200, good.text
    assert good.json()["preferred_language"] == "es"
    still_valid = client.get("/api/v1/voice/config", headers=headers)
    assert still_valid.json()["preferred_language"] == "es"


def test_shopify_authorize_rejects_invalid_shop_domain_with_400(auth_environment, monkeypatch):
    from cryptography.fernet import Fernet

    from backend.app.config.settings import get_settings

    monkeypatch.setenv("CONNECTOR_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    get_settings.cache_clear()
    try:
        client, _factory, notifier = auth_environment
        headers = _register(client, notifier, "shop-dom@example.ca", "Shop Dom")
        response = client.post(
            "/api/v1/connectors/shopify/authorize", headers=headers, json={"shop_domain": "evil.example.com/x"}
        )
        assert response.status_code == 400, response.text
    finally:
        get_settings.cache_clear()
