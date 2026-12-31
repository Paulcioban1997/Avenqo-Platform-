"""Centralized Super Admin Commercial Notification Service.

Persists every commercial, contractual, trial, billing, quote, support, deletion,
and email-delivery failure event in ``platform_notifications`` (FORCE RLS),
prevents duplicate alerts via unique ``event_key``, dispatches branded emails
(official AVENQO logo + PMC SOLUTIONS AI INC. graphic signature from
``info@avenqo.ca``) to ``paulmircea15@gmail.com`` and ``info@avenqo.ca``, and
tracks Resend ``provider_message_id`` and delivery status via narrow RPC.

Zero passwords, OTP codes, or card numbers are ever stored or sent.
"""

from __future__ import annotations

from hashlib import sha256
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import insert, text as sa_text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings
from backend.app.models.platform_notification import PlatformNotification
from backend.app.services.account_notifications import EmailAttachment, mask_email
from backend.app.services.email_branding import build_admin_commercial_alert_email

logger = logging.getLogger(__name__)

FOUNDER_FALLBACK_EMAIL = "paulmircea15@gmail.com"
INFO_COPY_EMAIL = "info@avenqo.ca"

_PRIORITY_LABELS: dict[str, str] = {
    "info": "Information",
    "commercial": "Commerciale",
    "opportunity": "Opportunité commerciale",
    "action_required": "À traiter",
    "followup": "Suivi commercial",
    "urgent": "Urgente",
}

_FORBIDDEN_META_KEYS = frozenset({
    "password", "password_hash", "otp", "code", "challenge_code", "token",
    "secret", "api_key", "card_number", "cvv", "cvc", "iban", "pan",
})


