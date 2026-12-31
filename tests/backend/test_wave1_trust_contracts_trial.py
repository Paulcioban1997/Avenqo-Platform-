"""Targeted tests for Wave 1: Sandbox OTP delivery, Welcome Day 1 email, Square env alias, NDA pilot guard & no-auto-charge trial."""

from __future__ import annotations

from types import SimpleNamespace

from backend.app.config.settings import Settings
from backend.app.connectors.pos.square import SquarePosAdapter
from backend.app.services.account_notifications import (
    build_trial_welcome_day1_email,
    deliver_contract_signed_admin_notice,
    deliver_signature_otp,
)


class _FakeRealNotifier:
    email_delivery_configured = True
    delivers_to_mailbox = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send_transactional(self, recipient: str, subject: str, body: str, html_body: str | None = None, attachments=None) -> None:
        self.sent.append((recipient, subject, body, attachments))


def test_sandbox_otp_allows_verified_signer_only() -> None:
    settings = SimpleNamespace(
        environment="sandbox",
        sandbox_allow_external_email=True,
        sandbox_email_capture_enabled=False,
        is_sandbox_email_recipient_approved=lambda r: r == "approved@example.com",
    )
    notifier = _FakeRealNotifier()
    assert deliver_signature_otp(notifier=notifier, settings=settings, recipient="other@example.com", code="12345678", signer_verified=False) == "failed"
    assert len(notifier.sent) == 0
    assert deliver_signature_otp(notifier=notifier, settings=settings, recipient="other@example.com", code="12345678", signer_verified=True) == "email_accepted"
    assert len(notifier.sent) == 1
    assert "12345678" in notifier.sent[0][2]


def test_admin_contract_signed_notice_includes_pdf_and_admin_link() -> None:
    from backend.app.services.account_notifications import EmailAttachment

    settings = SimpleNamespace(
        environment="sandbox",
        platform_admin_email="paulmircea15@gmail.com",
        avenqo_owner_notification_email="paulmircea15@gmail.com",
        public_frontend_origin=lambda: "https://sandbox.avenqo.ca",
    )
    notifier = _FakeRealNotifier()
    pdf_att = EmailAttachment(filename="MUTUAL_NDA_TEST.pdf", content=b"%PDF-1.4\n%test\n")
    status = deliver_contract_signed_admin_notice(
        notifier=notifier,
        settings=settings,
        company_id="50a7f3ab-dec2-4d40-abb1-fb6e4e411f9a",
        company_name="Bistro Boréal",
        contract_type="MUTUAL_NDA",
        version="2026-V1",
        sha256_hash="a" * 64,
        signatory_name="Marc-Antoine Tremblay",
        signed_at_iso="2026-12-31T04:00:00Z",
        attachment=pdf_att,
    )
    assert status == "email_accepted"
    assert notifier.sent[0][0] == "paulmircea15@gmail.com"
    assert "/admin?company=50a7f3ab-dec2-4d40-abb1-fb6e4e411f9a&tab=contracts" in notifier.sent[0][2]
    assert notifier.sent[0][3] is not None
    assert notifier.sent[0][3][0].filename == "MUTUAL_NDA_TEST.pdf"


def test_welcome_day1_email_official_content() -> None:
    subject, text, html = build_trial_welcome_day1_email(
        first_name="Mathias",
        company_name="Legio Lucis Oie",
        plan_label="Enterprise",
        sector_label="Industrie / Fabrication",
        start_date="2026-12-31",
        end_date="2027-01-07",
        price_label="449,99 $ CAD / mois",
        workspace_url="https://sandbox.avenqo.ca/dashboard",
    )
    assert subject == "Bienvenue chez AVENQO — Votre essai gratuit commence !"
    for snippet in (
        "Bonjour Mathias,",
        "Legio Lucis Oie",
        "Aucun montant ne vous sera prélevé pendant votre essai.",
        "sans prélèvement automatique",
        "info@avenqo.ca",
        "Accéder à mon espace AVENQO",
        "449,99 $ CAD / mois",
    ):
        assert snippet in text
        assert snippet in html


def test_square_adapter_accepts_sandbox_app_id_alias(monkeypatch) -> None:
    monkeypatch.delenv("SQUARE_APPLICATION_ID", raising=False)
    monkeypatch.setenv("SQUARE_APP_ID", "sandbox-sq0idb-demo")
    monkeypatch.setenv("SQUARE_SANDBOX_ACCESS_TOKEN", "sq0atp-demo-token")
    adapter = SquarePosAdapter()
    assert adapter.is_sandbox_token_configured is True
    assert not adapter.is_configured  # secret still required for full OAuth


def test_platform_privacy_allows_readonly_company_contracts_only() -> None:
    import pytest
    from fastapi import HTTPException
    from backend.app.core.platform_privacy import enforce_platform_route

    operator = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    path = "/api/v1/platform/companies/50a7f3ab-dec2-4d40-abb1-fb6e4e411f9a/contracts"

    # Read-only GET is allowed for platform operators
    enforce_platform_route(operator, "GET", path)

    # Mutating POST on the contracts list endpoint stays blocked
    with pytest.raises(HTTPException) as exc_post:
        enforce_platform_route(operator, "POST", path)
    assert exc_post.value.status_code == 403

    # Business tenant routes stay strictly blocked
    with pytest.raises(HTTPException) as exc_biz:
        enforce_platform_route(operator, "GET", "/api/v1/accounting/overview")
    assert exc_biz.value.status_code == 403
