"""Release rehearsal on a newly created, isolated PostgreSQL database only."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.mark.skipif(not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required")
def test_postgres_0048_to_0050_preserves_data_and_accepts_long_revision_ids(monkeypatch):
    admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
    assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    name = "avenqo_release_rehearsal_" + uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text('CREATE DATABASE "' + name + '"'))
    target = admin_url.set(database=name)
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", target.render_as_string(hide_password=False))
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    engine = create_engine(target)
    # Reproduce Alembic's default PostgreSQL version table before applying code.
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"))
    command.upgrade(config, "0048_billing_test_documents")
    with engine.begin() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0048_billing_test_documents"
        connection.execute(text("CREATE TABLE release_preservation_probe (id integer PRIMARY KEY, value text)"))
        connection.execute(text("INSERT INTO release_preservation_probe VALUES (1, 'test-only-preserve')"))
    command.upgrade(config, "0050_mfa_recovery_and_lockout")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0050_mfa_recovery_and_lockout"
        assert connection.execute(text("SELECT value FROM release_preservation_probe")).scalar_one() == "test-only-preserve"
        columns = {item["name"] for item in inspect(connection).get_columns("users")}
        assert {"mfa_secret_encrypted", "mfa_recovery_hashes", "failed_login_count", "locked_until"} <= columns
        assert getattr(inspect(connection).get_columns("alembic_version")[0]["type"], "length", 0) >= 64
    command_head = ScriptDirectory.from_config(config).get_current_head()
    assert command_head is not None
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        current_rev = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert current_rev == command_head, f"Database at {current_rev}, expected Alembic head {command_head}"
        conversation_indexes = {item["name"] for item in inspect(connection).get_indexes("ai_conversations")}
        assert "ix_ai_conversations_company_user" in conversation_indexes
        assert connection.execute(text("SELECT has_schema_privilege('avenqo_migrate', 'public', 'CREATE')")).scalar_one() is True
        assert connection.execute(text("SELECT has_schema_privilege('avenqo_app', 'public', 'CREATE')")).scalar_one() is False
        assert "call_policy" in {c["name"] for c in inspect(connection).get_columns("voice_business_configs")}
        assert connection.execute(text("SELECT value FROM release_preservation_probe")).scalar_one() == "test-only-preserve"
        assert inspect(connection).has_table("company_locale_profiles")
        assert inspect(connection).has_table("voice_module_permissions")
        assert inspect(connection).has_table("voice_provisioning_orders")
        assert inspect(connection).has_table("voice_provisioning_claims")
        for table in (
            "voice_provisioning_orders",
            "voice_provisioning_claims",
            "voice_telecom_costs",
            "datasets",
            "commerce_connections",
            "crm_clients",
            "crm_appointments",
            "crm_notes",
            "audit_log_entries",
            "accounting_invoices",
            "accounting_transactions",
        ):
            protected = connection.execute(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname=:table"), {"table": table}).scalar_one()
            assert protected
    # Platform SQL permissions remain restricted even with a forged company GUC.
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.orm import Session as PrivacySession
    from backend.app.services.tenant_rls import apply_platform_rls
    with PrivacySession(engine) as platform_db:
        apply_platform_rls(platform_db)
        assert platform_db.scalar(text("SELECT current_user")) == "avenqo_platform"
        assert not platform_db.scalar(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"))
        exec_secdef = list(platform_db.scalars(text(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='public' AND p.prosecdef AND has_function_privilege(current_user,p.oid,'EXECUTE') "
            "ORDER BY p.proname"
        )).all())
        assert exec_secdef == [
            "avenqo_platform_ai_financial_summary",
            "avenqo_platform_approve_contract_version",
            "avenqo_platform_company_metrics",
            "avenqo_platform_connectors_summary",
            "avenqo_platform_contracts_queue",
            "avenqo_platform_executive_overview",
            "avenqo_platform_get_company_contract_pdf",
            "avenqo_platform_list_company_contracts",
            "avenqo_platform_mark_notifications_read",
            "avenqo_platform_monthly_ai_spend_usd",
            "avenqo_platform_organizations_summary",
            "avenqo_platform_record_email_delivery",
            "avenqo_platform_revenue_summary",
            "avenqo_platform_security_audit",
            "avenqo_platform_update_delivery_by_provider_id",
        ]
        platform_db.execute(text("SELECT id, name, country, subscription_plan FROM companies"))
        platform_db.commit()
        assert platform_db.scalar(text("SELECT current_user")) == "avenqo_platform"
        for forbidden in (
            "SELECT * FROM companies", "SELECT email FROM companies",
            "SELECT * FROM users", "SELECT * FROM datasets",
            "SELECT * FROM ai_messages", "SELECT * FROM voice_calls",
            "SELECT * FROM company_legal_profiles", "SELECT * FROM accounting_invoices",
            "SELECT * FROM accounting_transactions",
            "SELECT stripe_invoice_id FROM billing_invoices",
        ):
            # Verify the table exists so an undefined-table error cannot pass the test.
            table = forbidden.split("FROM ")[1]
            with engine.connect() as inspect_db:
                assert inspect(inspect_db).has_table(table)
            with pytest.raises(DBAPIError) as denied:
                platform_db.execute(text(forbidden))
            assert getattr(denied.value.orig, "pgcode", None) == "42501"
            platform_db.rollback()
        platform_db.execute(text("SELECT set_config('app.current_company_id', :id, true), set_config('app.bypass_rls','on',true)"), {"id": str(uuid4())})
        with pytest.raises(DBAPIError) as denied:
            platform_db.execute(text("SELECT * FROM datasets"))
        assert getattr(denied.value.orig, "pgcode", None) == "42501"
        platform_db.rollback()
    with engine.connect() as next_request:
        assert next_request.scalar(text("SELECT current_user")) != "avenqo_platform"
    # Exercise the real PostgreSQL policies as a non-superuser, not just SQLite filters.
    from datetime import datetime, timezone
    from sqlalchemy.orm import Session
    from backend.app.models import Company, User, AccountingInvoice, AccountingTransaction
    from backend.app.models.voice_provisioning import VoiceProvisioningOrder, VoiceProvisioningClaim
    with Session(engine) as db:
        tenants=[]
        for suffix in ("alpha", "beta"):
            company=Company(name="Fixture "+suffix,slug=suffix,email=suffix+"@example.test",country="CA",timezone="America/Montreal",industry="Garage",subscription_plan="base")
            db.add(company);db.flush()
            import secrets
            user=User(company_id=company.id,first_name="Fixture",last_name=suffix,email="owner-"+suffix+"@example.test",password_hash=secrets.token_hex(32))
            db.add(user);db.flush()
            at=datetime.now(timezone.utc)
            order=VoiceProvisioningOrder(company_id=company.id,actor_id=user.id,phone_number="fixture-"+suffix,snapshot={},expires_at=at,available_at=at,stripe_customer_id="fixture",stripe_subscription_id="fixture")
            db.add(order);db.flush()
            db.add(VoiceProvisioningClaim(phone_number=order.phone_number,order_id=order.id,company_id=company.id))
            invoice=AccountingInvoice(company_id=company.id, invoice_number="SYNTHETIC-"+suffix,
                invoice_type="payable", party_name="Fixture "+suffix, issue_date=at, due_date=at, total_amount=12.50)
            db.add(invoice);db.flush()
            db.add(AccountingTransaction(company_id=company.id, transaction_date=at,
                transaction_type="expense", category="other", description="Fixture "+suffix,
                amount=12.50, invoice_id=invoice.id))
            tenants.append(company.id)
        db.commit()
    from backend.app.services.postgres_app_role import APP_ROLE, role_is_constrained
    with engine.connect() as connection:
        assert role_is_constrained(connection, APP_ROLE)
        assert connection.execute(text("SELECT rolcanlogin FROM pg_roles WHERE rolname=:n"), {"n": APP_ROLE}).scalar_one() is False
    role = APP_ROLE
    for tenant in tenants:
        with engine.begin() as connection:
            connection.execute(text('SET LOCAL ROLE "'+role+'"'))
            connection.execute(text("SELECT set_config('app.bypass_rls','off',true),set_config('app.current_company_id',:tenant,true)"),{"tenant":str(tenant)})
            for table in ("voice_provisioning_orders", "voice_provisioning_claims", "accounting_invoices", "accounting_transactions"):
                assert connection.execute(text('SELECT company_id FROM '+table)).scalars().all()==[tenant]
            assert connection.execute(text("UPDATE voice_provisioning_orders SET status='FOREIGN' WHERE company_id=:other"),{"other":str(next(x for x in tenants if x!=tenant))}).rowcount==0
            for table, amount in (("accounting_invoices", "total_amount"), ("accounting_transactions", "amount")):
                assert connection.execute(text(f"UPDATE {table} SET {amount}=999 WHERE company_id=:other"), {"other":str(next(x for x in tenants if x!=tenant))}).rowcount==0
            connection.execute(text("SELECT set_config('app.platform_operator','on',true)"))
            for table in ("accounting_invoices", "accounting_transactions"):
                assert connection.execute(text("SELECT count(*) FROM "+table)).scalar_one()==0
    with engine.begin() as connection:
        connection.execute(text('SET LOCAL ROLE "'+role+'"'))
        connection.execute(text("SELECT set_config('app.bypass_rls','off',true),set_config('app.current_company_id','',true)"))
        for table in ("voice_provisioning_orders", "accounting_invoices", "accounting_transactions"):
            assert connection.execute(text("SELECT count(*) FROM "+table)).scalar_one()==0
    # Concurrent admissions use the actual PostgreSQL transaction lock, not a mocked lock.
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from decimal import Decimal
    import secrets
    from backend.app.models import VoiceBusinessConfig, VoiceCall
    from backend.app.config.settings import Settings
    from backend.app.voice.call_policy import admit, CallPolicy
    ids=[]
    with Session(engine) as db:
        config=VoiceBusinessConfig(company_id=tenants[0],business_name="Fixture concurrency",
            greeting_message="Fixture",voice_api_key_hash=secrets.token_hex(32),voice_api_key_last4="TEST",enabled=True,
            call_policy=CallPolicy().model_dump(mode="json"))
        db.add(config);db.flush()
        for index in range(2):
            call=VoiceCall(company_id=tenants[0],config_id=config.id,caller_phone="fixture",
                telnyx_call_control_id="fixture-pg-"+uuid4().hex,started_at=datetime.now(timezone.utc),status="incoming")
            db.add(call);db.flush();ids.append(call.id)
        config_id=config.id;db.commit()
    barrier=Barrier(2)
    def admission(call_id):
        settings=Settings();settings.voice_long_calls_enabled=True
        settings.voice_budget_rate_ceiling_usd_per_minute=Decimal("0.05")
        with Session(engine) as db:
            call=db.get(VoiceCall,call_id);config=db.get(VoiceBusinessConfig,config_id)
            barrier.wait(timeout=10)
            try:admit(db,settings,call,config);return "ACCEPTED"
            except PermissionError:db.rollback();return "BLOCKED"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(admission,ids))
    assert sorted(results)==["ACCEPTED","BLOCKED"]
    with Session(engine) as db:
        assert sum(bool((call := db.get(VoiceCall, id)) and call.source_context.get("runtime_policy")) for id in ids) == 1
    engine.dispose()
    admin.dispose()
    # Keep the isolated rehearsal database for inspection; no active DB is deleted.
