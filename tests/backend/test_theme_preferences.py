"""Per-user premium theme preferences API."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import Base
from backend.main import create_application
from shared.themes.theme_catalog import ALL_30_THEMES, DEFAULT_THEME_ID
from tests.backend.test_auth import RecordingNotifier, registration_payload, verify_and_login


@pytest.fixture
def theme_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, RecordingNotifier], None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'theme_prefs.db'}",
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
    res = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email=email, company_name="Theme Co"),
    )
    assert res.status_code == 201, res.text
    session_data = verify_and_login(client, notifier, email)
    return {"Authorization": f"Bearer {session_data['access_token']}"}


def test_theme_preferences_select_favorite_and_persist(theme_env):
    client, notifier = theme_env
    headers = _register(client, notifier, "theme-owner@example.com")

    catalog = client.get("/api/v1/theme-preferences", headers=headers)
    assert catalog.status_code == 200
    body = catalog.json()
    assert body["catalog_count"] == 30
    assert len(body["catalog"]) == 30
    assert body["theme_id"] == DEFAULT_THEME_ID
    assert body["has_explicit_theme"] is False
    assert body["favorite_theme_ids"] == []

    target = ALL_30_THEMES[8]  # midnight_gold
    saved = client.put(
        "/api/v1/theme-preferences",
        headers=headers,
        json={"theme_id": target.id, "toggle_favorite": target.id},
    )
    assert saved.status_code == 200
    payload = saved.json()
    assert payload["theme_id"] == target.id
    assert payload["has_explicit_theme"] is True
    assert target.id in payload["favorite_theme_ids"]

    again = client.get("/api/v1/theme-preferences", headers=headers)
    assert again.status_code == 200
    assert again.json()["theme_id"] == target.id
    assert target.id in again.json()["favorite_theme_ids"]

    toggled = client.put(
        "/api/v1/theme-preferences",
        headers=headers,
        json={"toggle_favorite": target.id},
    )
    assert toggled.status_code == 200
    assert target.id not in toggled.json()["favorite_theme_ids"]


def test_theme_preferences_reject_unknown_theme(theme_env):
    client, notifier = theme_env
    headers = _register(client, notifier, "theme-bad@example.com")
    response = client.put(
        "/api/v1/theme-preferences",
        headers=headers,
        json={"theme_id": "not_a_real_theme"},
    )
    assert response.status_code == 400


def test_all_thirty_themes_round_trip_preference(theme_env):
    client, notifier = theme_env
    headers = _register(client, notifier, "theme-all@example.com")
    for theme in ALL_30_THEMES:
        response = client.put(
            "/api/v1/theme-preferences",
            headers=headers,
            json={"theme_id": theme.id},
        )
        assert response.status_code == 200, theme.id
        assert response.json()["theme_id"] == theme.id
        assert response.json()["theme"]["primary_color"] == theme.primary_color


def test_platform_admin_can_read_and_persist_theme_preference(theme_env):
    from backend.app.models import User

    client, notifier = theme_env
    email = "theme-root@example.com"
    headers = _register(client, notifier, email)
    override = client.app.dependency_overrides[get_db]
    session = next(override())
    user = session.query(User).filter(User.email == email).one()
    user.is_platform_admin = True
    session.commit()
    session.close()

    target = ALL_30_THEMES[29]
    saved = client.put("/api/v1/theme-preferences", headers=headers, json={"theme_id": target.id})
    assert saved.status_code == 200, saved.text
    reread = client.get("/api/v1/theme-preferences", headers=headers)
    assert reread.status_code == 200
    assert reread.json()["theme_id"] == target.id
    assert reread.json()["has_explicit_theme"] is True
