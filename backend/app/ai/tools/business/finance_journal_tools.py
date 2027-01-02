"""Read-only deterministic journal evidence for the existing Accounting agent.

Uses the provider-agnostic tool registry, so provider routing, metering and
streaming remain in the existing engine. No new privileged mutation tool.
"""
from uuid import UUID

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.ai.tools.base import AccountingAITool, ToolArguments
from backend.app.ai.tools.contracts import ToolExecutionContext, ToolResult
from backend.app.models.base import UserRole
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.finance_journal import FinanceJournalAccount, FinanceJournalPeriod
from backend.app.models.user import User
from backend.app.core.permission_grants import effective_permissions
from backend.app.core.platform_privacy import is_platform_operator
from backend.app.services.finance_journal import JournalError
from backend.app.services.finance_journal_reports import financial_movements
from backend.app.services.finance_cash_query import cash_scenario_for_account


class JournalPeriodArgs(ToolArguments):
    period_id: UUID


FINANCE_READ = ("ai:use", "data:read", "accounting:read")


def _can_read_journal(session: Session, context: ToolExecutionContext) -> bool:
    if (context.voice_path or context.user_id is None
            or context.user_id != context.tenant.user_id
            or not set(FINANCE_READ).issubset(context.permissions)):
        return False
    user = session.get(User, context.user_id, populate_existing=True)
    if (user is None or not user.is_active or user.company_id != context.tenant.company_id
            or user.role not in {UserRole.OWNER, UserRole.ADMIN}
            or is_platform_operator(user)
            or not set(FINANCE_READ).issubset(effective_permissions(user))):
        return False
    membership = session.scalar(select(CompanyMembership).where(
        CompanyMembership.user_id == user.id,
        CompanyMembership.company_id == context.tenant.company_id,
    ).execution_options(populate_existing=True))
    return membership is None or membership.is_active


class JournalPeriodsArgs(ToolArguments):
    pass


class ListFinanceJournalPeriodsTool(AccountingAITool):
    name = "list_finance_journal_periods"
    description = (
        "List up to 24 recent journal periods in the active tenant, with dates, currency and "
        "closed status, to identify the period UUID for exact posted journal movement reports."
    )
    input_schema = JournalPeriodsArgs
    required_permissions = FINANCE_READ

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: JournalPeriodsArgs) -> ToolResult:
        if not _can_read_journal(self._session, context):
            return ToolResult(success=False, error="finance_access_denied")
        periods = self._session.scalars(select(FinanceJournalPeriod).where(
            FinanceJournalPeriod.company_id == context.tenant.company_id,
        ).order_by(FinanceJournalPeriod.period_start.desc()).limit(25)).all()
        return ToolResult(success=True, data={
            "periods": [
                {"period_id": str(p.id), "start": p.period_start.isoformat(),
                 "end": p.period_end.isoformat(), "currency": p.currency,
                 "minor_unit": p.minor_unit, "closed": p.closed}
                for p in periods[:24]
            ],
            "has_more": len(periods) > 24,
        }, source_refs=("finance_journal_periods",),
            metadata={"read_only": True})


class ListFinanceAssetAccountsTool(AccountingAITool):
    name = "list_finance_asset_accounts"
    description = "List up to 24 active asset accounts by code and UUID. Asset accounts are not necessarily bank accounts."
    input_schema = JournalPeriodsArgs
    required_permissions = FINANCE_READ

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: JournalPeriodsArgs) -> ToolResult:
        if not _can_read_journal(self._session, context):
            return ToolResult(success=False, error="finance_access_denied")
        rows = self._session.scalars(select(FinanceJournalAccount).where(
            FinanceJournalAccount.company_id == context.tenant.company_id,
            FinanceJournalAccount.kind == "asset",
            FinanceJournalAccount.active.is_(True),
        ).order_by(FinanceJournalAccount.code).limit(25)).all()
        return ToolResult(success=True, data={
            "accounts": [{"account_id": str(row.id), "code": row.code} for row in rows[:24]],
            "has_more": len(rows) > 24,
        }, source_refs=("finance_journal_accounts",), metadata={"read_only": True})


class FinanceCashScenarioArgs(ToolArguments):
    account_id: UUID
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    horizon_days: int = Field(default=90, ge=1, le=365, strict=True)


class GetFinanceCashScenarioTool(AccountingAITool):
    name = "get_finance_cash_scenario"
    description = (
        "Return exact integer-minor-unit scenario from a selected active posted asset account "
        "and authorized confirmed open invoice evidence. Requires explicit account UUID and currency. "
        "Not a verified bank balance, investment recommendation or predictive guarantee. No payments."
    )
    input_schema = FinanceCashScenarioArgs
    required_permissions = FINANCE_READ

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: FinanceCashScenarioArgs) -> ToolResult:
        if not _can_read_journal(self._session, context):
            return ToolResult(success=False, error="finance_access_denied")
        try:
            result = cash_scenario_for_account(
                self._session, context.tenant, arguments.account_id, arguments.currency, arguments.horizon_days,
            )
        except (JournalError, ValueError):
            return ToolResult(success=False, error="finance_scenario_unavailable")
        # The deterministic scenario is shared with the HTTP endpoint. Limit
        # the model output to aggregate evidence instead of 365 daily entries.
        data = {key: value for key, value in result.items() if key not in {"account_id", "projection"}}
        data["horizon_days"] = arguments.horizon_days
        return ToolResult(success=True, data=data,
                          source_refs=("finance_journal_entries", "finance_journal_lines", "accounting_invoices"),
                          metadata={"read_only": True, "human_review_required": True})


class GetPostedJournalMovementsTool(AccountingAITool):
    name = "get_posted_journal_movements"
    description = (
        "Return exact debit, credit, revenue, expense and net-income movements from a posted "
        "journal period in its own currency. This is not a statutory statement, bank balance, "
        "or verified historical financial position. Amounts are integer minor-unit strings. "
        "Requires the actual accounting period UUID and financial administration access."
    )
    input_schema = JournalPeriodArgs
    required_permissions = FINANCE_READ

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: JournalPeriodArgs) -> ToolResult:
        # Defense in depth: the central executor still checks capabilities,
        # module entitlements and permissions. No voice exposure or actorless use.
        if not _can_read_journal(self._session, context):
            return ToolResult(success=False, error="finance_access_denied")
        try:
            result = financial_movements(self._session, company_id=context.tenant.company_id,
                                         period_id=arguments.period_id)
        except JournalError:
            return ToolResult(success=False, error="finance_period_unavailable")
        # Only aggregate evidence is needed by the model; no account labels,
        # document bodies, individual journal descriptions or private identifiers.
        data = {key: value for key, value in result.items() if key != "accounts"}
        return ToolResult(success=True, data=data,
                          source_refs=("finance_journal_entries", "finance_journal_lines"),
                          metadata={"read_only": True, "human_review_required": True})
