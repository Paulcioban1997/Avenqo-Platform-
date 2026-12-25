"""Authentication dependencies specific to Avenqo AI entry points."""

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models import CompanyMembership
from backend.app.core.platform_privacy import require_business_identity
from backend.app.services.trial_lifecycle_service import (
    ACCESS_EXPIRED,
    TRIAL_GRACE_PERIOD,
    TrialLifecycleService,
)


def get_active_ai_membership(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> CompanyMembership:
    require_business_identity(identity.user)
    # Phase 8.2: hard server-side AI policy block for minor-restricted accounts
    if bool(getattr(identity.user, "is_minor_restricted", False)) and bool(
        getattr(identity.user, "minor_ai_blocked", True)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MINOR_AI_POLICY_RESTRICTED: L'accès aux fonctionnalités IA est désactivé pour les comptes mineurs en attente de validation des fournisseurs.",
        )
    membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.user_id == identity.user.id,
            CompanyMembership.company_id == identity.user.company_id,
            CompanyMembership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An active tenant membership is required for AI access.",
        )
    # Phase 8: block billable AI during read-only grace period or after access expiration
    lifecycle = TrialLifecycleService(db).sync_state(identity.user.company_id)
    if lifecycle["lifecycle_state"] in {TRIAL_GRACE_PERIOD, ACCESS_EXPIRED}:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                "AI calls are suspended during the grace period or after trial expiration. "
                "Please activate your subscription in Billing."
            ),
        )
    return membership
