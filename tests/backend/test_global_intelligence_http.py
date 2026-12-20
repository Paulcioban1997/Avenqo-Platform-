"""HTTP isolation for transversal Global Data routes."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import Base, Company, User
from backend.main import create_application
from tests.backend.test_auth import RecordingNotifier, registration_payload, verify_and_login
from tests.subscription_helpers import activate_subscription_by_id


@pytest.fixture
def gi_env(tmp_path: Path) -> Generator[tuple[TestClient, RecordingNotifier], None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gi_http.db'}",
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


def _owner(client: TestClient, notifier: RecordingNotifier, email: str, company_name: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json=registration_payload(email=email, company_name=company_name),
    )
    assert res.status_code == 201, res.text
    session_data = verify_and_login(client, notifier, email)
    override = client.app.dependency_overrides[get_db]
    session = next(override())
    user = session.query(User).filter(User.email == email).one()
    company = session.get(Company, user.company_id)
    assert company is not None
    company.city = "Montreal"
    company.latitude = 45.5017
    company.longitude = -73.5673
    activate_subscription_by_id(session, user.company_id)
    session.close()
    return {"Authorization": f"Bearer {session_data['access_token']}"}


def test_snapshot_is_tenant_scoped_and_export_omits_foreign_sites(gi_env):
    client, notifier = gi_env
    headers_a = _owner(client, notifier, "gi-a@example.com", "GI Tenant A")
    headers_b = _owner(client, notifier, "gi-b@example.com", "GI Tenant B")

    snapshot_a = client.get("/api/v1/global-intelligence/snapshot", headers=headers_a)
    snapshot_b = client.get("/api/v1/global-intelligence/snapshot", headers=headers_b)
    assert snapshot_a.status_code == 200, snapshot_a.text
    assert snapshot_b.status_code == 200, snapshot_b.text
    names_a = {marker["name"] for marker in snapshot_a.json()["markers"]}
    names_b = {marker["name"] for marker in snapshot_b.json()["markers"]}
    assert "GI Tenant A" in names_a
    assert "GI Tenant B" not in names_a
    assert "GI Tenant B" in names_b
    assert snapshot_a.json()["scope"] == "tenant_authorized_geography"

    export = client.get("/api/v1/global-intelligence/export", headers=headers_a)
    assert export.status_code == 200
    body = export.text
    assert "GI Tenant A" in body
    assert "GI Tenant B" not in body
    assert "latitude" in body


def test_platform_operator_cannot_read_tenant_global_data(gi_env):
    client, notifier = gi_env
    headers = _owner(client, notifier, "gi-root@example.com", "GI Platform Co")
    override = client.app.dependency_overrides[get_db]
    session = next(override())
    user = session.query(User).filter(User.email == "gi-root@example.com").one()
    user.is_platform_admin = True
    session.commit()
    session.close()

    denied = client.get("/api/v1/global-intelligence/snapshot", headers=headers)
    assert denied.status_code == 403
    export = client.get("/api/v1/global-intelligence/export", headers=headers)
    assert export.status_code == 403
    locale = client.get("/api/v1/locale-preferences", headers=headers)
    assert locale.status_code == 200


def test_unknown_layer_is_rejected(gi_env):
    client, notifier = gi_env
    headers = _owner(client, notifier, "gi-layer@example.com", "GI Layer Co")
    response = client.get("/api/v1/global-intelligence/snapshot?layers=gps", headers=headers)
    assert response.status_code == 422
