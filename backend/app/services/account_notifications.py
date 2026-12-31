import base64
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import re
import threading
import time
from uuid import UUID, uuid4
"""Frontière d'envoi des emails liés au compte."""

from email.message import EmailMessage
from email.utils import formataddr
import json
import logging
import smtplib
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path

from backend.app.config.settings import Settings
from backend.app.services.tenant_locale_service import catalog_code_or_none, get_company_locale

logger = logging.getLogger(__name__)

SIGNATURE_OTP_SUBJECT = "Code de signature Avenqo"
_SIGNATURE_OTP_BODY_RE = re.compile(
    r"code de confirmation de signature|signature confirmation code|Code de signature",
    re.IGNORECASE,
)


def mask_email(email: str) -> str:
    """Mask a mailbox for UI/status only. Never reverse to recover the address."""
    value = (email or "").strip()
    local, sep, domain = value.partition("@")
    if not sep or not domain:
        return "***"
    keep = min(2, len(local))
    return f"{local[:keep]}***@{domain}"


def _company_locale(company: object) -> str:
    """Use the explicit tenant profile, then the legacy setting if absent.

    Profile updates synchronize Company.preferred_language. A stale legacy
    value must not make invoices disagree with Voice, CRM and Central AI.
    """
    company_id = getattr(company, "id", None)
    try:
        from sqlalchemy.orm import object_session

        db = object_session(company)
    except Exception:
        db = None
    if db is not None and company_id is not None:
        resolved = get_company_locale(db, company_id)
        if resolved:
            return resolved
    profile = getattr(company, "locale_profile", None)
    if profile is not None and getattr(profile, "primary_locale", None):
        return str(profile.primary_locale)
    return catalog_code_or_none(getattr(company, "preferred_language", None)) or "fr"


_SMTP_CONNECTION_TIMEOUT_SECONDS = 10
_HTTPS_CONNECTION_TIMEOUT_SECONDS = 10
_RESEND_EMAIL_API_URL = "https://api.resend.com/emails"


@dataclass(frozen=True, slots=True)
class EmailAttachment:
    filename: str
    content: bytes
    content_type: str = "application/pdf"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


