"""Per-user premium theme preference and favorites.

Company branding (onboarding design) remains the tenant default. This service
stores a personal override + favorites on the authenticated user only.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.app.models.user import User
from shared.themes.theme_catalog import DEFAULT_THEME_ID, THEMES_BY_ID, get_theme


def _parse(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _normalize_favorites(values: list[Any] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in values:
        theme_id = str(item or "").strip()
        if theme_id not in THEMES_BY_ID or theme_id in seen:
            continue
        seen.add(theme_id)
        out.append(theme_id)
        if len(out) >= 30:
            break
    return out


class ThemePreferenceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user: User) -> dict[str, Any]:
        return self._view(user.ui_preferences)

    @staticmethod
    def _view(raw: str | None) -> dict[str, Any]:
        data = _parse(raw)
        theme_id = str(data.get("theme_id") or "").strip() or None
        if theme_id and theme_id not in THEMES_BY_ID:
            theme_id = None
        favorites = _normalize_favorites(list(data.get("favorite_theme_ids") or []))
        theme = get_theme(theme_id or DEFAULT_THEME_ID)
        return {
            "theme_id": theme_id or DEFAULT_THEME_ID,
            "favorite_theme_ids": favorites,
            "theme": theme.to_dict(),
            "has_explicit_theme": bool(theme_id),
        }

    def save(
        self,
        user: User,
        *,
        theme_id: str | None = None,
        favorite_theme_ids: list[str] | None = None,
        toggle_favorite: str | None = None,
    ) -> dict[str, Any]:
        data = _parse(user.ui_preferences)
        if theme_id is not None:
            cleaned = str(theme_id).strip()
            if cleaned not in THEMES_BY_ID:
                raise ValueError("unknown_theme_id")
            data["theme_id"] = cleaned
        favorites = _normalize_favorites(list(data.get("favorite_theme_ids") or []))
        if favorite_theme_ids is not None:
            favorites = _normalize_favorites(list(favorite_theme_ids))
        if toggle_favorite:
            fav = str(toggle_favorite).strip()
            if fav not in THEMES_BY_ID:
                raise ValueError("unknown_theme_id")
            if fav in favorites:
                favorites = [item for item in favorites if item != fav]
            else:
                favorites = _normalize_favorites([*favorites, fav])
        data["favorite_theme_ids"] = favorites
        serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        user.ui_preferences = serialized
        self._session.add(user)
        self._session.commit()
        # No refresh: a Super Admin session runs as avenqo_platform, which may
        # read only granted users columns; the saved value is already in hand.
        return self._view(serialized)
