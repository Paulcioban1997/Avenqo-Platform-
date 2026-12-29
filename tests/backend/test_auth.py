import secrets
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import Settings
from backend.app.core.security import decode_access_token, hash_token, verify_password
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import AccountToken, Base, Company, CompanyModule, CompanyOnboarding, Module, User
from backend.app.services.account_notifications import HTTPSAccountNotifier, SMTPAccountNotifier
from backend.main import create_application
from modules.registry import BUSINESS_MODULE_REGISTRY
from scripts.seed_demo import DEMO_EMAIL, seed_demo
from tests.subscription_helpers import activate_subscription_by_id


# Ephemeral fixture for local synthetic test accounts; no deployed credential.
NON_SENSITIVE_TEST_PASSWORD = secrets.token_urlsafe(24) + "Aa1!"

class RecordingNotifier:
    """Capture les jetons sans envoyer de vrai courriel pendant les tests."""

    def __init__(self) -> None:
        self.verification_tokens: dict[str, str] = {}
        self.reset_tokens: dict[str, str] = {}
        self.sent: list[tuple[str, str, str]] = []

    email_delivery_configured = True
    delivers_to_mailbox = True
    test_transport = True

    def send_email_verification(self, email: str, token: str) -> None:
        self.verification_tokens[email] = token

    def send_password_reset(self, email: str, token: str) -> None:
        self.reset_tokens[email] = token

    def send_transactional(self, recipient: str, subject: str, body: str) -> None:
        self.sent.append((recipient, subject, body))


@pytest.fixture
def auth_environment(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session], RecordingNotifier], None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'auth.db'}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    notifier = RecordingNotifier()
    app = create_application()

    def override_db() -> Generator[Session, None, None]:
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_account_notifier] = lambda: notifier
    with TestClient(app) as client:
        yield client, testing_session, notifier


def registration_payload(
    email: str = "owner@acme.ca",
    company_name: str = "Acme Retail",
) -> dict[str, str]:
    return {
        "company_name": company_name,
        "company_email": f"billing+{email}",
        "first_name": "Alex",
        "last_name": "Martin",
        "email": email,
        "password": NON_SENSITIVE_TEST_PASSWORD,
        "country": "Canada",
        "timezone": "America/Toronto",
        "industry": "E-commerce",
    }


def verify_and_login(
    client: TestClient,
    notifier: RecordingNotifier,
    email: str,
    password: str = NON_SENSITIVE_TEST_PASSWORD,
) -> dict[str, object]:
    verification = client.post(
        "/api/v1/auth/email/verify",
        json={"token": notifier.verification_tokens[email]},
    )
    assert verification.status_code == 200
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    # These helpers model bearer-only API clients; cookie sessions have their own tests.
    client.cookies.clear()
    return login.json()


def test_inscription_cree_tenant_owner_et_session_revoquable(auth_environment) -> None:
    client, session_factory, notifier = auth_environment
    payload = registration_payload()

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["email_delivery_configured"] is True
    assert payload["email"] in notifier.verification_tokens
    with session_factory() as session:
        companies = session.scalars(select(Company)).all()
        users = session.scalars(select(User)).all()
        assert len(companies) == len(users) == 1
        assert users[0].company_id == companies[0].id
        assert users[0].role.value == "owner"
        assert users[0].is_platform_admin is False
        assert users[0].email_verified_at is None
        assert users[0].password_hash != payload["password"]
        assert verify_password(payload["password"], users[0].password_hash)

    immediate_login = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert immediate_login.status_code == 401
    assert "vérifiée" in immediate_login.text

    login = verify_and_login(client, notifier, payload["email"])
    token = login["access_token"]
    claims = decode_access_token(token)
    assert claims["tenant_id"] == login["company"]["id"]
    assert login["refresh_token"] != token
    headers = {"Authorization": f"Bearer {token}"}
    identity = client.get("/api/v1/auth/me", headers=headers)
    assert identity.status_code == 200
    assert identity.json()["user"]["company_id"] == login["company"]["id"]
    assert identity.json()["user"]["is_platform_admin"] is False
    assert "company:manage" in identity.json()["user"]["permissions"]

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    ).status_code == 401


