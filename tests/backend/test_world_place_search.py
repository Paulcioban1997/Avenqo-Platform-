import io
import json
from types import SimpleNamespace
from typing import cast

import pytest

from backend.app.config.settings import Settings
from backend.app.services import world_place_search as service


def config(url: str | None) -> Settings:
    return cast(Settings, SimpleNamespace(world_geocoding_url=url,
        city_geocoding_user_agent="Avenqo unit test", city_geocoding_timeout_seconds=2))


@pytest.mark.parametrize("url", [None, "http://private.example/search", "https://nominatim.openstreetmap.org/search"])
def test_disabled_or_public_provider_never_calls_network(monkeypatch, url):
    def fail(*args, **kwargs):
        pytest.fail("unapproved network request")
    monkeypatch.setattr(service, "urlopen", fail)
    with pytest.raises(service.PlaceSearchUnavailable):
        service.search_world_places(config(url), "Tokyo")


def test_provider_validates_coordinates_country_and_timezone(monkeypatch):
    rows = [
        {"lat": "-1.29", "lon": "36.82", "display_name": "Nairobi, Kenya",
         "address": {"country_code": "ke", "country": "Kenya", "city": "Nairobi"}, "timezone": "Africa/Nairobi"},
        {"lat": "91", "lon": "0", "display_name": "Invalid", "address": {"country_code": "ke"}},
        {"lat": "1", "lon": "2", "display_name": "Wrong country", "address": {"country_code": "fr"}},
        {"lat": "1", "lon": "2", "display_name": "Valid unknown time", "address": {"country_code": "ke"}, "timezone": "Invented/Zone"},
    ]
    def fake(request, timeout):
        assert "countrycodes=ke" in request.full_url
        assert timeout == 2
        return io.BytesIO(json.dumps(rows).encode())
    monkeypatch.setattr(service, "urlopen", fake)
    results = service.search_world_places(config("https://private.example/search"), "Nairobi", "KE")
    assert len(results) == 2
    assert results[0]["city"] == "Nairobi"
    assert results[0]["timezone"] == "Africa/Nairobi"
    assert results[1]["timezone"] is None
    assert results[1]["city"] is None


def test_provider_response_limit(monkeypatch):
    monkeypatch.setattr(service, "urlopen", lambda *a, **k: io.BytesIO(b" " * 1_000_001))
    with pytest.raises(service.PlaceSearchUnavailable):
        service.search_world_places(config("https://private.example/search"), "Wellington")
