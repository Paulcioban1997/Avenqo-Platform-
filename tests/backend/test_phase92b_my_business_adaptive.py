"""Phase 9.2B — Adaptive Multi-Sector & Role Intelligence (« Mon activité » / « My Business ») tests.

Covers:
- 24+ canonical sector templates (distinct tabs, KPIs, connectors, zero retail hardcoding)
- 5 free-text custom sectors via AvenqoAIGateway + anti-hallucination server validator
- Persistence in CompanyWorkspaceConfig & 0 AI credits consumed on reload
- Multi-role personalization (Owner vs Dispatcher vs Driver vs Fleet Manager vs Accountant)
- Strict RBAC & multi-tenant isolation negative tests
- Deterministic sector switching preserving data
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models.base import Base, UserRole
from backend.app.models.company import Company
from backend.app.models.sector_engine import CompanyOrgPosition, CompanyWorkspaceConfig
from backend.app.models.user import User
from backend.app.services.my_business_sector_service import (
    SECTOR_TEMPLATES,
    MyBusinessSectorService,
    validate_and_sanitize_sector_profile,
)
from shared.ai_engine.contracts import TenantContext


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _make_company(session, *, name="QA Co", sector_code="retail", industry="Commerce"):
    tag = uuid4().hex[:8]
    c = Company(
        id=uuid4(),
        name=name,
        slug=f"qa-{tag}",
        email=f"{tag}@example.test",
        country="CA",
        timezone="America/Toronto",
        industry=industry,
        sector_code=sector_code,
        subscription_plan="professional",
        currency_code="CAD",
        billing_email=f"billing-{tag}@example.test",
        status="active",
    )
    session.add(c)
    session.commit()
    return c


def _make_user(session, company_id, *, role=UserRole.OWNER, job_title="Propriétaire"):
    u = User(
        id=uuid4(),
        company_id=company_id,
        email=f"{uuid4().hex[:8]}@example.test",
        password_hash="hashed",
        first_name="Test",
        last_name="User",
        role=role,
        job_title=job_title,
        is_active=True,
    )
    session.add(u)
    session.commit()
    return u


def _tenant_ctx(company_id):
    return TenantContext(company_id=company_id, user_id=uuid4())


def test_catalog_covers_at_least_24_distinct_sectors(db_session):
    svc = MyBusinessSectorService(db_session)
    catalog = svc.list_sector_catalog()
    assert len(catalog) >= 24
    codes = {s["sector_code"] for s in catalog}
    required = {
        "retail", "wholesale", "transport", "delivery_courier", "real_estate",
        "restaurant", "construction", "medical", "pharmacy", "legal",
        "agriculture", "manufacturing", "media_journalism", "hospitality",
        "consulting", "auto", "education", "beauty", "it_services", "finance",
    }
    assert required.issubset(codes)


@pytest.mark.parametrize("sector_code", sorted(SECTOR_TEMPLATES.keys()))
def test_every_sector_builds_adapted_workspace_zero_credits(db_session, sector_code):
    company = _make_company(db_session, name=f"Co {sector_code}", sector_code=sector_code)
    owner = _make_user(db_session, company.id, role=UserRole.OWNER, job_title="Owner")
    svc = MyBusinessSectorService(db_session)
    ws = svc.build_workspace(_tenant_ctx(company.id), owner, {"data:read", "company:manage", "accounting:read"})
    assert ws["title_fr"] == "Mon activité"
    assert ws["title_en"] == "My Business"
    assert ws["sector_code"] == sector_code
    assert ws["ai_credits_consumed"] == 0
    assert len(ws["tabs"]) >= 4
    if sector_code != "retail" and sector_code != "wholesale" and sector_code not in {"restaurant", "auto", "veterinary"}:
        tab_ids = {t["id"] for t in ws["tabs"]}
        assert "products" not in tab_ids
    # Honest empty state: no fabricated sales totals
    for kpi in ws["kpis"]:
        assert kpi["status"] in {"no_data", "measured", "restricted", "requires_connector"}
        if kpi["status"] == "no_data":
            assert kpi["value"] is None


def test_transport_multi_role_personalization_and_rbac(db_session):
    company = _make_company(db_session, name="Trans QA", sector_code="transport", industry="Transport")
    owner = _make_user(db_session, company.id, role=UserRole.OWNER, job_title="Président")
    dispatcher = _make_user(db_session, company.id, role=UserRole.USER, job_title="Dispatcher")
    driver = _make_user(db_session, company.id, role=UserRole.USER, job_title="Chauffeur longue distance")
    fleet = _make_user(db_session, company.id, role=UserRole.USER, job_title="Gestionnaire de flotte")
    accountant = _make_user(db_session, company.id, role=UserRole.USER, job_title="Comptable CPA")

    # Owner-approved org positions (never escalate RBAC!)
    db_session.add(CompanyOrgPosition(
        company_id=company.id, title="Chauffeur longue distance", assigned_user_id=driver.id, is_active=True
    ))
    db_session.commit()

    svc = MyBusinessSectorService(db_session)
    ctx = _tenant_ctx(company.id)

    ws_owner = svc.build_workspace(ctx, owner, {"data:read", "company:manage", "accounting:read"})
    ws_disp = svc.build_workspace(ctx, dispatcher, {"data:read", "transport:dispatch"})
    ws_driver = svc.build_workspace(ctx, driver, {"data:read", "transport:driver_self"})
    ws_fleet = svc.build_workspace(ctx, fleet, {"data:read"})
    ws_acc = svc.build_workspace(ctx, accountant, {"data:read", "accounting:read"})

    assert "profitability" in {t["id"] for t in ws_owner["tabs"]}
    assert ws_owner["role_lens"]["can_configure_sector"] is True

    assert "deliveries" in {t["id"] for t in ws_disp["tabs"]}
    assert "profitability" not in {t["id"] for t in ws_disp["tabs"]}

    driver_tabs = {t["id"] for t in ws_driver["tabs"]}
    assert "deliveries" in driver_tabs
    assert "routes" in driver_tabs
    assert "profitability" not in driver_tabs
    assert "fleet" not in driver_tabs
    assert ws_driver["role_lens"]["can_configure_sector"] is False
    # Financial KPIs restricted for driver
    fin_kpis = [k for k in ws_driver["kpis"] if k.get("requires_financial_access")]
    assert all(k["status"] == "restricted" and k["value"] is None for k in fin_kpis)

    assert "fleet" in {t["id"] for t in ws_fleet["tabs"]}
    assert "profitability" not in {t["id"] for t in ws_fleet["tabs"]}

    assert "profitability" in {t["id"] for t in ws_acc["tabs"]}
    assert ws_acc["role_lens"]["can_configure_sector"] is False


def test_anti_hallucination_validator_rejects_fake_connectors_and_sensitive_permissions():
    raw_ai = {
        "sector_label_fr": "Apiculture bio",
        "sector_label_en": "Organic beekeeping",
        "compatible_connectors": ["stripe", "fake_erp_9000", "quantum_sync"],
        "recommended_modules": ["crm", "teleportation_ai"],
        "recommended_permissions": ["data:read", "billing:manage", "platform:admin", "fake:perm"],
        "tabs": [
            {"id": "hives", "label_fr": "Ruches", "label_en": "Hives", "kind": "unknown_kind", "target_route": "https://evil.test"},
            {"id": "profit", "label_fr": "Revenus", "label_en": "Revenue", "kind": "financial_profitability"},
        ],
        "kpis": [
            {"key": "honey_kg", "label_fr": "Miel produit", "label_en": "Honey produced", "value": 999999, "source_binding": "magic_ai_number"},
        ],
    }
    profile, report = validate_and_sanitize_sector_profile(raw_ai, fallback_label="Apiculture bio")
    assert "stripe" in profile["connectors"]
    assert "fake_erp_9000" not in profile["connectors"]
    assert "fake_erp_9000" in report["rejected_connectors"]
    assert "teleportation_ai" in report["rejected_modules"]
    assert "billing:manage" in report["rejected_permissions"]
    assert "platform:admin" in report["rejected_permissions"]
    assert "billing:manage" not in profile["recommended_permissions"]
    # Invented KPI value stripped and coerced to safe no_data_binding
    assert profile["kpis"][0]["source_binding"] == "no_data_binding"
    assert "value" not in profile["kpis"][0]
    # Unsafe external route coerced to safe internal route
    hives_tab = next(t for t in profile["tabs"] if t["id"] == "hives")
    assert hives_tab["target_route"] == "/enterprise-intelligence"
    assert hives_tab["kind"] == "sector_workspace"


CUSTOM_SECTORS = [
    "Élevage apicole biologique et vente de miel artisanal",
    "Studio de tournage par drone cinématographique",
    "Atelier de réparation de montres suisses de collection",
    "Centre de recyclage de batteries lithium-ion",
    "Maison d'édition indépendante de bandes dessinées",
]


@pytest.mark.parametrize("description", CUSTOM_SECTORS)
def test_custom_free_text_sectors_generate_persist_and_reload_zero_credits(db_session, description):
    company = _make_company(db_session, name="Custom QA", sector_code="custom", industry="Autre")
    owner = _make_user(db_session, company.id, role=UserRole.OWNER, job_title="Fondateur")
    svc = MyBusinessSectorService(db_session)
    ctx = _tenant_ctx(company.id)

    class _FakeGateway:
        async def generate(self, system_instruction, prompt):
            payload = {
                "sector_label_fr": description[:45],
                "sector_label_en": description[:45],
                "subtitle_fr": f"Espace dédié : {description[:60]}",
                "subtitle_en": f"Dedicated workspace: {description[:60]}",
                "tabs": [
                    {"id": "production", "label_fr": "Production", "label_en": "Production", "kind": "sector_workspace"},
                    {"id": "clients", "label_fr": "Clients", "label_en": "Clients", "kind": "crm_appointments"},
                ],
                "kpis": [
                    {"key": "clients", "label_fr": "Clients", "label_en": "Clients", "source_binding": "crm_clients_count", "unit": "count"},
                ],
                "compatible_connectors": ["stripe", "hallucinated_connector_xyz"],
                "recommended_modules": ["crm", "accounting"],
            }
            return SimpleNamespace(
                content=json.dumps(payload),
                provider="openai",
                model="gpt-4o-mini",
                token_usage={"total_tokens": 120},
                attempts=(),
            )

    res = asyncio.run(svc.generate_custom_sector_profile(
        ctx,
        owner,
        {"data:read", "company:manage", "accounting:read"},
        sector_description=description,
        persist=True,
        gateway=_FakeGateway(),
    ))
    assert res["ai_used"] is True
    assert res["persisted"] is True
    assert "hallucinated_connector_xyz" in res["validation_report"]["rejected_connectors"]

    # Reload consumes 0 AI credits and reads persisted snapshot from DB
    reloaded = svc.build_workspace(ctx, owner, {"data:read", "company:manage", "accounting:read"})
    assert reloaded["source"] == "ai_generated_persisted"
    assert reloaded["ai_credits_consumed"] == 0
    assert reloaded["sector_code"] == "custom"
    assert reloaded["config_version"] >= 1
    assert any(t["id"] == "production" for t in reloaded["tabs"])

    # Verify DB persistence row exists
    saved_rows = db_session.query(CompanyWorkspaceConfig).filter_by(company_id=company.id, status="approved").all()
    assert len(saved_rows) == 1


def test_sector_switching_and_multi_tenant_isolation(db_session):
    co_a = _make_company(db_session, name="Co A", sector_code="retail")
    co_b = _make_company(db_session, name="Co B", sector_code="legal")
    owner_a = _make_user(db_session, co_a.id)
    owner_b = _make_user(db_session, co_b.id)
    svc = MyBusinessSectorService(db_session)

    # Switch A from retail -> transport -> pharmacy
    ws_a1 = svc.switch_sector(_tenant_ctx(co_a.id), owner_a, {"data:read", "company:manage"}, sector_code="transport")
    assert ws_a1["sector_code"] == "transport"
    assert "deliveries" in {t["id"] for t in ws_a1["tabs"]}

    # Co B remains strictly isolated on legal
    ws_b = svc.build_workspace(_tenant_ctx(co_b.id), owner_b, {"data:read", "company:manage"})
    assert ws_b["sector_code"] == "legal"
    assert "cases" in {t["id"] for t in ws_b["tabs"]}
    assert "deliveries" not in {t["id"] for t in ws_b["tabs"]}
