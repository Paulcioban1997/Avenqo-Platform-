from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
from shared.iana_timezone import validate_iana_timezone

@pytest.mark.parametrize("zone", ["America/Montreal", "America/Vancouver", "Europe/Paris", "Asia/Kathmandu", "Australia/Eucla", "Pacific/Auckland", "Pacific/Chatham", "Pacific/Kiritimati", "UTC"])
def test_worldwide_timezone(zone):
    assert validate_iana_timezone(zone) == zone

@pytest.mark.parametrize("zone", ["", "Moon/Unknown", "../etc/passwd", "Factory", "UTC+14", None])
def test_reject_invalid_timezone(zone):
    with pytest.raises(ValueError, match="Invalid IANA timezone"):
        validate_iana_timezone(zone)

def test_new_zealand_and_fractional_offsets():
    assert datetime(2026, 1, 1, tzinfo=ZoneInfo("Pacific/Auckland")).utcoffset() == timedelta(hours=13)
    assert datetime(2026, 7, 1, tzinfo=ZoneInfo("Pacific/Auckland")).utcoffset() == timedelta(hours=12)
    assert datetime(2026, 7, 1, tzinfo=ZoneInfo("Pacific/Chatham")).utcoffset() == timedelta(hours=12, minutes=45)
    assert datetime(2026, 1, 1, tzinfo=ZoneInfo("Asia/Kathmandu")).utcoffset() == timedelta(hours=5, minutes=45)
