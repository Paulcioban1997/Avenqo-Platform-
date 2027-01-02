"""Read-only worldwide place discovery; no tenant data is sent automatically.

Requires an operator-approved Nominatim-compatible endpoint. The public
OSMF service is intentionally excluded from this multi-tenant search.
"""
from __future__ import annotations

import json
import math
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.config.settings import Settings


class PlaceSearchUnavailable(RuntimeError):
    pass


def search_world_places(settings: Settings, query: str, country_code: str | None = None) -> list[dict[str, Any]]:
    endpoint = settings.world_geocoding_url
    parsed = urlsplit(endpoint or "")
    # Explicit, HTTPS provider only; do not silently use public Nominatim.
    if not endpoint or parsed.scheme != "https" or not parsed.hostname or parsed.hostname.lower().rstrip(".") == "nominatim.openstreetmap.org" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise PlaceSearchUnavailable("world_provider_not_configured")
    cleaned = query.strip()
    if not 2 <= len(cleaned) <= 200:
        raise ValueError("invalid_place_query")
    params = {"q": cleaned, "format": "jsonv2", "addressdetails": "1", "limit": "6"}
    if country_code:
        if len(country_code) != 2 or not country_code.isascii() or not country_code.isalpha():
            raise ValueError("invalid_country_code")
        params["countrycodes"] = country_code.lower()
    request = Request(f"{endpoint}?{urlencode(params)}", headers={"Accept": "application/json", "User-Agent": settings.city_geocoding_user_agent})
    try:
        with urlopen(request, timeout=settings.city_geocoding_timeout_seconds) as response:
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("provider_response_too_large")
            payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, list):
            raise ValueError("invalid_provider_response")
    except (OSError, ValueError) as exc:
        raise PlaceSearchUnavailable("world_provider_unavailable") from exc
    results: list[dict[str, Any]] = []
    for row in payload[:6]:
        if not isinstance(row, dict):
            continue
        try:
            lat, lon = float(row["lat"]), float(row["lon"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            continue
        address = row.get("address")
        if not isinstance(address, dict):
            continue
        def field(*keys: str, source_address: dict[str, Any] = address) -> str | None:
            for key in keys:
                value = source_address.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()[:200]
            return None
        code = (field("country_code") or "").upper()
        if len(code) != 2 or not code.isascii() or not code.isalpha() or (country_code and code != country_code.upper()):
            continue
        name = row.get("display_name")
        if not isinstance(name, str) or not name.strip():
            continue
        # The configured provider supplies the actual feature classification.
        # Never label a centroid as a street address or manufacture a city.
        timezone = row.get("timezone")
        if isinstance(timezone, str):
            try:
                ZoneInfo(timezone)
            except (ZoneInfoNotFoundError, ValueError):
                timezone = None
        else:
            timezone = None
        results.append({"name": name.strip()[:500], "latitude": lat, "longitude": lon,
            "country": field("country") or code, "country_code": code,
            "region": field("state", "region", "province"),
            "city": field("city", "town", "village", "municipality", "hamlet"),
            "timezone": timezone,
            "precision": str(row.get("addresstype") or row.get("type") or "unknown")[:80],
            "source": "configured_geographic_provider"})
    return results
