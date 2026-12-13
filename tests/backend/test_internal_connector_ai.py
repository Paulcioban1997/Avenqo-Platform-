from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.app.dependencies import internal
from backend.app.routers import internal_connector_ai


class _EvaluationService:
    def __init__(self, *args, **kwargs):
        _EvaluationService.kwargs = kwargs

    def run_due(self):
        return 3


def _settings(**overrides):
    values = {
        "connector_ai_scheduler_token": "expected",
        "connector_ai_scheduler_enabled": True,
        "connector_ai_evaluation_lease_seconds": 60,
        "connector_ai_evaluation_batch_size": 5,
        "connector_ai_evaluation_max_attempts": 4,
        "connector_ai_evaluation_backoff_seconds": 10,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _use(monkeypatch, settings):
    monkeypatch.setattr(internal, "get_settings", lambda: settings)
    monkeypatch.setattr(internal_connector_ai, "get_settings", lambda: settings)


def test_scheduler_trigger_requires_configured_token(monkeypatch) -> None:
    _use(monkeypatch, _settings(connector_ai_scheduler_token=""))
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token("")
    assert error.value.status_code == 503


@pytest.mark.parametrize("marker", ["DISABLED_BY_AUDIT", "disabled", " Disabled_By_Audit "])
def test_api_rejects_the_cron_disabled_sentinel_as_its_own_token(monkeypatch, marker) -> None:
    _use(monkeypatch, _settings(connector_ai_scheduler_token=marker))
    for presented in (marker, marker.strip(), "DISABLED_BY_AUDIT"):
        with pytest.raises(HTTPException) as error:
            internal.require_internal_service_token(presented)
        assert error.value.status_code == 503


def test_scheduler_trigger_rejects_invalid_token(monkeypatch) -> None:
    _use(monkeypatch, _settings())
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token("wrong")
    assert error.value.status_code == 401


@pytest.mark.parametrize("presented", ["tökén-é", "\u00ff\u00fe", "日本語", "ex\x80pected"])
def test_non_ascii_token_is_a_401_never_a_500(monkeypatch, presented) -> None:
    _use(monkeypatch, _settings())
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token(presented)
    assert error.value.status_code == 401


def test_non_ascii_configured_token_still_compares_safely(monkeypatch) -> None:
    _use(monkeypatch, _settings(connector_ai_scheduler_token="clé-secrète-é"))
    internal.require_internal_service_token("clé-secrète-é")
    with pytest.raises(HTTPException) as error:
        internal.require_internal_service_token("cle-secrete-e")
    assert error.value.status_code == 401


def test_scheduler_trigger_runs_due_evaluations(monkeypatch) -> None:
    _use(monkeypatch, _settings())
    monkeypatch.setattr(internal_connector_ai, "ConnectorAIEvaluationService", _EvaluationService)
    assert internal_connector_ai.evaluate_connector_changes(object(), object()) == {"claimed": 3, "status": "ok"}
    assert _EvaluationService.kwargs["max_attempts"] == 4
    assert _EvaluationService.kwargs["backoff_seconds"] == 10


def test_kill_switch_claims_nothing(monkeypatch) -> None:
    _use(monkeypatch, _settings(connector_ai_scheduler_enabled=False))

    class _Forbidden:
        def __init__(self, *args, **kwargs):
            raise AssertionError("the evaluation service must not be built when the kill switch is off")

    monkeypatch.setattr(internal_connector_ai, "ConnectorAIEvaluationService", _Forbidden)
    assert internal_connector_ai.evaluate_connector_changes(object(), object()) == {
        "claimed": 0,
        "status": "disabled",
    }
