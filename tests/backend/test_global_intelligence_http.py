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


def test_snapshot_overlays_stay_on_stored_company_coordinates(gi_env):
    client, notifier = gi_env
    headers = _owner(client, notifier, "gi-overlay@example.com", "GI Overlay Co")
    snapshot = client.get("/api/v1/global-intelligence/snapshot", headers=headers)
    assert snapshot.status_code == 200, snapshot.text
    overlays = snapshot.json()["overlays"]
    assert overlays["unavailable"]["revenue"] == "no_stored_coordinates_or_amounts"
    assert overlays["unavailable"]["sales"] == "no_stored_coordinates"
    assert overlays["zones"]
    assert all(item["precision"] == "stored_coordinate_centroid" for item in overlays["zones"])
    assert overlays["zones"][0]["latitude"] == 45.5017
    assert overlays["zones"][0]["longitude"] == -73.5673


def test_map_stream_is_tenant_scoped_and_private(gi_env):
    client, notifier = gi_env
    headers_a = _owner(client, notifier, "gi-stream-a@example.com", "GI Stream A")
    headers_b = _owner(client, notifier, "gi-stream-b@example.com", "GI Stream B")
    stream_a = client.get("/api/v1/global-intelligence/stream?once=true", headers=headers_a)
    stream_b = client.get("/api/v1/global-intelligence/stream?once=true", headers=headers_b)
    assert stream_a.status_code == 200, stream_a.text
    assert stream_b.status_code == 200, stream_b.text
    assert stream_a.headers["content-type"].startswith("text/event-stream")
    assert stream_a.headers["cache-control"] == "private, no-store"
    assert "event: snapshot" in stream_a.text
    assert "GI Stream A" in stream_a.text
    assert "GI Stream B" not in stream_a.text
    assert "GI Stream B" in stream_b.text
    assert "GI Stream A" not in stream_b.text


def test_platform_operator_cannot_open_map_stream(gi_env):
    client, notifier = gi_env
    headers = _owner(client, notifier, "gi-stream-root@example.com", "GI Stream Platform")
    override = client.app.dependency_overrides[get_db]
    session = next(override())
    user = session.query(User).filter(User.email == "gi-stream-root@example.com").one()
    user.is_platform_admin = True
    session.commit()
    session.close()
    denied = client.get("/api/v1/global-intelligence/stream?once=true", headers=headers)
    assert denied.status_code == 403


def _employee(client, notifier, owner_headers, email: str, role: str, password: str, job_title: str) -> dict[str, str]:
    created = client.post(
        "/api/v1/employees",
        json={
            "first_name": "Role",
            "last_name": role.title(),
            "email": email,
            "password": password,
            "role": role,
            "job_title": job_title,
        },
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    session_data = verify_and_login(client, notifier, email, password)
    return {"Authorization": f"Bearer {session_data['access_token']}"}


def test_analyst_reads_company_site_without_crm_layers(gi_env):
    client, notifier = gi_env
    owner = _owner(client, notifier, "gi-analyst-owner@example.com", "GI Analyst Co")
    analyst = _employee(client, notifier, owner, "gi-analyst@example.com", "analyst", "Analyst2026!", "Vice President")
    snapshot = client.get(
        "/api/v1/global-intelligence/snapshot?layers=sites,clients",
        headers=analyst,
    )
    assert snapshot.status_code == 200, snapshot.text
    payload = snapshot.json()
    assert any(marker["name"] == "GI Analyst Co" for marker in payload["markers"])
    assert payload["unavailable_layers"]["clients"] == "crm_module_or_permission_required"
    assert all(marker.get("layer") != "clients" for marker in payload["markers"])


def test_viewer_crm_layers_stay_hidden(gi_env):
    client, notifier = gi_env
    owner = _owner(client, notifier, "gi-viewer-owner@example.com", "GI Viewer Co")
    viewer = _employee(client, notifier, owner, "gi-viewer@example.com", "viewer", "Viewer2026!", "Board member, read only")
    snapshot = client.get(
        "/api/v1/global-intelligence/snapshot?layers=sites,clients,prospects,appointments",
        headers=viewer,
    )
    assert snapshot.status_code == 200, snapshot.text
    payload = snapshot.json()
    assert any(marker["name"] == "GI Viewer Co" for marker in payload["markers"])
    for layer in ("clients", "prospects", "appointments"):
        assert payload["unavailable_layers"][layer] == "crm_module_or_permission_required"
    assert all(marker.get("layer") in {None, "sites"} for marker in payload["markers"])
