"""Unit tests for Universal AVENQO Branded Email Automation (PR #345)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from backend.app.routers.email_webhooks import verify_svix_signature
from backend.app.services import email_branding as eb
from backend.app.services.account_notifications import (
    ResendHTTPSEmailTransport,
    deliver_subscription_cancelled_email,
)


def _assert_branded(subject: str, text_body: str, html_body: str, expected_logo_fragment: str = "avenqo-logo.png") -> None:
    assert subject.strip()
    assert "info@avenqo.ca" in text_body
    assert "PMC Solutions AI Inc." in text_body
    assert expected_logo_fragment in html_body
    assert "info@avenqo.ca" in html_body
    assert "PMC Solutions AI Inc." in html_body
    assert "<table role='presentation'" in html_body


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_all_10_branded_email_builders(locale: str) -> None:
    origin = "https://sandbox.avenqo.ca"
    samples = [
        eb.build_email_verification_email(locale=locale, link=f"{origin}/verify-email?token=abc", first_name="Paul", company_name="Transport Nord", origin=origin, environment="sandbox"),
        eb.build_password_reset_email(locale=locale, link=f"{origin}/reset-password?token=abc", origin=origin, environment="sandbox"),
        eb.build_signature_otp_email(locale=locale, code="12345678", contract_label="NDA", company_name="Transport Nord", origin=origin, environment="sandbox"),
        eb.build_signed_contract_customer_email(
            locale=locale,
            signer_name="Paul",
            company_name="Transport Nord",
            contract_title="NDA",
            contract_type="MUTUAL_NDA",
            version="2026-V1",
            transaction_id="TX-123",
            audit_receipt_id="rcpt-123",
            signed_at_str="2026-12-31 12:00:00 UTC",
            sha256_hash="a" * 64,
            pdf_sha256="b" * 64,
            pilot=True,
            portal_url=f"{origin}/settings/contracts",
            secure_download_url=f"{origin}/api/v1/secure-downloads/tok",
            origin=origin,
            environment="sandbox",
        ),
        eb.build_signed_contract_admin_email(
            company_id="cid-1",
            company_name="Transport Nord",
            contract_type="MUTUAL_NDA",
            version="2026-V1",
            sha256_hash="a" * 64,
            signatory_name="Paul",
            signed_at_iso="2026-12-31 12:00:00 UTC",
            admin_link=f"{origin}/admin?company=cid-1&tab=contracts",
            has_pdf_attachment=True,
            origin=origin,
            environment="sandbox",
        ),
        eb.build_employee_invitation_email(locale=locale, company_name="Transport Nord", job_title="Dispatcher", link=f"{origin}/join?token=xyz", access_code="87654321", origin=origin, environment="sandbox"),
        eb.build_trial_welcome_day1_email(
            first_name="Paul",
            company_name="Transport Nord",
            plan_label="Professional",
            sector_label="Transport",
            start_date="2026-12-31",
            end_date="2027-01-07",
            price_label="199,99 $ CAD / mois",
            workspace_url=f"{origin}/dashboard",
            locale=locale,
            origin=origin,
            environment="sandbox",
        ),
        eb.build_trial_lifecycle_branded_email(
            stage="j_minus_1",
            locale=locale,
            first_name="Paul",
            company_name="Transport Nord",
            plan_label="Professional",
            sector_label="Transport",
            start_date="2026-12-31",
            end_date="2027-01-07",
            price_label="199,99 $ CAD / mois",
            workspace_url=f"{origin}/dashboard",
            billing_url=f"{origin}/billing",
            origin=origin,
            environment="sandbox",
        ),
        eb.build_invoice_paid_email(
            locale=locale,
            company_name="Transport Nord",
            invoice_number="INV-001",
            plan_label="Professional",
            period="2027-01-07 – 2027-02-07",
            subtotal="199.99 CAD",
            taxes="0.00 CAD",
            total_paid="199.99 CAD",
            status_label="paid",
            hosted_url="https://stripe.example/inv",
            pdf_url="https://stripe.example/inv.pdf",
            is_renewal=True,
            origin=origin,
            environment="sandbox",
        ),
        eb.build_subscription_cancelled_email(
            locale=locale,
            first_name="Paul",
            company_name="Transport Nord",
            plan_label="Professional",
            effective_date="2027-02-07",
            billing_url=f"{origin}/billing",
            origin=origin,
            environment="sandbox",
        ),
    ]
    for subj, txt, html in samples:
        _assert_branded(subj, txt, html)
        assert "[SANDBOX]" not in subj
        assert "[SANDBOX]" not in txt
        assert "[SANDBOX]" not in html


def test_resend_transport_retries_transient_503_and_captures_provider_id(monkeypatch) -> None:
    calls: list[dict] = []

    class _FakeResp:
        status = 200

        def read(self) -> bytes:
            return json.dumps({"id": "msg_abc123"}).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=10):
        calls.append(json.loads(req.data.decode("utf-8")))
        if len(calls) == 1:
            raise HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b'{"message":"temporary"}'))
        return _FakeResp()

    monkeypatch.setattr("backend.app.services.account_notifications.urlopen", _fake_urlopen)
    monkeypatch.setattr("backend.app.services.account_notifications.time.sleep", lambda _s: None)

    settings = SimpleNamespace(
        email_api_key="re_test_key_placeholder",
        email_from_email="info@avenqo.ca",
        email_from_name="AVENQO",
        is_external_email_allowed=True,
    )
    transport = ResendHTTPSEmailTransport(settings)  # type: ignore[arg-type]
    transport.send("client@example.com", "Test", "Hello", "<p>Hello</p>")
    assert len(calls) == 2
    assert calls[1]["reply_to"] == "info@avenqo.ca"
    assert "X-Entity-Ref-ID" in calls[1]["headers"]
    assert transport.last_provider_message_id == "msg_abc123"


def test_resend_transport_does_not_retry_permanent_400(monkeypatch) -> None:
    attempts = 0

    def _fake_urlopen(req, timeout=10):
        nonlocal attempts
        attempts += 1
        raise HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"name":"validation_error"}'))

    monkeypatch.setattr("backend.app.services.account_notifications.urlopen", _fake_urlopen)
    monkeypatch.setattr("backend.app.services.account_notifications.time.sleep", lambda _s: None)

    settings = SimpleNamespace(
        email_api_key="re_test_key_placeholder",
        email_from_email="info@avenqo.ca",
        email_from_name="AVENQO",
        is_external_email_allowed=True,
    )
    transport = ResendHTTPSEmailTransport(settings)  # type: ignore[arg-type]
    with pytest.raises(HTTPError):
        transport.send("bad@example.com", "Test", "Hello", "<p>Hello</p>")
    assert attempts == 1


def test_svix_webhook_signature_verification() -> None:
    raw_key = b"0123456789abcdef0123456789abcdef"
    secret = "whsec_" + base64.b64encode(raw_key).decode("ascii")
    payload = b'{"type":"email.bounced","data":{"email_id":"em_1","to":["u@example.com"]}}'
    msg_id = "msg_1"
    ts = "1700000000"
    signed = f"{msg_id}.{ts}.".encode("utf-8") + payload
    sig = base64.b64encode(hmac.new(raw_key, signed, hashlib.sha256).digest()).decode("ascii")

    assert verify_svix_signature(
        payload=payload,
        secret=secret,
        svix_id=msg_id,
        svix_timestamp=ts,
        svix_signature=f"v1,{sig}",
        now_ts=1700000010,
    ) is True
    assert verify_svix_signature(
        payload=payload,
        secret=secret,
        svix_id=msg_id,
        svix_timestamp=ts,
        svix_signature="v1,invalid",
        now_ts=1700000010,
    ) is False


def test_deliver_subscription_cancelled_email() -> None:
    sent: list[tuple[str, str]] = []

    class _FakeNotifier:
        email_delivery_configured = True
        delivers_to_mailbox = True

        def send_transactional(self, recipient: str, subject: str, body: str, html_body: str | None = None) -> None:
            sent.append((recipient, subject))

    settings = SimpleNamespace(
        environment="sandbox",
        sandbox_allow_external_email=True,
        is_sandbox_email_recipient_approved=lambda _r: False,
        public_frontend_origin=lambda: "https://sandbox.avenqo.ca",
    )
    res = deliver_subscription_cancelled_email(
        notifier=_FakeNotifier(),
        settings=settings,  # type: ignore[arg-type]
        recipient="owner@transport.example",
        first_name="Luc",
        company_name="Transport Nord",
        plan_label="Professional",
        effective_date="2027-02-07",
        recipient_verified=True,
        locale="fr",
    )
    assert res == "email_accepted"
    assert sent[0][0] == "owner@transport.example"
    assert "annulation" in sent[0][1].lower()


def test_no_hardcoded_sandbox_gmail_aliases_in_email_branding() -> None:
    src = Path(eb.__file__).read_text(encoding="utf-8")
    assert "avenqo-bistro" not in src
    assert "avenqo-employe" not in src
    assert "paulmircea15" not in src


def test_bimi_svg_tiny_ps_exists_and_is_valid() -> None:
    svg_path = Path(__file__).resolve().parents[2] / "web" / "public" / "brand" / "avenqo-bimi.svg"
    assert svg_path.exists()
    content = svg_path.read_text(encoding="utf-8")
    assert 'baseProfile="tiny-ps"' in content
    assert "<title>AVENQO</title>" in content
    assert "<script" not in content.lower()
