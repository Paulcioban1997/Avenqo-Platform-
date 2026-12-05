from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.app.config.settings import Settings


class CityGeocodingError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CityCoordinates:
    latitude: float
    longitude: float
    source: str = "openstreetmap_nominatim"
    precision: str = "city_center"


class CityGeocodingService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def geocode(self, city: str, country: str) -> CityCoordinates:
        normalized_city = city.strip()
        normalized_country = country.strip()
        if not normalized_city or not normalized_country:
            raise CityGeocodingError("city_and_country_required")

        query = urlencode({
            "city": normalized_city,
            "country": normalized_country,
            "format": "jsonv2",
            "limit": "1",
        })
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
        except Exception as exc:
            raise CityGeocodingError("city_geocoding_unavailable") from exc

        if not isinstance(payload, list) or not payload:
            raise CityGeocodingError("city_not_found")
        try:
            latitude = float(payload[0]["lat"])
            longitude = float(payload[0]["lon"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CityGeocodingError("invalid_geocoding_response") from exc
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise CityGeocodingError("invalid_geocoding_coordinates")
        return CityCoordinates(latitude=latitude, longitude=longitude)
