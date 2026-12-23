"""Authenticated employee interface language."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.locale_preference_service import LocalePreferenceService

router = APIRouter(prefix="/locale-preferences", tags=["locale-preferences"])


class UpdateLocalePreferenceRequest(BaseModel):
    locale: str = Field(min_length=2, max_length=16)


@router.get("")
def get_locale_preferences(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return LocalePreferenceService(db).get(identity.user)


@router.put("")
def update_locale_preferences(
    payload: UpdateLocalePreferenceRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LocalePreferenceService(db).save(identity.user, payload.locale)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
