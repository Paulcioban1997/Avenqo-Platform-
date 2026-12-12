"""Every one of the 30 canonical company sectors resolves to a real KPI set and modules.

Backs the "30-sector coverage" claim: for each canonical code the dashboard
payload carries the engine sector, its own KPI definitions as starter
guidance, modules that really exist, and retail panels only where the sector
allows them. Nothing here fabricates values.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.models import Base, Company
from backend.app.services.company_sector_dashboard import (
    NON_RETAIL_SECTORS,
    apply_company_sector_dashboard,
    retail_metrics_allowed,
)
from backend.app.services.company_sector_profile import declare_company_sectors
from backend.app.services.industry_intelligence_catalog import INDUSTRY_SECTOR_MAP
from modules.registry import BUSINESS_MODULES_BY_KEY
from shared.ai_engine.contracts import TenantContext
from shared.company_sectors import COMPANY_SECTOR_CODES, COMPANY_SECTORS, load_taxonomy

EXPECTED_SECTOR_CODES = {
    "auto", "medical", "restaurant", "retail", "transport", "real_estate", "hospitality", "beauty",
    "construction", "finance", "insurance", "legal",
}


def _company(session: Session) -> Company:
    company = Company(
        name="Sector coverage", slug=f"coverage-{uuid4().hex[:8]}", email=f"{uuid4().hex}@example.com",
        country="Canada", timezone="America/Toronto", industry="", subscription_plan="professional",
        currency_code="CAD",
    )
    session.add(company)
    session.commit()
    return company


def _retail_payload() -> dict:
    return {
        "kpis": [{"key": "revenue", "available": True, "value": 150, "state": "AVAILABLE"}],
        "visible_kpis": [
            {"key": "revenue", "label_fr": "Chiffre d'affaires", "label_en": "Revenue", "value": 150},
            {"key": "orders", "label_fr": "Commandes", "label_en": "Orders", "value": 2},
        ],
        "kpi_library": [],
        "trend": {"points": [{"period": "2026-08", "revenue": 150.0, "orders": 2, "customers": 2}]},
        "category_split": {"available": True, "items": [{"label": "A", "revenue": 150, "orders": 2, "share": 100}]},
        "regional_split": {"available": False, "items": []},
        "conversion": {"available": True, "type": "sessions", "value": 3.0},
        "priorities": [],
    }


def test_non_retail_engine_sectors_match_the_web_coverage_test() -> None:
    assert NON_RETAIL_SECTORS == {
        "healthcare_services", "hair_barbershop", "wellness_beauty", "transport_logistics", "manufacturing_industry",
    }


def test_the_canonical_registry_has_exactly_30_unique_sectors() -> None:
    assert len(COMPANY_SECTOR_CODES) == 30
    assert len(set(COMPANY_SECTOR_CODES)) == 30
    assert EXPECTED_SECTOR_CODES <= set(COMPANY_SECTOR_CODES)
    assert [entry["code"] for entry in load_taxonomy()["sectors"]] == list(COMPANY_SECTOR_CODES)


@pytest.mark.parametrize("sector", COMPANY_SECTORS, ids=lambda sector: sector.code)
def test_sector_kpi_set_and_modules_for_each_canonical_sector(sector, tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / (sector.code + '.db')}")
    Base.metadata.create_all(engine)
    engine_sector = INDUSTRY_SECTOR_MAP[sector.engine_sector]
    with Session(engine) as session:
        company = _company(session)
        declare_company_sectors(session, company.id, primary_code=sector.code, source="settings")
        session.commit()

        empty = apply_company_sector_dashboard(
            {"kpis": [], "visible_kpis": [], "kpi_library": []}, session, TenantContext(company.id),
        )
        assert empty["sector"]["sector_code"] == sector.engine_sector
        assert empty["sector"]["retail_metrics"] is retail_metrics_allowed(sector.engine_sector)
        assert empty["company_sector_profile"]["primary"] == sector.code
        guidance = empty["company_sector_profile"]["guidance"]
        expected_keys = [item["key"] for item in engine_sector.kpi_definitions]
        assert expected_keys, sector.code
        assert [item["key"] for item in guidance["suggested_kpis"]] == expected_keys
        assert all("value" not in item for item in guidance["suggested_kpis"])
        assert guidance["recommended_modules"]
        for module in guidance["recommended_modules"]:
            definition = BUSINESS_MODULES_BY_KEY.get(module)
            assert definition is not None and definition.is_available, (sector.code, module)

        with_sales = apply_company_sector_dashboard(_retail_payload(), session, TenantContext(company.id))
        retail_allowed = sector.engine_sector not in NON_RETAIL_SECTORS
        trend_points = with_sales["trend"]["points"]
        assert bool(trend_points) is retail_allowed, sector.code
        assert ("customers" in trend_points[0]) is retail_allowed if trend_points else True
        assert bool(with_sales["category_split"]["available"]) is retail_allowed
        assert (with_sales["conversion"]["available"]) is retail_allowed
        assert {card["key"] for card in with_sales["visible_kpis"]} == (
            {"revenue", "orders"} if retail_allowed else set()
        )
    engine.dispose()


def test_every_engine_sector_used_by_a_canonical_sector_defines_kpis() -> None:
    for sector in COMPANY_SECTORS:
        definition = INDUSTRY_SECTOR_MAP[sector.engine_sector]
        keys = [item["key"] for item in definition.kpi_definitions]
        assert len(keys) == len(set(keys)), sector.code
        assert all(item["label_fr"] and item["label_en"] and item["unit"] for item in definition.kpi_definitions)
