"""Phase 9: Commercial Product Recovery & Adaptive Workforce Intelligence tests."""

from __future__ import annotations

import pytest

from backend.app.services.workforce_intelligence_service import (
    analyze_role,
    load_occupations_catalog,
    search_occupations,
    project_workspace_navigation,
)
from modules.registry import ModuleAvailability, get_business_module


def test_module_catalog_retires_workflow_and_ai_agents() -> None:
    wf = get_business_module("workflow")
    agents = get_business_module("ai_agents")
    appts = get_business_module("appointments")
    assert wf is not None and wf.availability == ModuleAvailability.UNAVAILABLE
    assert agents is not None and agents.availability == ModuleAvailability.UNAVAILABLE
    assert appts is not None and appts.availability == ModuleAvailability.COMING_SOON


def test_occupations_catalog_searchable_and_allows_custom_title() -> None:
    catalog = load_occupations_catalog()
    assert len(catalog) >= 48
    res = search_occupations(query="dispatcher", locale="fr")
    assert res["allow_custom_title"] is True
    assert any("dispatch" in item["title"].lower() for item in res["items"])


@pytest.mark.parametrize(
    "title,expected_archetype,expect_mobile",
    [
        ("Comptable CPA", "accountant", False),
        ("Chauffeur classe 1", "driver", True),
        ("Dispatcher de flotte", "dispatcher", False),
        ("Avocat commercial", "lawyer", False),
        ("Journaliste d'enquête", "journalist", False),
        ("Juge administratif", "judge", False),
        ("Responsable RH", "hr", False),
        ("Technicien CVC", "technician", True),
        ("Caissier principal", "cashier", True),
        ("Réceptionniste", "receptionist", False),
        ("Sommelier moléculaire spatial", "custom", False),
    ],
)
def test_analyze_role_tailors_workspace_and_never_auto_grants(
    title: str,
    expected_archetype: str,
    expect_mobile: bool,
) -> None:
    proposal = analyze_role(job_title=title, sector_code="transport", language="fr")
    assert proposal["archetype"] == expected_archetype
    assert proposal["requires_owner_approval"] is True
    assert proposal["mobile_first"] is expect_mobile
    assert len(proposal["navigation"]) >= 2
    assert len(proposal["kpis"]) >= 2
    if expected_archetype == "judge":
        assert proposal["guardrails"].get("no_ai_judicial_decisions") is True
    if expected_archetype == "custom":
        assert proposal["is_custom_role"] is True
        assert title in proposal["ai_context"]


def test_analyze_role_respects_active_modules() -> None:
    proposal = analyze_role(
        job_title="Comptable",
        sector_code="retail",
        language="fr",
        active_modules=["crm"],  # accounting NOT active
    )
    nav_keys = [n["key"] for n in proposal["navigation"]]
    assert "accounting" not in nav_keys
    assert "accounting" in proposal["missing_optional_modules"]



def test_explicitly_empty_modules_do_not_recommend_unsubscribed_navigation() -> None:
    proposal = analyze_role(job_title="Comptable", active_modules=[])
    assert all(item["module"] is None for item in proposal["navigation"])
    assert "accounting" in proposal["missing_optional_modules"]


def test_navigation_revalidates_persisted_profile_and_revocation() -> None:
    stale = [
        {"key": "home", "href": "/home"},
        {"key": "accounting", "href": "/admin", "module": None},
        {"key": "crm", "href": "/crm", "module": "crm"},
        {"key": "team", "href": "/employees"},
        {"key": "unknown", "href": "/admin"},
        {"key": "crm", "href": "/admin"},
    ]
    permitted = project_workspace_navigation(
        stale, permissions=frozenset({"accounting:read", "crm:clients:read"}),
        active_modules=frozenset({"accounting", "crm"}), language="fr",
    )
    assert [(row["key"], row["href"]) for row in permitted] == [
        ("home", "/home"), ("accounting", "/accounting"), ("crm", "/crm"),
    ]
    revoked = project_workspace_navigation(
        stale, permissions=frozenset({"crm:clients:read"}),
        active_modules=frozenset({"accounting"}), language="fr",
    )
    assert [row["key"] for row in revoked] == ["home"]


def test_unknown_and_malformed_layout_never_expose_routes() -> None:
    assert project_workspace_navigation(
        [{"key": []}, None, {"key": "not_real"}, {"key": "dashboard"}],
        permissions=frozenset(), active_modules=frozenset(), language="en",
    ) == []


def test_every_catalog_sector_ranks_only_real_entitled_owner_sections() -> None:
    from shared.company_sectors import COMPANY_SECTORS
    from backend.app.services.workforce_intelligence_service import sector_workspace_sections

    assert len(COMPANY_SECTORS) >= 54
    for sector in COMPANY_SECTORS:
        result = analyze_role(job_title="Propriétaire", sector_code=sector.code, active_modules=list(sector.recommended_modules))
        nav = result["navigation"]
        operational = [row["module"] for row in nav if row["module"] is not None]
        assert set(operational) <= set(sector.recommended_modules)
        ordered = [sector.recommended_modules.index(module) for module in operational]
        assert ordered == sorted(ordered)
        assert result["requires_owner_approval"]
        employee_sections = ["my_day", "documents", "settings"]
        assert set(sector_workspace_sections(employee_sections, sector.code, "technician")) == set(employee_sections)


def test_owner_industry_priorities_differ_and_optional_subsector_is_validated() -> None:
    from shared.company_subsectors import subsectors_for
    garage = analyze_role(job_title="Owner", sector_code="auto")
    salon = analyze_role(job_title="Owner", sector_code="beauty")
    assert [row["key"] for row in garage["navigation"]] != [row["key"] for row in salon["navigation"]]
    first = subsectors_for("auto")[0]
    assert analyze_role(job_title="Owner", sector_code="auto", subsector_code=first.code)["subsector_code"] == first.code
    assert analyze_role(job_title="Owner", sector_code="beauty", subsector_code=first.code)["subsector_code"] is None
