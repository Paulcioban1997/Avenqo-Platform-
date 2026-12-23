"""Allow a platform identity to manage only its own MFA material."""

from alembic import op
import sqlalchemy as sa

revision = "0102_platform_self_mfa"
down_revision = "0101_platform_reconciliation_proof"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text(
        "GRANT SELECT (id, company_id, email, mfa_enabled, mfa_secret_encrypted, mfa_recovery_hashes) "
        "ON users TO avenqo_platform"
    ))
    bind.execute(sa.text(
        "GRANT UPDATE (mfa_enabled, mfa_secret_encrypted, mfa_recovery_hashes) "
        "ON users TO avenqo_platform"
    ))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_self_mfa ON users"))
    bind.execute(sa.text("""
        CREATE POLICY platform_self_mfa ON users
        FOR ALL TO avenqo_platform
        USING (
          is_platform_admin
          AND id::text = current_setting('app.current_user_id', true)
        )
        WITH CHECK (
          is_platform_admin
          AND id::text = current_setting('app.current_user_id', true)
        )
    """))
    # 0094's restrictive policy must admit the same exact self row; the
    # column-level grants above still make every non-MFA mutation impossible.
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON users"))
    bind.execute(sa.text("""
        CREATE POLICY platform_business_deny ON users
        AS RESTRICTIVE FOR ALL TO PUBLIC
        USING (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
          OR (
            is_platform_admin
            AND id::text = current_setting('app.current_user_id', true)
          )
        )
        WITH CHECK (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
          OR (
            is_platform_admin
            AND id::text = current_setting('app.current_user_id', true)
          )
        )
    """))
    bind.execute(sa.text(
        "GRANT INSERT (id, actor_user_id, action, target_type, target_id, company_id, safe_metadata, created_at) "
        "ON audit_log_entries TO avenqo_platform"
    ))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_self_mfa_audit ON audit_log_entries"))
    bind.execute(sa.text("""
        CREATE POLICY platform_self_mfa_audit ON audit_log_entries
        FOR INSERT TO avenqo_platform
        WITH CHECK (
          actor_user_id::text = current_setting('app.current_user_id', true)
          AND action IN ('mfa_enabled', 'mfa_disabled')
        )
    """))
    # 0094's restrictive deny remains authoritative for every other platform
    # write, while admitting only the two self-security audit actions above.
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON audit_log_entries"))
    bind.execute(sa.text("""
        CREATE POLICY platform_business_deny ON audit_log_entries
        AS RESTRICTIVE FOR ALL TO PUBLIC
        USING (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
          OR (
            actor_user_id::text = current_setting('app.current_user_id', true)
            AND action IN ('mfa_enabled', 'mfa_disabled')
          )
        )
        WITH CHECK (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
          OR (
            actor_user_id::text = current_setting('app.current_user_id', true)
            AND action IN ('mfa_enabled', 'mfa_disabled')
          )
        )
    """))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_self_mfa ON users"))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_self_mfa_audit ON audit_log_entries"))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON users"))
    bind.execute(sa.text("""
        CREATE POLICY platform_business_deny ON users
        AS RESTRICTIVE FOR ALL TO PUBLIC
        USING (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
        )
        WITH CHECK (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
        )
    """))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON audit_log_entries"))
    bind.execute(sa.text("""
        CREATE POLICY platform_business_deny ON audit_log_entries
        AS RESTRICTIVE FOR ALL TO PUBLIC
        USING (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
        )
        WITH CHECK (
          coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
        )
    """))
    bind.execute(sa.text(
        "REVOKE SELECT (id, company_id, email, mfa_enabled, mfa_secret_encrypted, mfa_recovery_hashes) "
        "ON users FROM avenqo_platform"
    ))
    bind.execute(sa.text(
        "REVOKE UPDATE (mfa_enabled, mfa_secret_encrypted, mfa_recovery_hashes) "
        "ON users FROM avenqo_platform"
    ))
    bind.execute(sa.text(
        "REVOKE INSERT (id, actor_user_id, action, target_type, target_id, company_id, safe_metadata, created_at) "
        "ON audit_log_entries FROM avenqo_platform"
    ))