class AccountNotifier(Protocol):
    email_delivery_configured: bool

    def send_email_verification(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
        company_name: str = "",
    ) -> None: ...
    def send_password_reset(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
    ) -> None: ...

    def send_new_company(self, company: Any, user: Any, request: Any) -> None: ...
    def send_invoice_paid(self, recipient: str, company: Any, invoice: Any) -> None: ...
    def send_transactional(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None: ...


class EmailTransport(Protocol):
    def send(
        self,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None: ...


class LoggingAccountNotifier:
    """Adaptateur local lorsque la livraison d'email n'est pas configurée."""

    email_delivery_configured = False
    delivers_to_mailbox = False

    def send_email_verification(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
        company_name: str = "",
    ) -> None:
        logger.info("Email de vérification demandé")

    def send_password_reset(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
    ) -> None:
        logger.info("Réinitialisation de mot de passe demandée")

    def send_new_company(self, company: Any, user: Any, request: Any) -> None:
        logger.info("Nouvelle entreprise Avenqo enregistrée")

    def send_invoice_paid(self, recipient: str, company: Any, invoice: Any) -> None:
        logger.info("Notification de facture Avenqo demandée invoice_id=%s", getattr(invoice, "id", None))

    def send_transactional(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        logger.info(
            "Notification transactionnelle demandée subject=%s attachments=%d",
            subject,
            len(attachments or ()),
        )


class AccountNotificationService:
    """Construit les notifications de compte indépendamment du transport."""

    email_delivery_configured = True
    delivers_to_mailbox = True

    def __init__(self, settings: Settings, transport: EmailTransport) -> None:
        self._settings = settings
        self._transport = transport

    def send_email_verification(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
        company_name: str = "",
    ) -> None:
        from backend.app.services.email_branding import build_email_verification_email

        link = self._account_link("/verify-email", token)
        subject, text_body, html_body = build_email_verification_email(
            locale=locale,
            link=link,
            first_name=first_name,
            company_name=company_name,
            origin=self._settings.public_frontend_origin(),
            environment=self._settings.environment,
        )
        self._send(email, subject, text_body, html_body)

    def send_password_reset(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
    ) -> None:
        from backend.app.services.email_branding import build_password_reset_email

        link = self._account_link("/reset-password", token)
        subject, text_body, html_body = build_password_reset_email(
            locale=locale,
            link=link,
            first_name=first_name,
            origin=self._settings.public_frontend_origin(),
            environment=self._settings.environment,
        )
        self._send(email, subject, text_body, html_body)

    def send_new_company(self, company: Any, user: Any, request: Any) -> None:
        # Configured owner mailbox(es), plus the approved AVENQO support mailbox.
        configured = self._settings.avenqo_owner_notification_email
        if not configured:
            return
        recipients = dict.fromkeys(
            value.strip().lower()
            for value in (*configured.split(","), "info@avenqo.ca")
            if value.strip()
        )
        environment = self._settings.environment.strip().lower()
        prefix = "" if environment in {"production", "prod"} else "[TEST] "
        body = "\n".join(
            (
                f"{prefix}New company registered on Avenqo.",
                f"Company: {company.name}",
                f"Selected plan: {company.subscription_plan}",
                f"Account representative: {user.first_name} {user.last_name}",
                f"Registration time: {company.created_at.isoformat()}",
                f"Company ID: {company.id}",
                "Status: registered (not a paid subscription)",
            )
        )
        # Do not disclose tenant business goals, tools, email or billing details.
        # Respect the existing Sandbox external-delivery allowlist independently.
        failed = False
        for recipient in recipients:
            if not self._settings.is_sandbox_email_recipient_approved(recipient):
                continue
            try:
                self._send(recipient, f"{prefix}New Avenqo Company — {company.name} — {company.subscription_plan}", body)
            except Exception:
                failed = True
        if failed:
            raise RuntimeError("One or more commercial registration messages failed to send")

    def send_invoice_paid(self, recipient: str, company: Any, invoice: Any, *, is_renewal: bool = False) -> None:
        from backend.app.services.email_branding import render_avenqo_email

        locale = _company_locale(company)
        labels = self._invoice_labels(locale)
        amount = lambda value: f"{int(value) / 100:.2f} {invoice.currency.upper()}"
        period = "—"
        if invoice.period_start and invoice.period_end:
            period = f"{invoice.period_start.date().isoformat()} – {invoice.period_end.date().isoformat()}"
        inv_num = invoice.number or invoice.stripe_invoice_id
        env_prefix = ""
        base_subject = labels["subject"].replace("{number}", inv_num)
        subject = f"{env_prefix}{base_subject}"
        if is_renewal and locale.startswith("fr") and "renouvellement" not in subject.lower():
            subject = f"{env_prefix}AVENQO — Facture de renouvellement {inv_num}"
        elif is_renewal and locale.startswith("en") and "renewal" not in subject.lower():
            subject = f"{env_prefix}AVENQO — Renewal invoice {inv_num}"
        details = (
            (labels["invoiceNumber"], inv_num),
            (labels["plan"], str(invoice.plan_code or "—")),
            (labels["billingPeriod"], period),
            (labels["subtotal"], amount(invoice.subtotal)),
            (labels["taxes"], amount(invoice.tax_total)),
            (labels["totalPaid"], amount(invoice.amount_paid)),
            (labels["status"], str(invoice.status)),
        )
        sec_note = f"{labels['downloadPdf']}: {invoice.invoice_pdf}" if invoice.invoice_pdf else None
        _subj, text_body, html_body = render_avenqo_email(
            subject=subject,
            eyebrow=("Renouvellement" if (is_renewal and not locale.startswith("en")) else ("Renewal" if is_renewal else labels["status"])),
            heading=labels["greeting"].replace("{company}", company.name),
            badge_text=str(invoice.status),
            paragraphs=(labels["greeting"].replace("{company}", company.name),),
            details=details,
            cta_label=(labels["viewInvoice"] if invoice.hosted_invoice_url else None),
            cta_url=(invoice.hosted_invoice_url or None),
            secondary_note=sec_note,
            locale=locale,
            origin=self._settings.public_frontend_origin(),
            environment=self._settings.environment,
        )
        self._send(recipient, subject, text_body, html_body)

    def send_transactional(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        self._send(recipient, subject, body, html_body, attachments=attachments)

    @staticmethod
    def _invoice_labels(locale: str) -> dict[str, str]:
        catalog_dir = Path(__file__).resolve().parents[3] / "frontend" / "assets" / "i18n"
        fallback = json.loads((catalog_dir / "en.json").read_text(encoding="utf-8"))["invoiceEmail"]
        catalog_path = catalog_dir / f"{locale}.json"
        if not catalog_path.exists():
            return fallback
        return {**fallback, **json.loads(catalog_path.read_text(encoding="utf-8")).get("invoiceEmail", {})}

    def _account_link(self, path: str, token: str) -> str:
        params = {"token": token}
        environment = self._settings.environment.strip().lower()
        if environment == "sandbox":
            params["env"] = "sandbox"
        base_url = self._settings.public_frontend_origin()
        return f"{base_url}{path}?{urlencode(params)}"

    def _send(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        *,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        if not html_body:
            from backend.app.services.email_branding import render_avenqo_email

            paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()] or [body]
            _subj, _txt, html_body = render_avenqo_email(
                subject=subject,
                eyebrow="AVENQO",
                heading=subject,
                paragraphs=paragraphs,
                locale="fr",
                origin=self._settings.public_frontend_origin(),
                environment=self._settings.environment,
            )
        try:
            self._transport.send(recipient, subject, body, html_body, attachments=attachments)
        except TypeError:
            self._transport.send(recipient, subject, body, html_body)


class SMTPEmailTransport:
    """Transport SMTP historique, conservé pour les environnements compatibles."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(
        self,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        if not getattr(self._settings, "is_external_email_allowed", True):
            raise RuntimeError(
                "External email dispatch blocked: live SMTP transmission is prohibited in Sandbox environment. "
                "Use EMAIL_PROVIDER=sandbox_capture for safe testing."
            )
        message = EmailMessage()
        message["From"] = self._settings.smtp_from_email
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")
        for attachment in attachments or ():
            maintype, _, subtype = (attachment.content_type or "application/octet-stream").partition("/")
            message.add_attachment(
                attachment.content,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=attachment.filename,
            )

        try:
            with smtplib.SMTP(
                self._settings.smtp_host or "localhost",
                self._settings.smtp_port,
                timeout=_SMTP_CONNECTION_TIMEOUT_SECONDS,
            ) as server:
                if self._settings.smtp_use_tls:
                    server.starttls()
                if self._settings.smtp_username and self._settings.smtp_password:
                    server.login(self._settings.smtp_username, self._settings.smtp_password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning(
                "SMTP delivery failed port=%s starttls=%s error_type=%s errno=%s",
                self._settings.smtp_port,
                self._settings.smtp_use_tls,
                type(exc).__name__,
                getattr(exc, "errno", None),
            )
            raise


class ResendHTTPSEmailTransport:
    """Transport HTTPS compatible avec l'API transactionnelle Resend."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._api_key = settings.email_api_key
        self._from_email = settings.email_from_email
        self._from_name = settings.email_from_name
        self.last_provider_message_id: str | None = None

    def send(
        self,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        if not getattr(self._settings, "is_external_email_allowed", True):
            raise RuntimeError(
                "External email dispatch blocked: live Resend transmission is prohibited in Sandbox environment. "
                "Use EMAIL_PROVIDER=sandbox_capture for safe testing."
            )
        self.last_provider_message_id = None
        reply_to = self._from_email or "info@avenqo.ca"
        body_dict: dict[str, object] = {
            "from": formataddr((self._from_name, self._from_email)),
            "reply_to": reply_to,
            "to": [recipient],
            "subject": subject,
            "text": text_body,
            "html": html_body,
            "headers": {"X-Entity-Ref-ID": str(uuid4())},
        }
        if attachments:
            body_dict["attachments"] = [
                {
                    "filename": att.filename,
                    "content": base64.b64encode(att.content).decode("ascii"),
                    "content_type": att.content_type,
                }
                for att in attachments
            ]
        payload = json.dumps(body_dict).encode("utf-8")
        retry_delays = (0.5, 1.5)
        transient_codes = {429, 500, 502, 503, 504}
        last_exc: BaseException | None = None
        for attempt in range(len(retry_delays) + 1):
            request = Request(
                _RESEND_EMAIL_API_URL,
                data=payload,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "Avenqo-Backend/1.0",
                },
                method="POST",
            )
            try:
                with urlopen(request, timeout=_HTTPS_CONNECTION_TIMEOUT_SECONDS) as response:
                    status_code = response.status
                    raw = response.read()
                    payload_response = _parse_email_api_payload(raw)
                    provider_id = payload_response.get("id")
                    if not 200 <= status_code < 300 or not provider_id:
                        raise RuntimeError("Transactional email API rejected the request")
                    self.last_provider_message_id = str(provider_id)
                    logger.info(
                        "HTTPS email accepted status=%s provider_message_id=%s recipient=%s",
                        status_code,
                        self.last_provider_message_id,
                        mask_email(recipient),
                    )
                    return
            except (HTTPError, URLError, OSError, RuntimeError) as exc:
                last_exc = exc
                http_code = getattr(exc, "code", None)
                is_transient = (
                    http_code in transient_codes
                    or isinstance(exc, (URLError, TimeoutError))
                    and not isinstance(exc, HTTPError)
                )
                error_name = _email_api_error_name(exc)
                logger.warning(
                    "HTTPS email delivery failed attempt=%d status=%s error_type=%s error_name=%s recipient=%s",
                    attempt + 1,
                    http_code,
                    type(exc).__name__,
                    error_name,
                    mask_email(recipient),
                )
                if is_transient and attempt < len(retry_delays):
                    time.sleep(retry_delays[attempt])
                    continue
                raise
        if last_exc is not None:
            raise last_exc


class SMTPAccountNotifier(AccountNotificationService):
    """Compatibilité avec la configuration SMTP historique."""

    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_delivery_configured:
            raise ValueError(
                "SMTP non configuré : définir l'hôte et les identifiants d'envoi"
            )
        super().__init__(settings, SMTPEmailTransport(settings))


def _parse_email_api_payload(raw: bytes | str | None) -> dict[str, object]:
    if not raw:
        return {}
    if isinstance(raw, bytes):
        text_body = raw.decode("utf-8", errors="replace")
    else:
        text_body = raw
    try:
        parsed = json.loads(text_body)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _email_api_error_name(exc: BaseException) -> str:
    raw = b""
    if isinstance(exc, HTTPError):
        try:
            raw = exc.read()
        except Exception:
            raw = b""
    payload = _parse_email_api_payload(raw)
    name = payload.get("name") or payload.get("message") or ""
    if name:
        return str(name)[:80]
    text_body = raw.decode("utf-8", errors="replace") if raw else ""
    if "1010" in text_body:
        return "cloudflare_1010"
    return text_body.strip()[:80]


class HTTPSAccountNotifier(AccountNotificationService):
    """Notifications de compte livrées par API HTTPS transactionnelle."""

    def __init__(self, settings: Settings) -> None:
        if not settings.https_email_delivery_configured:
            raise ValueError(
                "API email HTTPS non configurée : définir la clé et l'expéditeur"
            )
        super().__init__(settings, ResendHTTPSEmailTransport(settings))


@dataclass
class CapturedEmail:
    recipient: str
    subject: str
    text_body: str
    html_body: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    verification_code: str | None = None
    company_id: str | None = None
    attachments: tuple[EmailAttachment, ...] = ()


def missing_mailbox_settings(settings: Settings) -> list[str]:
    """Names of Sandbox mail settings that are absent. Values are never included."""
    missing: list[str] = []
    environment = settings.environment.lower()
    if environment in {"sandbox", "staging"} and not settings.sandbox_allow_external_email:
        missing.append("SANDBOX_ALLOW_EXTERNAL_EMAIL")
    if settings.email_provider == "https_api":
        if not settings.email_api_key:
            missing.append("EMAIL_API_KEY")
        if not settings.email_from_email:
            missing.append("EMAIL_FROM_EMAIL")
        return missing
    if not settings.smtp_host:
        missing.append("SMTP_HOST")
    if not settings.smtp_username:
        missing.append("SMTP_USERNAME")
    if not settings.smtp_password:
        missing.append("SMTP_PASSWORD")
    if not settings.smtp_from_email:
        missing.append("SMTP_FROM_EMAIL")
    return missing


def mailbox_delivery(notifier: object, settings: Settings) -> tuple[bool, list[str]]:
    """True only when a message can leave this process for the recipient's mailbox.

    A fake or capture transport used by tests is explicit. Sandbox capture and the
    logging adapter never count as delivery to the client.
    """
    missing = missing_mailbox_settings(settings)
    configured = bool(getattr(notifier, "email_delivery_configured", False))
    delivers = bool(getattr(notifier, "delivers_to_mailbox", False))
    if not configured or not delivers:
        return False, missing
    environment = settings.environment.lower()
    if (
        environment in {"sandbox", "staging"}
        and not settings.is_external_email_allowed
        and not getattr(notifier, "test_transport", False)
    ):
        return False, missing
    return True, []


sandbox_mail_company_id: ContextVar[str | None] = ContextVar("sandbox_mail_company_id", default=None)
sandbox_mail_session: ContextVar[object | None] = ContextVar("sandbox_mail_session", default=None)


class SandboxCaptureAccountNotifier:
    """Safe Sandbox/Test email notifier that captures all outbound emails locally.

    Guarantees:
    - Zero external network dispatch (100% prevented).
    - Captures emails deterministically for testing and test harness verification.
    - Extracts 8-digit signature confirmation codes for synthetic E2E testing.
    - Never logs or exposes raw OTP codes to external APIs or unauthenticated consumers.
    """

    email_delivery_configured = True
    delivers_to_mailbox = True
    test_transport = True

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings
        self._captured: list[CapturedEmail] = []
        self._lock = threading.Lock()

    def send_email_verification(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
        company_name: str = "",
    ) -> None:
        self._record(email, "Vérifiez votre adresse email Avenqo", f"Token: {token}", f"<p>Token: {token}</p>")

    def send_password_reset(
        self,
        email: str,
        token: str,
        *,
        locale: str = "fr",
        first_name: str = "",
    ) -> None:
        self._record(email, "Réinitialisez votre mot de passe Avenqo", f"Token: {token}", f"<p>Token: {token}</p>")

    def send_new_company(self, company: Any, user: Any, request: Any) -> None:
        self._record(getattr(user, "email", "owner@avenqo.ca"), "New Avenqo Company", f"Company: {getattr(company, 'name', '')}", "")

    def send_invoice_paid(self, recipient: str, company: Any, invoice: Any) -> None:
        self._record(recipient, "Facture payée", f"Invoice: {getattr(invoice, 'id', '')}", "")

    def send_transactional(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        self._record(recipient, subject, body, html_body or body, attachments=attachments)

    def _record(
        self,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
        company_id: str | None = None,
        attachments: Sequence[EmailAttachment] | None = None,
    ) -> None:
        code = None
        match = re.search(r"\b(\d{8})\b", text_body)
        if match:
            code = match.group(1)
        resolved_company_id = company_id or sandbox_mail_company_id.get()
        item = CapturedEmail(
            recipient=recipient,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            verification_code=code,
            company_id=resolved_company_id,
            attachments=tuple(attachments or ()),
        )
        with self._lock:
            self._captured.append(item)
        logger.info("Sandbox captured email recipient=%s subject=%s code_present=%s", recipient, subject, bool(code))
        # Signature OTPs must never appear in the shared Team mailbox.
        if subject.strip() == SIGNATURE_OTP_SUBJECT or _SIGNATURE_OTP_BODY_RE.search(text_body or ""):
            return
        session = sandbox_mail_session.get()
        company = sandbox_mail_company_id.get()
        if session is None or not company:
            return
        from backend.app.models.workspace import SandboxMailboxMessage

        session.add(  # type: ignore[attr-defined]
            SandboxMailboxMessage(
                company_id=UUID(company),
                recipient=recipient[:320],
                subject=subject[:200],
                body=text_body,
                created_at=item.timestamp,
            )
        )
        session.flush()  # type: ignore[attr-defined]

    def get_captured_emails(self, recipient: str | None = None, company_id: str | None = None) -> list[CapturedEmail]:
        with self._lock:
            emails = list(self._captured)
            if recipient is not None:
                emails = [e for e in emails if e.recipient == recipient]
            if company_id is not None:
                emails = [e for e in emails if e.company_id == company_id]
            return emails

    def get_latest_code_for(self, recipient: str, company_id: str | None = None) -> str | None:
        with self._lock:
            for e in reversed(self._captured):
                if e.recipient == recipient and (company_id is None or e.company_id == company_id) and e.verification_code:
                    return e.verification_code
        return None

    def clear(self) -> None:
        with self._lock:
            self._captured.clear()


_sandbox_capture_notifier: SandboxCaptureAccountNotifier | None = None


def get_sandbox_capture_notifier(settings: Settings | None = None) -> SandboxCaptureAccountNotifier:
    global _sandbox_capture_notifier
    if _sandbox_capture_notifier is None:
        _sandbox_capture_notifier = SandboxCaptureAccountNotifier(settings)
    return _sandbox_capture_notifier


def _is_capture_notifier(notifier: object) -> bool:
    return type(notifier).__name__ == "SandboxCaptureAccountNotifier"


def _is_real_mailbox_notifier(notifier: object) -> bool:
    if _is_capture_notifier(notifier):
        return False
    if type(notifier).__name__ == "LoggingAccountNotifier":
        return False
    return bool(getattr(notifier, "delivers_to_mailbox", False) or getattr(notifier, "email_delivery_configured", False))


def deliver_signature_otp(
    *,
    notifier: object,
    settings: Settings,
    recipient: str,
    code: str,
    signer_verified: bool = False,
    locale: str = "fr",
    contract_label: str | None = None,
    company_name: str | None = None,
) -> str:
    """Send a branded signature OTP without exposing it in API/logs/Team.

    Returns one of:
    - email_accepted: provider accepted the message for the signer's mailbox
    - sandbox_internal_capture: sandbox-only capture; no outbound email
    - failed: nothing was delivered or captured safely
    """
    from backend.app.services.email_branding import build_signature_otp_email

    recipient = (recipient or "").strip()
    if "@" not in recipient or not code or not code.isdigit() or len(code) != 8:
        return "failed"
    origin = settings.public_frontend_origin() if hasattr(settings, "public_frontend_origin") else "https://avenqo.ca"
    subject, body, html_body = build_signature_otp_email(
        locale=locale,
        code=code,
        contract_label=contract_label or "",
        company_name=company_name or "",
        origin=origin,
        environment=getattr(settings, "environment", None),
    )
    environment = settings.environment.lower()
    try:
        if environment in {"sandbox", "staging"}:
            sandbox_allowed = (
                settings.is_sandbox_email_recipient_approved(recipient)
                or (signer_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
            )
            if sandbox_allowed and _is_real_mailbox_notifier(notifier):
                try:
                    notifier.send_transactional(recipient, subject, body, html_body)  # type: ignore[attr-defined]
                except TypeError:
                    notifier.send_transactional(recipient, subject, body)  # type: ignore[attr-defined]
                logger.info(
                    "Signature OTP accepted by provider recipient=%s delivery=email_accepted",
                    mask_email(recipient),
                )
                return "email_accepted"
            if _is_capture_notifier(notifier) or getattr(notifier, "test_transport", False):
                try:
                    notifier.send_transactional(recipient, subject, body, html_body)  # type: ignore[attr-defined]
                except TypeError:
                    notifier.send_transactional(recipient, subject, body)  # type: ignore[attr-defined]
                logger.info(
                    "Signature OTP sandbox-internal capture recipient=%s delivery=sandbox_internal_capture",
                    mask_email(recipient),
                )
                return "sandbox_internal_capture"
            logger.warning(
                "Signature OTP blocked in sandbox recipient=%s approved=%s",
                mask_email(recipient),
                settings.is_sandbox_email_recipient_approved(recipient),
            )
            return "failed"
        if not _is_real_mailbox_notifier(notifier):
            return "failed"
        try:
            notifier.send_transactional(recipient, subject, body, html_body)  # type: ignore[attr-defined]
        except TypeError:
            notifier.send_transactional(recipient, subject, body)  # type: ignore[attr-defined]
        logger.info(
            "Signature OTP accepted by provider recipient=%s delivery=email_accepted",
            mask_email(recipient),
        )
        return "email_accepted"
    except Exception:
        logger.warning(
            "Signature OTP delivery failed recipient=%s",
            mask_email(recipient),
            exc_info=False,
        )
        return "failed"


def _dispatch_transactional_with_attachment(
    notifier: object,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str,
    attachment: EmailAttachment,
) -> None:
    send_fn = getattr(notifier, "send_transactional", None)
    if not callable(send_fn):
        raise RuntimeError("Notifier does not implement send_transactional")
    try:
        send_fn(recipient, subject, text_body, html_body, attachments=[attachment])
    except TypeError:
        try:
            send_fn(recipient, subject, text_body, attachments=[attachment])
        except TypeError:
            send_fn(recipient, subject, text_body)


def deliver_signed_contract_copy(
    *,
    notifier: object | None,
    settings: Settings,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str,
    attachment: EmailAttachment,
    signer_verified: bool = False,
) -> str:
    """Send a signed contract PDF copy to the verified signer.

    Returns an honest delivery status:
    - email_accepted: provider accepted the message for dispatch to the signer's mailbox
      (never falsely claimed as 'delivered' since final mailbox delivery depends on the remote MTA)
    - sandbox_internal_capture: captured in Sandbox test harness without external dispatch
    - skipped_not_configured: no outbound email adapter configured or sandbox recipient not approved
    - failed: transport error or invalid recipient/attachment
    """
    recipient = (recipient or "").strip()
    if "@" not in recipient or not attachment.content or not attachment.content.startswith(b"%PDF"):
        return "failed"
    if notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    environment = settings.environment.lower()
    try:
        if environment in {"sandbox", "staging"}:
            sandbox_allowed = (
                settings.is_sandbox_email_recipient_approved(recipient)
                or (signer_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
            )
            if sandbox_allowed and _is_real_mailbox_notifier(notifier):
                _dispatch_transactional_with_attachment(notifier, recipient, subject, text_body, html_body, attachment)
                logger.info(
                    "Signed contract PDF accepted by provider recipient=%s filename=%s delivery=email_accepted",
                    mask_email(recipient),
                    attachment.filename,
                )
                return "email_accepted"
            if _is_capture_notifier(notifier) or getattr(notifier, "test_transport", False) or not hasattr(notifier, "email_delivery_configured"):
                _dispatch_transactional_with_attachment(notifier, recipient, subject, text_body, html_body, attachment)
                logger.info(
                    "Signed contract PDF sandbox capture recipient=%s filename=%s delivery=sandbox_internal_capture",
                    mask_email(recipient),
                    attachment.filename,
                )
                return "sandbox_internal_capture"
            return "skipped_not_configured"
        if _is_real_mailbox_notifier(notifier) or not hasattr(notifier, "email_delivery_configured"):
            _dispatch_transactional_with_attachment(notifier, recipient, subject, text_body, html_body, attachment)
            logger.info(
                "Signed contract PDF accepted by provider recipient=%s filename=%s delivery=email_accepted",
                mask_email(recipient),
                attachment.filename,
            )
            return "email_accepted"
        if _is_capture_notifier(notifier):
            _dispatch_transactional_with_attachment(notifier, recipient, subject, text_body, html_body, attachment)
            return "sandbox_internal_capture"
        return "skipped_not_configured"
    except Exception:
        logger.warning(
            "Signed contract PDF delivery failed recipient=%s filename=%s",
            mask_email(recipient),
            attachment.filename,
            exc_info=False,
        )
        return "failed"


def deliver_contract_signed_admin_notice(
    *,
    notifier: object | None,
    settings: Settings,
    company_id: str,
    company_name: str,
    contract_type: str,
    version: str,
    sha256_hash: str,
    signatory_name: str,
    signed_at_iso: str,
    attachment: EmailAttachment | None = None,
    locale: str = "fr",
) -> str:
    """Notify founder/platform admin of a contract signature (PDF attached when provided + Super Admin link)."""
    from backend.app.services.email_branding import build_signed_contract_admin_email

    if notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    raw_admin = (
        getattr(settings, "platform_admin_email", None)
        or getattr(settings, "avenqo_owner_notification_email", None)
        or "paulmircea15@gmail.com"
    )
    recipient = str(raw_admin).split(",")[0].strip().lower()
    if "@" not in recipient:
        return "skipped_not_configured"
    origin = settings.public_frontend_origin()
    admin_link = f"{origin}/admin?company={company_id}&tab=contracts"
    subject, text_body, html_body = build_signed_contract_admin_email(
        company_id=company_id,
        company_name=company_name,
        contract_type=contract_type,
        version=version,
        sha256_hash=sha256_hash,
        signatory_name=signatory_name,
        signed_at_iso=signed_at_iso,
        admin_link=admin_link,
        has_pdf_attachment=attachment is not None,
        origin=origin,
        environment=settings.environment,
    )
    try:
        if attachment is not None:
            _dispatch_transactional_with_attachment(notifier, recipient, subject, text_body, html_body, attachment)
        else:
            notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
        logger.info(
            "Admin contract-signed notice accepted contract=%s recipient=%s pdf_attached=%s",
            contract_type,
            mask_email(recipient),
            attachment is not None,
        )
        return "email_accepted"
    except Exception:
        logger.warning("Admin contract-signed notice failed contract=%s", contract_type, exc_info=False)
        return "failed"


def build_trial_welcome_day1_email(
    *,
    first_name: str,
    company_name: str,
    plan_label: str,
    sector_label: str,
    start_date: str,
    end_date: str,
    price_label: str,
    workspace_url: str,
    locale: str = "fr",
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    """Return (subject, text_body, html_body) using AVENQO branded Day 1 Welcome template."""
    from backend.app.services.email_branding import build_trial_welcome_day1_email as _branded_welcome

    return _branded_welcome(
        first_name=first_name,
        company_name=company_name,
        plan_label=plan_label,
        sector_label=sector_label,
        start_date=start_date,
        end_date=end_date,
        price_label=price_label,
        workspace_url=workspace_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def deliver_trial_lifecycle_email(
    *,
    notifier: object | None,
    settings: Settings,
    recipient: str,
    stage: str,
    first_name: str,
    company_name: str,
    plan_label: str,
    sector_label: str,
    start_date: str,
    end_date: str,
    price_label: str,
    recipient_verified: bool = True,
    locale: str = "fr",
) -> str:
    """Send branded trial lifecycle emails (day1, day3, day5, j_minus_3, j_minus_1, j_0, activated, declined)."""
    from backend.app.services.email_branding import build_trial_lifecycle_branded_email

    recipient = (recipient or "").strip()
    if "@" not in recipient or notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    env = settings.environment.strip().lower()
    if env in {"sandbox", "staging"}:
        allowed = (
            settings.is_sandbox_email_recipient_approved(recipient)
            or (recipient_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
        )
        if not allowed and not _is_capture_notifier(notifier):
            return "skipped_not_configured"
    origin = settings.public_frontend_origin()
    workspace_url = f"{origin}/dashboard"
    billing_url = f"{origin}/billing"
    subject, text_body, html_body = build_trial_lifecycle_branded_email(
        stage=stage,
        locale=locale,
        first_name=first_name,
        company_name=company_name,
        plan_label=plan_label,
        sector_label=sector_label,
        start_date=start_date,
        end_date=end_date,
        price_label=price_label,
        workspace_url=workspace_url,
        billing_url=billing_url,
        origin=origin,
        environment=settings.environment,
    )
    try:
        notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
        logger.info("Trial lifecycle email accepted stage=%s recipient=%s", stage, mask_email(recipient))
        return "email_accepted"
    except Exception:
        logger.warning("Trial lifecycle email failed stage=%s recipient=%s", stage, mask_email(recipient), exc_info=False)
        return "failed"


def deliver_subscription_cancelled_email(
    *,
    notifier: object | None,
    settings: Settings,
    recipient: str,
    first_name: str,
    company_name: str,
    plan_label: str,
    effective_date: str,
    recipient_verified: bool = True,
    locale: str = "fr",
) -> str:
    """Send branded subscription cancellation confirmation email."""
    from backend.app.services.email_branding import build_subscription_cancelled_email

    recipient = (recipient or "").strip()
    if "@" not in recipient or notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    env = settings.environment.strip().lower()
    if env in {"sandbox", "staging"}:
        allowed = (
            settings.is_sandbox_email_recipient_approved(recipient)
            or (recipient_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
        )
        if not allowed and not _is_capture_notifier(notifier):
            return "skipped_not_configured"
    origin = settings.public_frontend_origin()
    billing_url = f"{origin}/billing"
    subject, text_body, html_body = build_subscription_cancelled_email(
        locale=locale,
        first_name=first_name,
        company_name=company_name,
        plan_label=plan_label,
        effective_date=effective_date,
        billing_url=billing_url,
        origin=origin,
        environment=settings.environment,
    )
    try:
        notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
        logger.info("Subscription cancelled email accepted recipient=%s", mask_email(recipient))
        return "email_accepted"
    except Exception:
        logger.warning("Subscription cancelled email failed recipient=%s", mask_email(recipient), exc_info=False)
        return "failed"


def deliver_security_alert_email(
    *,
    notifier: object | None,
    settings: Settings,
    recipient: str,
    first_name: str,
    company_name: str,
    event_summary: str,
    action_url: str | None = None,
    recipient_verified: bool = True,
    locale: str = "fr",
) -> str:
    """Send branded security alert email to any verified customer automatically."""
    from backend.app.services.email_branding import build_security_alert_email

    recipient = (recipient or "").strip()
    if "@" not in recipient or notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    env = settings.environment.strip().lower()
    if env in {"sandbox", "staging"}:
        allowed = (
            settings.is_sandbox_email_recipient_approved(recipient)
            or (recipient_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
        )
        if not allowed and not _is_capture_notifier(notifier):
            return "skipped_not_configured"
    origin = settings.public_frontend_origin()
    subject, text_body, html_body = build_security_alert_email(
        locale=locale,
        first_name=first_name,
        company_name=company_name,
        event_summary=event_summary,
        action_url=action_url or f"{origin}/settings",
        origin=origin,
        environment=settings.environment,
    )
    try:
        notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
        logger.info("Security alert email accepted recipient=%s", mask_email(recipient))
        return "email_accepted"
    except Exception:
        logger.warning("Security alert email failed recipient=%s", mask_email(recipient), exc_info=False)
        return "failed"


def deliver_support_confirmation_email(
    *,
    notifier: object | None,
    settings: Settings,
    recipient: str,
    first_name: str,
    company_name: str,
    ticket_subject: str,
    message_summary: str,
    portal_url: str | None = None,
    recipient_verified: bool = True,
    locale: str = "fr",
) -> str:
    """Send branded support confirmation email to any verified customer automatically."""
    from backend.app.services.email_branding import build_support_confirmation_email

    recipient = (recipient or "").strip()
    if "@" not in recipient or notifier is None or type(notifier).__name__ == "LoggingAccountNotifier":
        return "skipped_not_configured"
    env = settings.environment.strip().lower()
    if env in {"sandbox", "staging"}:
        allowed = (
            settings.is_sandbox_email_recipient_approved(recipient)
            or (recipient_verified and bool(getattr(settings, "sandbox_allow_external_email", False)))
        )
        if not allowed and not _is_capture_notifier(notifier):
            return "skipped_not_configured"
    origin = settings.public_frontend_origin()
    subject, text_body, html_body = build_support_confirmation_email(
        locale=locale,
        first_name=first_name,
        company_name=company_name,
        ticket_subject=ticket_subject,
        message_summary=message_summary,
        portal_url=portal_url or f"{origin}/dashboard",
        origin=origin,
        environment=settings.environment,
    )
    try:
        notifier.send_transactional(recipient, subject, text_body, html_body)  # type: ignore[attr-defined]
        logger.info("Support confirmation email accepted recipient=%s", mask_email(recipient))
        return "email_accepted"
    except Exception:
        logger.warning("Support confirmation email failed recipient=%s", mask_email(recipient), exc_info=False)
        return "failed"
