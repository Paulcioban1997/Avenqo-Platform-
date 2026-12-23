"""Official-API adapter scaffold for ISAAC Instruments (HOS / ELD & Fleet Telemetry).

HONEST STATUS: PARTNER_ACCESS_REQUIRED.
AVENQO never substitutes itself for certified ELDs and never alters official HOS logs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class CanonicalEldSnapshot:
    driver_name: str
    vehicle_code: str
    duty_status: str  # OFF | SB | D | ON
    driving_remaining_minutes: int | None
    on_duty_remaining_minutes: int | None
    break_remaining_minutes: int | None
    cycle_remaining_minutes: int | None
    rest_period_minutes: int | None
    next_available_at: datetime | None
    regulatory_regime: str
    source_provider: str
    synced_at: datetime | None


class IsaacInstrumentsAdapter:
    """Read-only parser & honest capability descriptor for ISAAC Instruments."""

    provider_key = "isaac_instruments"
    status = "PARTNER_ACCESS_REQUIRED"
    official_docs_url = "https://www.isaacinstruments.com/"

    def parse_hos_record(self, payload: Mapping[str, Any]) -> CanonicalEldSnapshot:
        """Normalize an authorized read-only ISAAC HOS payload without fabricating missing hours."""
        raw_synced = payload.get("synced_at") or payload.get("timestamp")
        synced_at = datetime.fromisoformat(str(raw_synced).replace("Z", "+00:00")) if raw_synced else None
        raw_next = payload.get("next_available_at")
        next_avail = datetime.fromisoformat(str(raw_next).replace("Z", "+00:00")) if raw_next else None
        return CanonicalEldSnapshot(
            driver_name=str(payload.get("driver_name") or "").strip(),
            vehicle_code=str(payload.get("vehicle_code") or "").strip(),
            duty_status=str(payload.get("duty_status") or "OFF").upper(),
            driving_remaining_minutes=int(payload["driving_remaining_minutes"]) if payload.get("driving_remaining_minutes") is not None else None,
            on_duty_remaining_minutes=int(payload["on_duty_remaining_minutes"]) if payload.get("on_duty_remaining_minutes") is not None else None,
            break_remaining_minutes=int(payload["break_remaining_minutes"]) if payload.get("break_remaining_minutes") is not None else None,
            cycle_remaining_minutes=int(payload["cycle_remaining_minutes"]) if payload.get("cycle_remaining_minutes") is not None else None,
            rest_period_minutes=int(payload["rest_period_minutes"]) if payload.get("rest_period_minutes") is not None else None,
            next_available_at=next_avail,
            regulatory_regime=str(payload.get("regulatory_regime") or "CA_SOUTH_70H_7D"),
            source_provider=self.provider_key,
            synced_at=synced_at,
        )
