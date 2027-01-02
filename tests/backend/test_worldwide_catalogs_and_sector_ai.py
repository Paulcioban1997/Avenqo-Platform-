"""Tests for Phase 8 worldwide catalogs, AI validation guards, and migration 0125."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.models.company import Company
from backend.app.models.sector_engine import CompanyOrgPosition, CompanyWorkspaceConfig
from backend.app.models.user import User
from backend.app.services.sector_intelligence_ai_service import (
    HEADCOUNT_BRACKETS,
    SectorIntelligenceAIService,
    sanitize_proposed_permissions,
    validate_workspace_recommendation,
)
from shared.worldwide_catalogs import (
    get_catalog_manifest,
    get_country,
    search_countries,
    search_economic_activities,
    search_occupations,
)


def test_worldwide_catalogs_are_official_verifiable_and_complete():
    manifest = get_catalog_manifest()
    counts = manifest["counts"]
    assert counts["countries_m49"] >= 240
    assert counts["economic_activities_total"] >= 6000
    assert counts["scian_2022_count"] >= 2000
    assert counts["us_naics_2022_count"] >= 2000
    assert counts["isic_rev4_count"] >= 700
    assert counts["eurostat_nace_r2_1_count"] >= 1000
    assert counts["occupations_total"] >= 1600
    assert counts["onet_alternate_titles_indexed"] >= 5000

    # Check honest provenance coverage flags
    ca = get_country("CA")
    assert ca is not None and ca["coverage_type"] == "official_imported" and ca["classification_system"] == "SCIAN"
    fr = get_country("FR")
    assert fr is not None and fr["coverage_type"] == "nace_eu_mapped"
    jp = get_country("JP")
    assert jp is not None and jp["coverage_type"] == "isic_fallback"
    assert len(HEADCOUNT_BRACKETS) == 15


def test_multilingual_search_and_non_escalating_occupations():
    assert len(search_countries("Canada", locale="fr")) >= 1
    ca_cold = search_economic_activities("frigorifique", country_code="CA", locale="fr", limit=5)
    assert any(item["system"] == "SCIAN" and item["avenqo_sector"] == "transport" for item in ca_cold)

    ca_pharm = search_economic_activities("pharmacie", country_code="CA", locale="fr", limit=5)
    assert any(item["avenqo_sector"] == "pharmacy" for item in ca_pharm)

    drivers = search_occupations("chauffeur", limit=5)
    assert drivers and all(d["grants_sensitive_permissions"] is False for d in drivers)
    accountants = search_occupations("comptable", limit=5)
    assert any("account" in a["title"].lower() for a in accountants)


def test_validator_rejects_hallucinated_modules_connectors_and_sensitive_permissions():
    safe, blocked = sanitize_proposed_permissions(["data:read", "billing:manage", "company:manage", "admin:all"])
    assert safe == ["data:read"]
    assert set(blocked) == {"billing:manage", "company:manage", "admin:all"}

    result = validate_workspace_recommendation(
        {
            "economic_activity_code": "FAKE-999999",
            "classification_system": "SCIAN",
            "departments": ["Ops", "Fleet"],
            "recommended_modules": ["accounting", "hallucinated_module_xyz"],
            "recommended_connectors": ["samsara", "fake_erp_9000"],
            "roles": [
                {
                    "title": "Dispatcher",
                    "department": "Fleet",
                    "missions": ["Plan routes"],
                    "proposed_permissions": ["data:read", "accounting:approve", "billing:manage"],
                }
            ],
            "confidence_score": 1.4,
        },
        fallback_sector="transport",
        headcount_bracket="1",  # solo worker must clear departments
    )
    assert result["departments"] == []
    assert result["recommended_modules"] == ["accounting"]
    assert [c["id"] for c in result["recommended_connectors"]] == ["samsara"]
    assert result["economic_activity_code"] is None
    assert result["roles"][0]["proposed_permissions"] == ["data:read"]
    assert set(result["roles"][0]["blocked_sensitive_permissions"]) == {"accounting:approve", "billing:manage"}
    assert "module:hallucinated_module_xyz" in result["rejected_hallucinated_items"]
    assert "connector:fake_erp_9000" in result["rejected_hallucinated_items"]
    assert "activity:SCIAN:FAKE-999999" in result["rejected_hallucinated_items"]
    assert result["confidence_score"] == 1.0
    assert result["requires_owner_approval"] is True


def test_sector_ai_fallback_apply_and_rollback_sqlite():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        company = Company(
            name="Atlas Transport",
            slug="atlas-transport",
            email="owner@atlas.example",
            country="Canada",
            timezone="America/Toronto",
            industry="Transport",
            sector_code="transport",
            subscription_plan="professional",
            status=CompanyStatus.ACTIVE,
        )
        db.add(company)
        db.flush()
        owner = User(
            company_id=company.id,
            email="owner@atlas.example",
            password_hash="x",
            first_name="Paul",
            last_name="Owner",
            role=UserRole.OWNER,
            is_active=True,
        )
        db.add(owner)
        db.commit()

        svc = SectorIntelligenceAIService(db)
        with patch("backend.app.services.sector_intelligence_ai_service._build_openai_provider", return_value=None):
            cls_res = asyncio.run(svc.classify_activity(description="entreposage frigorifique", country_code="CA", locale="fr"))
            assert cls_res["ai_used"] is False
            assert len(cls_res["candidates"]) >= 1

            rec1 = asyncio.run(
                svc.recommend_workspace(
                    company_id=company.id,
                    description="Transport frigorifique 76 employés",
                    country_code="CA",
                    headcount_bracket="51-100",
                    exact_headcount=76,
                    site_count=3,
                    sector_code="transport",
                    locale="fr",
                )
            )
            assert rec1["ai_used"] is False
            assert rec1["version"] == 1

        applied1 = svc.apply_workspace_config(
            company.id,
            actor_user_id=owner.id,
            config_id=None,
            departments=["Direction", "Flotte"],
            roles=[{"title": "Chauffeur", "department": "Flotte", "proposed_permissions": ["data:read", "billing:manage"]}],
            headcount_bracket="51-100",
            exact_headcount=76,
            site_count=3,
            config_mode="manual",
        )
        assert applied1["status"] == "active"
        assert applied1["created_positions"] == 1
        pos = db.query(CompanyOrgPosition).filter_by(company_id=company.id).one()
        assert pos.scoped_permissions_json == ["data:read"]

        rb = svc.rollback_workspace_config(company.id, 1, actor_user_id=owner.id)
        assert rb["version"] == 1
        assert rb["status"] == "active"
        assert "company_workspace_configs" in inspect(engine).get_table_names()
        assert db.query(CompanyWorkspaceConfig).filter_by(company_id=company.id).count() == 2


def test_custom_workspace_recommendation_reuses_tenant_snapshot():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        companies = [Company(name=f"Custom {i}", slug=f"custom-{i}", email=f"custom{i}@example.com", country="Canada", timezone="UTC", industry="Apiculture", sector_code="custom", subscription_plan="base", status=CompanyStatus.ACTIVE) for i in range(2)]
        db.add_all(companies)
        db.commit()
        svc = SectorIntelligenceAIService(db)
        with patch("backend.app.services.sector_intelligence_ai_service._build_openai_provider", return_value=None) as provider:
            args = dict(description="Apiculture biologique et ruches", sector_code="custom", locale="fr")
            first = asyncio.run(svc.recommend_workspace(company_id=companies[0].id, **args))
            resumed = asyncio.run(svc.recommend_workspace(company_id=companies[0].id, **args))
            other = asyncio.run(svc.recommend_workspace(company_id=companies[1].id, **args))
            assert resumed["config_id"] == first["config_id"]
            assert resumed["reused"] is True
            assert other["config_id"] != first["config_id"]
            assert provider.call_count == 2
            assert db.query(CompanyWorkspaceConfig).count() == 2


# Cross-platform location catalog and independent commercial authorization.
from pathlib import Path
import json
import subprocess
import sys
import pytest
from backend.app.core.locale_catalog import currency_for_country, distinct_currencies
from payments.master_local_catalog import COUNTRY_CURRENCY, billing_country, LocalTariffError

_GEOGRAPHY_ROOT = Path(__file__).resolve().parents[2]
def test_all_249_territories_have_synchronized_mirrors():
    countries = json.loads((_GEOGRAPHY_ROOT / "shared/locales/worldwide_countries.json").read_text(encoding="utf-8"))["countries"]
    assert len(countries) == len(COUNTRY_CURRENCY) == 249
    assert len({row["code"] for row in countries}) == 249
    subprocess.run([sys.executable, str(_GEOGRAPHY_ROOT / "shared/locales/generate_worldwide_countries.py"), "--check"], check=True)
    assert currency_for_country("AE") == "AED"
    assert currency_for_country("AQ") == "XXX"
    assert len(distinct_currencies()) >= 150

def test_unreviewed_territories_remain_non_billable():
    for code in ("AQ", "AE", "IR", "RU", "CU"):
        with pytest.raises(LocalTariffError):
            billing_country(code)
    assert billing_country("TR") == ("TR", "TRY")
    assert billing_country("CA") == ("CA", "CAD")


# Exercise the actual country-level payment policy for every ISO territory.
# Geographic selection never implies Stripe acceptance or provider availability.
@pytest.mark.parametrize("row", json.loads(
    (_GEOGRAPHY_ROOT / "shared/locales/worldwide_countries.json").read_text(encoding="utf-8")
)["countries"], ids=lambda row: row["code"])
def test_payment_policy_for_each_iso_territory(row):
    from payments.master_local_catalog import country_matches

    code = row["code"]
    assert COUNTRY_CURRENCY[code] == row["currency"]
    assert country_matches(code, code.lower())
    for alias in row["legacyAliases"]:
        assert country_matches(code, alias)
    if row["commercialReviewRequired"] or code in {"IR", "RU"}:
        with pytest.raises(LocalTariffError, match="Billing unavailable for this country"):
            billing_country(code.lower())
    else:
        assert billing_country(code.lower()) == (code, row["currency"])
        assert row["currency"] != "XXX"

