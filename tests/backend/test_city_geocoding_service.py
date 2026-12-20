import json
from pathlib import Path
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


def test_city_geocoding_stays_off_by_default_and_never_queries_a_street(monkeypatch) -> None:
    monkeypatch.delenv("CITY_GEOCODING_ENABLED", raising=False)
    settings = Settings(
        DATABASE_URL="sqlite:///test.db",
        JWT_SECRET="test-secret",
        CITY_GEOCODING_USER_AGENT="Avenqo-Test/1.0",
    )
    assert settings.city_geocoding_enabled is False

    repo_root = Path(__file__).resolve().parents[2]
    auth_source = (repo_root / "backend/app/services/auth_service.py").read_text(encoding="utf-8")
    contracts_source = (repo_root / "backend/app/routers/contracts.py").read_text(encoding="utf-8")
    assert "if settings.city_geocoding_enabled:" in auth_source
    assert "if settings.city_geocoding_enabled:" in contracts_source

    with patch(
        "backend.app.services.city_geocoding_service.urlopen",
        return_value=_Response([{"lat": "45.4554579", "lon": "-73.4678695"}]),
    ) as mocked_urlopen:
        CityGeocodingService(settings).geocode("Brossard", "CA")
    request_url = mocked_urlopen.call_args.args[0].full_url
    assert "city=Brossard" in request_url
    assert "country=CA" in request_url
    assert "street=" not in request_url
    assert "address=" not in request_url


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
