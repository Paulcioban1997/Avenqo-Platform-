"""Alembic 0109/0110 (PMC metrics) on SQLite: additive, idempotent, data kept on downgrade."""
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[2]
TABLES = {
    "platform_mrr_snapshots": {"period", "provenance", "currency", "closing_mrr_minor", "arr_minor", "by_plan"},
    "platform_ai_credit_snapshots": {"period", "provenance", "credits_used"},
    "platform_health_probes": {"component", "status", "latency_ms", "error_code", "source", "probed_at"},
    "platform_incidents": {"component", "severity", "status", "started_at", "resolved_at", "failed_probes"},
}


@pytest.fixture
def sqlite_config(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'pmc.db'}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config, create_engine(url)


def test_0109_and_0110_extend_the_single_linear_chain():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["0143_finance_cpa_mandates"]
    chain = [r.revision for r in script.walk_revisions(base="0108_platform_statistics_provenance", head="heads")]
    assert chain == [
        "0143_finance_cpa_mandates",
        "0142_membership_permission_scope",
        "0141_finance_journal",
        "0140_vendor_invoice_provenance",
        "0139_super_admin_notifications_and_esignature",
        "0138_platform_contract_review_and_academy",
        "0137_platform_company_metrics_and_grants",
        "0136_universal_pos_restaurant_engine",
        "0135_master_autonomous_erp_governance",
        "0134_master_erp_procurement_projects_manufacturing",
        "0133_phase93_ai_provider_controls_and_backup_grants",
        "0132_phase92c_classification_and_ai_circuits",
        "0131_phase91_invitation_resolver_rpc", "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls", "0129_phase9_recovery_workforce_trash_billing_mode",
        "0128_phase84_ai_financial_intelligence_rpc",
        "0127_fix_phase82_force_rls",
        "0126_phase82_eligibility_and_ai_budgets",
        "0125_phase8_worldwide_catalogs_and_trial_lifecycle",
        "0124_phase7_workforce_tasks_and_skills",
        "0123_phase5b_whitelabel_receipts_document_vault",
        "0122_phase5a_enterprise_config_my_day",
        "0121_phase5_sector_engine_transport_pharmacy",
        "0120_align_ai_credit_pack_offers",
        "0119_company_subsector_code",
        "0118_company_ai_analysis_mode",
        "0117_acquired_monthly_ai_credits",
        "0116_billing_addons_and_price_schedule",
        "0115_ai_credit_internal_limits", "0114_mfa_replay_reports_to", "0113_scheduler_opt_in_retry", "0112_crm_reservation_tables", "0111_platform_notifications_rls",
        "0110_platform_health_probes", "0109_platform_mrr_snapshots", "0108_platform_statistics_provenance",
    ]


def test_upgrade_creates_platform_only_tables_without_company_id(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    inspector = inspect(engine)
    for table, expected in TABLES.items():
        columns = {c["name"] for c in inspector.get_columns(table)}
        assert expected <= columns, table
        assert "company_id" not in columns, table
    assert {i["name"] for i in inspector.get_indexes("platform_health_probes")} >= {
        "ix_platform_health_probes_probed_at", "ix_platform_health_probes_component_time",
    }
    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("platform_mrr_snapshots")}
    assert ("period", "provenance", "currency") in unique


def test_downgrade_is_non_destructive_and_reupgrade_is_idempotent(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO platform_health_probes (id, component, status, source, probed_at) "
            "VALUES ('00000000-0000-0000-0000-000000000001', 'database', 'ok', 'api_internal', CURRENT_TIMESTAMP)"
        ))
    command.downgrade(config, "0108_platform_statistics_provenance")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0108_platform_statistics_provenance"
        )
        assert connection.execute(text("SELECT count(*) FROM platform_health_probes")).scalar_one() == 1
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM platform_health_probes")).scalar_one() == 1
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0143_finance_cpa_mandates"
        )


def test_status_checks_reject_invalid_values(sqlite_config):
    config, engine = sqlite_config
    command.upgrade(config, "head")
    with pytest.raises(Exception):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO platform_health_probes (id, component, status, source, probed_at) "
                "VALUES ('00000000-0000-0000-0000-000000000002', 'api', 'fine', 'external_cron', CURRENT_TIMESTAMP)"
            ))

