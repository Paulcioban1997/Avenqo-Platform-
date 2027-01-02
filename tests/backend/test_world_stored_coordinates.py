import pytest
from backend.app.services.geo_resolver import (
    UNKNOWN_LOCATION_LABEL, preserve_stored_coordinates, resolve_coordinates,
)


@pytest.mark.parametrize("lat,lon", [(-54.8,-68.3), (-49.25,69.16), (12.34,-165.67)])
def test_unlisted_coordinates_preserved_without_manufactured_locality(lat, lon):
    location = preserve_stored_coordinates(lat, lon)
    assert (location.latitude, location.longitude) == (lat, lon)
    assert location.country == UNKNOWN_LOCATION_LABEL
    assert location.city is None and location.timezone is None
    assert location.precision == "source_coordinates_unresolved"


def test_source_labels_preserved_without_invented_timezone():
    location = preserve_stored_coordinates(-54.8, -68.3, city="Ushuaia", region="Tierra del Fuego", country="Argentina")
    assert location.city == "Ushuaia"
    assert location.region == "Tierra del Fuego"
    assert location.country == "Argentina"
    assert location.timezone is None
    assert location.source == "source_coordinates"


@pytest.mark.parametrize("lat,lon", [(91,0),(0,-181),(float("nan"),0)])
def test_invalid_coordinates_rejected(lat,lon):
    with pytest.raises(ValueError):
        preserve_stored_coordinates(lat,lon)


def test_existing_resolver_contract_preserved():
    assert resolve_coordinates(45.5,-73.57) is not None
