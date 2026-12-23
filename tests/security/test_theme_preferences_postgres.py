"""Theme preferences (migration 0105) under the real PostgreSQL roles.

SQLite cannot see column grants or RLS, so the personal-chrome route is
exercised here for both a tenant user (avenqo_app) and a Super Admin
(avenqo_platform), the two identities the allowlist lets through.
"""
import os
import secrets
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)


@pytest.fixture(scope="module")
def theme_pg():
    from backend.app.models import Company, User, UserRole

    admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
    assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    name = "avenqo_theme_prefs_" + uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    target = admin_url.set(database=name)
    previous = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = target.render_as_string(hide_password=False)
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    engine = create_engine(target)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64) PRIMARY KEY)"))
        command.upgrade(config, "head")
        with Session(engine) as db:
            company = Company(
                name="Theme Fixture", slug="theme-fixture", email="theme@example.test",
                country="CA", timezone="America/Montreal", industry="Garage", subscription_plan="base",
            )
            db.add(company)
            db.flush()
            owner = User(
                company_id=company.id, first_name="Tenant", last_name="Owner",
                email="tenant-owner@example.test", password_hash=secrets.token_hex(32),
                role=UserRole.OWNER, is_active=True,
            )
            operator = User(
                company_id=company.id, first_name="Platform", last_name="Owner",
                email="platform-owner@example.test", password_hash=secrets.token_hex(32),
                role=UserRole.OWNER, is_active=True, is_platform_admin=True,
                platform_role="PLATFORM_SUPER_ADMIN",
            )
            db.add_all([owner, operator])
            db.commit()
            ids = {"owner": owner.id, "operator": operator.id, "company": company.id}
        yield engine, ids
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _client(engine, user_id, who):
    from backend.app.database import get_db
    from backend.app.dependencies.auth import get_auth_service
    from backend.app.models import User
    from backend.app.routers import theme_preferences

    app = FastAPI()
    app.include_router(theme_preferences.router, prefix="/api/v1")

    def database():
        session = Session(engine, expire_on_commit=False)
        try:
            yield session
        finally:
            session.rollback()
            session.close()

    def auth_service(db: Session = Depends(get_db)):
        return SimpleNamespace(authenticate=lambda token: (SimpleNamespace(), db.get(User, user_id)))

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_auth_service] = auth_service
    client = TestClient(app, raise_server_exceptions=True)
    client.headers["Authorization"] = "Bearer test-only"
    return client


@pytest.mark.parametrize("who", ["owner", "operator"])
def test_theme_preference_round_trip_under_real_role(theme_pg, who):
    engine, ids = theme_pg
    with _client(engine, ids[who], who) as client:
        saved = client.put("/api/v1/theme-preferences", json={"theme_id": "midnight_gold", "toggle_favorite": "midnight_gold"})
        assert saved.status_code == 200, saved.text
        assert saved.json()["theme_id"] == "midnight_gold"
        loaded = client.get("/api/v1/theme-preferences")
        assert loaded.status_code == 200, loaded.text
        assert loaded.json()["theme_id"] == "midnight_gold"
        assert loaded.json()["favorite_theme_ids"] == ["midnight_gold"]
