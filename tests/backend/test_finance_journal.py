"""Real SQLite persistence and journal invariants; PostgreSQL security separate."""
from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Column, Table, create_engine, event, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Session

from backend.app.models.base import Base
from backend.app.models.finance_journal import FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod
from backend.app.services.finance_journal import JournalError, PostingLine, post_entry


@pytest.fixture
def journal():
    engine = create_engine("sqlite://")
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    if "companies" not in Base.metadata.tables:
        Table("companies", Base.metadata, Column("id", PGUUID(as_uuid=True), primary_key=True))
    company_table = Base.metadata.tables["companies"]
    Base.metadata.create_all(engine, tables=[company_table, FinanceJournalAccount.__table__, FinanceJournalPeriod.__table__,
        FinanceJournalEntry.__table__, FinanceJournalLine.__table__, FinanceBankReview.__table__])
    c, other, actor, cash, sales, foreign = [uuid4() for _ in range(6)]
    with Session(engine) as db:
        companies = [{"id": c}, {"id": other}]
        if "name" in company_table.c:
            companies = [{"id": uid, "name": f"Journal-{i}", "slug": f"journal-{i}",
                "email": f"journal-{i}@example.test", "country": "CA", "timezone": "America/Toronto",
                "industry": "retail", "subscription_plan": "enterprise"} for i, uid in enumerate((c, other))]
        db.execute(company_table.insert(), companies)
        db.add_all([FinanceJournalAccount(id=cash, company_id=c, code="1000", name="Cash", kind="asset", active=True),
                    FinanceJournalAccount(id=sales, company_id=c, code="4000", name="Sales", kind="revenue", active=True),
                    FinanceJournalAccount(id=foreign, company_id=other, code="4000", name="Other sales", kind="revenue", active=True),
                    FinanceJournalPeriod(company_id=c, period_start=date(2027, 1, 1), period_end=date(2027, 1, 31), currency="CAD", minor_unit=2, closed=False)])
        db.commit()
        yield db, c, actor, cash, sales, foreign
    engine.dispose()


def submit(journal, **overrides):
    db, c, actor, cash, sales, _ = journal
    values = dict(company_id=c, actor_id=actor, day=date(2027, 1, 2), currency="CAD", description="Sale",
                  idempotency_key="sale:42", lines=(PostingLine(cash, 100), PostingLine(sales, credit_minor=100)))
    values.update(overrides)
    return post_entry(db, **values)


def test_persistence_exact_replay_and_conflict(journal):
    db, *_ = journal
    first = submit(journal)
    db.commit()
    assert submit(journal).id == first.id
    with pytest.raises(JournalError, match="idempotency_conflict"):
        submit(journal, description="Changed")
    assert len(db.scalars(select(FinanceJournalEntry)).all()) == 1
    assert len(db.scalars(select(FinanceJournalLine)).all()) == 2


def test_rejects_unbalanced_and_other_tenant_and_currency(journal):
    db, _, _, cash, sales, foreign = journal
    for lines, error in [((PostingLine(cash, 101), PostingLine(sales, credit_minor=100)), "unbalanced"),
                         ((PostingLine(cash, 100), PostingLine(foreign, credit_minor=100)), "account_missing"),
                         ((PostingLine(cash, 100.0), PostingLine(sales, credit_minor=100)), "integer_minor")]:
        with pytest.raises(JournalError, match=error):
            submit(journal, lines=lines)
    with pytest.raises(JournalError, match="currency_mismatch"):
        submit(journal, currency="USD")
    assert not db.scalars(select(FinanceJournalEntry)).all()


def test_period_lock_preserves_replay_but_denies_new_posts(journal):
    db, *_ = journal
    entry = submit(journal)
    db.commit()
    period = db.scalar(select(FinanceJournalPeriod))
    period.closed = True
    db.commit()
    assert submit(journal).id == entry.id
    with pytest.raises(JournalError, match="period_missing_ambiguous_or_closed"):
        submit(journal, idempotency_key="new")


def test_exact_reversal_is_append_only(journal):
    db, _, _, cash, sales, _ = journal
    first = submit(journal)
    db.commit()
    reversed_lines = (PostingLine(cash, credit_minor=100), PostingLine(sales, 100))
    with pytest.raises(JournalError, match="reversal_lines"):
        submit(journal, idempotency_key="bad-reversal", reversal_of_id=first.id)
    second = submit(journal, idempotency_key="reverse", reversal_of_id=first.id, lines=reversed_lines)
    db.commit()
    assert submit(journal, idempotency_key="reverse", reversal_of_id=first.id, lines=reversed_lines).id == second.id
    with pytest.raises(JournalError, match="already_reversed"):
        submit(journal, idempotency_key="reverse-again", reversal_of_id=first.id, lines=reversed_lines)
    assert len(db.scalars(select(FinanceJournalEntry)).all()) == 2
    assert len(db.scalars(select(FinanceJournalLine)).all()) == 4

