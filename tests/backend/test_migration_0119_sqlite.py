from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
REVISION = "0119_company_subsector_code"


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'm0119.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_0119_adds_nullable_subsector_without_backfilling_existing_companies(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "0118_company_ai_analysis_mode")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, country, timezone, industry, subscription_plan, status, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000dd', 'Existing', 'existing-0119', 'existing-0119@example.test', 'Canada', "
            "'America/Toronto', 'Retail', 'professional', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
    command.upgrade(config, REVISION)
    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    columns = {column["name"]: column for column in inspector.get_columns("companies")}
    assert "subsector_code" in columns
    assert columns["subsector_code"]["nullable"] is True
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == REVISION
        assert connection.execute(text(
            "SELECT subsector_code FROM companies WHERE slug = 'existing-0119'"
        )).scalar_one() is None
    command.downgrade(config, "0118_company_ai_analysis_mode")
    with engine.connect() as connection:
        assert "subsector_code" in {column["name"] for column in inspect(engine).get_columns("companies")}
