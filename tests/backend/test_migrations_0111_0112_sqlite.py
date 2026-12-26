"""Alembic 0111/0112 on SQLite: additive, idempotent, model-compatible, data kept."""
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from backend.app.models import Base

ROOT = Path(__file__).resolve().parents[2]
TABLES = ("crm_leads", "crm_contacts", "crm_opportunities", "crm_activities", "product_reservations")


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'crm.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_0112_creates_the_five_tables_matching_the_models(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "0111_platform_notifications_rls")
    assert not set(TABLES) & set(inspect(engine).get_table_names())
    command.upgrade(config, "head")
    inspector = inspect(engine)
    for name in TABLES:
        model = Base.metadata.tables[name]
        columns = {c["name"]: c for c in inspector.get_columns(name)}
        assert set(columns) == {c.name for c in model.columns}, name
        assert columns["company_id"]["nullable"] is False, name
        for column in model.columns:
            assert columns[column.name]["nullable"] == column.nullable, (name, column.name)
        assert {i["name"] for i in inspector.get_indexes(name)} >= {i.name for i in model.indexes}, name
        company_fk = [fk for fk in inspector.get_foreign_keys(name) if fk["constrained_columns"] == ["company_id"]]
        assert company_fk and company_fk[0]["referred_table"] == "companies", name
        assert company_fk[0]["options"].get("ondelete") == "CASCADE", name
    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("product_reservations")}
    assert ("company_id", "reference_code") in unique


def test_0112_is_idempotent_keeps_existing_tables_and_rows(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "0111_platform_notifications_rls")
    company_id = uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO companies (id, name, slug, email, billing_email, country, timezone, business_hours, industry, "
            "region, company_size, preferred_language, currency_code, subscription_plan, status, created_at, updated_at) "
            "VALUES (:id, 'Legacy', 'legacy', 'legacy@example.test', 'legacy@example.test', 'CA', 'UTC', '{}', "
            "'Retail', 'North America', '1-10', 'fr', 'CAD', 'base', 'ACTIVE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ), {"id": company_id})
    for name in ("crm_leads", "product_reservations"):
        Base.metadata.tables[name].create(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO crm_leads (id, company_id, first_name, last_name, email, source, status, score, "
            "estimated_value, conversion_probability, extra_data) "
            "VALUES (:id, :cid, 'A', 'B', 'a@example.test', 'web', 'new', 50, 0, 0.2, '{}')"
        ), {"id": uuid4().hex, "cid": company_id})
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 1
    assert set(TABLES) <= set(inspect(engine).get_table_names())


def test_downgrade_keeps_business_tables_and_notifications(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    command.downgrade(config, "0110_platform_health_probes")
    tables = set(inspect(engine).get_table_names())
    assert set(TABLES) <= tables and "platform_notifications" in tables
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"
        )