def test_inscription_invalide_retourne_422_sans_exposer_le_mot_de_passe(
    auth_environment,
) -> None:
    client, _, _ = auth_environment
    payload = registration_payload("invalid@acme.ca", "Invalid Company")
    payload["password"] = "weakpassword"

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["details"][0]["loc"] == ["body", "password"]
    assert "weakpassword" not in response.text
    assert "ctx" not in response.text


def test_inscription_signale_une_erreur_smtp_sans_effacer_le_compte(auth_environment) -> None:
    client, _, notifier = auth_environment
    app = client.app

    class FailingNotifier:
        def send_email_verification(self, email: str, token: str) -> None:
            raise RuntimeError("smtp unavailable")

        def send_password_reset(self, email: str, token: str) -> None:
            return None

        def send_new_company(self, company: object, user: object, request: object) -> None:
            return None

    app.dependency_overrides[get_account_notifier] = lambda: FailingNotifier()
    payload = registration_payload("smtpfail@acme.ca", "SMTP Company")

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["email_delivery_configured"] is False
    assert "temporairement indisponible" in response.json()["message"].lower()

    token = notifier.verification_tokens.get(payload["email"])
    assert token is None
    verify = client.post("/api/v1/auth/verify-email", json={"token": "deadbeef" * 4})
    assert verify.status_code == 400


def test_verification_expiration_rejeu_et_renvoi_restent_lies_au_bon_compte(
    auth_environment,
) -> None:
    client, session_factory, notifier = auth_environment
    first = registration_payload("verify-first@acme.ca", "Verify First")
    second = registration_payload("verify-second@nova.ca", "Verify Second")
    assert client.post("/api/v1/auth/register", json=first).status_code == 201
    assert client.post("/api/v1/auth/register", json=second).status_code == 201
    first_token = notifier.verification_tokens[first["email"]]

    with session_factory() as session:
        account_token = session.scalar(
            select(AccountToken).where(AccountToken.token_hash == hash_token(first_token))
        )
        assert account_token is not None
        account_token.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()

    assert client.post(
        "/api/v1/auth/email/verify", json={"token": first_token}
    ).status_code == 400
    resend = client.post(
        "/api/v1/auth/email/resend", json={"email": first["email"]}
    )
    unknown = client.post(
        "/api/v1/auth/email/resend", json={"email": "unrelated@example.ca"}
    )
    assert resend.status_code == unknown.status_code == 200
    assert resend.json() == unknown.json()

    replacement_token = notifier.verification_tokens[first["email"]]
    assert replacement_token != first_token
    assert client.post(
        "/api/v1/auth/email/verify", json={"token": replacement_token}
    ).status_code == 200
    assert client.post(
        "/api/v1/auth/email/verify", json={"token": replacement_token}
    ).status_code == 400

    with session_factory() as session:
        first_user = session.scalar(select(User).where(User.email == first["email"]))
        second_user = session.scalar(select(User).where(User.email == second["email"]))
        assert first_user is not None and first_user.email_verified_at is not None
        assert first_user.is_platform_admin is False
        assert second_user is not None and second_user.email_verified_at is None
        assert first_user.company_id != second_user.company_id


def test_renvoi_verification_reste_non_bloquant_sans_smtp(auth_environment) -> None:
    client, _, _ = auth_environment

    class UnconfiguredNotifier:
        email_delivery_configured = False

        def send_email_verification(self, email: str, token: str) -> None:
            raise AssertionError("unconfigured email delivery must not be called")

    client.app.dependency_overrides[get_account_notifier] = lambda: UnconfiguredNotifier()

    response = client.post(
        "/api/v1/auth/email/resend",
        json={"email": "owner@acme.ca"},
    )

    assert response.status_code == 200
    assert response.json()["email_delivery_configured"] is False
    assert "temporairement indisponible" in response.json()["message"].lower()


