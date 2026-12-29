"""Validate operating timezones using the system IANA database."""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def validate_iana_timezone(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid IANA timezone")
    normalized = value.strip()
    if not normalized or normalized in {"Factory", "localtime", "posixrules"}:
        raise ValueError("Invalid IANA timezone")
    try:
        ZoneInfo(normalized)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Invalid IANA timezone") from exc
    return normalized
