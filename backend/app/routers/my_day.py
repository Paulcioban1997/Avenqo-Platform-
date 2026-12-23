"""Phase 5A: Personalized « Ma journée » API route."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.my_day_service import MyDayService
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/my-day", tags=["my-day"])


@router.get("")
def get_my_day(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return MyDayService(db).build_workspace(identity.user)
