"""Explanation payload: four scores, language-neutral codes, no translated prose."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from shared.ai_engine.dataset_ingestion.quality_explanation import (
    HISTORICAL_AGE_DAYS,
    QUALITY_ENGINE_VERSION,
    SCORE_KEYS,
    build_quality_explanation,
    quality_level,
    refresh_explanation_freshness,
)
from tests.ai_engine.test_data_quality_engine_regression import (
    _assess,
    _delivery_rows,
    _invoice_rows,
    _superstore_rows,
)

KNOWN_REASONS = {
    "no_issue",
    "required_missing",
    "optional_missing",
    "exact_duplicates",
    "invalid_values",
    "date_incoherence",
    "amount_incoherence",
    "blank_identifiers",
    "grain_duplicates",
    "excluded_nulls",
    "historical_not_penalised",
    "schema_gap",
    "required_mapped",
    "age_days",
    "no_date_column",
    "dates_unparseable",
    "no_rows",
}


def _explain(rows, name):
    quality, *_ = _assess(rows, name)
    return quality, build_quality_explanation(quality)


def test_four_scores_are_explained_for_every_regression_source() -> None:
    for rows, name in (
        (_superstore_rows(), "Superstore.csv"),
        (_delivery_rows(), "delivery_jl.csv"),
        (_invoice_rows(), "invoices.xlsx"),
    ):
        quality, explanation = _explain(rows, name)
        assert explanation["engine_version"] == QUALITY_ENGINE_VERSION
        assert tuple(explanation["scores"]) == SCORE_KEYS
        assert explanation["headline"] == round(quality.score, 1)
        for entry in explanation["scores"].values():
            assert entry["reasons"], name
            assert {reason["code"] for reason in entry["reasons"]} <= KNOWN_REASONS
        assert explanation["scores"]["quality"]["affects_headline"] is True
        assert explanation["scores"]["coverage"]["affects_headline"] is False
        assert explanation["scores"]["freshness"]["affects_headline"] is False
        json.dumps(explanation)


def test_explanation_never_ships_translated_prose() -> None:
    _, explanation = _explain(_superstore_rows(), "Superstore.csv")
    for entry in explanation["scores"].values():
        for reason in entry["reasons"]:
            assert set(reason) == {"code", "params"}
            assert reason["code"].replace("_", "").isalnum()


def test_historical_superstore_freshness_is_low_but_quality_is_unchanged() -> None:
    quality, explanation = _explain(_superstore_rows(), "Superstore.csv")
    assert explanation["historical"] is True
    assert explanation["scores"]["freshness"]["value"] < 50
    assert explanation["scores"]["quality"]["value"] == round(quality.pillars.intrinsic, 1)
    reasons = {r["code"] for r in explanation["scores"]["freshness"]["reasons"]}
    assert "historical_not_penalised" in reasons


def test_refresh_only_ages_freshness() -> None:
    _, explanation = _explain(_delivery_rows(), "delivery_jl.csv")
    future = datetime(2030, 1, 1, tzinfo=timezone.utc)
    aged = refresh_explanation_freshness(explanation, as_of=future)
    assert aged["scores"]["quality"]["value"] == explanation["scores"]["quality"]["value"]
    assert aged["headline"] == explanation["headline"]
    assert aged["scores"]["freshness"]["value"] <= explanation["scores"]["freshness"]["value"]
    age = next(r for r in aged["scores"]["freshness"]["reasons"] if r["code"] == "age_days")
    assert age["params"]["days"] > HISTORICAL_AGE_DAYS and aged["historical"] is True
    assert explanation["scores"]["freshness"]["reasons"][0]["params"]["days"] != age["params"]["days"]


def test_levels_are_monotonic_and_never_invented() -> None:
    assert quality_level(None) == "not_computed"
    assert [quality_level(v) for v in (100, 85, 70, 50, 10)] == [
        "excellent",
        "good",
        "fair",
        "warning",
        "poor",
    ]
