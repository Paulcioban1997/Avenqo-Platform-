"""Lightspeed Restaurant K-Series Adapter (MVP 2 — requires partner agreement)."""

from __future__ import annotations

from typing import Any

from backend.app.connectors.pos.base import NormalizedPosOrder, NormalizedPosPayment, UniversalPOSAdapter


class LightspeedRestaurantAdapter(UniversalPOSAdapter):
    provider = "lightspeed_restaurant"

    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str, environment: str = "sandbox") -> str:
        raise RuntimeError(
            "Lightspeed Restaurant (K-Series) requires approved Technology Partner credentials (MVP 2). "
            "Use Generic POS CSV/Excel/JSON import in the meantime."
        )

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        signature_header: str | None,
        notification_url: str,
        webhook_key: str,
    ) -> bool:
        return False

    def normalize_webhook_event(self, payload: dict[str, Any]) -> tuple[list[NormalizedPosOrder], list[NormalizedPosPayment]]:
        raise NotImplementedError("Lightspeed Restaurant live webhook ingestion activates after partner API approval (MVP 2).")
