"""Read-only deterministic journal evidence for the existing Accounting agent.

Uses the provider-agnostic tool registry, so provider routing, metering and
streaming remain in the existing engine. No new privileged mutation tool.
"""
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.ai.tools.base import AccountingAITool, ToolArguments
from backend.app.ai.tools.contracts import ToolExecutionContext, ToolResult
from backend.app.models.base import UserRole
from backend.app.models.user import User
from backend.app.services.finance_journal import JournalError
from backend.app.services.finance_journal_reports import financial_movements


class JournalPeriodArgs(ToolArguments):
    period_id: UUID


class GetPostedJournalMovementsTool(AccountingAITool):
    name = "get_posted_journal_movements"
    description = (
        "Return exact debit, credit, revenue, expense and net-income movements from a posted "
        "journal period in its own currency. This is not a statutory statement, bank balance, "
        "or verified historical financial position. Amounts are integer minor-unit strings. "
        "Requires the actual accounting period UUID and financial administration access."
    )
    input_schema = JournalPeriodArgs
    required_permissions = ("ai:use", "data:read", "accounting:read")

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: JournalPeriodArgs) -> ToolResult:
        # Defense in depth: the central executor still checks capabilities,
        # module entitlements and permissions. No voice exposure or actorless use.
        if (context.voice_path or not set(self.required_permissions).issubset(context.permissions)
                or context.user_id != context.tenant.user_id):
            return ToolResult(success=False, error="finance_access_denied")
        user = self._session.get(User, context.user_id)
        if (user is None or not user.is_active or user.company_id != context.tenant.company_id
                or user.role not in {UserRole.OWNER, UserRole.ADMIN}):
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
