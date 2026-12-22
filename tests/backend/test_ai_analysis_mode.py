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


class MockNotifier:
    email_delivery_configured = True

    def __init__(self) -> None:
        self.verification_tokens: dict[str, str] = {}

    def send_email_verification(self, email: str, token: str) -> None:
        self.verification_tokens[email] = token

    def send_password_reset(self, email: str, token: str) -> None:
        pass


@pytest.fixture
def api(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session], MockNotifier], None, None]:
    engine = create_engine(f"sqlite:///{tmp_path / 'ai-mode.db'}", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    notifier = MockNotifier()
    app = create_application()

    def override_db() -> Generator[Session, None, None]:
        session = sessions()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_account_notifier] = lambda: notifier
    with TestClient(app) as client:
        yield client, sessions, notifier


def _register(client: TestClient, notifier: MockNotifier, email: str) -> str:
    body = {
        "company_name": "Entreprise " + email.split("@")[0],
        "company_email": f"billing_{email}",
        "first_name": "Owner",
        "last_name": "Test",
        "email": email,
        "password": "Password123!",
        "country": "Canada",
        "timezone": "America/Toronto",
        "industry": "Commerce",
        "sector_code": "retail",
        "preferred_language": "fr",
    }
    res = client.post("/api/v1/auth/register", json=body)
    assert res.status_code == 201, res.text
    token = notifier.verification_tokens[email]
    assert client.post("/api/v1/auth/email/verify", json={"token": token}).status_code == 200
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    assert login.status_code == 200, login.text
    client.cookies.clear()
    return login.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_new_company_defaults_to_classic_and_refuses_automatic_evaluate(api) -> None:
    client, sessions, notifier = api
    token = _register(client, notifier, "owner@aimode.ca")
    profile = client.get("/api/v1/company/ai-analysis", headers=_auth(token)).json()
    assert profile["mode"] == "classic"
    assert profile["automatic_analysis"] is False
    assert profile["manual_analysis"] is False
    assert profile["can_edit"] is True
    with sessions() as session:
        user = session.query(User).filter_by(email="owner@aimode.ca").one()
        company = session.get(Company, user.company_id)
        assert company is not None
        assert company.ai_analysis_mode == "classic"
    refused = client.post("/api/v1/company/ai-analysis/evaluate", headers=_auth(token))
    assert refused.status_code == 409
    assert refused.json()["success"] is False


def test_owner_can_switch_to_on_demand_and_request_evaluation(api, monkeypatch) -> None:
    client, _sessions, notifier = api
    token = _register(client, notifier, "owner2@aimode.ca")
    updated = client.put(
        "/api/v1/company/ai-analysis",
        headers=_auth(token),
        json={"mode": "on_demand"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["mode"] == "on_demand"
    assert updated.json()["automatic_analysis"] is False
    assert updated.json()["manual_analysis"] is True

    class _Service:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def run_due_for_company(self, company_id):
            return 0

    monkeypatch.setattr("backend.app.routers.company_ai_analysis.ConnectorAIEvaluationService", _Service)
    ran = client.post("/api/v1/company/ai-analysis/evaluate", headers=_auth(token))
    assert ran.status_code == 200, ran.text
    assert ran.json() == {"claimed": 0, "status": "ok", "mode": "on_demand"}


def test_invalid_mode_is_rejected(api) -> None:
    client, _sessions, notifier = api
    token = _register(client, notifier, "owner3@aimode.ca")
    res = client.put("/api/v1/company/ai-analysis", headers=_auth(token), json={"mode": "silent"})
    assert res.status_code == 422
