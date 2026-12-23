from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_0094_has_no_cluster_role_mutation_for_restricted_migrator():
    source = (ROOT / "alembic/versions/0094_platform_zero_access.py").read_text()
    assert "CREATE ROLE avenqo_platform" not in source
    assert "ALTER ROLE avenqo_platform" not in source
    assert "GRANT avenqo_platform TO" not in source
    assert "Platform role prerequisites were not prepared" in source


def test_0077_has_no_cluster_role_mutation_for_restricted_migrator():
    source = (ROOT / "alembic/versions/0077_voice_resolver_bypass_rls.py").read_text()
    assert "CREATE ROLE avenqo_voice_resolver" not in source
    assert "ALTER ROLE avenqo_voice_resolver" not in source
    assert "GRANT USAGE ON SCHEMA" not in source
    assert "GRANT SELECT ON TABLE" not in source
    assert "has_schema_privilege(oid, 'public', 'CREATE')" in source
    assert "has_table_privilege(oid, 'public.voice_phone_numbers', 'SELECT')" in source
    assert "Voice resolver role prerequisites were not prepared" in source


def test_self_mfa_migration_is_column_scoped_and_user_bound():
    source = (ROOT / "alembic/versions/0102_platform_self_mfa.py").read_text()
    assert "GRANT SELECT (id, company_id, email, mfa_enabled" in source
    assert "GRANT UPDATE (mfa_enabled, mfa_secret_encrypted, mfa_recovery_hashes)" in source
    assert "id::text = current_setting('app.current_user_id', true)" in source
    assert "action IN ('mfa_enabled', 'mfa_disabled')" in source
    assert "DROP POLICY IF EXISTS platform_business_deny ON users" in source
    assert "GRANT SELECT ON users" not in source
    assert "GRANT UPDATE ON users" not in source
