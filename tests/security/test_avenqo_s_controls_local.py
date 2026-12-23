"""Local AVENQO evidence for PMC GLOBAL SECURITY 001 controls S01–S30.

These tests stay on localhost fixtures. They do not contact Sandbox or Production.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from starlette.requests import Request

from backend.app.config.settings import get_settings
from backend.app.core.rate_limit import _client_key
from backend.app.core.security import create_access_token, decode_access_token
from backend.app.services.totp import totp_code
from tests.backend.test_auth import (
    NON_SENSITIVE_TEST_PASSWORD,
    auth_environment,
    registration_payload,
    verify_and_login,
)
from tests.backend.test_security_center import account, headers


def test_s02_fifty_two_character_company_name_is_accepted_and_overflow_is_rejected(auth_environment):
    client, _factory, _notifier = auth_environment
    accepted = "A" * 52
    ok = client.post("/api/v1/auth/register", json=registration_payload(email="len52@example.com", company_name=accepted))
    assert ok.status_code == 201, ok.text
    overflow = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email="len256@example.com", company_name="B" * 256),
    )
    assert overflow.status_code == 422


def test_s03_saml_login_surface_is_absent(auth_environment):
    client, _factory, _notifier = auth_environment
    for path in ("/saml/login", "/api/v1/auth/saml", "/api/v1/saml/acs"):
        response = client.post(path, json={"SAMLResponse": "invalid"})
        assert response.status_code in {404, 405}


def test_s05_inbound_graphql_surface_is_absent(auth_environment):
    client, _factory, _notifier = auth_environment
    response = client.post("/graphql", json={"query": "{ __typename }"})
    assert response.status_code in {404, 405}
    api = client.post("/api/v1/graphql", json={"query": "{ __typename }"})
    assert api.status_code in {404, 405}


def test_s06_totp_code_cannot_be_replayed(auth_environment):
    client, factory, notifier = auth_environment
    login = account(client, notifier, "mfa-replay@example.com", "MFA Replay")
    request_headers = headers(login)
    enrollment = client.post("/api/v1/security/mfa/enroll", headers=request_headers)
    secret = enrollment.json()["secret"]
    code = totp_code(secret)
    confirmed = client.post("/api/v1/security/mfa/confirm", headers=request_headers, json={"code": code})
    assert confirmed.status_code == 200, confirmed.text
    first = client.post(
        "/api/v1/auth/login",
        json={"email": "mfa-replay@example.com", "password": NON_SENSITIVE_TEST_PASSWORD, "otp": code},
    )
    # Confirm already consumed this counter, so the same code must not open a session.
    assert first.status_code == 401
    later = totp_code(secret, for_time=int(datetime.now(timezone.utc).timestamp()) + 30)
    second = client.post(
        "/api/v1/auth/login",
        json={"email": "mfa-replay@example.com", "password": NON_SENSITIVE_TEST_PASSWORD, "otp": later},
    )
    assert second.status_code == 200, second.text
    replay = client.post(
        "/api/v1/auth/login",
        json={"email": "mfa-replay@example.com", "password": NON_SENSITIVE_TEST_PASSWORD, "otp": later},
    )
    assert replay.status_code == 401


def test_s08_jwt_rejects_none_wrong_audience_and_expired_tokens():
    settings = get_settings()
    token, _expires = create_access_token(uuid4(), uuid4(), uuid4())
    payload = decode_access_token(token)
    assert payload["type"] == "access"

    none_token = jwt.encode(
        {**payload, "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        key="",
        algorithm="none",
    )
    with pytest.raises(ValueError):
        decode_access_token(none_token)

    wrong_aud = jwt.encode(
        {
            "sub": str(uuid4()),
            "tenant_id": str(uuid4()),
            "session_id": str(uuid4()),
            "jti": str(uuid4()),
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            "iss": settings.auth_jwt_issuer,
            "aud": "someone-else",
            "type": "access",
        },
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )
    with pytest.raises(ValueError):
        decode_access_token(wrong_aud)

    expired = jwt.encode(
        {
            "sub": str(uuid4()),
            "tenant_id": str(uuid4()),
            "session_id": str(uuid4()),
            "jti": str(uuid4()),
            "iat": datetime.now(timezone.utc) - timedelta(minutes=30),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
            "iss": settings.auth_jwt_issuer,
            "aud": settings.auth_jwt_audience,
            "type": "access",
        },
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )
    with pytest.raises(ValueError):
        decode_access_token(expired)


def _request(headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [(key.lower().encode(), value.encode()) for key, value in headers.items()],
        "client": ("203.0.113.10", 12345),
    }
    return Request(scope)


def test_s11_spoofed_forwarded_ip_is_ignored_without_proxy_secret(monkeypatch):
    monkeypatch.setenv("AVENQO_BFF_CLIENT_IP_SECRET", "")
    get_settings.cache_clear()
    try:
        request = _request({
            "x-avenqo-client-ip": "198.51.100.20",
            "x-forwarded-for": "198.51.100.21",
        })
        assert _client_key(request) == "203.0.113.10"
    finally:
        get_settings.cache_clear()


def test_s11_trusted_bff_secret_allows_asserted_client_ip(monkeypatch):
    monkeypatch.setenv("AVENQO_BFF_CLIENT_IP_SECRET", "local-test-proxy-secret")
    get_settings.cache_clear()
    try:
        request = _request({
            "x-avenqo-proxy-secret": "local-test-proxy-secret",
            "x-avenqo-client-ip": "198.51.100.20",
        })
        assert _client_key(request) == "198.51.100.20"
        spoof = _request({
            "x-avenqo-proxy-secret": "wrong-secret",
            "x-avenqo-client-ip": "198.51.100.20",
        })
        assert _client_key(spoof) == "203.0.113.10"
    finally:
        monkeypatch.delenv("AVENQO_BFF_CLIENT_IP_SECRET", raising=False)
        get_settings.cache_clear()


def test_s13_session_tokens_use_csprng_length():
    from backend.app.core.security import generate_token

    tokens = {generate_token() for _ in range(8)}
    assert len(tokens) == 8
    assert all(len(token) >= 32 for token in tokens)


def test_s20_email_login_is_case_insensitive_without_colliding_tenants(auth_environment):
    client, _factory, notifier = auth_environment
    payload = registration_payload(email="case.owner@example.com", company_name="Case Co")
    created = client.post("/api/v1/auth/register", json=payload)
    assert created.status_code == 201, created.text
    session = verify_and_login(client, notifier, "case.owner@example.com")
    assert session["access_token"]
    mixed = client.post(
        "/api/v1/auth/login",
        json={"email": "Case.Owner@Example.com", "password": payload["password"]},
    )
    client.cookies.clear()
    assert mixed.status_code == 200
    duplicate = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email="CASE.OWNER@example.com", company_name="Other Co"),
    )
    assert duplicate.status_code in {409, 422}


def test_s22_foreign_employee_update_is_denied(auth_environment):
    client, factory, notifier = auth_environment
    first = account(client, notifier, "idor-a@example.com", "IDOR A")
    second = account(client, notifier, "idor-b@example.com", "IDOR B")
    foreign_id = second["user"]["id"]
    denied = client.patch(
        f"/api/v1/employees/{foreign_id}",
        headers=headers(first),
        json={"job_title": "Intrus"},
    )
    assert denied.status_code in {403, 404}


def test_s04_google_oauth_state_rejects_tampering():
    from backend.app.routers.crm import _google_oauth_state, _verify_google_oauth_state

    tenant_id = uuid4()
    user_id = uuid4()
    state = _google_oauth_state(tenant_id, user_id, "test-secret")
    payload = _verify_google_oauth_state(state, "test-secret")
    assert payload["tenant_id"] == str(tenant_id)
    with pytest.raises(Exception):
        _verify_google_oauth_state(f"{state}tampered", "test-secret")


def test_s07_login_rejects_oversized_email_without_hanging(auth_environment):
    client, _factory, _notifier = auth_environment
    started = datetime.now(timezone.utc)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": ("a" * 4000) + "@example.com", "password": "short"},
    )
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    assert response.status_code in {401, 422}
    assert elapsed < 5


def test_s09_woocommerce_private_store_url_is_rejected():
    import asyncio

    from backend.app.connectors.woocommerce import (
        WooCommerceAuthenticationError,
        WooCommerceConnector,
    )

    async def resolve_private(_hostname: str):
        return ("127.0.0.1",)

    connector = WooCommerceConnector(
        callback_uri="https://api.avenqo.test/callback",
        return_uri="https://app.avenqo.test/connections",
        webhook_uri="https://api.avenqo.test/webhook",
        resolve_host=resolve_private,
    )
    with pytest.raises(WooCommerceAuthenticationError):
        asyncio.run(connector._validate_remote_host("https://internal.example"))


def test_s10_global_intelligence_snapshot_is_not_shared_cache(auth_environment):
    client, _factory, notifier = auth_environment
    login = account(client, notifier, "cache-owner@example.com", "Cache Co")
    response = client.get("/api/v1/global-intelligence/snapshot", headers=headers(login))
    assert response.status_code in {200, 403}
    if response.status_code == 200:
        assert "no-store" in response.headers.get("Cache-Control", "")


def test_s14_refresh_or_access_token_is_rejected_after_expiry():
    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": str(uuid4()),
            "tenant_id": str(uuid4()),
            "session_id": str(uuid4()),
            "jti": str(uuid4()),
            "iat": datetime.now(timezone.utc) - timedelta(hours=2),
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
            "iss": settings.auth_jwt_issuer,
            "aud": settings.auth_jwt_audience,
            "type": "access",
        },
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )
    with pytest.raises(ValueError):
        decode_access_token(expired)


def test_s15_corrupted_mfa_ciphertext_is_rejected():
    from cryptography.fernet import InvalidToken

    from backend.app.services.totp import decrypt_mfa_secret, encrypt_mfa_secret

    token = encrypt_mfa_secret("JBSWY3DPEHPK3PXP")
    with pytest.raises(InvalidToken):
        decrypt_mfa_secret(token[:-4] + "AAAA")


def test_s16_register_cannot_inject_platform_privileges(auth_environment):
    client, factory, _notifier = auth_environment
    payload = registration_payload(email="proto@example.com", company_name="Proto Co")
    payload["is_platform_admin"] = True
    payload["role"] = "platform_admin"
    created = client.post("/api/v1/auth/register", json=payload)
    assert created.status_code in {201, 422}
    if created.status_code == 201:
        from backend.app.models.user import User
        from sqlalchemy import select

        with factory() as db:
            user = db.scalar(select(User).where(User.email == "proto@example.com"))
            assert user is not None
            assert getattr(user, "is_platform_admin", False) is False
            assert str(getattr(user, "role", "")).lower() not in {"platform_admin", "super_admin"}


def test_s17_company_name_is_stored_as_literal_template_text(auth_environment):
    from backend.app.models.company import Company
    from sqlalchemy import select

    client, factory, _notifier = auth_environment
    name = "{{7*7}}"
    created = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email="tpl@example.com", company_name=name),
    )
    assert created.status_code == 201, created.text
    with factory() as db:
        company = db.scalar(select(Company).where(Company.name == name))
        assert company is not None
        assert company.name == name


def test_s18_office_xml_parser_disables_entities():
    import inspect

    from backend.app.services import document_original_preview

    source = inspect.getsource(document_original_preview)
    assert "resolve_entities=False" in source
    assert "no_network=True" in source


def test_s21_sql_injection_login_payload_does_not_authenticate(auth_environment):
    client, _factory, _notifier = auth_environment
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com' OR '1'='1", "password": "' OR 1=1 --"},
    )
    assert response.status_code in {401, 422}


def test_s23_api_sets_browser_security_headers(auth_environment):
    client, _factory, _notifier = auth_environment
    response = client.get("/api/v1/health")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_s25_wrong_password_does_not_open_a_session(auth_environment):
    client, _factory, notifier = auth_environment
    payload = registration_payload(email="brute@example.com", company_name="Brute Co")
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    verify_and_login(client, notifier, "brute@example.com")
    client.cookies.clear()
    for _ in range(5):
        failed = client.post(
            "/api/v1/auth/login",
            json={"email": "brute@example.com", "password": "definitely-wrong-password"},
        )
        assert failed.status_code == 401
        assert "access_token" not in failed.json()


def test_s26_stripe_webhook_without_signature_is_rejected(auth_environment):
    client, _factory, _notifier = auth_environment
    response = client.post("/api/v1/billing/webhook", content=b"{}")
    assert response.status_code in {400, 503}


def test_s27_no_live_credentials_in_tracked_files():
    from tests.security.test_no_committed_secrets import test_no_live_credentials_in_tracked_files as scan

    scan()


@pytest.mark.asyncio
async def test_s19_voice_websocket_rejects_missing_credentials():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from backend.app.routers import ai_voice

    websocket = SimpleNamespace(headers={}, close=AsyncMock())
    await ai_voice._stream_session(websocket, uuid4(), SimpleNamespace(), None)
    websocket.close.assert_awaited_once_with(code=4401)


def test_s24_branding_upload_rejects_plain_text(auth_environment):
    client, _factory, notifier = auth_environment
    login = account(client, notifier, "upload-owner@example.com", "Upload Co")
    response = client.post(
        "/api/v1/onboarding/upload-asset",
        headers=headers(login),
        files={"file": ("logo.txt", b"not an allowed image document", "text/plain")},
    )
    assert response.status_code in {400, 415, 422}
    oversized = client.post(
        "/api/v1/onboarding/upload-asset",
        headers=headers(login),
        files={"file": ("logo.png", b"x" * (5 * 1024 * 1024 + 1), "image/png")},
    )
    assert oversized.status_code in {400, 413, 422}


def test_s28_public_voice_cannot_read_private_sales_or_invoices():
    from backend.app.voice.caller_scope import public_voice_tool_allowed

    assert public_voice_tool_allowed("get_business_info") is True
    assert public_voice_tool_allowed("get_sales_summary") is False
    assert public_voice_tool_allowed("get_unpaid_invoices") is False


def test_s29_sqlite_backup_restores_fixture_rows(tmp_path):
    import sqlite3
    from types import SimpleNamespace

    from backend.app.services.backup_service import BackupService

    source = tmp_path / "source.db"
    restored = tmp_path / "restored.db"
    connection = sqlite3.connect(source)
    connection.execute("CREATE TABLE fixture (id INTEGER PRIMARY KEY, label TEXT)")
    connection.execute("INSERT INTO fixture(label) VALUES ('kept')")
    connection.commit()
    connection.close()

    settings = SimpleNamespace(
        database_url=f"sqlite:///{source}",
        backup_database_url=None,
        environment="test",
        app_version="test",
        backup_root=str(tmp_path / "backups"),
        backup_retention_days=7,
        backup_s3_enabled=False,
        artifact_root=str(tmp_path / "artifacts"),
    )
    (tmp_path / "artifacts").mkdir()
    service = BackupService(settings)
    metadata = service.create_backup()
    service.restore_backup(metadata.backup_id, f"sqlite:///{restored}")
    restored_db = sqlite3.connect(restored)
    try:
        rows = restored_db.execute("SELECT label FROM fixture").fetchall()
    finally:
        restored_db.close()
    assert rows == [("kept",)]
