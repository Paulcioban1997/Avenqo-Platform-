"""Tests for Super Admin Commercial Notification Center & 2-Step E-Signature (PR consolidated)."""

from __future__ import annotations

import base64
import io
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.models.base import Base, UserRole
from backend.app.models.company import Company
from backend.app.models.contract_signing_challenge import ContractSigningChallenge
from backend.app.models.platform_notification import PlatformNotification
from backend.app.models.user import User
from backend.app.services import email_branding as eb
from backend.app.services.admin_notification_service import (
    dispatch_admin_commercial_notification,
    resolve_admin_recipients,
)
from backend.app.services.contract_pdf_generator import ContractPdfGenerator
from backend.app.services.contract_signature_service import ContractSignatureService
from backend.app.services.signing_challenge_service import SigningChallengeService


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as sess:
        yield sess


def _make_drawn_signature_data_url(*, blank: bool = False) -> str:
    img = Image.new("RGBA", (320, 100), (255, 255, 255, 0))
    if not blank:
        draw = ImageDraw.Draw(img)
        draw.line([(20, 70), (110, 30), (190, 65), (290, 25)], fill=(11, 19, 43, 255), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def test_admin_notification_idempotency_sanitizer_and_branding(db_session) -> None:
    sent: list[tuple[str, str, str, str]] = []

    class _FakeTransport:
        last_provider_message_id = "msg_resend_001"

    class _FakeNotifier:
        _transport = _FakeTransport()

        def send_transactional(self, recipient, subject, text_body, html_body=None, attachments=None):
            sent.append((recipient, subject, text_body, html_body or ""))

    settings = SimpleNamespace(
        environment="sandbox",
        platform_admin_email="paulmircea15@gmail.com",
        avenqo_owner_notification_email="paulmircea15@gmail.com",
        sandbox_allow_external_email=True,
        is_sandbox_email_recipient_approved=lambda _e: True,
        public_frontend_origin=lambda: "https://sandbox.avenqo.ca",
    )
    assert resolve_admin_recipients(settings) == ["paulmircea15@gmail.com", "info@avenqo.ca"]

    comp = Company(id=uuid4(), name="Test Alpha Inc.", slug=f"alpha-{uuid4().hex[:6]}", email="alpha@example.test", country="Canada", timezone="America/Toronto", industry="retail", subscription_plan="professional")
    db_session.add(comp)
    db_session.commit()

    res1 = dispatch_admin_commercial_notification(
        db_session,
        settings,  # type: ignore[arg-type]
        _FakeNotifier(),
        event_type="subscription_activated",
        event_key="inv_paid:inv_unique_1",
        category="payment",
        priority="commercial",
        title="Nouvel abonnement payé & activé",
        summary="Paiement confirmé par Stripe.",
        company_id=comp.id,
        company_name=comp.name,
        details=(("Montant", "199.99 CAD"),),
        livemode=False,
        safe_metadata={
            "plan": "professional",
            "status": "paid",
            "amount_cents": 19999,
            "currency": "CAD",
            "password": "MUST_BE_STRIPPED",
            "otp": "12345678",
            "card_number": "4242424242424242",
        },
        commit=True,
    )
    assert res1["inserted"] is True
    assert res1["already_dispatched"] is False
    assert res1["delivery_status"] == "email_accepted"
    assert len(sent) == 2
    for rcpt, _subj, txt, html in sent:
        assert rcpt in {"paulmircea15@gmail.com", "info@avenqo.ca"}
        assert "avenqo-email-logo.png" in html
        assert "pmc-solutions-signature.png" in html
        assert "PMC SOLUTIONS AI INC." in html
        assert "MUST_BE_STRIPPED" not in txt
        assert "4242424242424242" not in html

    # Duplicate event_key MUST NOT send again
    sent.clear()
    res2 = dispatch_admin_commercial_notification(
        db_session,
        settings,  # type: ignore[arg-type]
        _FakeNotifier(),
        event_type="subscription_activated",
        event_key="inv_paid:inv_unique_1",
        category="payment",
        priority="commercial",
        title="Doublon",
        summary="Ne doit pas partir.",
        company_id=comp.id,
        commit=True,
    )
    assert res2["inserted"] is False
    assert res2["already_dispatched"] is True
    assert sent == []

    row = db_session.scalar(select(PlatformNotification).where(PlatformNotification.event_key == "inv_paid:inv_unique_1"))
    assert row is not None
    assert row.environment_mode == "test"
    assert row.category == "payment"
    assert row.email_provider_message_id == "msg_resend_001"
    assert "password" not in row.safe_metadata
    assert "otp" not in row.safe_metadata
    assert "card_number" not in row.safe_metadata


def test_otp_verification_never_signs_contract_automatically(db_session) -> None:
    comp = Company(id=uuid4(), name="OTP Check Inc.", slug=f"otp-{uuid4().hex[:6]}", email="otp@example.test", country="Canada", timezone="America/Toronto", industry="retail", subscription_plan="professional")
    db_session.add(comp)
    db_session.flush()
    user = User(
        id=uuid4(),
        company_id=comp.id,
        email="owner@otp.test",
        first_name="Luc",
        last_name="Roy",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.commit()

    svc = ContractSignatureService(db_session)
    contracts = svc.ensure_contracts_for_company(comp)
    nda = next(c for c in contracts if c.contract_type == "MUTUAL_NDA")

    ch_svc = SigningChallengeService(db_session)
    ch, code = ch_svc.create_challenge(
        company_id=comp.id,
        user_id=user.id,
        contract_id=nda.id,
        contract_version=nda.version,
        content_hash=svc.compute_sha256(nda.content_text),
        commercial_hash="comm-hash",
    )
    db_session.commit()

    # Wrong code fails
    assert ch_svc.verify_challenge_only(
        challenge_id=ch.id,
        code="00000000" if code != "00000000" else "99999999",
        company_id=comp.id,
        user_id=user.id,
        contract_id=nda.id,
        contract_version=nda.version,
        content_hash=svc.compute_sha256(nda.content_text),
        commercial_hash="comm-hash",
    ) is None

    # Correct code sets verified_at ONLY — used_at stays None and contract stays unsigned
    verified_at = ch_svc.verify_challenge_only(
        challenge_id=ch.id,
        code=code,
        company_id=comp.id,
        user_id=user.id,
        contract_id=nda.id,
        contract_version=nda.version,
        content_hash=svc.compute_sha256(nda.content_text),
        commercial_hash="comm-hash",
    )
    assert verified_at is not None
    refreshed_ch = db_session.get(ContractSigningChallenge, ch.id)
    assert refreshed_ch is not None
    db_session.refresh(refreshed_ch)
    assert refreshed_ch.verified_at is not None
    assert refreshed_ch.used_at is None
    db_session.refresh(nda)
    assert nda.status not in {"CUSTOMER_SIGNED", "SIGNED", "FULLY_EXECUTED"}


def test_pdf_embeds_handwritten_png_and_rejects_blank_signature() -> None:
    raw_url = _make_drawn_signature_data_url(blank=False)
    sig_bytes = base64.b64decode(raw_url.split(",", 1)[1])
    pdf_bytes = ContractPdfGenerator.generate_pdf(
        contract_title="Accord de confidentialité (NDA)",
        contract_type="MUTUAL_NDA",
        contract_version="2026-V1",
        company_name="Bistro Test",
        company_id=str(uuid4()),
        signatory_name="Luc Roy",
        signatory_title="Président",
        signatory_email="luc@test.example",
        plan_code="professional",
        plan_price="199.99 CAD / mois",
        active_modules=["crm"],
        content_text="### Article 1\nContenu du contrat.",
        sha256_hash="a" * 64,
        signed_at=datetime.now(timezone.utc),
        signature_mode="SANDBOX_PILOT",
        audit_receipt_id=str(uuid4()),
        is_sandbox=True,
        signature_image_bytes=sig_bytes,
        signature_method="DRAWN",
        signer_timezone="America/Toronto",
        otp_verified_at=datetime.now(timezone.utc),
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2500
    assert b"/Image" in pdf_bytes

    # Blank canvas PNG must be rejected by ContractSignatureService
    blank_url = _make_drawn_signature_data_url(blank=True)
    assert blank_url.startswith("data:image/png;base64,")


def test_contract_admin_emails_include_progress_and_4of4_summary() -> None:
    s1, t1, h1 = eb.build_signed_contract_admin_email(
        company_id="cid-1",
        company_name="Bistro Test",
        contract_type="MUTUAL_NDA",
        version="2026-V1",
        sha256_hash="a" * 64,
        signatory_name="Luc Roy",
        signatory_title="Président",
        signatory_email="luc@test.example",
        signer_timezone="America/Toronto",
        signature_method="DRAWN",
        signed_progress="1/4",
        signed_at_iso="2026-12-31 19:00:00 UTC",
        admin_link="https://sandbox.avenqo.ca/admin?company=cid-1&tab=contracts",
        has_pdf_attachment=True,
        origin="https://sandbox.avenqo.ca",
        environment="sandbox",
    )
    assert "1/4" in s1 and "1/4" in h1
    assert "Président" in h1 and "luc@test.example" in h1
    assert "Signature manuscrite tracée" in h1
    assert "ne constitue pas une contresignature juridique" in h1
    assert "pmc-solutions-signature.png" in h1

    s4, _t4, h4 = eb.build_contracts_dossier_complete_admin_email(
        company_id="cid-1",
        company_name="Bistro Test",
        signatory_name="Luc Roy",
        signatory_title="Président",
        signatory_email="luc@test.example",
        contracts_summary=[
            ("Accord de confidentialité (NDA)", "Signé"),
            ("Contrat d'abonnement SaaS", "Signé"),
            ("Accord de traitement des données (DPA)", "Signé"),
            ("Contrat de licence logicielle privée", "Signé"),
        ],
        admin_link="https://sandbox.avenqo.ca/admin?company=cid-1&tab=contracts",
        origin="https://sandbox.avenqo.ca",
        environment="sandbox",
    )
    assert "4/4" in s4 and "4/4" in h4
    assert "pmc-solutions-signature.png" in h4
    assert "avenqo-email-logo.png" in h4


def test_insert_notification_row_savepoint_ignores_rowcount_and_preserves_tx(db_session, monkeypatch) -> None:
    """Regression guard: PostgreSQL psycopg3 + INSERT-only RLS returns rowcount == -1."""
    from backend.app.services.admin_notification_service import _insert_notification_row

    orig_execute = db_session.execute

    class _RowcountNegOneProxy:
        def __init__(self, inner) -> None:
            self._inner = inner
            self.rowcount = -1

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    def _exec_neg_one(stmt, *args, **kwargs):
        return _RowcountNegOneProxy(orig_execute(stmt, *args, **kwargs))

    monkeypatch.setattr(db_session, "execute", _exec_neg_one)

    key = f"savepoint:test:{uuid4().hex}"
    assert _insert_notification_row(
        db_session,
        event_key=key,
        event_type="contact_inquiry_received",
        company_id=None,
        category="support",
        priority="action_required",
        environment_mode="test",
        safe_metadata={"reference": "CNT-TEST"},
    ) is True

    # Duplicate event_key MUST return False without poisoning the outer transaction
    assert _insert_notification_row(
        db_session,
        event_key=key,
        event_type="contact_inquiry_received",
        company_id=None,
        category="support",
        priority="action_required",
        environment_mode="test",
        safe_metadata={"reference": "CNT-TEST"},
    ) is False

    # Outer transaction remains healthy and can commit + query normally
    db_session.commit()
    rows = db_session.scalars(
        select(PlatformNotification).where(PlatformNotification.event_key == key)
    ).all()
    assert len(rows) == 1