def test_email_verification_smtp_utilise_le_domaine_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages = []
    tls_started = False

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            assert host == "smtp.example.test"
            assert port == 587
            assert timeout == 10

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            nonlocal tls_started
            tls_started = True

        def login(self, username: str, password: str) -> None:
            assert username == "mailer@example.test"
            assert password

        def send_message(self, message) -> None:
            sent_messages.append(message)

    monkeypatch.setattr("backend.app.services.account_notifications.smtplib.SMTP", FakeSMTP)
    notifier = SMTPAccountNotifier(
        Settings(
            FRONTEND_URL="https://avenqo.ca",
            SMTP_HOST="smtp.example.test",
            SMTP_USERNAME="mailer@example.test",
            SMTP_PASSWORD="test-password",
            SMTP_FROM_EMAIL="info@avenqo.ca",
        )
    )

    notifier.send_email_verification("customer@example.ca", "safe-token")

    assert len(sent_messages) == 1
    assert tls_started is True
    message = sent_messages[0]
    assert message["To"] == "customer@example.ca"
    assert message["From"] == "info@avenqo.ca"
    body = message.get_body(preferencelist=("plain",)).get_content()
    assert "https://avenqo.ca/verify-email?token=safe-token" in body
    assert "24 heures" in body


def test_configuration_production_selectionne_le_transport_https(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        EMAIL_PROVIDER="https_api",
        EMAIL_API_KEY="provider-api-key",
        EMAIL_FROM_EMAIL="info@avenqo.ca",
        EMAIL_FROM_NAME="Avenqo",
        FRONTEND_URL="https://avenqo.ca",
        SMTP_HOST=None,
        SMTP_USERNAME=None,
        SMTP_PASSWORD=None,
    )
    monkeypatch.setattr("backend.app.dependencies.auth.get_settings", lambda: settings)

    notifier = get_account_notifier()

    assert isinstance(notifier, HTTPSAccountNotifier)
    assert settings.email_delivery_configured is True
    assert settings.smtp_delivery_configured is False


def test_email_verification_https_envoie_le_payload_attendu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class SuccessfulResponse:
        status = 200

        def read(self) -> bytes:
            return b'{"id":"re_fixture_message"}'

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def fake_urlopen(request, timeout: int):
        captured["request"] = request
        captured["timeout"] = timeout
        return SuccessfulResponse()

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        fake_urlopen,
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY="provider-api-key",
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            EMAIL_FROM_NAME="Avenqo",
            FRONTEND_URL="https://avenqo.ca",
            SMTP_HOST=None,
            SMTP_USERNAME=None,
            SMTP_PASSWORD=None,
        )
    )

    notifier.send_email_verification("customer@example.ca", "safe-token")

    request = captured["request"]
    payload = json.loads(request.data)
    assert request.full_url == "https://api.resend.com/emails"
    assert captured["timeout"] == 10
    assert request.get_header("Authorization") == "Bearer provider-api-key"
    assert payload["from"] == "Avenqo <info@avenqo.ca>"
    assert payload["to"] == ["customer@example.ca"]
    assert payload["subject"] == "Vérifiez votre adresse email Avenqo"
    assert "https://avenqo.ca/verify-email?token=safe-token" in payload["text"]
    assert "https://avenqo.ca/verify-email?token=safe-token" in payload["html"]
    assert "24 heures" in payload["text"]


def test_echec_email_https_est_journalise_sans_secrets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "provider-secret-value"
    token = "verification-secret-token"
    recipient = "private@example.ca"

    def failing_urlopen(request, timeout: int):
        raise OSError("HTTPS unavailable")

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        failing_urlopen,
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY=secret,
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            FRONTEND_URL="https://avenqo.ca",
        )
    )

    with caplog.at_level("WARNING"), pytest.raises(OSError):
        notifier.send_email_verification(recipient, token)

    logs = caplog.text
    assert "HTTPS email delivery failed" in logs
    assert "error_type=OSError" in logs
    assert secret not in logs
    assert token not in logs
    assert recipient not in logs


