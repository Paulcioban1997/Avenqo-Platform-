"""Read-only Samsara vehicle GPS snapshot adapter.

Intentionally not registered in the commerce sync runner: telemetry must be
persisted through the tenant-scoped unified data engine, not order records.
This adapter does not persist tokens, coordinates, or cursors.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any, Mapping

import httpx


class SamsaraError(RuntimeError):
    """Sanitized provider error (never contains credentials or response data)."""


@dataclass(frozen=True, slots=True)
class VehiclePosition:
    vehicle_id: str
    observed_at: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None


@dataclass(frozen=True, slots=True)
class VehiclePositionPage:
    positions: tuple[VehiclePosition, ...]
    next_cursor: str | None
    rejected_count: int


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    try:
        result = float(value)
    except (OverflowError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _position(record: Mapping[str, Any]) -> VehiclePosition | None:
    identifier = record.get("id")
    gps = record.get("gps")
    if not isinstance(identifier, str) or not identifier.strip() or not isinstance(gps, dict):
        return None
    lat = _number(gps.get("latitude"))
    lon = _number(gps.get("longitude"))
    if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    stamp = gps.get("time")
    if not isinstance(stamp, str):
        return None
    try:
        observed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if observed.tzinfo is None:
        return None
    speed = _number(gps.get("speedMilesPerHour"))
    speed_kmh = speed * 1.609344 if speed is not None and 0 <= speed <= 1000 else None
    return VehiclePosition(identifier, observed.astimezone(timezone.utc), lat, lon, speed_kmh)


class SamsaraGPSAdapter:
    """One paginated snapshot GET, with an explicitly supplied tenant token.

    A snapshot is last-known telemetry, never proof of a live event. A caller
    must authorize the tenant/connection, decrypt its token, and only mark a
    successful synchronization after persisting all pages. No user-provided
    hostname or URL is accepted.
    """

    _URL = "https://api.samsara.com/fleet/vehicles/stats"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    async def snapshot_page(
        self, *, access_token: str, cursor: str | None = None
    ) -> VehiclePositionPage:
        if (
            not isinstance(access_token, str)
            or not access_token.strip()
            or any(char.isspace() for char in access_token)
        ):
            raise SamsaraError("Samsara credential is missing or invalid")
        params = {"types": "gps"}
        if cursor:
            params["after"] = cursor
        client = self._client or httpx.AsyncClient(timeout=15.0, trust_env=False)
        try:
            response = await client.get(
                self._URL,
                params=params,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
                follow_redirects=False,
                timeout=15.0,
            )
        except (httpx.HTTPError, ValueError):
            raise SamsaraError("Samsara request failed") from None
        finally:
            if self._client is None:
                await client.aclose()
        if response.status_code in {401, 403}:
            raise SamsaraError("Samsara authorization denied")
        if response.status_code == 429:
            raise SamsaraError("Samsara rate limit reached; retry later")
        if response.status_code != 200:
            raise SamsaraError("Samsara snapshot unavailable")
        try:
            payload = response.json()
        except ValueError:
            raise SamsaraError("Samsara returned an invalid snapshot") from None
        if not isinstance(payload, dict):
            raise SamsaraError("Samsara returned an invalid snapshot")
        records, pagination = payload.get("data"), payload.get("pagination")
        if not isinstance(records, list) or not isinstance(pagination, dict):
            raise SamsaraError("Samsara returned an invalid snapshot")
        more = pagination.get("hasNextPage")
        next_cursor = pagination.get("endCursor")
        if type(more) is not bool or (
            more and (
                not isinstance(next_cursor, str)
                or not next_cursor.strip()
                or next_cursor == cursor
            )
        ):
            raise SamsaraError("Samsara pagination is invalid")
        positions = tuple(
            item for record in records
            if isinstance(record, dict) and (item := _position(record)) is not None
        )
        return VehiclePositionPage(positions, next_cursor if more else None, len(records) - len(positions))
