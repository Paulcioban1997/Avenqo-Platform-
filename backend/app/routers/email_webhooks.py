"""Signed Resend transactional email delivery / bounce / complaint webhook."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from backend.app.config.settings import get_settings
from backend.app.services.account_notifications import mask_email

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["email-webhooks"])

_ALLOWED_EVENT_TYPES = frozenset({
    "email.sent",
    "email.delivered",
    "email.delivery_delayed",
    "email.bounced",
    "email.complained",
})
_SVIX_TOLERANCE_SECONDS = 300


def verify_svix_signature(
    *,
    payload: bytes,
    secret: str,
    svix_id: str | None,
    svix_timestamp: str | None,
    svix_signature: str | None,
    now_ts: int | None = None,
) -> bool:
    """Verify Svix HMAC-SHA256 webhook signature used by Resend."""
    if not secret or not svix_id or not svix_timestamp or not svix_signature:
        return False
    try:
        ts = int(svix_timestamp)
    except (TypeError, ValueError):
        return False
    current = int(time.time()) if now_ts is None else int(now_ts)
    if abs(current - ts) > _SVIX_TOLERANCE_SECONDS:
        return False
    raw_secret = secret.strip()
    if raw_secret.startswith("whsec_"):
        raw_secret = raw_secret[len("whsec_"):]
    try:
        key = base64.b64decode(raw_secret)
    except Exception:
        return False
    signed_content = f"{svix_id}.{svix_timestamp}.".encode("utf-8") + payload
    expected = base64.b64encode(hmac.new(key, signed_content, hashlib.sha256).digest()).decode("ascii")
    for part in svix_signature.split(" "):
        version, _, sig = part.strip().partition(",")
        if version == "v1" and sig and hmac.compare_digest(expected, sig):
            return True
    return False


@router.post("/resend")
async def resend_webhook(request: Request) -> dict[str, Any]:
    settings = get_settings()
    secret = (getattr(settings, "resend_webhook_secret", None) or "").strip()
    raw_body = await request.body()
    if not secret:
        if settings.environment.strip().lower() in {"production", "prod"}:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Resend webhook secret not configured",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook signature verification required",
        )
    if not verify_svix_signature(
        payload=raw_body,
        secret=secret,
        svix_id=request.headers.get("svix-id"),
        svix_timestamp=request.headers.get("svix-timestamp"),
        svix_signature=request.headers.get("svix-signature"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload") from None
    if not isinstance(event, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload")
    event_type = str(event.get("type") or "").strip()
    if event_type not in _ALLOWED_EVENT_TYPES:
        return {"received": True, "ignored": True, "event_type": event_type}
    data_value = event.get("data")
    data = data_value if isinstance(data_value, dict) else {}
    recipients_value = data.get("to")
    recipients = recipients_value if isinstance(recipients_value, list) else []
    masked_recipients = [mask_email(str(r)) for r in recipients[:5]]
    email_id = str(data.get("email_id") or "")
    bounce_value = data.get("bounce")
    bounce = bounce_value if isinstance(bounce_value, dict) else {}
    bounce_type = str(bounce.get("type") or "")
    logger.info(
        "Resend webhook event=%s email_id=%s recipients=%s bounce_type=%s",
        event_type,
        email_id,
        ",".join(masked_recipients),
        bounce_type,
    )
    return {
        "received": True,
        "event_type": event_type,
        "email_id": email_id,
        "recipients_count": len(masked_recipients),
    }