def test_https_email_requires_provider_id(monkeypatch: pytest.MonkeyPatch) -> None:
    class EmptyIdResponse:
        status = 200

        def read(self) -> bytes:
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        lambda request, timeout: EmptyIdResponse(),
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY="provider-api-key",
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            FRONTEND_URL="https://avenqo.ca",
        )
    )
    with pytest.raises(RuntimeError):
        notifier.send_email_verification("customer@example.ca", "safe-token")


def test_https_error_body_is_logged_without_secrets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "provider-secret-value"
    from urllib.error import HTTPError
    from io import BytesIO

    def failing_urlopen(request, timeout: int):
        payload = json.dumps({"name": "validation_error", "message": "domain is not verified"}).encode()
        raise HTTPError(request.full_url, 403, "Forbidden", hdrs=None, fp=BytesIO(payload))

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        failing_urlopen,
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY=secret,
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            FRONTEND_URL="https://avenqo.ca",
        )
    )
    with caplog.at_level("WARNING"), pytest.raises(HTTPError):
        notifier.send_email_verification("private@example.ca", "verification-secret-token")
    logs = caplog.text
    assert "status=403" in logs
    assert "error_name=validation_error" in logs
    assert secret not in logs
    assert "private@example.ca" not in logs
    assert "verification-secret-token" not in logs


def test_https_cloudflare_1010_is_logged_without_secrets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "provider-secret-value"
    from urllib.error import HTTPError
    from io import BytesIO

    def failing_urlopen(request, timeout: int):
        raise HTTPError(
            request.full_url,
            403,
            "Forbidden",
            hdrs=None,
            fp=BytesIO(b"error code: 1010\n"),
        )

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        failing_urlopen,
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY=secret,
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            FRONTEND_URL="https://avenqo.ca",
        )
    )
    with caplog.at_level("WARNING"), pytest.raises(HTTPError):
        notifier.send_email_verification("private@example.ca", "verification-secret-token")
    logs = caplog.text
    assert "status=403" in logs
    assert "error_name=cloudflare_1010" in logs
    assert secret not in logs
    assert "private@example.ca" not in logs
    assert "verification-secret-token" not in logs


def test_smtp_respecte_la_desactivation_starttls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            assert timeout == 10

        def __enter__(self):
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            pytest.fail("STARTTLS ne doit pas être appelé")

        def login(self, username: str, password: str) -> None:
            return None

        def send_message(self, message) -> None:
            return None

    monkeypatch.setattr("backend.app.services.account_notifications.smtplib.SMTP", FakeSMTP)
    notifier = SMTPAccountNotifier(
        Settings(
            SMTP_HOST="smtp.example.test",
            SMTP_USERNAME="mailer@example.test",
            SMTP_PASSWORD="test-password",
            SMTP_USE_TLS=False,
        )
    )

    notifier.send_email_verification("customer@example.ca", "safe-token")


def test_echec_smtp_est_journalise_sans_secrets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "smtp-secret-value"
    token = "verification-secret-token"
    recipient = "private@example.ca"

    class UnreachableSMTP:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            raise OSError(101, "Network is unreachable")

    monkeypatch.setattr(
        "backend.app.services.account_notifications.smtplib.SMTP",
        UnreachableSMTP,
    )
    notifier = SMTPAccountNotifier(
        Settings(
            FRONTEND_URL="https://avenqo.ca",
            SMTP_HOST="smtp.private.example",
            SMTP_USERNAME="mailer@example.test",
            SMTP_PASSWORD=secret,
            SMTP_FROM_EMAIL="info@avenqo.ca",
        )
    )

    with caplog.at_level("WARNING"), pytest.raises(OSError):
        notifier.send_email_verification(recipient, token)

    logs = caplog.text
    assert "SMTP delivery failed" in logs
    assert "port=587" in logs
    assert "starttls=True" in logs
    assert "errno=101" in logs
    assert secret not in logs
    assert token not in logs
    assert recipient not in logs
    assert "smtp.private.example" not in logs


