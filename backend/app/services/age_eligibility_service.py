"""Phase 8.2: 18+ Default Access Policy & Minor Entrepreneur Exception Workflow.

Standard access is strictly reserved for adults (18+).
The exceptional minor entrepreneur workflow is feature-flagged OFF by default
(`MINOR_ENTREPRENEUR_EXCEPTION_ENABLED=false`) until legal and AI-provider policies
are fully validated. Minors can NEVER access AI providers (`minor_ai_blocked=True`)
or sensitive modules (`legal`, `trading`, `voice`) regardless of invite or direct API.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

ADULT_18_PLUS = "adult_18_plus"
MINOR_PENDING_REVIEW = "minor_pending_review"
MINOR_APPROVED_RESTRICTED = "minor_approved_restricted"
MINOR_REJECTED = "minor_rejected"

MINOR_RESTRICTED_MODULES = ("legal", "trading", "voice", "accounting")


def minor_exception_enabled() -> bool:
    return (os.environ.get("MINOR_ENTREPRENEUR_EXCEPTION_ENABLED") or "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def evaluate_age_from_birth_year(birth_year: int | None, *, current_year: int | None = None) -> tuple[bool, int | None]:
    if birth_year is None:
        return True, None
    now_year = current_year or datetime.now(timezone.utc).year
    if birth_year < 1900 or birth_year > now_year:
        raise ValueError("Année de naissance invalide.")
    age = now_year - birth_year
    return age >= 18, age


class AgeEligibilityService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def submit_minor_application(
        self,
        *,
        applicant_email: str,
        country_code: str,
        birth_year: int,
        business_registry_ref: str,
        guardian_name: str | None = None,
        guardian_email: str | None = None,
        company_id: UUID | None = None,
        user_id: UUID | None = None,
    ) -> dict[str, Any]:
        if not minor_exception_enabled():
            raise PermissionError(
                "Le parcours exceptionnel pour entrepreneurs mineurs est actuellement désactivé "
                "en attente de validation juridique et des fournisseurs IA."
            )
        is_adult, approx_age = evaluate_age_from_birth_year(birth_year)
        if is_adult:
            raise ValueError("Ce formulaire est réservé aux personnes âgées de moins de 18 ans.")
        if not business_registry_ref or len(business_registry_ref.strip()) < 3:
            raise ValueError("Une référence officielle d'immatriculation commerciale est requise.")

        app_id = uuid4()
        email_norm = applicant_email.strip().lower()
        country_norm = country_code.strip().upper()[:8]
        import json

        self._db.execute(
            text(
                """
                INSERT INTO age_eligibility_applications (
                    id, company_id, user_id, applicant_email, country_code, birth_year,
                    business_registry_ref, ownership_proof_status, guardian_consent_status,
                    guardian_name, guardian_email, status, ai_access_permitted,
                    restricted_modules_json, created_at, updated_at
                ) VALUES (
                    :id, :cid, :uid, :email, :country, :birth_year,
                    :reg_ref, 'pending', :g_status,
                    :g_name, :g_email, 'pending_human_review', false,
                    :restricted, :now, :now
                )
                """
            ),
            {
                "id": str(app_id),
                "cid": str(company_id) if company_id else None,
                "uid": str(user_id) if user_id else None,
                "email": email_norm,
                "country": country_norm,
                "birth_year": birth_year,
                "reg_ref": business_registry_ref.strip()[:128],
                "g_status": "pending_guardian_confirmation" if guardian_email else "required",
                "g_name": (guardian_name or "").strip()[:160] or None,
                "g_email": (guardian_email or "").strip().lower()[:255] or None,
                "restricted": json.dumps(list(MINOR_RESTRICTED_MODULES)),
                "now": datetime.now(timezone.utc),
            },
        )
        self._audit(
            application_id=app_id,
            actor_user_id=user_id,
            action="minor_application_submitted",
            details={"country_code": country_norm, "approx_age": approx_age, "ai_access_permitted": False},
        )
        self._db.commit()
        return {
            "id": str(app_id),
            "status": "pending_human_review",
            "ai_access_permitted": False,
            "restricted_modules": list(MINOR_RESTRICTED_MODULES),
        }

    def list_applications(self, *, status_filter: str | None = None) -> list[dict[str, Any]]:
        if status_filter:
            rows = self._db.execute(
                text(
                    "SELECT id, company_id, user_id, applicant_email, country_code, birth_year, "
                    "business_registry_ref, ownership_proof_status, guardian_consent_status, "
                    "status, ai_access_permitted, restricted_modules_json, review_note, reviewed_at, created_at "
                    "FROM age_eligibility_applications WHERE status = :st ORDER BY created_at DESC LIMIT 200"
                ),
                {"st": status_filter},
            ).mappings().all()
        else:
            rows = self._db.execute(
                text(
                    "SELECT id, company_id, user_id, applicant_email, country_code, birth_year, "
                    "business_registry_ref, ownership_proof_status, guardian_consent_status, "
                    "status, ai_access_permitted, restricted_modules_json, review_note, reviewed_at, created_at "
                    "FROM age_eligibility_applications ORDER BY created_at DESC LIMIT 200"
                )
            ).mappings().all()
        return [
            {
                "id": str(r["id"]),
                "applicant_email": r["applicant_email"],
                "country_code": r["country_code"],
                "birth_year": r["birth_year"],
                "business_registry_ref": r["business_registry_ref"],
                "ownership_proof_status": r["ownership_proof_status"],
                "guardian_consent_status": r["guardian_consent_status"],
                "status": r["status"],
                "ai_access_permitted": bool(r["ai_access_permitted"]),
                "restricted_modules": r["restricted_modules_json"],
                "review_note": r["review_note"],
                "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            }
            for r in rows
        ]

    def review_application(
        self,
        *,
        application_id: UUID,
        reviewer_user_id: UUID,
        decision: str,
        note: str = "",
    ) -> dict[str, Any]:
        if decision not in {"approved_restricted", "rejected"}:
            raise ValueError("Décision invalide. Valeurs autorisées : approved_restricted, rejected.")
        now = datetime.now(timezone.utc)
        # Never grant AI access automatically upon human review — AI remains blocked until provider policy approval
        self._db.execute(
            text(
                """
                UPDATE age_eligibility_applications
                SET status = :st,
                    ai_access_permitted = false,
                    review_note = :note,
                    reviewed_by_user_id = :reviewer,
                    reviewed_at = :now,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {
                "st": decision,
                "note": (note or "").strip()[:1000],
                "reviewer": str(reviewer_user_id),
                "now": now,
                "id": str(application_id),
            },
        )
        self._audit(
            application_id=application_id,
            actor_user_id=reviewer_user_id,
            action=f"minor_application_{decision}",
            details={"ai_access_permitted": False},
        )
        self._db.commit()
        return {"id": str(application_id), "status": decision, "ai_access_permitted": False}

    def _audit(self, *, application_id: UUID | None, actor_user_id: UUID | None, action: str, details: dict[str, Any]) -> None:
        import json

        self._db.execute(
            text(
                """
                INSERT INTO age_eligibility_audit_logs (id, application_id, actor_user_id, action, details_json, created_at)
                VALUES (:id, :app_id, :actor, :action, :details, :now)
                """
            ),
            {
                "id": str(uuid4()),
                "app_id": str(application_id) if application_id else None,
                "actor": str(actor_user_id) if actor_user_id else None,
                "action": action,
                "details": json.dumps(details),
                "now": datetime.now(timezone.utc),
            },
        )
