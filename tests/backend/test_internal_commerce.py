from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.app.dependencies import internal
from backend.app.routers import internal_commerce
from backend.app.services.commerce_sync_runner import ReconciliationReport


class _Runner:
    def __init__(self) -> None:
        self.dry_runs: list[bool] = []

    async def reconcile_report(self, *, dry_run: bool = False) -> ReconciliationReport:
        self.dry_runs.append(dry_run)
        return ReconciliationReport(dry_run=dry_run, companies=1, candidates=2, claimed=0 if dry_run else 2)


def test_reconciliation_trigger_requires_configured_token(monkeypatch) -> None:
    monkeypatch.setattr(
        internal,
        "get_settings",
        lambda: SimpleNamespace(connector_ai_scheduler_token=""),
    )
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token("")
    assert error.value.status_code == 503


def test_reconciliation_trigger_rejects_invalid_token(monkeypatch) -> None:
    monkeypatch.setattr(
        internal,
        "get_settings",
        lambda: SimpleNamespace(connector_ai_scheduler_token="expected"),
    )
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token("wrong")
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_reconciliation_trigger_runs_active_connections(monkeypatch) -> None:
    monkeypatch.setattr(
        internal,
        "get_settings",
        lambda: SimpleNamespace(connector_ai_scheduler_token="expected"),
    )
    internal.require_internal_service_token("expected")
    runner = _Runner()
    payload = await internal_commerce.reconcile_commerce_connections(False, runner)
    assert payload["claimed"] == 2 and payload["status"] == "ok" and payload["dry_run"] is False
    assert runner.dry_runs == [False]


@pytest.mark.asyncio
async def test_reconciliation_trigger_dry_run_claims_nothing() -> None:
    runner = _Runner()
    payload = await internal_commerce.reconcile_commerce_connections(True, runner)
    assert payload["claimed"] == 0 and payload["candidates"] == 2 and payload["dry_run"] is True
    assert runner.dry_runs == [True]