def _sanitize_metadata(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    clean: dict[str, Any] = {}
    for k, v in raw.items():
        if str(k).strip().lower() in _FORBIDDEN_META_KEYS:
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            clean[str(k)] = v
        elif isinstance(v, datetime):
            clean[str(k)] = v.isoformat()
        elif isinstance(v, UUID):
            clean[str(k)] = str(v)
        else:
            clean[str(k)] = str(v)[:240]
    return clean


def resolve_environment_mode(settings: Settings, livemode: bool | None = None) -> str:
    if isinstance(livemode, bool):
        return "live" if livemode else "test"
    env = (getattr(settings, "environment", "") or "").strip().lower()
    if env in {"production", "prod"}:
        return "live"
    return "test"


def resolve_admin_recipients(settings: Settings) -> list[str]:
    """Return deduplicated admin recipients (founder + info@avenqo.ca copy)."""
    candidates: list[str] = []
    for attr in ("platform_admin_email", "avenqo_owner_notification_email"):
        raw = getattr(settings, attr, None)
        if raw:
            candidates.extend(part.strip().lower() for part in str(raw).split(",") if part.strip())
    if not candidates:
        candidates.append(FOUNDER_FALLBACK_EMAIL)
    candidates.append(INFO_COPY_EMAIL)
    deduped = list(dict.fromkeys(e for e in candidates if "@" in e))

    env = (getattr(settings, "environment", "") or "").strip().lower()
    if env in {"sandbox", "staging"}:
        allow_ext = bool(getattr(settings, "sandbox_allow_external_email", False))
        approved_fn = getattr(settings, "is_sandbox_email_recipient_approved", None)
        if not allow_ext and callable(approved_fn):
            deduped = [e for e in deduped if approved_fn(e)]
    return deduped


def _insert_notification_row(
    session: Session,
    *,
    event_key: str,
    event_type: str,
    company_id: UUID | None,
    category: str,
    priority: str,
    environment_mode: str,
    safe_metadata: dict[str, Any],
) -> bool:
    """Insert once per event_key. Returns True if newly inserted, False if duplicate."""
    values = {
        "id": uuid4(),
        "event_key": event_key[:255],
        "event_type": event_type[:80],
        "company_id": company_id,
        "category": category[:40],
        "priority": priority[:24],
        "environment_mode": environment_mode[:12],
        "email_delivery_status": "pending",
        "email_delivery_attempts": 0,
        "safe_metadata": safe_metadata,
    }
    dialect = getattr(getattr(session.get_bind(), "dialect", None), "name", "")
    if dialect == "postgresql":
        # Check existence via conflict-free insert with rowcount (works with INSERT-only RLS).
        res = session.execute(pg_insert(PlatformNotification).values(**values).on_conflict_do_nothing())
        return int(getattr(res, "rowcount", 0) or 0) == 1
    if dialect == "sqlite":
        res = session.execute(sqlite_insert(PlatformNotification).values(**values).on_conflict_do_nothing())
        return int(getattr(res, "rowcount", 0) or 0) == 1
    try:
        with session.begin_nested():
            session.execute(insert(PlatformNotification).values(**values))
        return True
    except IntegrityError:
        return False


def record_email_delivery_status(
    session: Session,
    *,
    event_key: str,
    status: str,
    provider_message_id: str | None = None,
    attempts: int = 1,
    last_error: str | None = None,
) -> None:
    """Update delivery status via narrow SECURITY DEFINER RPC on PG or direct UPDATE on SQLite."""
    dialect = getattr(getattr(session.get_bind(), "dialect", None), "name", "")
    clean_status = (status or "pending")[:32]
    clean_err = (last_error or None)
    if clean_err:
        clean_err = clean_err[:240]
    try:
        if dialect == "postgresql":
            session.execute(
                sa_text(
                    "SELECT public.avenqo_platform_record_email_delivery("
                    ":event_key, :status, :provider_message_id, :attempts, :last_error)"
                ),
                {
                    "event_key": event_key[:255],
                    "status": clean_status,
                    "provider_message_id": (provider_message_id or "")[:128] or None,
                    "attempts": max(0, int(attempts)),
                    "last_error": clean_err,
                },
            )
        else:
            vals: dict[str, Any] = {
                "email_delivery_status": clean_status,
                "email_delivery_attempts": max(0, int(attempts)),
                "email_last_error": clean_err,
            }
            if provider_message_id:
                vals["email_provider_message_id"] = provider_message_id[:128]
            if clean_status in {"sent", "email_accepted", "delivered", "sandbox_internal_capture"}:
                vals["email_sent_at"] = datetime.now(timezone.utc)
            session.execute(
                update(PlatformNotification)
                .where(PlatformNotification.event_key == event_key[:255])
                .values(**vals)
            )
    except Exception:
        logger.warning("Failed to record admin email delivery status for key=%s", event_key[:64], exc_info=False)


def update_delivery_status_by_provider_id(
    session: Session,
    *,
    provider_message_id: str,
    status: str,
    last_error: str | None = None,
) -> dict[str, Any]:
    """Update notification delivery status when Resend webhook reports delivered/bounced/complained."""
    if not provider_message_id:
        return {"updated": False}
    dialect = getattr(getattr(session.get_bind(), "dialect", None), "name", "")
    clean_err = last_error[:240] if last_error else None
    if dialect == "postgresql":
        row = session.execute(
            sa_text(
                "SELECT public.avenqo_platform_update_delivery_by_provider_id("
                ":provider_message_id, :status, :last_error)"
            ),
            {
                "provider_message_id": provider_message_id[:128],
                "status": status[:32],
                "last_error": clean_err,
            },
        ).scalar()
        return dict(row) if isinstance(row, dict) else {"updated": False}
    notif = session.query(PlatformNotification).filter(
        PlatformNotification.email_provider_message_id == provider_message_id[:128]
    ).first()
    if notif is None:
        return {"updated": False}
    notif.email_delivery_status = status[:32]
    if clean_err:
        notif.email_last_error = clean_err
    session.flush()
    return {
        "updated": True,
        "id": str(notif.id),
        "event_type": notif.event_type,
        "company_id": str(notif.company_id) if notif.company_id else None,
    }


def commercial_event_key(event_type: str, company_id: UUID, reference: str) -> str:
    """Canonical event_key shared with commercial_event_service.record_commercial_event."""
    return f"commercial:{event_type}:{company_id}:{sha256(str(reference).encode()).hexdigest()}"


def dispatch_admin_commercial_notification(
    session: Session,
    settings: Settings,
    notifier: object | None,
    *,
    event_type: str,
    event_key: str,
    category: str,
    priority: str,
    title: str,
    summary: str,
    company_id: UUID | None = None,
    company_name: str | None = None,
    details: Sequence[tuple[str, str]] = (),
    callout_title: str | None = None,
    callout_body: str | None = None,
    callout_tone: str = "info",
    environment_mode: str | None = None,
    livemode: bool | None = None,
    safe_metadata: dict[str, Any] | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    prebuilt_email: tuple[str, str, str] | None = None,
    attachments: Sequence[EmailAttachment] | None = None,
    commit: bool = False,
    reuse_existing_row: bool = False,
) -> dict[str, Any]:
    """Persist once and send branded corporate alert to founder + info@avenqo.ca."""
    env_mode = environment_mode or resolve_environment_mode(settings, livemode=livemode)
    meta = _sanitize_metadata(safe_metadata)
    meta.setdefault("title", title[:160])
    meta.setdefault("summary", summary[:280])
    if company_name:
        meta.setdefault("company_name", company_name[:160])
    if isinstance(livemode, bool):
        meta["livemode"] = livemode

    if reuse_existing_row:
        inserted = True
    else:
        inserted = _insert_notification_row(
            session,
            event_key=event_key,
            event_type=event_type,
            company_id=company_id,
            category=category,
            priority=priority,
            environment_mode=env_mode,
            safe_metadata=meta,
        )
        if not inserted:
            return {"inserted": False, "already_dispatched": True, "delivery_status": "duplicate_skipped"}

    if (
        notifier is None
        or type(notifier).__name__ == "LoggingAccountNotifier"
        or not callable(getattr(notifier, "send_transactional", None))
    ):
        record_email_delivery_status(session, event_key=event_key, status="skipped_not_configured", attempts=0)
        if commit:
            session.commit()
        return {"inserted": inserted, "already_dispatched": False, "delivery_status": "skipped_not_configured"}

    recipients = resolve_admin_recipients(settings)
    if not recipients:
        record_email_delivery_status(session, event_key=event_key, status="skipped_no_recipient", attempts=0)
        if commit:
            session.commit()
        return {"inserted": True, "already_dispatched": False, "delivery_status": "skipped_no_recipient"}

    origin = settings.public_frontend_origin()
    resolved_cta_url = cta_url or (f"{origin}/admin?company={company_id}" if company_id else f"{origin}/admin?tab=notifications")
    resolved_cta_label = cta_label or ("Ouvrir le dossier dans le Super Admin" if company_id else "Ouvrir le centre de notifications")

    if prebuilt_email is not None:
        subject, text_body, html_body = prebuilt_email
    else:
        detail_rows: list[tuple[str, str]] = []
        if company_name:
            detail_rows.append(("Entreprise", company_name))
        detail_rows.extend(details)
        detail_rows.append(("Environnement", "LIVE" if env_mode == "live" else "TEST"))
        subject, text_body, html_body = build_admin_commercial_alert_email(
            subject=f"AVENQO — {title}" + (f" ({company_name})" if company_name and company_name not in title else ""),
            eyebrow=_PRIORITY_LABELS.get(priority, "Notification"),
            heading=title,
            summary=summary,
            priority_label=_PRIORITY_LABELS.get(priority, "Information"),
            environment_mode=env_mode,
            details=detail_rows,
            callout_title=callout_title,
            callout_body=callout_body,
            callout_tone=callout_tone,
            cta_label=resolved_cta_label,
            cta_url=resolved_cta_url,
            origin=origin,
            environment=settings.environment,
        )

    sent_ids: list[str] = []
    errors: list[str] = []
    attempts = 0
    for recipient in recipients:
        attempts += 1
        try:
            if attachments:
                try:
                    notifier.send_transactional(recipient, subject, text_body, html_body, attachments=attachments)  # type: ignore[attr-defined]
                except TypeError:
                    notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
            else:
                try:
                    notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
                except TypeError:
                    notifier.send_transactional(recipient, subject, text_body)  # type: ignore[attr-defined]
            transport = getattr(notifier, "_transport", None)
            msg_id = str(getattr(transport, "last_provider_message_id", "") or "").strip()
            if msg_id:
                sent_ids.append(msg_id)
            logger.info(
                "Admin notification sent event=%s recipient=%s msg_id=%s",
                event_type,
                mask_email(recipient),
                msg_id or "n/a",
            )
        except Exception as exc:
            errors.append(f"{mask_email(recipient)}:{type(exc).__name__}")
            logger.warning("Admin notification failed event=%s recipient=%s err=%s", event_type, mask_email(recipient), type(exc).__name__)

    if errors and not sent_ids and len(errors) >= len(recipients):
        status = "failed"
    elif type(notifier).__name__ == "SandboxCaptureAccountNotifier":
        status = "sandbox_internal_capture"
    else:
        status = "email_accepted" if not errors else "partial_failure"

    record_email_delivery_status(
        session,
        event_key=event_key,
        status=status,
        provider_message_id=sent_ids[0] if sent_ids else None,
        attempts=attempts,
        last_error="; ".join(errors) if errors else None,
    )
    if commit:
        session.commit()
    return {
        "inserted": True,
        "already_dispatched": False,
        "delivery_status": status,
        "provider_message_ids": sent_ids,
        "recipients_count": len(recipients),
        "errors": errors,
    }