def test_renvoi_masque_lexistence_du_compte_si_https_echoue(
    auth_environment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, _ = auth_environment
    payload = registration_payload("resend-failure@acme.ca", "Resend Failure")
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201

    def failing_urlopen(request, timeout: int):
        raise OSError("HTTPS unavailable")

    monkeypatch.setattr(
        "backend.app.services.account_notifications.urlopen",
        failing_urlopen,
    )
    notifier = HTTPSAccountNotifier(
        Settings(
            EMAIL_PROVIDER="https_api",
            EMAIL_API_KEY="provider-api-key",
            EMAIL_FROM_EMAIL="info@avenqo.ca",
            FRONTEND_URL="https://avenqo.ca",
        )
    )
    client.app.dependency_overrides[get_account_notifier] = lambda: notifier

    existing = client.post(
        "/api/v1/auth/email/resend",
        json={"email": payload["email"]},
    )
    unknown = client.post(
        "/api/v1/auth/email/resend",
        json={"email": "unknown@example.ca"},
    )

    assert existing.status_code == unknown.status_code == 200
    assert existing.json() == unknown.json()
    assert existing.json()["email_delivery_configured"] is True
    with session_factory() as session:
        user = session.scalar(select(User).where(User.email == payload["email"]))
        assert user is not None
        assert user.email_verified_at is None


def test_preferred_language_patch_updates_company_without_changing_currency(auth_environment) -> None:
    client, session_factory, notifier = auth_environment
    payload = registration_payload("locale@acme.ca", "Locale Company") | {"preferred_language": "fr"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    tokens = verify_and_login(client, notifier, "locale@acme.ca")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["company"]["preferred_language"] == "fr"

    updated = client.patch("/api/v1/auth/preferred-language", json={"preferred_language": "ro"}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["preferred_language"] == "ro"

    rejected = client.patch("/api/v1/auth/preferred-language", json={"preferred_language": "xx"}, headers=headers)
    assert rejected.status_code == 422

    with session_factory() as session:
        company = session.scalar(select(Company).where(Company.name == "Locale Company"))
        assert company is not None
        assert company.preferred_language == "ro"
        assert company.currency_code == "CAD"


def test_inscription_persiste_le_profil_entreprise_et_les_besoins(auth_environment) -> None:
    client, session_factory, _ = auth_environment
    payload = registration_payload("profile@acme.ca", "Profile Company") | {
        "website": "https://profile.example",
        "region": "Europe",
        "company_size": "11-50",
        "preferred_language": "fr",
        "billing_email": "billing@profile.example",
        "job_title": "General Manager",
        "phone": "+33123456789",
        "plan_code": "professional",
        "business_goals": ["increase_sales", "reduce_churn"],
        "current_tools": ["csv", "crm"],
        "selected_modules": [
            "retail",
            "marketing",
            "crm",
            "accounting",
            "ocr",
        ],
    }

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    with session_factory() as session:
        company = session.scalar(select(Company).where(Company.name == "Profile Company"))
        assert company is not None
        assert company.website == "https://profile.example/"
        assert company.region == "Europe"
        assert company.company_size == "11-50"
        assert company.billing_email == "billing@profile.example"
        assert company.subscription_plan == "professional"
        user = session.scalar(select(User).where(User.email == "profile@acme.ca"))
        assert user is not None
        assert user.job_title == "General Manager"
        assert user.phone == "+33123456789"
        onboarding = session.get(CompanyOnboarding, company.id)
        assert onboarding is not None
        assert onboarding.business_goals == ["increase_sales", "reduce_churn"]
        assert onboarding.current_tools == ["csv", "crm"]
        selected_modules = session.execute(
            select(Module.code)
            .join(CompanyModule, CompanyModule.module_id == Module.id)
            .where(CompanyModule.company_id == company.id)
        ).scalars().all()
        available_selected_modules = {
            module.key
            for module in BUSINESS_MODULE_REGISTRY
            if module.is_available and module.key in payload["selected_modules"]
        }
        assert set(selected_modules) == available_selected_modules


@pytest.mark.parametrize("plan", ["base", "professional", "enterprise"])
@pytest.mark.parametrize("selected", [["voice"], ["retail"]])
def test_native_voice_onboarding_never_requires_phone_setup(auth_environment, plan, selected) -> None:
    from backend.app.models import VoiceBusinessConfig, VoicePhoneNumber
    client, session_factory, _ = auth_environment
    payload = registration_payload(f"native-{plan}-{selected[0]}@acme.ca", "Native Voice Company") | {
        "plan_code": plan, "selected_modules": selected,
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201
    with session_factory() as session:
        company = session.scalar(select(Company).where(Company.name == "Native Voice Company"))
        assert company is not None
        modules = session.scalars(select(Module.code).join(CompanyModule, CompanyModule.module_id == Module.id)
            .where(CompanyModule.company_id == company.id)).all()
        assert set(modules) == set(selected)
        config=session.scalar(select(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == company.id))
        if "voice" in selected:
            assert config is not None and config.company_id==company.id
            assert config.telnyx_phone_number is None
        else:
            assert config is None
        from backend.app.models.voice_provisioning import VoiceProvisioningOrder
        assert session.scalar(select(VoiceProvisioningOrder.id).where(VoiceProvisioningOrder.company_id==company.id)) is None
        assert session.scalar(select(VoicePhoneNumber.id).where(VoicePhoneNumber.company_id == company.id)) is None


def test_inscription_sans_site_web_est_valide(auth_environment) -> None:
    client, session_factory, _ = auth_environment
    payload = registration_payload("no-site@acme.ca", "No Site Company")
    payload["website"] = ""

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    with session_factory() as session:
        company = session.scalar(select(Company).where(Company.name == "No Site Company"))
        assert company is not None
        assert company.website is None


def test_inscription_refuse_un_depassement_de_modules_sans_creer_de_compte(
    auth_environment,
) -> None:
    client, session_factory, _ = auth_environment
    payload = registration_payload("over-limit@acme.ca", "Over Limit Company") | {
        "plan_code": "demo",
        "selected_modules": ["retail", "crm", "accounting", "marketing"],
    }

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 400
    with session_factory() as session:
        assert session.scalar(
            select(Company).where(Company.name == "Over Limit Company")
        ) is None
        assert session.scalar(
            select(User).where(User.email == "over-limit@acme.ca")
        ) is None


def test_refresh_token_est_rotatif_et_jwt_altere_est_refuse(auth_environment) -> None:
    client, _, notifier = auth_environment
    payload = registration_payload()
    client.post("/api/v1/auth/register", json=payload)
    login = verify_and_login(client, notifier, payload["email"])

    access_token = login["access_token"]
    # On altÃ¨re un caractÃ¨re au milieu de la signature (jamais le dernier
    # caractÃ¨re base64url) : le dernier caractÃ¨re d'un token peut encoder des
    # bits de bourrage inutilisÃ©s selon la longueur du segment, ce qui rendait
    # ce test intermittent (l'altÃ©ration pouvait parfois dÃ©coder aux mÃªmes
    # octets de signature et donc rester valide).
    middle_index = len(access_token) // 2
    replacement = "a" if access_token[middle_index] != "a" else "b"
    altered_token = f"{access_token[:middle_index]}{replacement}{access_token[middle_index + 1:]}"
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {altered_token}"},
    ).status_code == 401

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] != login["refresh_token"]
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    ).status_code == 401
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"},
    ).status_code == 200


