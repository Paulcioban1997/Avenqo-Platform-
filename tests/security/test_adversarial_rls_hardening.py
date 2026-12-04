"""Adversarial RLS rehearsal in a newly created localhost database only."""
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from tests.security.isolated_postgres import require_isolated_admin_url


def test_postgres_adversarial_suite(monkeypatch):
    # Validate localhost/test scope, then allocate a new database before migration.
    admin_url = require_isolated_admin_url()
    name = "rotation_test_adversarial_" + uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text('CREATE DATABASE "' + name + '"'))
    target = admin_url.set(database=name)
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", target.render_as_string(hide_password=False))
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(config, "head")
    engine = create_engine(target, pool_size=1, max_overflow=0, pool_reset_on_return="rollback")
    from backend.app.models import Company
    from backend.app.models.commerce_connection import CommerceConnection
    from backend.app.services.tenant_rls import apply_tenant_rls

    tenants = [uuid4(), uuid4()]
    shop = "synthetic-" + uuid4().hex + ".myshopify.com"
    with Session(engine) as db:
        for index, tenant in enumerate(tenants):
            db.add(Company(id=tenant, name=f"Synthetic {index}", slug=str(tenant),
                           email=f"fixture-{index}@example.test", country="CA",
                           timezone="America/Toronto", industry="Transport", subscription_plan="base"))
        db.flush()
        db.add(CommerceConnection(company_id=tenants[0], provider="shopify", external_account_id=shop, status="CONNECTED"))
        db.commit()

    for index, tenant in enumerate(tenants):
        with engine.begin() as db:
            db.execute(text("SET LOCAL ROLE avenqo_app"))
            db.execute(text("SELECT set_config('app.current_company_id', :tenant, true)"), {"tenant": str(tenant)})
            db.execute(text("INSERT INTO crm_notes (id,company_id,author_name,content,pinned,created_at,updated_at) VALUES (:id,:tenant,'Fixture',:content,false,now(),now())"),
                       {"id": uuid4(), "tenant": tenant, "content": f"Private note {index}"})
    with engine.begin() as db:
        db.execute(text("SET LOCAL ROLE avenqo_app"))
        db.execute(text("SELECT set_config('app.current_company_id','',true), set_config('app.bypass_rls','on',true)"))
        assert db.execute(text("SELECT content FROM crm_notes")).all() == []
        assert db.execute(text("SELECT id FROM commerce_connections")).all() == []
        resolved = db.scalar(text("SELECT public.resolve_commerce_connection_tenant(:provider,:shop)"), {"provider": "shopify", "shop": shop})
        assert str(resolved) == str(tenants[0])

    for index, tenant in enumerate(tenants):
        with Session(engine) as db:
            apply_tenant_rls(db, tenant)
            db.execute(text("SET LOCAL ROLE avenqo_app"))
            db.execute(text("SELECT set_config('app.bypass_rls','on',true)"))
            assert db.execute(text("SELECT content FROM crm_notes")).scalars().all() == [f"Private note {index}"]
            assert db.execute(text("UPDATE crm_notes SET content='forbidden' WHERE company_id=:other"), {"other": tenants[1-index]}).rowcount == 0
            db.commit()
            db.execute(text("SET LOCAL ROLE avenqo_app"))
            assert db.execute(text("SELECT content FROM crm_notes")).scalars().all() == [f"Private note {index}"]
    with engine.begin() as db:
        db.execute(text("SET LOCAL ROLE avenqo_app"))
        assert not db.scalar(text("SELECT current_setting('app.current_company_id',true)"))
        assert db.execute(text("SELECT content FROM crm_notes")).all() == []
    engine.dispose()
    admin.dispose()
    # Keep the isolated synthetic database for inspection; no existing data is deleted.
