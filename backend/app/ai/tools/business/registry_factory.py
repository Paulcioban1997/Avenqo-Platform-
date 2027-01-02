"""Construction du registre d'outils Avenqo et résolution des capacités tenant.

`resolve_tenant_capabilities` détermine quelles capacités optionnelles
(au-delà des données de vente de base) le tenant possède réellement, pour
que `ToolRegistry.available_for` ne propose jamais un outil inutilisable.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.app.ai.tools.business.finance_journal_tools import (
    GetPostedJournalMovementsTool, ListFinanceJournalPeriodsTool, ListFinanceAssetAccountsTool, GetFinanceCashScenarioTool,
)
from backend.app.ai.tools.business.accounting_tools import (
    GetCashFlowForecastTool,
    GetExpenseAnomaliesTool,
    GetFinancialOverviewTool,
    GetInvoiceDetailTool,
    GetInvoiceDownloadUrlTool,
    GetMonthlyExpensesTool,
    GetProfitMarginTool,
    GetUnpaidInvoicesTool,
    ReconcileSalesAndAccountingTool,
    SearchInvoicesTool,
)
from backend.app.ai.tools.business.automation_tools import (
    DraftAutomationWorkflowTool,
    ExecuteAutomationWorkflowTool,
)
from backend.app.ai.tools.business.cross_agent_tools import GetCrossAgentBusinessHealthTool
from backend.app.ai.tools.business.capability_tools import GetSubscriptionOptionsTool
from backend.app.ai.tools.business.document_tools import (
    AnalyzeLegalDocumentTool,
    ExtractInvoiceTotalsTool,
    GetContractDetailTool,
    GetContractDownloadUrlTool,
    GetDocumentCellEvidenceTool,
    GetDocumentDetailTool,
    GetDocumentDownloadUrlTool,
    GetDocumentSourceTool,
    GetOCRDocumentTool,
    ProposeAccountingFromOCRTool,
    SearchContractsTool,
    SearchDocumentsTool,
)
from backend.app.ai.tools.business.coach_tools import (
    GetMyDailyBriefingTool,
    GetMyTasksTool,
    MarkMyTaskCompletedTool,
    GetCoachingAdviceTool,
    OptimizeTaskExecutionTool,
    GetExecutiveBriefingTool,
)
from backend.app.ai.tools.business.marketing_tools import DraftMarketingCampaignTool
from backend.app.ai.tools.business.memory_tools import (
    SaveEnterpriseMemoryTool,
    SearchEnterpriseMemoryTool,
)
from backend.app.ai.tools.business.platform_tools import (
    GetAICreditsBalanceTool,
    GetCommerceConnectionsStatusTool,
)
from backend.app.ai.tools.business.pos_restaurant_tools import GetRestaurantPosSummaryTool
from backend.app.ai.tools.business.crm_tools import (
    CancelAppointmentTool,
    CheckAvailabilityTool,
    CreateAppointmentTool,
    GetCRMMetricsTool,
    GetCrmServicesTool,
    GetCRMOverviewTool,
    GetClientHistoryTool,
    GetClientTool,
    GetFollowUpRecommendationTool,
    GetHighRiskCustomersTool,
    GetLeadsToContactTool,
    GetRankedLeadsTool,
    GetTopRevenueDealsTool,
    ListAvailableSlotsTool,
    SearchAppointmentsTool,
    SearchClientsTool,
    UpdateAppointmentTool,
)
from backend.app.ai.tools.business.customer_tools import GetCustomerSegmentsTool, GetCustomerSummaryTool
from backend.app.ai.tools.business.commerce_tools import (
    GetInventorySummaryTool,
    GetProductDetailTool,
    ReserveProductTool,
)
from backend.app.ai.tools.business.predictive_tools import (
    GetAnomaliesTool,
    GetChurnRiskTool,
    GetDemandForecastTool,
    GetPredictionSummaryTool,
    GetSalesForecastTool,
    GetSegmentInsightsTool,
)
from backend.app.ai.tools.business.sales_tools import (
    GetBusinessOverviewTool,
    GetSalesComparisonTool,
    GetSalesSummaryTool,
    GetSalesTrendTool,
    GetTopProductsTool,
)
from backend.app.ai.tools.business.trading_tools import (
    GetTradingAssetQuoteTool,
    GetTradingPredictionsTool,
    GetTradingPortfolioRiskTool,
)
from backend.app.ai.tools.business.voice_intelligence_tools import (
    GetInventoryFreshnessTool,
    GetMyIdentityTool,
    GetProductMarginsTool,
    ListEnabledModulesTool,
    SearchProductsTool,
)
from backend.app.ai.tools.registry import ToolRegistry
from backend.app.models.enterprise_override import EnterpriseOverride
from backend.app.services.company_dataset_ingestion_service import CompanyDatasetIngestionService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.prediction_runtime import resolve_active_model_type
from modules.registry import RETAIL_MODULE_CODE
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.prediction.service import PredictionService

def build_business_tool_registry(
    session: Session,
    ingestion: CompanyDatasetIngestionService,
    prediction_service: PredictionService,
) -> ToolRegistry:
    """Enregistre tous les outils métier Avenqo, y compris ceux non disponibles."""

    registry = ToolRegistry()
    registry.register(GetSubscriptionOptionsTool(session))
    registry.register(GetBusinessOverviewTool(session, ingestion))
    registry.register(GetSalesSummaryTool(session, ingestion))
    registry.register(GetSalesTrendTool(session, ingestion))
    registry.register(GetSalesComparisonTool(session, ingestion))
    registry.register(GetTopProductsTool(session, ingestion))
    registry.register(GetCustomerSummaryTool(session, ingestion))
    registry.register(GetCustomerSegmentsTool(session, prediction_service))
    registry.register(GetProductDetailTool(session, ingestion))
    registry.register(ReserveProductTool(session, ingestion))
    registry.register(GetInventorySummaryTool(session, ingestion))
    # Phase 31 — Avenqo Predictive Intelligence : réutilise EXACTEMENT le
    # même Model Registry/PredictionService, jamais un second moteur.
    registry.register(GetChurnRiskTool(session, prediction_service))
    registry.register(GetSegmentInsightsTool(session, prediction_service))
    registry.register(GetDemandForecastTool(session, prediction_service))
    registry.register(GetSalesForecastTool(session, prediction_service))
    registry.register(GetAnomaliesTool(session, prediction_service))
    registry.register(GetPredictionSummaryTool(session))
    # Phase 13 & Production CRM AI Suite Tools
    registry.register(GetCRMOverviewTool(session))
    registry.register(GetLeadsToContactTool(session))
    registry.register(GetRankedLeadsTool(session))
    registry.register(GetHighRiskCustomersTool(session))
    registry.register(GetTopRevenueDealsTool(session))
    registry.register(GetFollowUpRecommendationTool(session))
    registry.register(SearchClientsTool(session))
    registry.register(GetClientTool(session))
    registry.register(CheckAvailabilityTool(session))
    registry.register(ListAvailableSlotsTool(session))
    registry.register(SearchAppointmentsTool(session))
    registry.register(CreateAppointmentTool(session))
    registry.register(UpdateAppointmentTool(session))
    registry.register(CancelAppointmentTool(session))
    registry.register(GetClientHistoryTool(session))
    registry.register(GetCRMMetricsTool(session))
    registry.register(GetCrmServicesTool(session))
    # Phase 14 — Accounting AI Tools
    registry.register(GetFinancialOverviewTool(session))
    registry.register(GetPostedJournalMovementsTool(session))
    registry.register(ListFinanceJournalPeriodsTool(session))
    registry.register(ListFinanceAssetAccountsTool(session))
    registry.register(GetFinanceCashScenarioTool(session))
    registry.register(GetMonthlyExpensesTool(session))
    registry.register(GetProfitMarginTool(session))
    registry.register(GetUnpaidInvoicesTool(session))
    registry.register(SearchInvoicesTool(session))
    registry.register(GetInvoiceDetailTool(session))
    registry.register(GetInvoiceDownloadUrlTool(session))
    registry.register(GetExpenseAnomaliesTool(session))
    registry.register(GetCashFlowForecastTool(session))
    registry.register(ReconcileSalesAndAccountingTool(session))
    # Phase 8.1 & Universal Copilot Phase 1 — Marketing, Documents, Contracts, Memory & Platform Tools
    registry.register(DraftMarketingCampaignTool(session))
    registry.register(GetOCRDocumentTool(session))
    registry.register(ProposeAccountingFromOCRTool(session))
    registry.register(AnalyzeLegalDocumentTool(session))
    registry.register(SearchDocumentsTool(session))
    registry.register(GetDocumentDetailTool(session))
    registry.register(GetDocumentSourceTool(session))
    registry.register(ExtractInvoiceTotalsTool(session))
    registry.register(GetDocumentCellEvidenceTool(session))
    registry.register(GetDocumentDownloadUrlTool(session))
    registry.register(SearchContractsTool(session))
    registry.register(GetContractDetailTool(session))
    registry.register(GetContractDownloadUrlTool(session))
    registry.register(SaveEnterpriseMemoryTool(session))
    registry.register(SearchEnterpriseMemoryTool(session))
    registry.register(DraftAutomationWorkflowTool(session))
    registry.register(ExecuteAutomationWorkflowTool(session))
    registry.register(GetCommerceConnectionsStatusTool(session))
    registry.register(GetAICreditsBalanceTool(session))
    # Phase 15 — Cross-Agent Synthesis Tools
    registry.register(GetCrossAgentBusinessHealthTool(session))
    # Phase Trading AI Voice & Central AI Integration
    registry.register(GetTradingAssetQuoteTool(session))
    registry.register(GetTradingPredictionsTool(session))
    registry.register(GetTradingPortfolioRiskTool(session))
    # Avenqo AI Employee Performance Coach Tools
    registry.register(GetMyDailyBriefingTool(session))
    registry.register(GetMyTasksTool(session))
    registry.register(MarkMyTaskCompletedTool(session))
    registry.register(GetCoachingAdviceTool(session))
    registry.register(OptimizeTaskExecutionTool(session))
    registry.register(GetExecutiveBriefingTool(session))
    # Universal Generative Voice & Central AI Intelligence Tools (Issue #130)
    registry.register(GetMyIdentityTool(session))
    registry.register(ListEnabledModulesTool(session))
    registry.register(SearchProductsTool(session))
    registry.register(GetProductMarginsTool(session))
    registry.register(GetInventoryFreshnessTool(session))
    registry.register(GetRestaurantPosSummaryTool(session))
    return registry


def resolve_tenant_capabilities(
    session: Session, tenant: TenantContext, prediction_service: PredictionService
) -> frozenset[str]:
    """Capacités optionnelles réellement disponibles pour ce tenant (pas d'inventaire)."""

    capabilities: set[str] = set()
    if resolve_active_model_type(session, tenant, RETAIL_MODULE_CODE, "segmentation") is not None:
        capabilities.add("segmentation")
    if resolve_active_model_type(session, tenant, RETAIL_MODULE_CODE, "churn") is not None:
        capabilities.add("churn")
    if resolve_active_model_type(session, tenant, RETAIL_MODULE_CODE, "demand") is not None:
        capabilities.add("demand_forecast")
    if resolve_active_model_type(session, tenant, RETAIL_MODULE_CODE, "weekly_forecast") is not None:
        capabilities.add("sales_forecast")
    if resolve_active_model_type(session, tenant, RETAIL_MODULE_CODE, "anomaly") is not None:
        capabilities.add("anomaly_detection")
    try:
        if ModuleEntitlementService(session).can_use_module(tenant, "trading"):
            capabilities.add("trading")
    except Exception:
        pass
    override = session.query(EnterpriseOverride).filter(
        EnterpriseOverride.company_id == tenant.company_id
    ).one_or_none()
    if override is not None:
        for capability, enabled in (override.capability_overrides or {}).items():
            if enabled:
                capabilities.add(capability)
            else:
                capabilities.discard(capability)
    return frozenset(capabilities)