def test_deux_compagnies_restent_isolees(auth_environment) -> None:
    client, _, notifier = auth_environment
    first = registration_payload("owner@acme.ca", "Acme Retail")
    second = registration_payload("owner@nova.ca", "Nova Commerce")
    assert client.post("/api/v1/auth/register", json=first).status_code == 201
    assert client.post("/api/v1/auth/register", json=second).status_code == 201

    first_login = verify_and_login(client, notifier, first["email"])
    second_login = verify_and_login(client, notifier, second["email"])

    assert first_login["company"]["id"] != second_login["company"]["id"]
    for login in (first_login, second_login):
        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {login['access_token']}"},
        )
        assert response.json()["company"]["id"] == login["company"]["id"]


def test_reset_password_revoque_les_sessions_existantes(auth_environment) -> None:
    client, _, notifier = auth_environment
    payload = registration_payload()
    client.post("/api/v1/auth/register", json=payload)
    login = verify_and_login(client, notifier, payload["email"])
    old_headers = {"Authorization": f"Bearer {login['access_token']}"}

    forgot = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": payload["email"]},
    )
    assert forgot.status_code == 200
    assert forgot.json()["email_delivery_configured"] is True
    reset = client.post(
        "/api/v1/auth/password/reset",
        json={
            "token": notifier.reset_tokens[payload["email"]],
            "new_password": "Avenqo2027!Secure",
        },
    )
    assert reset.status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "Avenqo2027!Secure"},
    ).status_code == 200


