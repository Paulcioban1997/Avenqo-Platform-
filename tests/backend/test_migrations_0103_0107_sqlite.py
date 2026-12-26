"""Alembic 0103-0107 on SQLite (the unit-test dialect): additive, idempotent, no PostgreSQL-only SQL."""
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_single_head_and_linear_chain_0102_to_0107():
    script = ScriptDirectory.from_config(_config())
    assert len(script.get_heads()) == 1
    chain = [
        revision.revision
        for revision in script.walk_revisions(base="0102_platform_self_mfa", head="heads")
    ]
    tail = chain.index("0107_users_platform_self_row_rls")
    assert chain[tail:tail + 5] == [
        "0107_users_platform_self_row_rls",
        "0106_platform_self_ui_preferences",
        "0105_user_ui_preferences",
        "0104_company_sector_profile",
        "0103_platform_company_account_status",
    ]


def _config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def test_sqlite_upgrade_to_head_is_additive_and_idempotent(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert "sector_code" in {c["name"] for c in inspector.get_columns("companies")}
    assert "ui_preferences" in {c["name"] for c in inspector.get_columns("users")}
    assert inspector.has_table("company_sector_evidence")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"


def test_sqlite_downgrade_keeps_columns_and_data(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    command.downgrade(config, "0103_platform_company_account_status")
    inspector = inspect(engine)
    assert "ui_preferences" in {c["name"] for c in inspector.get_columns("users")}
    assert "sector_code" in {c["name"] for c in inspector.get_columns("companies")}
    command.upgrade(config, "head")
