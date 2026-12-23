from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.app.config.settings import Settings
from backend.app.services.geo_resolver import infer_timezone_for_coords, resolve_place


class CityGeocodingError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CityCoordinates:
    latitude: float
    longitude: float
    source: str = "openstreetmap_nominatim"
    precision: str = "city_center"
    timezone: str | None = None
    resolved_city: str | None = None
    resolved_country: str | None = None
    resolved_region: str | None = None


class CityGeocodingService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def geocode(
        self,
        city: str,
        country: str,
        *,
        region: str | None = None,
        street: str | None = None,
        postal_code: str | None = None,
    ) -> CityCoordinates:
        normalized_city = (city or "").strip()
        normalized_country = (country or "").strip()
        if not normalized_city or not normalized_country:
            raise CityGeocodingError("city_and_country_required")

        # 1. Try external Nominatim when explicitly enabled
        if self._settings.city_geocoding_enabled:
            params: dict[str, str] = {
                "city": normalized_city,
                "country": normalized_country,
                "format": "jsonv2",
                "limit": "1",
            }
            if street and street.strip():
                params["street"] = street.strip()
            if region and region.strip():
                params["state"] = region.strip()
            if postal_code and postal_code.strip():
                params["postalcode"] = postal_code.strip()
            query = urlencode(params)
            request = Request(
                f"{self._settings.city_geocoding_url.rstrip('/')}?{query}",
                headers={
                    "Accept": "application/json",
                    "User-Agent": self._settings.city_geocoding_user_agent,
                },
            )
            try:
                with urlopen(request, timeout=self._settings.city_geocoding_timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if isinstance(payload, list) and payload:
                    latitude = float(payload[0]["lat"])
                    longitude = float(payload[0]["lon"])
                    if -90 <= latitude <= 90 and -180 <= longitude <= 180 and not (
                        abs(latitude) < 1e-6 and abs(longitude) < 1e-6
                    ):
                        tz = infer_timezone_for_coords(latitude, longitude)
                        return CityCoordinates(
                            latitude=latitude,
                            longitude=longitude,
                            source="openstreetmap_nominatim",
                            precision="street_address" if street else "city_center",
                            timezone=tz,
                            resolved_city=normalized_city,
                            resolved_country=normalized_country,
                            resolved_region=(region or "").strip() or None,
                        )
            except Exception:
                # Fall back to the deterministic verified gazetteer below.
                pass

            # Retry city+country on Nominatim if street-level lookup returned nothing
            if street or postal_code:
                retry_query = urlencode({
                    "city": normalized_city,
                    "country": normalized_country,
                    "format": "jsonv2",
                    "limit": "1",
                })
                retry_request = Request(
                    f"{self._settings.city_geocoding_url.rstrip('/')}?{retry_query}",
                    headers={
                        "Accept": "application/json",
                        "User-Agent": self._settings.city_geocoding_user_agent,
                    },
                )
                try:
                    with urlopen(retry_request, timeout=self._settings.city_geocoding_timeout_seconds) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    if isinstance(payload, list) and payload:
                        latitude = float(payload[0]["lat"])
                        longitude = float(payload[0]["lon"])
                        if -90 <= latitude <= 90 and -180 <= longitude <= 180 and not (
                            abs(latitude) < 1e-6 and abs(longitude) < 1e-6
                        ):
                            tz = infer_timezone_for_coords(latitude, longitude)
                            return CityCoordinates(
                                latitude=latitude,
                                longitude=longitude,
                                source="openstreetmap_nominatim",
                                precision="city_center",
                                timezone=tz,
                                resolved_city=normalized_city,
                                resolved_country=normalized_country,
                                resolved_region=(region or "").strip() or None,
                            )
                except Exception:
                    pass

        # 2. Deterministic verified gazetteer fallback (never invents unknown places)
        verified = resolve_place(normalized_city, region, normalized_country)
        if verified is not None:
            return CityCoordinates(
                latitude=verified.latitude,
                longitude=verified.longitude,
                source=verified.source,
                precision=verified.precision,
                timezone=verified.timezone,
                resolved_city=verified.city or normalized_city,
                resolved_country=verified.country,
                resolved_region=verified.region or (region.strip() if region else None),
            )

        raise CityGeocodingError("city_not_found")
