from fastapi import APIRouter, Depends

from backend.app.dependencies.subscription import require_active_subscription

from backend.app.routers.ai_chat import router as ai_chat_router
from backend.app.routers.ai_memory import router as ai_memory_router
from backend.app.routers.ai_support import router as ai_support_router
from backend.app.routers.accounting import router as accounting_router
from backend.app.routers.live_intelligence import router as live_intelligence_router, webhook_router as live_webhook_router
from backend.app.routers.tax import router as tax_router
from backend.app.routers.admin import router as admin_router
from backend.app.routers.platform_admin import router as platform_admin_router
from backend.app.routers.ceo_command_center import router as ceo_command_center_router
from backend.app.routers.assistants import router as assistants_router
from backend.app.routers.auth import router as auth_router
from backend.app.routers.account_settings import router as account_settings_router
from backend.app.routers.billing import router as billing_router
from backend.app.routers.voice_provisioning import router as voice_provisioning_router
from backend.app.routers.central_ai import router as central_ai_router
from backend.app.routers.commerce import router as commerce_router
from backend.app.routers.crm import (
	google_oauth_callback_router,
	router as crm_router,
)
from backend.app.routers.cross_agent import router as cross_agent_router
from backend.app.routers.dashboard import router as dashboard_router
from backend.app.routers.proactive_intelligence import router as proactive_intelligence_router
from backend.app.routers.my_business import router as my_business_router
from backend.app.routers.kpi_preferences import router as kpi_preferences_router
from backend.app.routers.theme_preferences import router as theme_preferences_router
from backend.app.routers.locale_preferences import router as locale_preferences_router
from backend.app.routers.global_intelligence import router as global_intelligence_router
from backend.app.routers.dataset_archives import router as dataset_archives_router
from backend.app.routers.datasets import router as datasets_router
from backend.app.routers.employees import router as employees_router
from backend.app.routers.hr import router as hr_router
from backend.app.routers.fx_display import router as fx_display_router
from backend.app.routers.health import router as health_router
from backend.app.routers.internal_commerce import router as internal_commerce_router
from backend.app.routers.internal_platform_metrics import router as internal_platform_metrics_router
from backend.app.routers.platform_metrics import router as platform_metrics_router
from backend.app.routers.internal_retraining import router as internal_retraining_router
from backend.app.routers.internal_connector_ai import router as internal_connector_ai_router
from backend.app.routers.internal_versioning import router as internal_versioning_router
from backend.app.routers.modules import router as modules_router
from backend.app.routers.onboarding import router as onboarding_router
from backend.app.routers.contracts import router as contracts_router
from backend.app.routers.performance import router as performance_router
from backend.app.routers.retail import router as retail_router
from backend.app.routers.sectors import router as sectors_router
from backend.app.routers.security import router as security_router
from backend.app.routers.tenant_locale import router as tenant_locale_router
from backend.app.routers.company_sector import router as company_sector_router
from backend.app.routers.sector_engine import (
    public_worldwide_router as sector_worldwide_public_router,
    router as sector_engine_router,
)
from backend.app.routers.transport import router as transport_router
from backend.app.routers.pharmacy import router as pharmacy_router
from backend.app.routers.procurement import router as procurement_router
from backend.app.routers.projects import router as projects_router
from backend.app.routers.manufacturing import router as manufacturing_router
from backend.app.routers.pos import router as pos_router
from backend.app.routers.connectors_matrix import router as connectors_matrix_router
from backend.app.routers.public_advisor import router as public_advisor_router
from backend.app.routers.academy import router as academy_router
from backend.app.routers.email_webhooks import router as email_webhooks_router
from backend.app.routers.public_contact import router as public_contact_router
from backend.app.routers.my_day import router as my_day_router
from backend.app.routers.commercial_receipts import router as commercial_receipts_router
from backend.app.routers.document_vault import router as document_vault_router
from backend.app.routers.company_ai_analysis import router as company_ai_analysis_router
from backend.app.routers.trading import router as trading_router
from backend.app.routers.training import router as training_router
from backend.app.routers.voice import router as voice_router
from backend.app.routers.ai_voice import router as ai_voice_router
from backend.app.routers.workspace import router as workspace_router
from backend.app.routers.workforce import router as workforce_router
from backend.app.routers.documents import legal_router, ocr_router
from backend.app.routers.secure_downloads import router as secure_downloads_router
from backend.app.routers.media import router as media_router
from backend.app.routers.ads import router as ads_router
from backend.app.routers.automations import router as automations_router
from backend.app.routers.marketplace import router as marketplace_router
from backend.app.routers.agents_catalog import router as agents_catalog_router
from backend.app.routers.tenant_business import customers_router, sales_router
from backend.app.routers.tenant_products_recommendations import (
	products_router,
	recommendations_router,
)

