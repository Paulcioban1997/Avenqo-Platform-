"""Explicit, audited role assignment for an existing verified Sandbox account.

Dry run by default. Never creates an account, changes a password or grants tenant
membership. Apply only inside the exact authorized Railway Sandbox environment.
"""
import argparse
import os
from datetime import datetime, timezone

from sqlalchemy import select, update

from backend.app.config.settings import get_settings
from backend.app.database import SessionLocal
from backend.app.models import AuthSession, User
from backend.app.models.voice import VoiceAuthSession, VoiceCentralSession
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.tenant_rls import apply_tenant_rls

SANDBOX_ENVIRONMENT = "e5adc24d-23b9-4275-84de-91a7801649b8"
SANDBOX_PROJECT = "062bbe91-68e7-4e79-8de7-cffeb8a5f5cd"


def provision(db, email: str, *, apply: bool = False) -> str:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active or user.email_verified_at is None:
        raise ValueError("An existing active, verified account is required")
    if not apply:
        return "verified_account_found_no_changes"
    apply_tenant_rls(db, user.company_id)
    now = datetime.now(timezone.utc)
    user.is_platform_admin = True
    user.platform_role = "PLATFORM_SUPER_ADMIN"
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).values(revoked_at=now))
    db.execute(update(VoiceAuthSession).where(VoiceAuthSession.principal_id == user.id, VoiceAuthSession.caller_type.in_(["OWNER", "EMPLOYEE", "USER"])).values(revoked_at=now))
    db.execute(update(VoiceCentralSession).where(VoiceCentralSession.user_id == user.id, VoiceCentralSession.status == "active").values(status="ended", ended_at=now))
    AuditLogService(db).record(actor_user_id=user.id, company_id=user.company_id,
        action="platform_zero_access_owner_assigned", target_type="user", target_id=str(user.id),
        metadata={"role": "PLATFORM_SUPER_ADMIN", "environment": "sandbox", "business_access": False}, commit=False)
    db.commit()
    return "platform_owner_assigned_reauthentication_required"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if (get_settings().environment.lower() != "sandbox"
        or os.getenv("RAILWAY_ENVIRONMENT_ID") != SANDBOX_ENVIRONMENT
        or os.getenv("RAILWAY_PROJECT_ID") != SANDBOX_PROJECT):
        raise SystemExit("Refused: exact Railway Sandbox environment required")
    with SessionLocal() as db:
        print(provision(db, args.email, apply=args.apply))


if __name__ == "__main__":
    main()
