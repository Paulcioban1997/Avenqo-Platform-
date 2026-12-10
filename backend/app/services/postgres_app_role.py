"""Named PostgreSQL roles for tenant RLS. Passwords and live DATABASE_URL stay out of this module."""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

APP_ROLE = "avenqo_app"
MIGRATE_ROLE = "avenqo_migrate"
OWNER_ROLE = "avenqo_owner"
PLATFORM_ROLE = "avenqo_platform"
VOICE_RESOLVER_ROLE = "avenqo_voice_resolver"

_CREATE_ROLES_SQL = """
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_owner') THEN
    CREATE ROLE avenqo_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  END IF;
  ALTER ROLE avenqo_owner WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_app') THEN
    CREATE ROLE avenqo_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  END IF;
  ALTER ROLE avenqo_app WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_migrate') THEN
    CREATE ROLE avenqo_migrate NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  END IF;
  ALTER ROLE avenqo_migrate WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform') THEN
    CREATE ROLE avenqo_platform NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  END IF;
  ALTER ROLE avenqo_platform WITH NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_voice_resolver') THEN
    CREATE ROLE avenqo_voice_resolver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION BYPASSRLS;
  END IF;
  ALTER ROLE avenqo_voice_resolver WITH NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION BYPASSRLS;
END
$$;
"""


