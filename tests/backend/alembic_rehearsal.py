"""Shared setup for Alembic rehearsals on SQLite files or the CI PostgreSQL URL."""

from __future__ import annotations

import os

import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def reset_postgres_schema(database_url: str) -> None:
    """Drop leftover objects so a rehearsal starts from an empty database."""

    if "postgresql" not in database_url:
        return
    engine = sa.create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(sa.text("DROP SCHEMA IF EXISTS public CASCADE"))
            connection.execute(sa.text("CREATE SCHEMA public"))
            connection.execute(sa.text("GRANT ALL ON SCHEMA public TO CURRENT_USER"))
            connection.execute(sa.text("GRANT ALL ON SCHEMA public TO public"))
    finally:
        engine.dispose()


def restore_alembic_head(database_url: str) -> None:
    """Leave the shared PostgreSQL test database at the current head."""

    if "postgresql" not in database_url:
        return
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    previous = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = database_url
    try:
        command.upgrade(config, "head")
    finally:
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous


def prepare_postgres_rehearsal(database_url: str) -> None:
    reset_postgres_schema(database_url)


def finish_postgres_rehearsal(database_url: str) -> None:
    reset_postgres_schema(database_url)
    restore_alembic_head(database_url)
