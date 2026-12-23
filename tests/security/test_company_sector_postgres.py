"""Company sector profile on real PostgreSQL: backfill, tenant RLS and platform grant.

SQLite cannot see RLS policies or column grants, so migration 0104 is rehearsed
here against an isolated database: legacy companies are created at 0103, then
upgraded to head.
"""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)

_LEGACY_COMPANY = text(
    "INSERT INTO companies (id, name, slug, email, billing_email, country, timezone, business_hours, industry, "
    "region, company_size, preferred_language, currency_code, subscription_plan, status, created_at, updated_at) "
    "VALUES (:id, :name, :slug, :email, :email, 'CA', 'America/Montreal', '{}', :industry, 'North America', "
    "'1-10', 'fr', 'CAD', 'base', 'ACTIVE', now(), now())"
)


@pytest.fixture(scope="module")
def sector_pg():
    admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
    assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    name = "avenqo_company_sector_" + uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    target = admin_url.set(database=name)
    previous = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = target.render_as_string(hide_password=False)
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    engine = create_engine(target)
    ids = {key: uuid4() for key in ("garage", "salon", "fitness", "unknown", "declared")}
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64) PRIMARY KEY)"))
        command.upgrade(config, "0103_platform_company_account_status")
        with engine.begin() as connection:
            for key, industry in (
                ("garage", "Automobile"),
                ("salon", "Salon de coiffure"),
                ("fitness", "Fitness"),
                ("unknown", "Fabrique de bougies artisanales"),
                ("declared", "Commerce"),
            ):
                connection.execute(_LEGACY_COMPANY, {
                    "id": ids[key], "name": "Legacy " + key, "slug": "legacy-" + key,
                    "email": f"legacy-{key}@example.test", "industry": industry,
                })
            connection.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(ids["declared"])})
            connection.execute(text(
                "INSERT INTO live_industry_profiles (id, company_id, sector_code, is_primary, is_active, "
                "kpi_config_json, workflow_config_json, operational_form_schema_json, created_at, updated_at) "
                "VALUES (:id, :cid, 'transport_logistics', true, true, '[]', '[]', '{}', now(), now())"
            ), {"id": uuid4(), "cid": ids["declared"]})
        command.upgrade(config, "head")
        yield engine, ids
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _profile_rows(connection, company_id):
    connection.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(company_id)})
    return connection.execute(text(
        "SELECT sector_code, industry_code, declared_source, is_primary, custom_name "
        "FROM live_industry_profiles WHERE company_id = :cid AND is_active ORDER BY is_primary DESC"
    ), {"cid": company_id}).all()


def test_backfill_keeps_existing_companies_working(sector_pg):
    engine, ids = sector_pg
    with engine.begin() as connection:
        codes = dict(connection.execute(text("SELECT id, sector_code FROM companies")).all())
        assert codes[ids["garage"]] == "auto"
        assert codes[ids["salon"]] == "beauty"
        assert codes[ids["fitness"]] == "fitness_gym"
        assert codes[ids["unknown"]] == "custom"
        # An existing engine row wins over the free text: never overwritten.
        assert codes[ids["declared"]] == "transport"

        assert _profile_rows(connection, ids["salon"])[0][:4] == ("hair_barbershop", "beauty", "backfill", True)
        assert _profile_rows(connection, ids["fitness"])[0][:2] == ("wellness_beauty", "fitness_gym")
        unknown = _profile_rows(connection, ids["unknown"])[0]
        assert unknown[1] == "custom" and unknown[4] == "Fabrique de bougies artisanales"
        declared = _profile_rows(connection, ids["declared"])
        assert len(declared) == 1 and declared[0][:3] == ("transport_logistics", "transport", "backfill")
        industries = dict(connection.execute(text("SELECT id, industry FROM companies")).all())
        assert industries[ids["declared"]] == "Commerce"


def test_sector_evidence_is_isolated_per_tenant(sector_pg):
    engine, ids = sector_pg
    own, other = ids["garage"], ids["salon"]
    with engine.begin() as connection:
        for company_id in (own, other):
            connection.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(company_id)})
            connection.execute(text(
                "INSERT INTO company_sector_evidence (id, company_id, source_key, source_name, sector_code, industry_code, "
                "confidence, provenance_json, status) VALUES (:id, :cid, 'ds-1', 'Livraisons.csv', 'transport_logistics', "
                "'transport', 0.9, '{}', 'suggested')"
            ), {"id": uuid4(), "cid": company_id})

    with engine.connect() as connection:
        connection.execute(text("SET ROLE avenqo_app"))
        connection.execute(text("SELECT set_config('app.current_company_id', :cid, false)"), {"cid": str(own)})
        visible = connection.execute(text("SELECT company_id FROM company_sector_evidence")).scalars().all()
        assert visible == [own]
        assert connection.execute(text("SELECT count(*) FROM live_industry_profiles WHERE company_id = :cid"), {"cid": other}).scalar() == 0
        with pytest.raises(DBAPIError):
            connection.execute(text(
                "INSERT INTO company_sector_evidence (id, company_id, source_key, sector_code, industry_code, "
                "confidence, provenance_json, status) VALUES (:id, :cid, 'ds-2', 'retail', 'retail', 0.7, '{}', 'suggested')"
            ), {"id": uuid4(), "cid": other})
        connection.rollback()
        connection.execute(text("RESET ROLE"))


def test_platform_role_reads_sector_code_but_no_business_rows(sector_pg):
    from backend.app.services.tenant_rls import apply_platform_rls

    engine, ids = sector_pg
    with Session(engine) as db:
        apply_platform_rls(db, None)
        assert db.scalar(text("SELECT current_user")) == "avenqo_platform"
        codes = dict(db.execute(text("SELECT id, sector_code FROM companies")).all())
        assert codes[ids["garage"]] == "auto"
        for forbidden in (
            "SELECT * FROM company_sector_evidence",
            "SELECT industry_code FROM live_industry_profiles",
            "SELECT email FROM companies",
            "SELECT subsector_code FROM companies",
        ):
            with pytest.raises(DBAPIError) as denied:
                db.execute(text(forbidden))
            assert getattr(denied.value.orig, "pgcode", None) == "42501", forbidden
            db.rollback()
            apply_platform_rls(db, None)
