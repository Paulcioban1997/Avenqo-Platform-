"""Per-user premium theme catalog preferences (select + favorites)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.theme_preference_service import ThemePreferenceService
from shared.themes.theme_catalog import ALL_30_THEMES, get_all_candidate_themes

router = APIRouter(prefix="/theme-preferences", tags=["theme-preferences"])


class UpdateThemePreferencesRequest(BaseModel):
    theme_id: str | None = Field(default=None, max_length=64)
    favorite_theme_ids: list[str] | None = Field(default=None, max_length=30)
    toggle_favorite: str | None = Field(default=None, max_length=64)


@router.get("")
def get_theme_preferences(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prefs = ThemePreferenceService(db).get(identity.user)
    return {
        **prefs,
        "catalog_count": len(ALL_30_THEMES),
        "catalog": get_all_candidate_themes(),
    }


@router.put("")
def update_theme_preferences(
    payload: UpdateThemePreferencesRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.theme_id is None and payload.favorite_theme_ids is None and payload.toggle_favorite is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty_theme_preference_update")
    try:
        saved = ThemePreferenceService(db).save(
            identity.user,
            theme_id=payload.theme_id,
            favorite_theme_ids=payload.favorite_theme_ids,
            toggle_favorite=payload.toggle_favorite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        **saved,
        "catalog_count": len(ALL_30_THEMES),
    }