api_router = APIRouter()
api_router.include_router(security_router, prefix="/api/v1")
api_router.include_router(workspace_router, prefix="/api/v1")
api_router.include_router(workforce_router, prefix="/api/v1")
api_router.include_router(marketplace_router, prefix="/api/v1")
api_router.include_router(ocr_router, prefix="/api/v1")
api_router.include_router(legal_router, prefix="/api/v1")
api_router.include_router(secure_downloads_router, prefix="/api/v1")
api_router.include_router(media_router, prefix="/api/v1")
api_router.include_router(ads_router, prefix="/api/v1")
api_router.include_router(automations_router, prefix="/api/v1")
api_router.include_router(agents_catalog_router, prefix="/api/v1")
api_router.include_router(health_router, prefix="/api/v1")
api_router.include_router(
	ai_chat_router,
	prefix="/api/v1",
)
api_router.include_router(
	central_ai_router,
	prefix="/api/v1",
)
api_router.include_router(
	ai_memory_router,
	prefix="/api/v1",
)
api_router.include_router(ai_support_router, prefix="/api/v1")
api_router.include_router(admin_router, prefix="/api/v1")
api_router.include_router(platform_admin_router, prefix="/api/v1")
api_router.include_router(platform_metrics_router, prefix="/api/v1")
api_router.include_router(ceo_command_center_router, prefix="/api/v1")
api_router.include_router(
	assistants_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(auth_router, prefix="/api/v1")
api_router.include_router(account_settings_router, prefix="/api/v1")
api_router.include_router(fx_display_router, prefix="/api/v1", dependencies=[Depends(require_active_subscription)])
api_router.include_router(tenant_locale_router, prefix="/api/v1")
api_router.include_router(company_sector_router, prefix="/api/v1")
api_router.include_router(company_ai_analysis_router, prefix="/api/v1")
api_router.include_router(billing_router, prefix="/api/v1")
from backend.app.routers.addons import router as addons_router
api_router.include_router(addons_router, prefix="/api/v1")
api_router.include_router(commerce_router, prefix="/api/v1")
api_router.include_router(
	dashboard_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	kpi_preferences_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
# Personal chrome preferences (available to tenant users and platform operators).
api_router.include_router(theme_preferences_router, prefix="/api/v1")
api_router.include_router(locale_preferences_router, prefix="/api/v1")
api_router.include_router(
	global_intelligence_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	sales_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	customers_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	products_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	recommendations_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
# Dataset ingestion and management are core platform capabilities available
# on every paid tier. The routes still require an authenticated tenant and
# enforce company scoping; only paid AI/business execution uses the subscription
# gate below. In particular, an active subscription must not block Base users
# from uploading their own data.
api_router.include_router(datasets_router, prefix="/api/v1")
api_router.include_router(trading_router, prefix="/api/v1", dependencies=[Depends(require_active_subscription)])
api_router.include_router(dataset_archives_router, prefix="/api/v1")
api_router.include_router(onboarding_router, prefix="/api/v1")
api_router.include_router(contracts_router, prefix="/api/v1")
api_router.include_router(sectors_router, prefix="/api/v1")
api_router.include_router(
	modules_router,
	prefix="/api/v1",
)
api_router.include_router(
	retail_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	employees_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	hr_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	training_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	crm_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
# Google redirects here without an Avenqo JWT/cookie. The callback authenticates
# the transaction with its signed, tenant-bound OAuth state instead.
api_router.include_router(google_oauth_callback_router, prefix="/api/v1")
api_router.include_router(voice_router, prefix="/api/v1")
api_router.include_router(voice_provisioning_router, prefix="/api/v1")
api_router.include_router(
	accounting_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	tax_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(live_webhook_router, prefix="/api/v1")
api_router.include_router(
	live_intelligence_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(ai_voice_router, prefix="/api/v1")
api_router.include_router(
	cross_agent_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	performance_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
# Read-only official worldwide catalogs (UN M49, ISIC, SCIAN, NAICS, NACE, UK SIC, ISCO-08, O*NET)
# must be reachable during unauthenticated /signup onboarding before a tenant exists.
api_router.include_router(sector_worldwide_public_router, prefix="/api/v1")
api_router.include_router(
	sector_engine_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	transport_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	pharmacy_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	procurement_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	projects_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	manufacturing_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	pos_router,
	prefix="/api/v1",
)
api_router.include_router(connectors_matrix_router, prefix="/api/v1")
api_router.include_router(public_advisor_router, prefix="/api/v1")
api_router.include_router(academy_router, prefix="/api/v1")
api_router.include_router(email_webhooks_router, prefix="/api/v1")
api_router.include_router(public_contact_router, prefix="/api/v1")
api_router.include_router(
	my_day_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	commercial_receipts_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	document_vault_router,
	prefix="/api/v1",
)
api_router.include_router(
	proactive_intelligence_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)
api_router.include_router(
	my_business_router,
	prefix="/api/v1",
	dependencies=[Depends(require_active_subscription)],
)

# Routeur interne (Auto Retraining Enterprise, Phase 8) : jamais sous
# `/api/v1`, jamais consommé par le frontend utilisateur.
api_router.include_router(internal_retraining_router, prefix="/internal")
api_router.include_router(internal_connector_ai_router, prefix="/internal")
api_router.include_router(internal_commerce_router, prefix="/internal")
api_router.include_router(internal_platform_metrics_router, prefix="/internal")

# Routeur interne (Model Versioning Enterprise, Phase 9) : idem, jamais
# consommé par le frontend utilisateur.
api_router.include_router(internal_versioning_router, prefix="/internal")
