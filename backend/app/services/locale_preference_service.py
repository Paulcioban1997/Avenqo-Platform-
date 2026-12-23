"""Per-user interface language stored in users.ui_preferences.

Company preferred_language remains the tenant default. Theme keys already
stored on the same JSON document are preserved.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.locale_catalog import BY_BCP47, BY_LOCALE, resolve_locale
from backend.app.models.user import User


def _parse(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


class LocalePreferenceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user: User) -> dict[str, Any]:
        data = _parse(user.ui_preferences)
        locale = data.get("locale")
        if isinstance(locale, str) and locale.strip():
            resolved = resolve_locale(locale)
            return {"locale": resolved, "has_explicit_locale": True}
        return {"locale": None, "has_explicit_locale": False}

    def save(self, user: User, locale: str) -> dict[str, Any]:
        normalized = locale.strip().casefold().replace("_", "-")
        if normalized not in BY_LOCALE and normalized not in BY_BCP47:
            raise ValueError("unsupported_locale")
        data = _parse(user.ui_preferences)
        data["locale"] = resolve_locale(locale)
        user.ui_preferences = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self._session.add(user)
        self._session.commit()
        return self.get(user)
