"""Remédiation post-Phase 34 — Alembic : migrations versionnées.

Couvre : migration sur base fraîche (upgrade head), stratégie de baseline pour
une base existante (stamp), et le cycle upgrade/downgrade entre deux
révisions (0001 -> 0002 -> 0001). N'utilise jamais la base de développement
réelle — toujours un fichier SQLite temporaire dédié.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterator

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

REPO_ROOT = Path(__file__).resolve().parents[2]


def _alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    os.environ["ALEMBIC_DATABASE_URL"] = database_url
    return config


@pytest.fixture
def temp_db_url(tmp_path: Path) -> Iterator[str]:
    db_path = tmp_path / "phase34_migrations.db"
    url = f"sqlite:///{db_path.as_posix()}"
    yield url
    os.environ.pop("ALEMBIC_DATABASE_URL", None)


def test_fresh_database_upgrade_head_creates_full_schema(temp_db_url: str) -> None:
    application_logger = logging.getLogger("backend.app.services.training_dispatcher")
    application_logger.disabled = False
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "head")

    engine = create_engine(temp_db_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    for expected in (
        "companies",
        "users",
        "billing_invoices",
        "audit_log_entries",
        "ai_conversations",
        "company_onboarding",
        "tenant_ai_credit_balances",
        "tenant_ai_provider_attempts",
        "tenant_ai_credit_reservations",
        "tenant_ai_credit_ledger",
        "ai_credit_purchases",
        "commerce_connections",
        "commerce_oauth_states",
        "normalized_commerce_records",
        "commerce_raw_snapshots",
        "commerce_webhook_receipts",
        "voice_caller_credentials",
        "voice_auth_sessions",
        "company_locale_profiles",
    ):
        assert expected in tables

    with engine.connect() as connection:
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == ScriptDirectory.from_config(config).get_current_head()
    number_columns = {column["name"] for column in inspector.get_columns("voice_phone_numbers")}
    assert {"provider_connection_id", "provider_order_id", "upfront_cost"}.issubset(number_columns)
    configuration_columns = {column["name"]: column for column in inspector.get_columns("voice_business_configs")}
    assert configuration_columns["retell_agent_id"]["nullable"]
    assert configuration_columns["retell_sip_uri"]["nullable"]
    assert configuration_columns["telnyx_phone_number"]["nullable"]
    call_columns = {column["name"] for column in inspector.get_columns("voice_calls")}
    assert {"locale", "pin_challenge_hash", "pin_challenge_expires_at"}.issubset(call_columns)
    attempt_columns = {column["name"] for column in inspector.get_columns("tenant_ai_provider_attempts")}
    assert {
        "user_id",
        "conversation_id",
        "agent_id",
        "module_id",
        "pricing_version",
        "avenqo_credits_reserved",
        "avenqo_credits_charged",
        "avenqo_credits_released",
        "cached_audio_input_units",
        "audio_input_seconds",
        "audio_input_cost_per_million_usd",
        "cached_audio_input_cost_per_million_usd",
        "audio_output_cost_per_million_usd",
        "audio_input_cost_per_second_usd",
    }.issubset(attempt_columns)
    assert "locale" in {column["name"] for column in inspector.get_columns("ai_conversations")}
    assert "ai_tool_confirmation_challenges" in inspector.get_table_names()
    assert "voice_central_sessions" in inspector.get_table_names()
    assert "last_audio_sequence" in {
        column["name"] for column in inspector.get_columns("voice_central_sessions")
    }
    voice_columns = {
        column["name"] for column in inspector.get_columns("voice_central_sessions")
    }
    assert {
        "detected_language",
        "detected_locale",
        "language_confidence",
        "previous_locale",
    }.issubset(voice_columns)
    receipt_columns = {
        column["name"]
        for column in inspector.get_columns("commerce_webhook_receipts")
    }
    assert "source_record_id" in receipt_columns
    assert application_logger.disabled is False


def test_sandbox_membership_revision_upgrades_to_current_head(temp_db_url: str) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0019_company_memberships")

    command.upgrade(config, "head")

    engine = create_engine(temp_db_url)
    with engine.connect() as connection:
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == ScriptDirectory.from_config(config).get_current_head()
    assert "company_memberships" in inspect(engine).get_table_names()


def test_current_production_head_upgrades_through_compatibility_merge(temp_db_url: str) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0035_voice_language_continuity")

    command.upgrade(config, "head")

    engine = create_engine(temp_db_url)
    with engine.connect() as connection:
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == ScriptDirectory.from_config(config).get_current_head()


def test_sandbox_schema_created_from_models_upgrades_idempotently(temp_db_url: str) -> None:
    from backend.app.models import Base

    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0019_company_memberships")
    engine = create_engine(temp_db_url)
    Base.metadata.create_all(engine)

    command.upgrade(config, "head")

    with engine.connect() as connection:
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == ScriptDirectory.from_config(config).get_current_head()

    inspector = inspect(engine)
    for table, expected in {
        "billing_invoices": {"stripe_livemode"},
        "ai_credit_purchases": {"stripe_livemode", "paid_at"},
        "billing_accounts": {"trial_started_at"},
        "companies": {"city", "latitude", "longitude", "platform_globe_visible"},
        "crm_addresses": {"latitude", "longitude"},
        "platform_company_classifications": {"company_id", "classification", "updated_at"},
        "platform_company_classification_events": {"company_id", "actor_user_id", "classification"},
    }.items():
        assert expected.issubset({column["name"] for column in inspector.get_columns(table)})
    assert "ix_platform_company_classification_events_company_id" in {
        index["name"] for index in inspector.get_indexes("platform_company_classification_events")
    }


def test_fresh_database_has_audit_log_indexes_after_upgrade(temp_db_url: str) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "head")

    engine = create_engine(temp_db_url)
    inspector = inspect(engine)
    index_names = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" in index_names
    assert "ix_audit_log_entries_company_id" in index_names


def test_upgrade_downgrade_cycle_between_revisions(temp_db_url: str) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0001_baseline_schema")

    engine = create_engine(temp_db_url)
    inspector = inspect(engine)
    assert "audit_log_entries" in inspector.get_table_names()
    index_names_before = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" not in index_names_before

    command.upgrade(config, "0002_audit_log_indexes")
    inspector = inspect(engine)
    index_names_after = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" in index_names_after

    command.downgrade(config, "0001_baseline_schema")
    inspector = inspect(engine)
    index_names_reverted = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" not in index_names_reverted


def test_canonical_data_layers_upgrade_and_downgrade(temp_db_url: str) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0016_connector_ai_evaluations")

    engine = create_engine(temp_db_url)
    assert "commerce_raw_snapshots" not in inspect(engine).get_table_names()

    command.upgrade(config, "0017_canonical_data_layers")
    inspector = inspect(engine)
    assert "commerce_raw_snapshots" in inspector.get_table_names()
    columns = {
        column["name"]
        for column in inspector.get_columns("normalized_commerce_records")
    }
    assert "source_snapshot_id" in columns

    command.downgrade(config, "0016_connector_ai_evaluations")
    inspector = inspect(engine)
    assert "commerce_raw_snapshots" not in inspector.get_table_names()
    columns = {
        column["name"]
        for column in inspector.get_columns("normalized_commerce_records")
    }
    assert "source_snapshot_id" not in columns


def test_existing_database_baseline_stamp_strategy(temp_db_url: str) -> None:
    """Simule une base Avenqo EXISTANTE (créée via `Base.metadata.create_all()`
    avant l'introduction d'Alembic) : `stamp` doit permettre de continuer les
    migrations SANS jamais rejouer le DDL de création des tables déjà présentes."""

    engine = create_engine(temp_db_url)
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "0001_baseline_schema")
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alembic_version"))
    inspector = inspect(engine)
    assert "audit_log_entries" in inspector.get_table_names()

    # Le modèle actuel inclut déjà les index ajoutés par la migration 0002 (ils
    # ont été ajoutés au modèle EN MÊME TEMPS que la migration, pour rester
    # cohérents). Pour simuler fidèlement une base Phase 34 RÉELLEMENT
    # existante (créée AVANT cette remédiation, donc sans ces index), on les
    # supprime explicitement avant de tester la stratégie de stamp.
    with engine.begin() as connection:
        connection.execute(text("DROP INDEX IF EXISTS ix_audit_log_entries_created_at"))
        connection.execute(text("DROP INDEX IF EXISTS ix_audit_log_entries_company_id"))
    inspector = inspect(engine)
    index_names_before = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" not in index_names_before

    config = _alembic_config(temp_db_url)
    # Marque la base comme étant déjà au niveau du schéma baseline, SANS exécuter
    # le moindre CREATE TABLE (les tables existent déjà).
    command.stamp(config, "0001_baseline_schema")

    # Les futures migrations (ex. 0002) restent applicables normalement.
    command.upgrade(config, "head")
    inspector = inspect(engine)
    index_names_after = {idx["name"] for idx in inspector.get_indexes("audit_log_entries")}
    assert "ix_audit_log_entries_created_at" in index_names_after


def test_application_starts_after_migration(temp_db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _alembic_config(temp_db_url)
    command.upgrade(config, "head")

    # `backend.app.database.session.engine` est un singleton lié au module,
    # construit une seule fois à l'import — on ne peut pas le repointer via une
    # variable d'environnement après coup. On surcharge donc `get_db`
    # explicitement vers la base fraîchement migrée, comme les autres tests.
    monkeypatch.setenv("AUTH_JWT_SECRET", "d" * 32)
    from sqlalchemy.orm import sessionmaker

    from backend.app.config.settings import get_settings
    from backend.app.database import get_db
    from backend.main import create_application
    from fastapi.testclient import TestClient

    get_settings.cache_clear()
    migrated_engine = create_engine(temp_db_url)
    factory = sessionmaker(bind=migrated_engine, autoflush=False, expire_on_commit=False)

    app = create_application()

    def override_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        assert response.json()["database"] == "ok"
    get_settings.cache_clear()
