import json
from unittest.mock import patch

import pytest

from backend.app.config.settings import Settings
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService


class _Response:
    def __init__(self, payload: object) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")


def test_geocode_uses_city_and_country_and_returns_city_center() -> None:
    settings = Settings(
        DATABASE_URL="sqlite:///test.db",
        JWT_SECRET="test-secret",
        CITY_GEOCODING_USER_AGENT="Avenqo-Test/1.0",
    )
    with patch(
        "backend.app.services.city_geocoding_service.urlopen",
        return_value=_Response([{"lat": "45.4554579", "lon": "-73.4678695"}]),
    ) as mocked_urlopen:
        coordinates = CityGeocodingService(settings).geocode("Brossard", "CA")

    request = mocked_urlopen.call_args.args[0]
    assert "city=Brossard" in request.full_url
    assert "country=CA" in request.full_url
    assert request.headers["User-agent"] == "Avenqo-Test/1.0"
    assert coordinates.latitude == 45.4554579
    assert coordinates.longitude == -73.4678695
    assert coordinates.precision == "city_center"


def test_geocode_rejects_empty_provider_results() -> None:
    settings = Settings(DATABASE_URL="sqlite:///test.db", JWT_SECRET="test-secret")
    with (
        patch(
            "backend.app.services.city_geocoding_service.urlopen",
            return_value=_Response([]),
        ),
        pytest.raises(CityGeocodingError, match="city_not_found"),
    ):
        CityGeocodingService(settings).geocode("Unknown", "CA")
