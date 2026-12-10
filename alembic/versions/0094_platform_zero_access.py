"""Separate platform SQL privileges from all tenant business data."""
from alembic import op
from sqlalchemy import inspect, text

revision = "0094_platform_zero_access"
down_revision = "0093_live_event_sequence_uniqueness"
branch_labels = depends_on = None

# Column grants are deliberate: never grant SELECT on the entire invoice,
# company or usage row (tax identifiers, line items and prompts are private).
SAFE_COLUMNS = {
    "companies": "id,name,country,industry,subscription_plan,created_at",
    "billing_accounts": "company_id,plan_code,status",
    "billing_invoices": "currency,amount_paid,status,paid_at",
    "tenant_ai_credit_balances": "company_id,monthly_period,monthly_used,purchased_balance",
    "company_modules": "company_id,module_id,status",
    "modules": "id,code",
}


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # Cluster roles and memberships are administrator preparation, never an
    # Alembic side effect. The supported avenqo_migrate identity is deliberately
    # NOCREATEROLE and must fail closed when preparation was skipped.
    prepared = bind.execute(text("""
        SELECT
          EXISTS (
            SELECT 1 FROM pg_roles
            WHERE rolname = 'avenqo_platform'
              AND NOT rolsuper AND NOT rolbypassrls AND NOT rolcreaterole
              AND NOT rolcreatedb AND NOT rolcanlogin
          )
          AND pg_has_role('avenqo_app', 'avenqo_platform', 'MEMBER')
          AND pg_has_role('avenqo_migrate', 'avenqo_platform', 'MEMBER')
    """)).scalar_one()
    if not prepared:
        raise RuntimeError("Platform role prerequisites were not prepared by an administrator")
    bind.execute(text("GRANT USAGE ON SCHEMA public TO avenqo_platform"))
    inspector = inspect(bind)
    # SECURITY DEFINER resolvers must not become a side door to private rows.
    # Application and migration services retain their explicit grants.
    functions = bind.execute(text("SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.prosecdef")).scalars().all()
    for signature in functions:
        bind.execute(text(f"REVOKE EXECUTE ON FUNCTION {signature} FROM PUBLIC, avenqo_platform"))
        bind.execute(text(f"GRANT EXECUTE ON FUNCTION {signature} TO avenqo_app, avenqo_migrate"))
    for table, columns in SAFE_COLUMNS.items():
        if inspector.has_table(table):
            bind.execute(text(f"GRANT SELECT ({columns}) ON {table} TO avenqo_platform"))
    # Additive restrictive policies also protect against accidentally reusing
    # the normal application role with a platform request context.
    for table in inspector.get_table_names(schema="public"):
        if not any(col["name"] == "company_id" for col in inspector.get_columns(table)):
            continue
        if table in {"users", "company_memberships", "auth_sessions"}:
            continue  # authentication precedes role binding; no SQL grants above
        has_rls = bind.execute(text("SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(:name)"), {"name": f"public.{table}"}).scalar()
        if not has_rls:
            continue  # No SQL grants for platform; preserve service semantics.
        quoted = bind.dialect.identifier_preparer.quote(table)
        if table in SAFE_COLUMNS:
            bind.execute(text(f"CREATE POLICY platform_metadata_read ON {quoted} FOR SELECT TO avenqo_platform USING (current_setting('app.platform_operator', true) = 'on')"))
        else:
            bind.execute(text(f"ALTER TABLE {quoted} FORCE ROW LEVEL SECURITY"))
            bind.execute(text(f"CREATE POLICY platform_business_deny ON {quoted} AS RESTRICTIVE FOR ALL TO PUBLIC USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in inspect(bind).get_table_names(schema="public"):
        quoted = bind.dialect.identifier_preparer.quote(table)
        bind.execute(text(f"DROP POLICY IF EXISTS platform_business_deny ON {quoted}"))
        bind.execute(text(f"DROP POLICY IF EXISTS platform_metadata_read ON {quoted}"))
    # Keep role and FORCE RLS; rollback never weakens existing tenant policies.