def test_period_setup_overlap_and_trial_balance(journal):
    from backend.app.services.finance_journal import create_account, open_period, close_period, trial_balance
    db, company, actor, cash, sales, _ = journal
    opening = db.scalar(select(FinanceJournalPeriod).where(FinanceJournalPeriod.company_id == company))
    with pytest.raises(JournalError, match="overlapping_period"):
        open_period(db, company_id=company, start=date(2027,1,25), end=date(2027,2,25), currency="CAD")
    new = open_period(db, company_id=company, start=date(2027,2,1), end=date(2027,2,28), currency="CAD")
    assert open_period(db, company_id=company, start=date(2027,2,1), end=date(2027,2,28), currency="CAD").id == new.id
    acc = create_account(db, company_id=company, code="5000", name="Supplier Expense", kind="expense")
    assert create_account(db, company_id=company, code="5000", name="Supplier Expense", kind="expense").id == acc.id
    with pytest.raises(JournalError, match="account_code_conflict"):
        create_account(db, company_id=company, code="5000", name="Other", kind="expense")
    submit(journal)
    db.commit()
    result = trial_balance(db, company_id=company, period_id=opening.id)
    assert result["balanced"] and result["debit_minor"] == result["credit_minor"] == "100"
    assert [row["net_debit_minor"] for row in result["rows"]] == ["100", "-100"]
    assert trial_balance(db, company_id=company, period_id=new.id)["rows"] == []
    close_period(db, company_id=company, period_id=opening.id)
    assert trial_balance(db, company_id=company, period_id=opening.id)["closed"]
    with pytest.raises(JournalError, match="period_missing_ambiguous_or_closed"):
        submit(journal, idempotency_key="after-close")
    with pytest.raises(JournalError, match="period_not_found"):
        trial_balance(db, company_id=uuid4(), period_id=opening.id)


def test_general_ledger_running_balances_and_pagination(journal):
    from backend.app.services.finance_journal import open_period
    from backend.app.services.finance_journal_reports import general_ledger
    db, company, actor, cash, sales, foreign = journal
    submit(journal)
    feb = open_period(db,company_id=company,start=date(2027,2,1),end=date(2027,2,28),currency="CAD")
    submit(journal,day=date(2027,2,2),idempotency_key="feb1")
    submit(journal,day=date(2027,2,3),idempotency_key="feb2")
    db.commit()
    report = general_ledger(db,company_id=company,period_id=feb.id,account_id=cash,limit=1,offset=1)
    assert report["opening_minor"]=="100" and report["closing_minor"]=="300"
    assert report["total_lines"]==2 and report["rows"][0]["running_net_debit_minor"]=="300"
    assert report["rows"][0]["line_id"] == str(db.scalar(select(FinanceJournalLine).where(
        FinanceJournalLine.entry_id == UUID(report["rows"][0]["entry_id"]),
        FinanceJournalLine.account_id == cash)).id)
    assert not report["opening_balance_verified"]
    with pytest.raises(JournalError,match="account_not_found"):
        general_ledger(db,company_id=company,period_id=feb.id,account_id=foreign)
    with pytest.raises(JournalError,match="period_not_found"):
        general_ledger(db,company_id=uuid4(),period_id=feb.id,account_id=cash)


def test_financial_movements_isolate_currency_and_reversal(journal):
    from backend.app.services.finance_journal import create_account, open_period
    from backend.app.services.finance_journal_reports import financial_movements
    db, company, actor, cash, sales, _ = journal
    jan = db.scalar(select(FinanceJournalPeriod).where(FinanceJournalPeriod.company_id==company))
    expense = create_account(db,company_id=company,code="6000",name="Expense",kind="expense")
    sale = submit(journal)
    submit(journal,idempotency_key="expense",lines=(PostingLine(expense.id,25),PostingLine(cash,credit_minor=25)))
    feb = open_period(db,company_id=company,start=date(2027,2,1),end=date(2027,2,28),currency="USD")
    submit(journal,currency="USD",day=date(2027,2,2),idempotency_key="usd")
    db.commit()
    report=financial_movements(db,company_id=company,period_id=jan.id)
    assert report["currency"]=="CAD" and report["revenue_minor"]=="100" and report["expenses_minor"]=="25"
    assert report["net_income_minor"]==report["asset_movement_minor"]=="75"
    assert report["accounting_equation_balanced"] and not report["statutory_statement"]
    submit(journal,idempotency_key="reverse-sale",reversal_of_id=sale.id,
           lines=(PostingLine(cash,credit_minor=100),PostingLine(sales,100)))
    report=financial_movements(db,company_id=company,period_id=jan.id)
    assert report["net_income_minor"]=="-25" and report["accounting_equation_balanced"]


def _bank_review_fixture(journal):
    db, company, actor, cash, _, _ = journal
    entry = submit(journal)
    db.commit()
    line = db.scalar(select(FinanceJournalLine).where(FinanceJournalLine.entry_id == entry.id,
                                                    FinanceJournalLine.account_id == cash))
    return entry, dict(company_id=company, actor_id=actor, account_id=cash, line_id=line.id,
                       statement_reference=uuid4(), row_id="statement:42", statement_day=date(2027,1,3),
                       currency="CAD", signed_minor=100, idempotency_key="review:42",
                       confirmed_manual_review=True)


