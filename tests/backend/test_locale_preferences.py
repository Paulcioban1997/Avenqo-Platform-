"""Per-employee interface language stored on ui_preferences."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import Base, User
from backend.main import create_application
from tests.backend.test_auth import RecordingNotifier, registration_payload, verify_and_login
from tests.subscription_helpers import activate_subscription_by_id


@pytest.fixture
def locale_env(tmp_path: Path) -> Generator[tuple[TestClient, RecordingNotifier], None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'locale_prefs.db'}",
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
        yield client, notifier


def _register(client: TestClient, notifier: RecordingNotifier, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/register", json=registration_payload(email=email, company_name="Locale Co"))
    assert res.status_code == 201, res.text
    session_data = verify_and_login(client, notifier, email)
    override = client.app.dependency_overrides[get_db]
    session = next(override())
    user = session.query(User).filter(User.email == email).one()
    activate_subscription_by_id(session, user.company_id)
    session.close()
    return {"Authorization": f"Bearer {session_data['access_token']}"}


def test_employee_locale_persists_without_rewriting_company_language(locale_env):
    client, notifier = locale_env
    headers = _register(client, notifier, "locale-owner@example.com")
    before = client.get("/api/v1/auth/me", headers=headers)
    assert before.status_code == 200
    company_language = before.json()["company"].get("preferred_language")

    empty = client.get("/api/v1/locale-preferences", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["has_explicit_locale"] is False

    saved = client.put("/api/v1/locale-preferences", headers=headers, json={"locale": "ja"})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"locale": "ja", "has_explicit_locale": True}

    after = client.get("/api/v1/auth/me", headers=headers)
    assert after.json()["company"].get("preferred_language") == company_language

    rejected = client.put("/api/v1/locale-preferences", headers=headers, json={"locale": "xx-not-a-locale"})
    assert rejected.status_code == 422


def test_theme_save_preserves_employee_locale(locale_env):
    client, notifier = locale_env
    headers = _register(client, notifier, "locale-theme@example.com")
    saved = client.put("/api/v1/locale-preferences", headers=headers, json={"locale": "de"})
    assert saved.status_code == 200
    theme = client.put("/api/v1/theme-preferences", headers=headers, json={"theme_id": "midnight_gold"})
    assert theme.status_code == 200, theme.text
    again = client.get("/api/v1/locale-preferences", headers=headers)
    assert again.json()["locale"] == "de"