def ensure_application_roles(connection: Connection) -> None:
    """Create non-superuser roles and DML grants. Does not enable LOGIN or rotate DATABASE_URL."""

    if connection.dialect.name != "postgresql":
        return
    actor = connection.execute(text("SELECT current_user")).scalar_one()
    if actor == MIGRATE_ROLE:
        # Revision 0058/0059 also calls this helper. The restricted migrator
        # cannot ALTER ROLE or GRANT role memberships; an administrator must
        # prepare these privileges before migration. Verify, then proceed.
        checks = (
            role_is_constrained(connection, MIGRATE_ROLE)
            and role_is_constrained(connection, APP_ROLE)
            and role_is_constrained(connection, PLATFORM_ROLE)
            and connection.execute(text(
                "SELECT pg_has_role('avenqo_migrate', 'avenqo_owner', 'USAGE')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT has_schema_privilege('avenqo_migrate', 'public', 'CREATE')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT has_schema_privilege('avenqo_owner', 'public', 'CREATE')"
            )).scalar_one()
            and not connection.execute(text(
                "SELECT pg_has_role('avenqo_app', 'avenqo_owner', 'MEMBER')"
            )).scalar_one()
            and not connection.execute(text(
                "SELECT has_schema_privilege('avenqo_app', 'public', 'CREATE')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT pg_has_role('avenqo_app', 'avenqo_platform', 'MEMBER')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT pg_has_role('avenqo_migrate', 'avenqo_platform', 'MEMBER')"
            )).scalar_one()
            and connection.execute(text("""
                SELECT EXISTS (
                  SELECT 1 FROM pg_roles
                  WHERE rolname = 'avenqo_voice_resolver'
                    AND NOT rolsuper AND rolbypassrls AND NOT rolcreaterole
                    AND NOT rolcreatedb AND NOT rolcanlogin
                )
            """)).scalar_one()
            and connection.execute(text(
                "SELECT pg_has_role('avenqo_migrate', 'avenqo_voice_resolver', 'MEMBER')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT has_schema_privilege('avenqo_voice_resolver', 'public', 'USAGE') "
                "AND has_schema_privilege('avenqo_voice_resolver', 'public', 'CREATE')"
            )).scalar_one()
            and connection.execute(text(
                "SELECT has_table_privilege('avenqo_voice_resolver', 'public.voice_phone_numbers', 'SELECT') "
                "AND has_table_privilege('avenqo_voice_resolver', 'public.voice_calls', 'SELECT')"
            )).scalar_one()
        )
        if not checks:
            raise RuntimeError("Restricted migration roles were not prepared by an administrator")
        return
    connection.execute(text(_CREATE_ROLES_SQL))
    connection.execute(text("GRANT avenqo_owner TO avenqo_migrate WITH INHERIT TRUE"))
    # Membership permits explicit SET ROLE only. avenqo_app/avenqo_migrate are
    # NOINHERIT, so platform metadata grants never bleed into normal sessions.
    connection.execute(text("GRANT avenqo_platform TO avenqo_app, avenqo_migrate"))
    # The migrator may transfer SECURITY DEFINER resolver ownership only after
    # administrator preparation. The runtime role never receives membership.
    connection.execute(text("GRANT avenqo_voice_resolver TO avenqo_migrate"))
    # PostgreSQL requires the new function owner to have CREATE on its schema.
    # This no-login role is reachable only by the migrator, which already has
    # schema CREATE; the runtime application role receives no membership.
    connection.execute(text("GRANT USAGE, CREATE ON SCHEMA public TO avenqo_voice_resolver"))
    connection.execute(text("GRANT USAGE, CREATE ON SCHEMA public TO avenqo_owner"))
    connection.execute(text("GRANT USAGE ON SCHEMA public TO avenqo_app"))
    connection.execute(text("GRANT USAGE, CREATE ON SCHEMA public TO avenqo_migrate"))
    database = connection.execute(text("SELECT current_database()")).scalar_one()
    connection.execute(text(f'GRANT CONNECT ON DATABASE "{database}" TO avenqo_app, avenqo_migrate'))
    inspector = inspect(connection)
    tables = inspector.get_table_names(schema="public")
    resolver_tables = [name for name in ("voice_phone_numbers", "voice_calls") if name in tables]
    if resolver_tables:
        quoted_resolver = ", ".join(f'"{name}"' for name in resolver_tables)
        connection.execute(text(
            f"GRANT SELECT ON {quoted_resolver} TO avenqo_voice_resolver"
        ))
    dml_tables = [name for name in tables if name != "alembic_version"]
    if dml_tables:
        quoted = ", ".join(f'"{name}"' for name in dml_tables)
        connection.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {quoted} TO avenqo_app, avenqo_migrate"))
    if "alembic_version" in tables:
        connection.execute(text("GRANT SELECT ON alembic_version TO avenqo_app"))
        connection.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON alembic_version TO avenqo_migrate"))
    sequences = inspector.get_sequence_names(schema="public") if hasattr(inspector, "get_sequence_names") else []
    if sequences:
        quoted_seq = ", ".join(f'"{name}"' for name in sequences)
        connection.execute(text(f"GRANT USAGE, SELECT ON SEQUENCE {quoted_seq} TO avenqo_app, avenqo_migrate"))
    connection.execute(text("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO avenqo_app, avenqo_migrate"))
    connection.execute(
        text(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO avenqo_app, avenqo_migrate"
        )
    )
    connection.execute(
        text(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            "GRANT USAGE, SELECT ON SEQUENCES TO avenqo_app, avenqo_migrate"
        )
    )
    connection.execute(
        text(
            "ALTER DEFAULT PRIVILEGES FOR ROLE avenqo_migrate IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO avenqo_app, avenqo_migrate"
        )
    )


_ISOLATED_HOSTS = frozenset({"localhost", "127.0.0.1"})


def application_database_url(admin_url: str, password: str, *, role: str = APP_ROLE) -> str:
    """Build a role-specific URL for isolated rehearsals. Never log the return value."""

    from sqlalchemy.engine import make_url

    parsed = make_url(admin_url)
    if parsed.host not in _ISOLATED_HOSTS:
        raise ValueError("application_database_url is isolated-host only")
    if role not in {APP_ROLE, MIGRATE_ROLE}:
        raise ValueError("unsupported role")
    return parsed.set(username=role, password=password).render_as_string(hide_password=False)


def role_is_constrained(connection: Connection, role_name: str) -> bool:
    row = connection.execute(
        text(
            "SELECT NOT rolsuper AND NOT rolbypassrls AND NOT rolcreaterole AND NOT rolcreatedb "
            "FROM pg_roles WHERE rolname = :name"
        ),
        {"name": role_name},
    ).scalar_one_or_none()
    return bool(row)