def test_bank_review_idempotent_withdrawal_and_immutable_ledger(journal):
    from backend.app.services.finance_bank_review import accept_review, active_reviews, withdraw_review
    db, company, actor, cash, sales, _ = journal
    entry, values = _bank_review_fixture(journal)
    review = accept_review(db, **values)
    db.commit()
    assert accept_review(db, **values).id == review.id
    assert [row.id for row in active_reviews(db, company_id=company)] == [review.id]
    with pytest.raises(JournalError, match="idempotency_conflict"):
        accept_review(db, **{**values, "signed_minor": 101})
    with pytest.raises(JournalError, match="already_active"):
        accept_review(db, **{**values, "idempotency_key": "again"})
    with pytest.raises(JournalError, match="withdrawal_required"):
        submit(journal, idempotency_key="reverse", reversal_of_id=entry.id,
               lines=(PostingLine(cash, credit_minor=100), PostingLine(sales, 100)))
    withdrawal = dict(company_id=company, actor_id=actor, review_id=review.id,
                      idempotency_key="withdraw:42", confirmed_manual_review=True)
    removed = withdraw_review(db, **withdrawal)
    db.commit()
    assert withdraw_review(db, **withdrawal).id == removed.id
    assert removed.prior_id == review.id and removed.decision == "withdrawn"
    assert active_reviews(db, company_id=company) == []
    assert len(db.scalars(select(FinanceBankReview)).all()) == 2
    assert len(db.scalars(select(FinanceJournalEntry)).all()) == 1
    assert len(db.scalars(select(FinanceJournalLine)).all()) == 2
    submit(journal, idempotency_key="reverse", reversal_of_id=entry.id,
           lines=(PostingLine(cash, credit_minor=100), PostingLine(sales, 100)))
    db.commit()
    with pytest.raises(JournalError, match="reversal_requires_resolution"):
        accept_review(db, **{**values, "idempotency_key": "after-reversal"})


def test_bank_review_rejects_wrong_scope_amount_date_and_unconfirmed(journal):
    from backend.app.services.finance_bank_review import accept_review, active_reviews, withdraw_review
    db, company, actor, cash, sales, foreign = journal
    _, values = _bank_review_fixture(journal)
    for overrides, error in [
        ({"confirmed_manual_review": False}, "human_review_required"),
        ({"company_id": uuid4()}, "line_not_found"),
        ({"account_id": foreign}, "line_not_found"),
        ({"account_id": sales}, "line_not_found"),
        ({"signed_minor": -100}, "evidence_mismatch"),
        ({"currency": "USD"}, "evidence_mismatch"),
        ({"statement_day": date(2027,1,15)}, "evidence_mismatch"),
    ]:
        with pytest.raises(JournalError, match=error):
            accept_review(db, **{**values, **overrides})
    review = accept_review(db, **values)
    db.commit()
    assert active_reviews(db, company_id=uuid4()) == []
    with pytest.raises(JournalError, match="not_active"):
        withdraw_review(db, company_id=uuid4(), actor_id=actor, review_id=review.id,
                        idempotency_key="foreign", confirmed_manual_review=True)
    assert len(db.scalars(select(FinanceBankReview)).all()) == 1


def test_bank_review_same_row_cannot_match_second_line(journal):
    from backend.app.services.finance_bank_review import accept_review
    db, company, actor, cash, sales, _ = journal
    _, values = _bank_review_fixture(journal)
    second = submit(journal, idempotency_key="second")
    db.commit()
    line = db.scalar(select(FinanceJournalLine).where(FinanceJournalLine.entry_id == second.id,
                                                    FinanceJournalLine.account_id == cash))
    accept_review(db, **values)
    db.commit()
    with pytest.raises(JournalError, match="already_active"):
        accept_review(db, **{**values, "line_id": line.id, "idempotency_key": "other-line"})
    assert len(db.scalars(select(FinanceBankReview)).all()) == 1


def test_currency_unit_snapshot_preserves_journal_exponent(journal):
    from backend.app.services.finance_currency_units import CURRENCY_MINOR_UNITS, currency_minor_unit
    from backend.app.services.finance_journal import open_period, trial_balance
    db, company, *_ = journal
    assert len(CURRENCY_MINOR_UNITS) == 165
    assert [currency_minor_unit(code) for code in ('JPY', 'AFN', 'IQD', 'CLF')] == [0, 2, 3, 4]
    with pytest.raises(ValueError, match='currency_minor_units_unverified'):
        currency_minor_unit('XAU')
    period = open_period(db, company_id=company, start=date(2027, 2, 1), end=date(2027, 2, 28), currency='IQD')
    db.commit()
    assert period.minor_unit == 3
    assert trial_balance(db, company_id=company, period_id=period.id)['minor_unit'] == 3