def test_conflits_et_recuperation_ne_revelent_pas_les_comptes(auth_environment) -> None:
    client, _, _ = auth_environment
    payload = registration_payload()
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409

    known = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": payload["email"]},
    )
    unknown = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "unknown@example.ca"},
    )
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "Incorrect2026!"},
    ).status_code == 401


def test_echec_livraison_reset_ne_revele_pas_le_compte(auth_environment) -> None:
    client, _, _ = auth_environment
    payload = registration_payload("reset-failure@acme.ca", "Reset Failure")
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201

    class FailingNotifier:
        email_delivery_configured = True

        def send_password_reset(self, email: str, token: str) -> None:
            raise OSError("HTTPS unavailable")

    client.app.dependency_overrides[get_account_notifier] = lambda: FailingNotifier()

    known = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": payload["email"]},
    )
    unknown = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "unknown@example.ca"},
    )

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()


def test_gestion_employes_respecte_roles_et_tenants(auth_environment) -> None:
    client, session_factory, notifier = auth_environment
    acme = registration_payload("owner@acme.ca", "Acme Retail")
    nova = registration_payload("owner@nova.ca", "Nova Commerce")
    client.post("/api/v1/auth/register", json=acme)
    client.post("/api/v1/auth/register", json=nova)
    acme_login = verify_and_login(client, notifier, acme["email"])
    nova_login = verify_and_login(client, notifier, nova["email"])
    with session_factory() as session:
        activate_subscription_by_id(session, acme_login["company"]["id"])
        activate_subscription_by_id(session, nova_login["company"]["id"])
    acme_headers = {"Authorization": f"Bearer {acme_login['access_token']}"}
    nova_headers = {"Authorization": f"Bearer {nova_login['access_token']}"}

    employee_payload = {
        "first_name": "Marie",
        "last_name": "Tremblay",
        "email": "manager@acme.ca",
        "password": "Manager2026!",
        "role": "manager",
    }
    created = client.post("/api/v1/employees", json=employee_payload, headers=acme_headers)
    assert created.status_code == 201
    employee_id = created.json()["id"]
    assert created.json()["company_id"] == acme_login["company"]["id"]

    employee_login = verify_and_login(client, notifier, employee_payload["email"], employee_payload["password"])
    employee_headers = {"Authorization": f"Bearer {employee_login['access_token']}"}
    assert client.get("/api/v1/employees", headers=employee_headers).status_code == 403
    assert client.patch(
        f"/api/v1/employees/{employee_id}",
        json={"last_name": "Intrusion"},
        headers=nova_headers,
    ).status_code == 404

    admin_payload = {
        "first_name": "Sam",
        "last_name": "Admin",
        "email": "admin@acme.ca",
        "password": "AdminSecure2026!",
        "role": "admin",
    }
    admin = client.post("/api/v1/employees", json=admin_payload, headers=acme_headers)
    assert admin.status_code == 201
    admin_login = verify_and_login(client, notifier, admin_payload["email"], admin_payload["password"])
    admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}
    assert client.post(
        "/api/v1/employees",
        json={**admin_payload, "email": "second-admin@acme.ca"},
        headers=admin_headers,
    ).status_code == 403
    assert client.patch(
        f"/api/v1/employees/{acme_login['user']['id']}",
        json={"first_name": "Changed"},
        headers=admin_headers,
    ).status_code == 403

    deactivated = client.patch(
        f"/api/v1/employees/{employee_id}",
        json={"is_active": False},
        headers=acme_headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=employee_headers).status_code == 401


