"""Read-only Restaurant & POS Intelligence AI tool (strictly tenant-authorized)."""

from __future__ import annotations

from pydantic import Field
from sqlalchemy.orm import Session

from backend.app.ai.tools.base import MarketplaceAITool, ToolArguments
from backend.app.ai.tools.contracts import ToolExecutionContext, ToolResult
from backend.app.services.pos_intelligence_service import PosIntelligenceService


class RestaurantPosSummaryArgs(ToolArguments):
    days: int = Field(default=30, ge=1, le=365)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class GetRestaurantPosSummaryTool(MarketplaceAITool):
    name = "get_restaurant_pos_summary"
    description = (
        "Returns real authorized POS & restaurant metrics (gross/net sales, tips, taxes, refunds, "
        "revenue by location, top menu items, peak hours, unreconciled transactions, and alerts). "
        "Use to answer questions about top-performing restaurants, most profitable items, busy hours, "
        "payment discrepancies, or locations needing attention."
    )
    input_schema = RestaurantPosSummaryArgs
    required_permissions = ("ai:use", "data:read")

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: RestaurantPosSummaryArgs) -> ToolResult:
        role_val = str(getattr(context, "user_role", "owner") or "owner")
        data = PosIntelligenceService(self._session).restaurant_dashboard(
            company_id=context.tenant.company_id,
            user_id=getattr(context, "user_id", None),
            user_role=role_val,
            currency=arguments.currency,
            days=arguments.days,
        )
        return ToolResult(tool=self.name, ok=True, data=data)
