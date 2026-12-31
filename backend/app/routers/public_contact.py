"""Public commercial inquiry / contact form endpoint.

Dispatches branded corporate notifications (with official AVENQO logo and
PMC SOLUTIONS AI INC. graphic signature) to ``paulmircea15@gmail.com`` and
``info@avenqo.ca``, persists the event in ``platform_notifications`` (Super Admin
Notification Center), and sends a localized confirmation email to the prospect.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.core.rate_limit import rate_limit
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.services.account_notifications import AccountNotifier, mask_email
from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification
from backend.app.services.email_branding import build_support_confirmation_email

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/public", tags=["public-contact"])

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class PublicContactPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: str = Field(..., min_length=5, max_length=254)
    company: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=60)
    need: str | None = Field(default=None, max_length=300)
    message: str = Field(..., min_length=1, max_length=5000)
    billingPeriod: Literal["month", "year"] | None = None
    locale: str | None = Field(default="fr", max_length=16)


@router.post(
    "/contact",
    dependencies=[Depends(rate_limit("public_contact", "rate_limit_auth_per_minute"))],
)
def submit_public_contact(
    payload: PublicContactPayload,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    notifier: AccountNotifier = Depends(get_account_notifier),
) -> dict[str, Any]:
    clean_email = payload.email.strip().lower()
    if not _EMAIL_RE.match(clean_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adresse courriel invalide.",
        )

    now = datetime.now(timezone.utc)
    clean_name = payload.name.strip()
    clean_company = (payload.company or "").strip() or "Non renseignée"
    clean_phone = (payload.phone or "").strip() or "Non renseigné"
    clean_need = (payload.need or "").strip() or "Question générale"
    clean_msg = payload.message.strip()
    clean_locale = (payload.locale or request.headers.get("accept-language") or "fr").split(",")[0].strip()[:10] or "fr"
    period_label = (
        "Annuelle" if payload.billingPeriod == "year"
        else ("Mensuelle" if payload.billingPeriod == "month" else "Non spécifiée")
    )

    digest = sha256(f"{clean_email}:{clean_msg[:200]}:{now.strftime('%Y-%m-%dT%H')}".encode("utf-8")).hexdigest()[:24]
    ref_id = f"CNT-{digest[:8].upper()}"

    result = dispatch_admin_commercial_notification(
        db,
        settings,
        notifier,
        event_type="contact_inquiry_received",
        event_key=f"contact:{digest}",
        category="support",
        priority="action_required",
        title=f"Question / demande de contact — {clean_name}",
        summary=f"{clean_name} ({clean_company}) a envoyé une demande via le formulaire public AVENQO.",
        company_id=None,
        company_name=clean_company if clean_company != "Non renseignée" else None,
        details=(
            ("Référence", ref_id),
            ("Nom", clean_name),
            ("Courriel", clean_email),
            ("Téléphone", clean_phone),
            ("Besoin", clean_need),
            ("Période souhaitée", period_label),
            ("Message", clean_msg[:1500]),
        ),
        callout_title="Suivi recommandé",
        callout_body=f"Vous pouvez répondre directement à {clean_email} depuis info@avenqo.ca.",
        callout_tone="info",
        safe_metadata={
            "reference": ref_id,
            "status": "open",
            "contact_name": clean_name[:120],
            "contact_email_masked": mask_email(clean_email),
            "need": clean_need[:120],
            "billing_period": payload.billingPeriod or "",
        },
        commit=True,
    )

    # Best-effort localized confirmation email to the prospect (never blocks admin notification).
    try:
        origin = settings.public_frontend_origin()
        subj, txt, html = build_support_confirmation_email(
            locale=clean_locale,
            first_name=clean_name.split()[0] if clean_name else clean_name,
            company_name=clean_company if clean_company != "Non renseignée" else "AVENQO",
            ticket_subject=clean_need,
            message_summary=f"Référence : {ref_id}. Notre équipe vous répondra prochainement.",
            portal_url=origin,
            origin=origin,
            environment=settings.environment,
        )
        notifier.send_transactional(clean_email, subj, txt, html)  # type: ignore[call-arg]
    except Exception:
        logger.warning("Public contact confirmation email failed ref=%s", ref_id, exc_info=False)

    return {
        "success": True,
        "reference_id": ref_id,
        "delivery_status": result.get("delivery_status", "recorded"),
    }
