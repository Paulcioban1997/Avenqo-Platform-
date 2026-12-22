from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
REVISION = "0118_company_ai_analysis_mode"


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'm0118.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_0118_defaults_unconsented_and_new_rows_to_classic_and_preserves_explicit_opt_in(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "0117_acquired_monthly_ai_credits")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, country, timezone, industry, subscription_plan, status, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000aa', 'Unconsented', 'unconsented-0118', 'unconsented@example.test', 'Canada', "
            "'America/Toronto', 'Retail', 'professional', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, country, timezone, industry, subscription_plan, status, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000bb', 'OptedIn', 'opted-in-0118', 'opted-in@example.test', 'Canada', "
            "'America/Toronto', 'Retail', 'professional', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO company_scheduler_opt_ins (company_id, job, enabled_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000bb', 'connector_ai_evaluation', CURRENT_TIMESTAMP)"
        ))
    command.upgrade(config, REVISION)
    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    assert "ai_analysis_mode" in {column["name"] for column in inspector.get_columns("companies")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == REVISION
        assert connection.execute(text(
            "SELECT ai_analysis_mode FROM companies WHERE slug = 'unconsented-0118'"
        )).scalar_one() == "classic"
        assert connection.execute(text(
            "SELECT ai_analysis_mode FROM companies WHERE slug = 'opted-in-0118'"
        )).scalar_one() == "proactive"
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, country, timezone, industry, subscription_plan, status, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000cc', 'New', 'new-0118', 'new@example.test', 'Canada', "
            "'America/Toronto', 'Retail', 'professional', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.commit()
        assert connection.execute(text(
            "SELECT ai_analysis_mode FROM companies WHERE slug = 'new-0118'"
        )).scalar_one() == "classic"
    command.downgrade(config, "0117_acquired_monthly_ai_credits")
    with engine.connect() as connection:
        assert "ai_analysis_mode" in {column["name"] for column in inspect(engine).get_columns("companies")}
