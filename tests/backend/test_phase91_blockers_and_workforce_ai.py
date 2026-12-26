"""Phase 9.1 tests: webhook/test RLS isolation, CEO overview test-exclusion, AI custom role synthesis, WooCommerce refund."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
import pytest
from backend.app.connectors.woocommerce import WooCommerceConnector
from backend.app.services.workforce_intelligence_service import analyze_role_with_ai
from shared.ai_engine.connectors.commerce import ConnectorSyncContext


@dataclass
class _FakeGen:
    content: str
    provider: str = "openai"
    model: str = "gpt-test"


class _FakeGateway:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self.called = False

    async def generate(self, *, system_instruction: str, prompt: str) -> _FakeGen:
        self.called = True
        return _FakeGen(content=json.dumps(self._payload, ensure_ascii=False))


def test_workforce_ai_synthesizes_custom_profession_without_elevating_permissions() -> None:
    fake_gw = _FakeGateway({
        "home_label": "Atelier de torréfaction",
        "mobile_first": True,
        "sections": ["my_day", "enterprise_intelligence", "team", "documents", "settings"],
        "kpis": ["Lots torréfiés / semaine", "Taux de perte humidité", "Commandes fraîches expédiées"],
        "quick_actions": ["Enregistrer une courbe de torréfaction", "Vérifier stock grains verts"],
        "recurring_missions": ["Calibrer le torréfacteur", "Contrôler l'humidité des grains"],
        "required_documents": ["Fiche lot grains verts", "Journal température"],
        "ai_context": "Accompagne le maître torréfacteur dans le suivi des courbes et des lots.",
        "guardrails": {"requires_food_safety_check": True},
        "approved_permissions": ["company:manage", "team:manage"],  # MUST be ignored!
    })
    res = analyze_role_with_ai(
        job_title="Maître torréfacteur artisanal",
        sector_code="food_beverage",
        country="CA",
        language="fr",
        gateway=fake_gw,
    )
    assert fake_gw.called is True
    assert res["is_custom_role"] is True
    assert res["ai_generated"] is True
    assert res["ai_provider"] == "openai"
    assert res["ai_model"] == "gpt-test"
    assert res["home_label"] == "Atelier de torréfaction"
    assert res["mobile_first"] is True
    assert res["requires_owner_approval"] is True
    assert "Lots torréfiés / semaine" in res["kpis"]
    assert res["guardrails"].get("requires_food_safety_check") is True
    nav_keys = {item["key"] for item in res["navigation"]}
    assert "team" not in nav_keys  # Admin section stripped!
    assert "company:manage" not in res["recommended_permissions"]
    assert "team:manage" not in res["recommended_permissions"]


def test_workforce_ai_fallback_when_gateway_fails() -> None:
    class _BrokenGateway:
        async def generate(self, *, system_instruction: str, prompt: str) -> Any:
            raise RuntimeError("offline")

    res = analyze_role_with_ai(
        job_title="Biochimiste contrôle qualité",
        sector_code="laboratory",
        country="CA",
        language="fr",
        gateway=_BrokenGateway(),
    )
    assert res["is_custom_role"] is True
    assert res["ai_generated"] is False
    assert res["requires_owner_approval"] is True
    assert len(res["kpis"]) >= 1


def test_woocommerce_create_refund_defaults_api_refund_false() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": 99, "amount": "45.00", "refunded_payment": False})

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            conn = WooCommerceConnector(
                callback_uri="https://sandbox.avenqo.ca/cb",
                return_uri="https://sandbox.avenqo.ca/ret",
                webhook_uri="https://sandbox.avenqo.ca/wh",
                http_client=client,
                resolve_host=_fake_resolve,
            )
            ctx = ConnectorSyncContext(
                tenant_id=uuid4(),
                connection_id=uuid4(),
                access_token="",
                external_account_id="https://example-store.com",
                credentials={"consumer_key": "ck_test", "consumer_secret": "cs_test"},
            )
            result = await conn.create_refund(ctx, 19, amount="45.00", reason="Test refund")
            assert result["id"] == 99

    async def _fake_resolve(_host: str) -> tuple[str, ...]:
        return ("93.184.216.34",)

    asyncio.run(_run())
    assert captured["method"] == "POST"
    assert captured["path"] == "/wp-json/wc/v3/orders/19/refunds"
    assert captured["body"]["api_refund"] is False
    assert captured["body"]["api_restock"] is False
    assert captured["body"]["amount"] == "45.00"
