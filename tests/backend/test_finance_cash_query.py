from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from backend.app.services import finance_cash_query as query
from backend.app.services.finance_journal import JournalError


def test_cash_query_uses_tenant_source_and_exact_currency_filters():
    company_id, account_id, dataset_id = uuid4(), uuid4(), uuid4()
    tenant = SimpleNamespace(company_id=company_id)
    db = MagicMock()
    db.scalar.return_value = SimpleNamespace(id=account_id)
    db.execute.return_value.one.return_value = (4, 12001, 0)
    db.scalars.return_value.all.return_value = []
    with patch.object(query, "resolve_accounting_dataset_scope", return_value=(frozenset({dataset_id}), {})):
        result = query.cash_scenario_for_account(db, tenant, account_id, "CAD", 3,
                                                now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert result["ending_minor"] == "12001"
    assert result["bank_balance_verified"] is False
    assert result["minor_unit"] == 2
    aggregate = db.execute.call_args.args[0]
    params = aggregate.compile().params.values()
    assert company_id in params and account_id in params and "CAD" in params
    assert "FILTER" in str(aggregate)
    source = db.scalars.call_args.args[0]
    params = source.compile().params.values()
    assert company_id in params and [dataset_id] in params and 100_001 in params


@pytest.mark.parametrize("reason", ["foreign_account", "currency_unit_basis_mismatch"])
def test_cash_query_fails_closed_before_loading_invoices(reason):
    db = MagicMock()
    tenant = SimpleNamespace(company_id=uuid4())
    account_id = uuid4()
    db.scalar.return_value = None if reason == "foreign_account" else SimpleNamespace(id=account_id)
    db.execute.return_value.one.return_value = (1, 10, 1)
    with pytest.raises(JournalError, match="account_not_found" if reason == "foreign_account" else reason):
        query.cash_scenario_for_account(db, tenant, account_id, "CAD", 30)
    db.scalars.assert_not_called()


def test_cash_query_real_sqlite_rows_and_source_scope():
    from datetime import date, timedelta
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from backend.app.models.accounting import AccountingInvoice
    from backend.app.models.finance_journal import (
        FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod,
    )
    from backend.app.services.finance_journal import PostingLine, post_entry

    # Real SQL over isolated in-memory rows. PostgreSQL RLS/FK certification
    # is a separate integration suite, not claimed here.
    engine = create_engine("sqlite://")
    for model in (FinanceJournalAccount, FinanceJournalPeriod, FinanceJournalEntry,
                  FinanceJournalLine, AccountingInvoice):
        model.__table__.create(engine)
    tenant_a, tenant_b, dataset_a, dataset_b, actor = [uuid4() for _ in range(5)]
    now = datetime(2027, 1, 5, tzinfo=timezone.utc)
    with Session(engine) as db:
        accounts = {}
        for tenant_id, value in ((tenant_a, 12001), (tenant_b, 999999)):
            asset, revenue = uuid4(), uuid4()
            accounts[tenant_id] = asset
            db.add_all([
                FinanceJournalAccount(id=asset, company_id=tenant_id, code="1000", name="Asset", kind="asset", active=True),
                FinanceJournalAccount(id=revenue, company_id=tenant_id, code="4000", name="Revenue", kind="revenue", active=True),
                FinanceJournalPeriod(company_id=tenant_id, period_start=date(2027, 1, 1), period_end=date(2027, 1, 31), currency="CAD", minor_unit=2, closed=False),
            ])
            db.flush()
            post_entry(db, company_id=tenant_id, actor_id=actor, day=now.date(),
                       currency="CAD", description="Test", idempotency_key="local-test",
                       lines=(PostingLine(asset, value), PostingLine(revenue, credit_minor=value)))
        for i, (tenant_id, source_id, amount) in enumerate(((tenant_a, dataset_a, 25.25), (tenant_a, dataset_b, 900), (tenant_b, dataset_a, 800))):
            db.add(AccountingInvoice(company_id=tenant_id, dataset_id=source_id,
                invoice_number=f"LOCAL-{i}", invoice_type="receivable", document_nature="customer_invoice",
                direction="revenue", company_role="issuer_supplier", party_name="Synthetic fixture",
                issue_date=now, due_date=now+timedelta(days=2), total_amount=amount,
                paid_amount=0, currency="CAD", status="unpaid", is_confirmed=True))
        db.commit()
        tenant = SimpleNamespace(company_id=tenant_a)
        with patch.object(query, "resolve_accounting_dataset_scope", return_value=(frozenset({dataset_a}), {})):
            result = query.cash_scenario_for_account(db, tenant, accounts[tenant_a], "CAD", 3, now=now)
            assert result["opening_minor"] == "12001"
            assert result["ending_minor"] == "14526"
            assert result["source_invoice_count"] == 1
            with pytest.raises(JournalError, match="account_not_found"):
                query.cash_scenario_for_account(db, tenant, accounts[tenant_b], "CAD", 3, now=now)
    engine.dispose()

@pytest.mark.parametrize("currency", ["ZZZ", "CLF"])
def test_cash_query_refuses_unsupported_currency_before_database_access(currency):
    db = MagicMock()
    tenant = SimpleNamespace(company_id=uuid4())
    with pytest.raises(JournalError, match="unsupported_accounting_currency"):
        query.cash_scenario_for_account(db, tenant, uuid4(), currency, 30)
    db.scalar.assert_not_called()
    db.execute.assert_not_called()
    assert {"CAD", "USD", "JPY", "TRY", "RON", "EUR"} <= query.ACCOUNTING_CURRENCIES

def test_explicit_unavailable_invoice_source_does_not_assert_unchanged_balance():
    db=MagicMock()
    tenant=SimpleNamespace(company_id=uuid4())
    account=uuid4()
    db.scalar.return_value=SimpleNamespace(id=account)
    db.execute.return_value.one.return_value=(1,12345,0)
    with patch.object(query,"resolve_accounting_dataset_scope",return_value=(frozenset(),{"state":"NO_SELECTION"})):
        result=query.cash_scenario_for_account(db,tenant,account,"CAD",30)
    assert result["status"]=="invoice_source_unavailable"
    assert result["opening_minor"]=="12345"
    assert result["ending_minor"] is None and result["minimum_minor"] is None
    assert result["projection"]==[] and result["source_invoice_count"] is None
    db.scalars.assert_not_called()
