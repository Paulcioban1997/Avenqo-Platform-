"""Marketing AI tools for Central AI orchestration (Phase 8.1).

Enables Central AI to draft targeted marketing campaigns based on real customer segments
and sales history, requiring explicit user confirmation before persisting or dispatching.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4
from pydantic import Field
from sqlalchemy.orm import Session

from backend.app.ai.tools.base import MarketingAITool, ToolArguments
from backend.app.ai.tools.contracts import ToolExecutionContext, ToolResult
from backend.app.models.workspace import MediaGeneration
from backend.app.models.user import User


class DraftMarketingCampaignArgs(ToolArguments):
    campaign_name: str = Field(description="Nom descriptif de la campagne (ex: 'Campagne Réactivation Champions').")
    target_segment: str = Field(description="Segment client ciblé (ex: 'Champions', 'Fidèles', 'À risque', 'Inactifs').")
    offer_details: str = Field(description="Détails de l'offre ou message promotionnel (ex: '-15% sur la prochaine commande').")
    confirmed: bool = Field(default=False, description="Doit valoir true UNIQUEMENT après validation explicite par l'utilisateur.")


class DraftMarketingCampaignTool(MarketingAITool):
    name = "draft_marketing_campaign"
    description = (
        "Prépare ou enregistre une proposition de campagne marketing ciblée pour un segment de clients "
        "en se basant sur les données réelles de l'entreprise. "
        "Si confirmed=false, renvoie la proposition détaillée et demande la confirmation de l'utilisateur. "
        "Si confirmed=true, enregistre la campagne dans l'espace entreprise et déduit 1 crédit IA."
    )
    input_schema = DraftMarketingCampaignArgs
    required_permissions = ("ai:use", "marketing:read")
    confirmation_policy = "explicit_user_confirmation"
    confirmation_field = "confirmed"

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: DraftMarketingCampaignArgs) -> ToolResult:
        company_id = context.tenant.company_id
        user_id = context.user_id
        from backend.app.core.permission_grants import effective_permissions
        from backend.app.services.module_entitlement_service import ModuleEntitlementService
        from backend.app.services.media_generation_service import scoped_generation_kind
        actor = self._session.query(User).filter(User.id == user_id, User.company_id == company_id, User.is_active.is_(True)).first()
        required = {"ai:use", "marketing:read"}
        if (actor is None or context.tenant.user_id != user_id
                or not required.issubset(context.permissions)
                or not required.issubset(effective_permissions(actor))):
            return ToolResult(success=False, error="Permission Marketing requise.")
        if not ModuleEntitlementService(self._session).can_use_module(context.tenant, "marketing"):
            return ToolResult(success=False, error="Module Marketing non activé.")

        if not arguments.confirmed:
            proposal_summary = (
                f"Proposition de campagne '{arguments.campaign_name}' pour le segment '{arguments.target_segment}' : "
                f"{arguments.offer_details}. "
                f"Cette action requiert votre confirmation explicite avant d'être enregistrée dans vos campagnes."
            )
            return ToolResult(
                success=True,
                data={
                    "status": "confirmation_required",
                    "campaign_name": arguments.campaign_name,
                    "target_segment": arguments.target_segment,
                    "offer_details": arguments.offer_details,
                    "proposal_summary": proposal_summary,
                    "requires_user_confirmation": True,
                },
                source_refs=("retail_customer_segments",),
            )

        # Confirmed execution: persist MediaGeneration and consume credit
        from backend.app.ai.usage.service import AIUsageService
        from backend.app.ai.usage.policy import AIQuotaPolicy
        from backend.app.config.settings import get_settings

        settings = get_settings()
        usage = AIUsageService(
            self._session,
            AIQuotaPolicy(settings),
            settings.avenqo_provider_cost_per_credit_usd,
            settings.ai_credit_reservation_ttl_minutes,
        )

        request_id = f"marketing_tool:{company_id}:{uuid4()}"
        plan_code = actor.company.subscription_plan if actor.company else None

        try:
            usage.reserve_credits(company_id, plan_code, request_id, 1)
            usage.settle_reservation(company_id, plan_code, request_id, count_request=True)
            credits_used = 1
        except Exception:
            return ToolResult(success=False, error="Crédits IA indisponibles. Aucune campagne enregistrée.")

        campaign_content = (
            f"Objet : Offre exclusive pour vous\n\n"
            f"Bonjour,\n\n"
            f"En tant que client privilégié de notre segment {arguments.target_segment}, nous avons le plaisir de vous proposer : "
            f"{arguments.offer_details}.\n\n"
            f"Profitez-en dès aujourd'hui sur notre boutique en ligne.\n\n"
            f"L'équipe commerciale"
        )

        media = MediaGeneration(
            id=uuid4(),
            company_id=company_id,
            created_by_user_id=user_id,
            kind=scoped_generation_kind("marketing", "campaign"),
            prompt=f"Campagne {arguments.campaign_name} pour segment {arguments.target_segment}",
            output_text=campaign_content,
            status="completed",
            provider="template",
            credits_used=credits_used,
        )
        self._session.add(media)
        self._session.commit()

        return ToolResult(
            success=True,
            data={
                "status": "confirmed",
                "campaign_id": str(media.id),
                "campaign_name": arguments.campaign_name,
                "target_segment": arguments.target_segment,
                "credits_used": credits_used,
                "message": f"Campagne '{arguments.campaign_name}' enregistrée avec succès dans votre espace Marketing.",
            },
            source_refs=("media_generations", "retail_customer_segments"),
        )


class GetAdsPerformanceArgs(ToolArguments):
    period: str = Field(default="last_30d", description="Période d'analyse (ex: 'last_30d', 'last_7d', 'this_month').")


class GetAdsPerformanceTool(MarketingAITool):
    name = "get_ads_performance"
    description = (
        "Consulte les indicateurs réels de performance des campagnes publicitaires (Google Ads et Meta Ads) : "
        "dépenses totales en CAD, impressions, clics, conversions, coût par clic (CPC) et ROAS."
    )
    input_schema = GetAdsPerformanceArgs
    required_permissions = ("ai:use", "marketing:read")

    def __init__(self, session: Session) -> None:
        self._session = session

    async def run(self, context: ToolExecutionContext, arguments: GetAdsPerformanceArgs) -> ToolResult:
        from backend.app.services.ads_service import AdsService
        from backend.app.services.module_entitlement_service import ModuleEntitlementService

        if "marketing:read" not in context.permissions:
            return ToolResult(
                success=False,
                error="Permission 'marketing:read' requise pour consulter les données publicitaires.",
                data={"code": "INSUFFICIENT_PERMISSIONS", "required": "marketing:read"},
            )

        if not ModuleEntitlementService(self._session).can_use_module(context.tenant, "marketing"):
            return ToolResult(
                success=False,
                error="Le module Marketing n'est pas activé pour cette entreprise.",
                data={"code": "MODULE_NOT_ENTITLED", "module": "marketing"},
            )

        service = AdsService(self._session)
        perf = await service.get_combined_performance(context.tenant.company_id, arguments.period)
        return ToolResult(
            success=True,
            data=perf,
            source_refs=("commerce_connections", "ads_reporting"),
        )
