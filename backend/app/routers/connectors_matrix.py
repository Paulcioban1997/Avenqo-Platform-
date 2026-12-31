"""Connector Compatibility Matrix endpoints (54 sectors + full Transport & Logistics ecosystem)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from shared.connector_compatibility_matrix import (
    CONNECTOR_MATRIX,
    matrix_summary,
    recommend_connectors_for_sector,
)

router = APIRouter(prefix="/connectors-matrix", tags=["connectors-matrix"])


@router.get("")
def get_connector_matrix(
    sector: str = Query(default="", max_length=80),
    search: str = Query(default="", max_length=80),
    include_all: bool = Query(default=False),
) -> dict[str, Any]:
    """Return honest connector compatibility entries filtered by sector and search query."""
    items = recommend_connectors_for_sector(sector, search=search, include_all=include_all or not sector)
    return {
        "summary": matrix_summary(),
        "sector_filter": sector or None,
        "search": search or None,
        "count": len(items),
        "connectors": items,
    }


@router.get("/summary")
def get_connector_matrix_summary() -> dict[str, Any]:
    return matrix_summary()