def test_seed_demo_est_idempotent(auth_environment) -> None:
    client, session_factory, _ = auth_environment
    with session_factory() as session:
        first = seed_demo(session, NON_SENSITIVE_TEST_PASSWORD)
        first_id = first.id
    with session_factory() as session:
        second = seed_demo(session, NON_SENSITIVE_TEST_PASSWORD)
        assert second.id == first_id
        assert session.scalars(select(User).where(User.email == DEMO_EMAIL)).all() == [second]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_EMAIL, "password": NON_SENSITIVE_TEST_PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "owner"



def test_registration_and_trial_commercial_events_are_persisted_once(auth_environment):
    from backend.app.models.platform_notification import PlatformNotification
    from backend.app.services.trial_lifecycle_service import TrialLifecycleService

    client, session_factory, _ = auth_environment
    payload = registration_payload("commercial-qa@example.ca", "Commercial QA")
    # Synthetic pending-contract fixture; exercises lifecycle persistence only, not checkout.
    payload["plan_code"] = "enterprise"
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    # A replay must not create a second company or event.
    assert client.post("/api/v1/auth/register", json=payload).status_code != 201
    with session_factory() as db:
        company = db.scalar(select(Company).where(Company.name == "Commercial QA"))
        assert company is not None
        registered = db.scalars(select(PlatformNotification).where(
            PlatformNotification.company_id == company.id
        )).all()
        assert [e.event_type for e in registered] == ["company_registered"]
        assert "email" not in registered[0].safe_metadata
        lifecycle = TrialLifecycleService(db)
        start = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
        account = lifecycle.activate_trial_idempotent(company.id, activated_at_utc=start)
        lifecycle.activate_trial_idempotent(company.id, activated_at_utc=start + timedelta(days=1))
        assert account.trial_cutoff_exclusive_at is not None
        after = account.trial_cutoff_exclusive_at + timedelta(seconds=1)
        lifecycle.sync_state(company.id, now_utc=after)
        lifecycle.sync_state(company.id, now_utc=after + timedelta(seconds=1))
        events = db.scalars(select(PlatformNotification).where(
            PlatformNotification.company_id == company.id
        )).all()
        assert sorted(e.event_type for e in events) == ["company_registered", "trial_activated", "trial_expired"]
        assert len({e.event_key for e in events}) == 3


def test_commercial_registration_mail_is_minimal_dual_recipient_and_test_labelled():
    from types import SimpleNamespace
    from backend.app.services.account_notifications import AccountNotificationService

    class Transport:
        def __init__(self):
            self.messages = []
        def send(self, recipient, subject, text_body, html_body, attachments=None):
            self.messages.append((recipient, subject, text_body))
    transport = Transport()
    settings = Settings(
        ENVIRONMENT="sandbox", AVENQO_OWNER_NOTIFICATION_EMAIL="operator@example.test",
        SANDBOX_ALLOW_EXTERNAL_EMAIL=True,
        SANDBOX_APPROVED_EMAIL_RECIPIENTS="operator@example.test,info@avenqo.ca",
    )
    service = AccountNotificationService(settings, transport)
    company = SimpleNamespace(name="QA", subscription_plan="base", created_at=datetime.now(timezone.utc), id="qa-reference")
    user = SimpleNamespace(first_name="Test", last_name="Owner", email="private@example.test")
    service.send_new_company(company, user, SimpleNamespace(business_goals=["confidential goal"]))
    assert {m[0] for m in transport.messages} == {"operator@example.test", "info@avenqo.ca"}
    assert all(m[1].startswith("[TEST]") and "confidential goal" not in m[2] and "private@example.test" not in m[2] for m in transport.messages)
    settings.sandbox_approved_email_recipients = "operator@example.test"
    transport.messages.clear()
    service.send_new_company(company, user, SimpleNamespace())
    assert [m[0] for m in transport.messages] == ["operator@example.test"]
