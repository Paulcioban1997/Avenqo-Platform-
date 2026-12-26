from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
REVISION = "0113_scheduler_opt_in_retry"


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'm0113.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_0113_is_additive_idempotent_and_downgrade_is_non_destructive(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert inspector.has_table("company_scheduler_opt_ins")
    assert {c["name"] for c in inspector.get_columns("company_scheduler_opt_ins")} == {"company_id", "job", "enabled_at"}
    columns = {c["name"]: c for c in inspector.get_columns("commerce_connections")}
    assert "reconcile_failure_count" in columns

    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, country, timezone, industry, subscription_plan, status, created_at, updated_at) "
            "VALUES ('00000000-0000-0000-0000-0000000000aa', 'A', 'a-0113', 'a@example.test', 'Canada', 'America/Toronto', "
            "'Retail', 'professional', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO company_scheduler_opt_ins (company_id, job) "
            "VALUES ('00000000-0000-0000-0000-0000000000aa', 'commerce_reconciliation')"
        ))
    command.downgrade(config, "0112_crm_reservation_tables")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM company_scheduler_opt_ins")).scalar_one() == 1
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"
        assert connection.execute(text("SELECT count(*) FROM company_scheduler_opt_ins")).scalar_one() == 1
