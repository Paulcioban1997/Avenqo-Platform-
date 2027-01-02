from __future__ import annotations

from uuid import UUID

import json
from pathlib import Path
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, List

from pydantic import Field
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Centralise les paramÃ¨tres chargÃ©s depuis les variables d'environnement."""

    model_config = SettingsConfigDict(
        env_file="backend/.env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = Field(default="Avenqo", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    app_description: str = Field(
        default="Enterprise-grade SaaS AI Platform foundation",
        alias="APP_DESCRIPTION",
    )
    environment: str = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=True, alias="DEBUG")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    host: str = Field(default="127.0.0.1", alias="HOST")
    port: int = Field(default=8000, alias="PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    cors_origins: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"],
        alias="CORS_ORIGINS",
    )
    # Hôtes HTTP autorisés (TrustedHostMiddleware). "*" en développement ; à
    # restreindre explicitement (ex. api.avenqo.ca) en production.
    allowed_hosts: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: ["*"],
        alias="ALLOWED_HOSTS",
    )
    database_url: str = Field(
        default="sqlite:///./var/avenqo.db",
        validation_alias="DATABASE_URL",
    )
    artifact_root: str = Field(default="var/artifacts", alias="ARTIFACT_ROOT")
    model_registry_root: str = Field(default="var/models", alias="MODEL_REGISTRY_ROOT")
    dataset_max_upload_mb: int = Field(default=250, alias="DATASET_MAX_UPLOAD_MB")
    training_execution_mode: str = Field(default="auto", alias="TRAINING_EXECUTION_MODE")
    training_search_max_rows: int = Field(default=50_000, ge=1, alias="TRAINING_SEARCH_MAX_ROWS")
    training_final_fit_max_rows: int = Field(default=120_000, ge=1, alias="TRAINING_FINAL_FIT_MAX_ROWS")
    training_unsupervised_max_rows: int = Field(default=30_000, ge=1, alias="TRAINING_UNSUPERVISED_MAX_ROWS")
    training_recommendation_search_max_rows: int = Field(
        default=80_000,
        ge=1,
        alias="TRAINING_RECOMMENDATION_SEARCH_MAX_ROWS",
    )
    training_recommendation_final_fit_max_rows: int = Field(
        default=160_000,
        ge=1,
        alias="TRAINING_RECOMMENDATION_FINAL_FIT_MAX_ROWS",
    )
    training_explainability_max_rows: int = Field(
        default=2_000,
        ge=1,
        alias="TRAINING_EXPLAINABILITY_MAX_ROWS",
    )
    training_search_max_parallel_jobs: int = Field(
        default=1,
        ge=1,
        le=4,
        alias="TRAINING_SEARCH_MAX_PARALLEL_JOBS",
    )
    connector_ai_evaluation_debounce_seconds: int = Field(
        default=300,
        ge=0,
        alias="CONNECTOR_AI_EVALUATION_DEBOUNCE_SECONDS",
    )
    connector_ai_evaluation_lease_seconds: int = Field(
        default=900,
        ge=30,
        alias="CONNECTOR_AI_EVALUATION_LEASE_SECONDS",
    )
    connector_ai_evaluation_batch_size: int = Field(
        default=20,
        ge=1,
        le=200,
        alias="CONNECTOR_AI_EVALUATION_BATCH_SIZE",
    )
    connector_ai_evaluation_max_attempts: int = Field(
        default=5,
        ge=1,
        le=50,
        alias="CONNECTOR_AI_EVALUATION_MAX_ATTEMPTS",
        description="Claims allowed per evaluation before it is parked as dead_letter.",
    )
    connector_ai_evaluation_backoff_seconds: int = Field(
        default=300,
        ge=0,
        alias="CONNECTOR_AI_EVALUATION_BACKOFF_SECONDS",
        description="Base delay after a failed evaluation; doubles per attempt (capped at 6 hours).",
    )
    connector_ai_scheduler_enabled: bool = Field(
        default=True,
        alias="CONNECTOR_AI_SCHEDULER_ENABLED",
        description="Kill switch of the Connector AI cron. false: the route claims nothing.",
    )
    connector_ai_scheduler_token: str = Field(
        default="",
        alias="CONNECTOR_AI_SCHEDULER_TOKEN",
    )
    connector_ai_scheduler_url: str = Field(
        default="",
        alias="CONNECTOR_AI_SCHEDULER_URL",
    )
    commerce_reconciliation_enabled: bool = Field(
        default=True,
        alias="COMMERCE_RECONCILIATION_ENABLED",
        description="Kill switch of the commerce reconciliation cron. false: the route claims nothing.",
    )
    commerce_reconciliation_company_opt_in: bool | None = Field(
        default=None,
        alias="COMMERCE_RECONCILIATION_COMPANY_OPT_IN",
        description=(
            "true: only companies listed in company_scheduler_opt_ins are reconciled. "
            "Unset: required in sandbox/staging, not required elsewhere."
        ),
    )
    commerce_reconciliation_max_attempts: int = Field(
        default=5,
        ge=1,
        le=50,
        alias="COMMERCE_RECONCILIATION_MAX_ATTEMPTS",
        description="Consecutive failed reconciliations before a connection is parked.",
    )
    commerce_reconciliation_backoff_seconds: int = Field(
        default=900,
        ge=0,
        alias="COMMERCE_RECONCILIATION_BACKOFF_SECONDS",
        description="Base delay after a failed reconciliation; doubles per failure (capped at 6 hours).",
    )
    commerce_reconciliation_batch_size: int = Field(
        default=25,
        ge=1,
        le=500,
        alias="COMMERCE_RECONCILIATION_BATCH_SIZE",
        description="Maximum connections reconciled by one cron run.",
    )
    commerce_reconciliation_scheduler_url: str = Field(
        default="",
        alias="COMMERCE_RECONCILIATION_SCHEDULER_URL",
    )
    platform_reconciliation_enabled: bool = Field(
        default=False,
        alias="PLATFORM_RECONCILIATION_ENABLED",
    )
    platform_reconciliation_interval_seconds: int = Field(
        default=3600,
        ge=60,
        alias="PLATFORM_RECONCILIATION_INTERVAL_SECONDS",
    )
    platform_reconciliation_initial_delay_seconds: float = Field(
        default=30.0,
        ge=0,
        alias="PLATFORM_RECONCILIATION_INITIAL_DELAY_SECONDS",
    )
    platform_health_probe_enabled: bool = Field(
        default=False,
        alias="PLATFORM_HEALTH_PROBE_ENABLED",
    )
    platform_health_probe_interval_seconds: int = Field(
        default=300,
        ge=60,
        alias="PLATFORM_HEALTH_PROBE_INTERVAL_SECONDS",
    )
    platform_health_probe_initial_delay_seconds: float = Field(
        default=20.0,
        ge=0,
        alias="PLATFORM_HEALTH_PROBE_INITIAL_DELAY_SECONDS",
    )
    platform_health_retention_days: int = Field(
        default=90,
        ge=7,
        le=400,
        alias="PLATFORM_HEALTH_RETENTION_DAYS",
    )
    llm_provider: str = Field(default="openai", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-6.2-sol", alias="LLM_MODEL")
    # Chaque fournisseur IA a son propre espace de noms de modèles (les modèles
    # OpenAI ne sont pas valides pour Anthropic ou Gemini, et inversement) —
    # `llm_model` reste le défaut/rétrocompatible pour le fournisseur unique
    # (Phase 28), mais le Resilient AI Gateway (Phase 32) utilise ces valeurs
    # spécifiques par fournisseur pour éviter les erreurs "modèle inconnu".
    openai_model: str = Field(default="gpt-6.2-sol", alias="OPENAI_MODEL")
    openai_config_model: str | None = Field(default=None, alias="OPENAI_CONFIG_MODEL")
    openai_use_responses_api: bool = Field(default=True, alias="OPENAI_USE_RESPONSES_API")
    ai_assistant_enabled: bool = Field(default=True, alias="AI_ASSISTANT_ENABLED")
    ai_workspace_config_enabled: bool = Field(default=True, alias="AI_WORKSPACE_CONFIG_ENABLED")
    ai_monthly_budget_cad: Decimal | None = Field(default=None, gt=0, alias="AI_MONTHLY_BUDGET_CAD")
    anthropic_model: str = Field(default="claude-sonnet-4-6", alias="ANTHROPIC_MODEL")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    xai_model: str = Field(default="grok-4.3", alias="XAI_MODEL")
    xai_base_url: str = Field(default="https://api.x.ai/v1", alias="XAI_BASE_URL")
    vertex_enabled: bool = Field(default=False, alias="VERTEX_ENABLED")
    vertex_project: str = Field(default="", alias="VERTEX_PROJECT")
    vertex_location: str = Field(default="", alias="VERTEX_LOCATION")
    vertex_model: str = Field(default="", alias="VERTEX_MODEL")
    vertex_service_account_email: str = Field(default="", alias="VERTEX_SERVICE_ACCOUNT_EMAIL")
    google_service_account_json: str | None = Field(default=None, alias="GOOGLE_SERVICE_ACCOUNT_JSON")
    llm_temperature: float = Field(default=0.2, ge=0.0, le=1.0, alias="LLM_TEMPERATURE")
    llm_max_tokens: int = Field(default=800, ge=1, le=8192, alias="LLM_MAX_TOKENS")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    google_ai_api_key: str | None = Field(default=None, alias="GOOGLE_AI_API_KEY")
    xai_api_key: str | None = Field(default=None, alias="XAI_API_KEY")
    auth_access_minutes: int = Field(default=15, alias="AUTH_ACCESS_MINUTES")
    auth_refresh_days: int = Field(default=30, alias="AUTH_REFRESH_DAYS")
    auth_jwt_secret: str = Field(
        default="development-only-change-this-jwt-secret",
        min_length=32,
        alias="AUTH_JWT_SECRET",
    )
    auth_jwt_algorithm: str = Field(default="HS256", alias="AUTH_JWT_ALGORITHM")
    auth_jwt_issuer: str = Field(default="avenqo-api", alias="AUTH_JWT_ISSUER")
    auth_jwt_audience: str = Field(default="avenqo-clients", alias="AUTH_JWT_AUDIENCE")
    # Shared secret that lets the first-party BFF assert a client IP. Empty means
    # forwarded IP headers are ignored and rate limits use the TCP peer.
    bff_client_ip_secret: str = Field(default="", alias="AVENQO_BFF_CLIENT_IP_SECRET")
    auth_cookie_secure: bool | None = Field(default=None, alias="AUTH_COOKIE_SECURE")
    frontend_url: str = Field(default="http://localhost:3000", alias="FRONTEND_URL")
    # Explicit authorized private/contracted worldwide place-search provider.
    # No automatic use of the donated public Nominatim endpoint.
    world_geocoding_url: str | None = Field(default=None, alias="WORLD_GEOCODING_URL")
    city_geocoding_enabled: bool = Field(default=False, alias="CITY_GEOCODING_ENABLED")
    city_geocoding_url: str = Field(
        default="https://nominatim.openstreetmap.org/search",
        alias="CITY_GEOCODING_URL",
    )
    city_geocoding_user_agent: str = Field(
        default="Avenqo-Sandbox/1.0 (support@avenqo.ca)",
        alias="CITY_GEOCODING_USER_AGENT",
    )
    city_geocoding_timeout_seconds: float = Field(
        default=8.0,
        ge=1.0,
        le=20.0,
        alias="CITY_GEOCODING_TIMEOUT_SECONDS",
    )

    def public_api_origin(self) -> str:
        """Canonical public API origin for this environment. Never logs secrets."""
        env = self.environment.strip().lower()
        if env == "sandbox":
            return "https://avenqo-platform-sandbox.up.railway.app"
        if env == "production":
            return "https://api.avenqo.ca"
        return f"http://{self.host}:{self.port}"

    def public_frontend_origin(self) -> str:
        return self.frontend_url.strip().rstrip("/")
    email_provider: str = Field(default="smtp", alias="EMAIL_PROVIDER")
    sandbox_allow_external_email: bool = Field(default=False, alias="SANDBOX_ALLOW_EXTERNAL_EMAIL")
    sandbox_email_capture_enabled: bool = Field(default=False, alias="SANDBOX_EMAIL_CAPTURE_ENABLED")
    sandbox_approved_email_recipients: str = Field(
        default="",
        alias="SANDBOX_APPROVED_EMAIL_RECIPIENTS",
        description="Comma-separated sandbox addresses allowed to receive real transactional email.",
    )
    sandbox_commerce_sync_enabled: bool = Field(default=False, alias="SANDBOX_COMMERCE_SYNC_ENABLED")
    email_api_key: str | None = Field(default=None, alias="EMAIL_API_KEY")
    email_from_email: str = Field(default="info@avenqo.ca", alias="EMAIL_FROM_EMAIL")
    email_from_name: str = Field(default="AVENQO | PMC Solutions AI Inc.", alias="EMAIL_FROM_NAME")
    resend_webhook_secret: str | None = Field(default=None, alias="RESEND_WEBHOOK_SECRET")
    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str | None = Field(default=None, alias="SMTP_USERNAME")
    smtp_password: str | None = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="info@avenqo.ca", alias="SMTP_FROM_EMAIL")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    avenqo_owner_notification_email: str | None = Field(default=None, alias="AVENQO_OWNER_NOTIFICATION_EMAIL")
    stripe_secret_key: str | None = Field(default=None, alias="STRIPE_SECRET_KEY")
    # Phase 9: Optional isolated Stripe TEST credentials so designated TEST tenants
    # (e.g., Produits Ero) can run real Stripe TEST subscriptions in Production without
    # ever switching Production globally away from sk_live.
    stripe_test_secret_key: str | None = Field(default=None, alias="STRIPE_TEST_SECRET_KEY")
    stripe_test_webhook_secret: str | None = Field(default=None, alias="STRIPE_TEST_WEBHOOK_SECRET")
    stripe_test_price_professional: str | None = Field(default=None, alias="STRIPE_TEST_PRICE_PROFESSIONAL")
    stripe_test_price_professional_annual: str | None = Field(default=None, alias="STRIPE_TEST_PRICE_PROFESSIONAL_ANNUAL")
    stripe_automatic_tax_enabled: bool = Field(default=False, alias="STRIPE_AUTOMATIC_TAX_ENABLED")
    stripe_live_credit_packs_enabled: bool = Field(
        default=False,
        alias="STRIPE_LIVE_CREDIT_PACKS_ENABLED",
        description="Explicit commercial authorization gate required before selling AI credit packs in Stripe LIVE / Production mode.",
    )
    stripe_webhook_secret: str | None = Field(default=None, alias="STRIPE_WEBHOOK_SECRET")
    stripe_price_base: str | None = Field(default=None, alias="STRIPE_PRICE_BASE")
    stripe_price_demo: str | None = Field(default=None, alias="STRIPE_PRICE_DEMO")
    stripe_price_professional: str | None = Field(default=None, alias="STRIPE_PRICE_PROFESSIONAL")
    stripe_price_base_annual: str | None = Field(default=None, alias="STRIPE_PRICE_BASE_ANNUAL")
    stripe_price_professional_annual: str | None = Field(default=None, alias="STRIPE_PRICE_PROFESSIONAL_ANNUAL")
    stripe_prices_by_currency: Annotated[dict[str, dict[str, str]], NoDecode] = Field(
        default_factory=dict,
        alias="STRIPE_PRICES_BY_CURRENCY",
    )
    # Six owner-approved CAD prices. Keep old price variables for historical
    # subscriptions, reconciliation, and pre-Master checkout attempts.
    stripe_master_plan_prices: Annotated[dict[str, str], NoDecode] = Field(
        default_factory=dict, alias="STRIPE_MASTER_PLAN_PRICES",
    )
    # Explicit immutable foreign-currency Master prices, disabled unless configured.
    stripe_master_local_plan_prices: Annotated[dict[str, dict[str, dict[str, str | int]]], NoDecode] = Field(
        default_factory=dict, alias="STRIPE_MASTER_LOCAL_PLAN_PRICES",
    )
    # Historical Stripe prices are recognized on incoming webhooks only.
    # They must never be selected by a new checkout.
    stripe_legacy_plan_prices: Annotated[dict[str, str], NoDecode] = Field(
        default_factory=dict,
        alias="STRIPE_LEGACY_PLAN_PRICES",
    )
    stripe_price_credit_demo: str | None = Field(default=None, alias="STRIPE_PRICE_CREDIT_DEMO")
    stripe_price_credit_professional: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_PROFESSIONAL",
    )
    stripe_price_credit_6500: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_6500",
    )
    stripe_price_credit_25000: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_25000",
    )
    stripe_price_credit_65000: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_65000",
    )
    stripe_price_credit_professional_6500: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_PROFESSIONAL_6500",
    )
    stripe_price_credit_professional_25000: str | None = Field(
        default=None,
        alias="STRIPE_PRICE_CREDIT_PROFESSIONAL_25000",
    )
    stripe_price_enterprise: str | None = Field(default=None, alias="STRIPE_PRICE_ENTERPRISE")
    stripe_price_enterprise_annual: str | None = Field(default=None, alias="STRIPE_PRICE_ENTERPRISE_ANNUAL")
    stripe_addon_prices: Annotated[dict[str, dict[str, str]], NoDecode] = Field(
        default_factory=dict,
        alias="STRIPE_ADDON_PRICES",
    )
    connector_encryption_keys: Annotated[List[str], NoDecode] = Field(
        default_factory=list,
        alias="CONNECTOR_ENCRYPTION_KEYS",
    )
    mfa_encryption_keys: Annotated[List[str], NoDecode] = Field(
        default_factory=list,
        alias="MFA_ENCRYPTION_KEYS",
    )
    shopify_client_id: str | None = Field(default=None, alias="SHOPIFY_CLIENT_ID")
    shopify_client_secret: str | None = Field(default=None, alias="SHOPIFY_CLIENT_SECRET")
    shopify_redirect_uri: str | None = Field(default=None, alias="SHOPIFY_REDIRECT_URI")
    shopify_webhook_uri: str = Field(
        default="http://localhost:8000/api/v1/connectors/shopify/webhook",
        alias="SHOPIFY_WEBHOOK_URI",
    )
    shopify_api_version: str = Field(default="2026-07", alias="SHOPIFY_API_VERSION")
    shopify_scopes: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: [
            "read_orders",
            "read_customers",
            "read_products",
            "read_inventory",
            "read_locations",
        ],
        alias="SHOPIFY_SCOPES",
    )
    woocommerce_callback_uri: str | None = Field(
        default=None,
        alias="WOOCOMMERCE_CALLBACK_URI",
    )
    woocommerce_webhook_uri: str | None = Field(
        default=None,
        alias="WOOCOMMERCE_WEBHOOK_URI",
    )
    woocommerce_app_name: str = Field(default="Avenqo", alias="WOOCOMMERCE_APP_NAME")
    woocommerce_allow_insecure_localhost: bool = Field(
        default=False,
        alias="WOOCOMMERCE_ALLOW_INSECURE_LOCALHOST",
    )
    telnyx_api_key: str | None = Field(default=None, alias="TELNYX_API_KEY")
    telnyx_voice_connection_id: str | None = Field(default=None, alias="TELNYX_VOICE_CONNECTION_ID")
    telnyx_public_key: str | None = Field(default=None, alias="TELNYX_PUBLIC_KEY")
    telnyx_media_enabled: bool = Field(default=False, alias="TELNYX_MEDIA_ENABLED")
    telnyx_media_inbound_enabled: bool = Field(default=False, alias="TELNYX_MEDIA_INBOUND_ENABLED")
    telnyx_media_stream_base_url: str | None = Field(default=None, alias="TELNYX_MEDIA_STREAM_BASE_URL")
    telnyx_messaging_profile_id: str | None = Field(default=None, alias="TELNYX_MESSAGING_PROFILE_ID")
    retell_api_key: str | None = Field(default=None, alias="RETELL_API_KEY")
    retell_api_base_url: str = Field(default="https://api.retellai.com", alias="RETELL_API_BASE_URL")
    retell_sip_domain: str = Field(default="sip.retellai.com", alias="RETELL_SIP_DOMAIN")
    voice_stt_provider: str | None = Field(default="openai", alias="VOICE_STT_PROVIDER")
    voice_stt_model: str | None = Field(default="gpt-4o-mini-transcribe", alias="VOICE_STT_MODEL")
    voice_tts_provider: str | None = Field(default="openai", alias="VOICE_TTS_PROVIDER")
    voice_tts_model: str | None = Field(default="gpt-4o-mini-tts", alias="VOICE_TTS_MODEL")
    voice_tts_voice: str | None = Field(default="marin", alias="VOICE_TTS_VOICE")
    voice_realtime_provider: str | None = Field(default="openai", alias="VOICE_REALTIME_PROVIDER")
    # Isolated model lab only. This flag cannot enable unmetered PSTN inference.
    voice_open_speech_lab_enabled: bool = Field(default=False, alias="VOICE_OPEN_SPEECH_LAB_ENABLED")
    voice_open_speech_company_ids: list[UUID] = Field(default_factory=list, alias="VOICE_OPEN_SPEECH_COMPANY_IDS")
    voice_open_speech_asr_url: str | None = Field(default=None, alias="VOICE_OPEN_SPEECH_ASR_URL")
    voice_open_speech_tts_url: str | None = Field(default=None, alias="VOICE_OPEN_SPEECH_TTS_URL")
    voice_open_speech_api_key: str | None = Field(default=None, repr=False, alias="VOICE_OPEN_SPEECH_API_KEY")
    voice_open_speech_tts_backend: str = Field(default="kokoro", alias="VOICE_OPEN_SPEECH_TTS_BACKEND")
    voice_commercial_enabled: bool = Field(default=False, alias="VOICE_COMMERCIAL_ENABLED")
    voice_long_calls_enabled: bool = Field(default=False, alias="VOICE_LONG_CALLS_ENABLED")
    voice_sandbox_test_guard_enabled: bool = Field(default=True, alias="VOICE_SANDBOX_TEST_GUARD_ENABLED")
    voice_plan_max_call_seconds: dict[str, int | None] = Field(default_factory=lambda: {"base": 3600, "professional": 3600, "enterprise": None}, alias="VOICE_PLAN_MAX_CALL_SECONDS")
    voice_budget_rate_ceiling_usd_per_minute: Decimal | None = Field(default=None, gt=0, le=100, allow_inf_nan=False, alias="VOICE_BUDGET_RATE_CEILING_USD_PER_MINUTE")
    voice_auth_max_session_seconds: int = Field(default=600, ge=60, le=86400, alias="VOICE_AUTH_MAX_SESSION_SECONDS")
    voice_realtime_rotation_seconds: int = Field(default=3000, ge=60, le=3300, alias="VOICE_REALTIME_ROTATION_SECONDS")
    voice_commercial_max_call_seconds:int=Field(default=3600,ge=60,le=86400,alias="VOICE_COMMERCIAL_MAX_CALL_SECONDS")
    voice_commercial_payments_enabled: bool = Field(default=False, alias="VOICE_COMMERCIAL_PAYMENTS_ENABLED")
    voice_telecom_purchases_enabled: bool = Field(default=False, alias="VOICE_TELECOM_PURCHASES_ENABLED")
    voice_provisioning_worker_enabled: bool = Field(default=False, alias="VOICE_PROVISIONING_WORKER_ENABLED")
    voice_certified_realtime_locales: list[str] = Field(default_factory=list, alias="VOICE_CERTIFIED_REALTIME_LOCALES")
    voice_approved_realtime_models: list[str] = Field(default_factory=list, alias="VOICE_APPROVED_REALTIME_MODELS")
    voice_realtime_model: str | None = Field(default="gpt-live-1", alias="VOICE_REALTIME_MODEL")
    voice_realtime_fallback_model: str = Field(default="gpt-realtime-2.1", alias="VOICE_REALTIME_FALLBACK_MODEL")
    voice_reasoning_model: str = Field(default="gpt-6.2-astra", alias="VOICE_REASONING_MODEL")
    voice_reasoning_effort: str = Field(default="medium", alias="VOICE_REASONING_EFFORT")
    voice_standard_reasoning_model: str = Field(default="gpt-6.2-sol", alias="VOICE_STANDARD_REASONING_MODEL")
    voice_architecture_mode: str = Field(default="hybrid_realtime_central", alias="VOICE_ARCHITECTURE_MODE")
    voice_allow_astra_escalation: bool = Field(default=False, alias="VOICE_ALLOW_ASTRA_ESCALATION")
    ai_upgrade_legacy_openai_model_in_sandbox: bool = Field(
        default=True,
        alias="AI_UPGRADE_LEGACY_OPENAI_MODEL_IN_SANDBOX",
    )
    voice_ai_coach_enabled: bool = Field(default=True, alias="VOICE_AI_COACH_ENABLED")
    gemini_live_model: str = Field(default="gemini-3.8-live", alias="GEMINI_LIVE_MODEL")
    gemini_live_voice: str = Field(default="Aoede", alias="GEMINI_LIVE_VOICE")
    gemini_live_extended_thinking_model: str = Field(
        default="gemini-3.8-live-extended-thinking",
        alias="GEMINI_LIVE_EXTENDED_THINKING_MODEL",
    )
    voice_realtime_supported_locales: list[str] = Field(default_factory=lambda: ["fr", "en", "ro"], alias="VOICE_REALTIME_SUPPORTED_LOCALES")

    @field_validator("voice_realtime_supported_locales", mode="before")
    @classmethod
    def _parse_voice_locales(cls, value: object) -> list[str]:
        if not value:
            return ["fr", "en", "ro"]
        if isinstance(value, str):
            import json
            trimmed = value.strip()
            if trimmed.startswith("[") and trimmed.endswith("]"):
                try:
                    parsed = json.loads(trimmed)
                    if isinstance(parsed, list):
                        result = [str(item).strip() for item in parsed if str(item).strip()]
                        return result or ["fr", "en", "ro"]
                except Exception:
                    pass
            result = [part.strip() for part in trimmed.split(",") if part.strip()]
            return result or ["fr", "en", "ro"]
        if isinstance(value, (list, tuple, set)):
            result = [str(item).strip() for item in value if str(item).strip()]
            return result or ["fr", "en", "ro"]
        return ["fr", "en", "ro"]

    voice_pin_max_attempts: int = Field(default=5, ge=3, le=10, alias="VOICE_PIN_MAX_ATTEMPTS")
    voice_pin_lockout_seconds: int = Field(default=900, ge=60, le=86400, alias="VOICE_PIN_LOCKOUT_SECONDS")
    voice_tenant_max_total_auth_per_window: int = Field(default=120, ge=10, le=5000, alias="VOICE_TENANT_MAX_TOTAL_AUTH_PER_WINDOW")
    voice_tenant_max_failed_auth_per_window: int = Field(default=30, ge=5, le=500, alias="VOICE_TENANT_MAX_FAILED_AUTH_PER_WINDOW")
    voice_tenant_auth_window_seconds: int = Field(default=60, ge=10, le=3600, alias="VOICE_TENANT_AUTH_WINDOW_SECONDS")
    voice_pin_max_scan_candidates: int = Field(default=20, ge=1, le=100, alias="VOICE_PIN_MAX_SCAN_CANDIDATES")
    redis_url: str | None = Field(default=None, alias="REDIS_URL")
    voice_shared_dispatcher_number: str = Field(default="+14386075438", alias="VOICE_SHARED_DISPATCHER_NUMBER")
    voice_routing_nip_max_attempts: int = Field(default=3, ge=1, le=10, alias="VOICE_ROUTING_NIP_MAX_ATTEMPTS")
    telnyx_webhook_max_age_seconds: int = Field(default=300, ge=30, le=3600, alias="TELNYX_WEBHOOK_MAX_AGE_SECONDS")
    google_calendar_client_id: str | None = Field(default=None, alias="GOOGLE_CALENDAR_CLIENT_ID")
    google_calendar_client_secret: str | None = Field(default=None, alias="GOOGLE_CALENDAR_CLIENT_SECRET")
    google_calendar_redirect_uri: str | None = Field(default=None, alias="GOOGLE_CALENDAR_REDIRECT_URI")
    google_calendar_return_origins: str = Field(default="", alias="GOOGLE_CALENDAR_RETURN_ORIGINS")
    microsoft_calendar_client_id: str | None = Field(default=None, alias="MICROSOFT_CALENDAR_CLIENT_ID")
    microsoft_calendar_client_secret: str | None = Field(default=None, alias="MICROSOFT_CALENDAR_CLIENT_SECRET")
    microsoft_calendar_redirect_uri: str | None = Field(default=None, alias="MICROSOFT_CALENDAR_REDIRECT_URI")
    google_ads_client_id: str | None = Field(default=None, alias="GOOGLE_ADS_CLIENT_ID")
    google_ads_client_secret: str | None = Field(default=None, alias="GOOGLE_ADS_CLIENT_SECRET")
    google_ads_developer_token: str | None = Field(default=None, alias="GOOGLE_ADS_DEVELOPER_TOKEN")
    google_ads_redirect_uri: str | None = Field(default=None, alias="GOOGLE_ADS_REDIRECT_URI")
    meta_ads_app_id: str | None = Field(default=None, alias="META_ADS_APP_ID")
    meta_ads_app_secret: str | None = Field(default=None, alias="META_ADS_APP_SECRET")
    meta_ads_redirect_uri: str | None = Field(default=None, alias="META_ADS_REDIRECT_URI")
    ai_max_tool_iterations: int = Field(default=5, ge=1, le=20, alias="AI_MAX_TOOL_ITERATIONS")
    ai_max_tools_per_request: int = Field(default=8, ge=1, le=50, alias="AI_MAX_TOOLS_PER_REQUEST")
    ai_max_tool_result_chars: int = Field(default=8000, ge=500, alias="AI_MAX_TOOL_RESULT_CHARS")
    # Dérogations de quotas IA configurables par plan Avenqo (demo/professional/
    # enterprise/custom_enterprise) et pour les essais via la clé "trial".
    # L'allocation de crédits mensuelle vient du
    # catalogue commercial; ces valeurs permettent de la remplacer, ainsi que
    # les limites techniques des autres métriques.
    ai_quota_limits: dict[str, dict[str, int]] = Field(default_factory=dict, alias="AI_QUOTA_LIMITS")
    # Essai gratuit de 7 jours (configurable, sans affecter les clients existants).
    trial_duration_days: int = Field(default=7, ge=1, le=30, alias="TRIAL_DURATION_DAYS")
    # Isolated opt-in candidate; never enable in LIVE or change existing tenants.
    sandbox_card_first_signup_enabled: bool = Field(default=False, alias="SANDBOX_CARD_FIRST_SIGNUP_ENABLED")
    trial_ai_credits_base: int = Field(default=1500, ge=0, le=50000, alias="TRIAL_AI_CREDITS_BASE")
    trial_ai_credits_professional: int = Field(default=5000, ge=0, le=100000, alias="TRIAL_AI_CREDITS_PROFESSIONAL")
    # Politique de fraîcheur des modèles/prédictions (Phase 31.1) : défaut TECHNIQUE
    # configurable (pas un engagement commercial) — voir backend/app/services/prediction_freshness.py.
    ai_freshness_stale_after_days: int = Field(default=7, ge=0, alias="AI_FRESHNESS_STALE_AFTER_DAYS")
    ai_freshness_expired_after_days: int = Field(default=30, ge=0, alias="AI_FRESHNESS_EXPIRED_AFTER_DAYS")
    ai_freshness_block_on_expired: bool = Field(default=True, alias="AI_FRESHNESS_BLOCK_ON_EXPIRED")
    # Resilient AI Gateway (Phase 32) : ordre de fournisseurs primaire/fallback
    # (aucun engagement commercial — défauts techniques). Un fallback sans clé
    # API configurée est simplement ignoré par `LLMProviderFactory.create_gateway`.
    ai_primary_provider: str = Field(default="openai", alias="AI_PRIMARY_PROVIDER")
    ai_fallback_provider_1: str | None = Field(default=None, alias="AI_FALLBACK_PROVIDER_1")
    ai_fallback_provider_2: str | None = Field(default=None, alias="AI_FALLBACK_PROVIDER_2")
    ai_request_timeout_seconds: float = Field(default=90.0, gt=0, le=100.0, alias="AI_REQUEST_TIMEOUT_SECONDS")
    ai_gateway_max_retries: int = Field(default=2, ge=0, le=10, alias="AI_GATEWAY_MAX_RETRIES")
    ai_gateway_base_delay_seconds: float = Field(default=0.5, ge=0.0, le=30.0, alias="AI_GATEWAY_BASE_DELAY_SECONDS")
    ai_gateway_max_delay_seconds: float = Field(default=4.0, ge=0.0, le=60.0, alias="AI_GATEWAY_MAX_DELAY_SECONDS")
    ai_gateway_circuit_failure_threshold: int = Field(default=3, ge=1, le=20, alias="AI_GATEWAY_CIRCUIT_FAILURE_THRESHOLD")
    ai_gateway_circuit_cooldown_seconds: float = Field(default=30.0, ge=1.0, le=600.0, alias="AI_GATEWAY_CIRCUIT_COOLDOWN_SECONDS")
    avenqo_provider_cost_per_credit_usd: Decimal = Field(
        default=Decimal("0.00030"),
        gt=0,
        alias="AVENQO_PROVIDER_COST_PER_CREDIT_USD",
    )
    ai_credit_reservation_ttl_minutes: int = Field(
        default=1440,
        ge=1,
        le=10080,
        alias="AI_CREDIT_RESERVATION_TTL_MINUTES",
    )
    ai_credit_minimum_charge: int = Field(default=1, ge=0, alias="AI_CREDIT_MINIMUM_CHARGE")
    ai_credit_minimum_reserve: int = Field(default=1, ge=1, alias="AI_CREDIT_MINIMUM_RESERVE")
    ai_credit_margin_protection_factor: Decimal = Field(
        default=Decimal("1"), gt=0, alias="AI_CREDIT_MARGIN_PROTECTION_FACTOR"
    )
    ai_max_estimated_provider_cost_usd: Decimal | None = Field(
        default=None, gt=0, alias="AI_MAX_ESTIMATED_PROVIDER_COST_USD"
    )
    ai_max_input_tokens_per_request: int | None = Field(
        default=None, gt=0, alias="AI_MAX_INPUT_TOKENS_PER_REQUEST"
    )
    ai_max_output_tokens_per_request: int | None = Field(
        default=None, gt=0, alias="AI_MAX_OUTPUT_TOKENS_PER_REQUEST"
    )
    ai_max_request_credits: int | None = Field(
        default=None, gt=0, alias="AI_MAX_REQUEST_CREDITS"
    )
    ai_max_session_credits: int | None = Field(
        default=None, gt=0, alias="AI_MAX_SESSION_CREDITS"
    )
    ai_max_session_cost_usd: Decimal | None = Field(
        default=None, gt=0, alias="AI_MAX_SESSION_COST_USD"
    )
    ai_max_company_monthly_cost_usd: Decimal | None = Field(
        default=None, gt=0, alias="AI_MAX_COMPANY_MONTHLY_COST_USD"
    )
    ai_model_rate_card: dict[str, dict[str, object]] = Field(
        default_factory=dict,
        alias="AI_MODEL_RATE_CARD",
    )
    ai_provider_models: dict[str, list[str]] = Field(
        default_factory=dict,
        alias="AI_PROVIDER_MODELS",
    )
    ai_model_catalog: dict[str, dict[str, object]] = Field(
        default_factory=dict,
        alias="AI_MODEL_CATALOG",
    )
    # Avenqo Platform Support AI (Phase 32) : dossier de la base de connaissances
    # produit (jamais les données métier d'un tenant — voir backend/app/ai/support/).
    ai_support_knowledge_root: str = Field(default="platform_knowledge", alias="AI_SUPPORT_KNOWLEDGE_ROOT")

    # Avenqo Enterprise Memory (Phase 7.2) : Mem0 OSS stockage sémantique persistant
    avenqo_memory_enabled: bool = Field(default=True, alias="AVENQO_MEMORY_ENABLED")
    avenqo_memory_backend: str = Field(default="qdrant", alias="AVENQO_MEMORY_BACKEND")
    avenqo_memory_storage_path: str = Field(default="var/avenqo_memory_qdrant", alias="AVENQO_MEMORY_STORAGE_PATH")
    avenqo_memory_collection_name: str = Field(default="avenqo_enterprise_memories", alias="AVENQO_MEMORY_COLLECTION_NAME")
    avenqo_memory_embedding_dims: int = Field(default=1536, alias="AVENQO_MEMORY_EMBEDDING_DIMS")
    avenqo_memory_max_context_items: int = Field(default=5, ge=1, le=20, alias="AVENQO_MEMORY_MAX_CONTEXT_ITEMS")
    avenqo_memory_embedder_provider: str = Field(default="openai", alias="AVENQO_MEMORY_EMBEDDER_PROVIDER")
    avenqo_memory_llm_provider: str = Field(default="openai", alias="AVENQO_MEMORY_LLM_PROVIDER")
    # Rate limiting (Phase 34) : limites TECHNIQUES par défaut (pas un engagement
    # commercial), configurables par déploiement. Fenêtre glissante en mémoire —
    # voir backend/app/core/rate_limit.py (limitation : par process, non partagée
    # entre plusieurs workers/instances ; acceptable pour ce stade du produit).
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rate_limit_auth_per_minute: int = Field(default=10, ge=1, alias="RATE_LIMIT_AUTH_PER_MINUTE")
    rate_limit_ai_per_minute: int = Field(default=30, ge=1, alias="RATE_LIMIT_AI_PER_MINUTE")
    rate_limit_webhook_per_minute: int = Field(default=120, ge=1, alias="RATE_LIMIT_WEBHOOK_PER_MINUTE")
    rate_limit_billing_per_minute: int = Field(default=20, ge=1, alias="RATE_LIMIT_BILLING_PER_MINUTE")
    rate_limit_admin_per_minute: int = Field(default=60, ge=1, alias="RATE_LIMIT_ADMIN_PER_MINUTE")
    rate_limit_signing_challenge_per_minute: int = Field(
        default=5, ge=1, alias="RATE_LIMIT_SIGNING_CHALLENGE_PER_MINUTE"
    )
    rate_limit_default_per_minute: int = Field(default=120, ge=1, alias="RATE_LIMIT_DEFAULT_PER_MINUTE")
    db_pool_size: int = Field(default=6, ge=1, le=100, alias="AVENQO_DB_POOL_SIZE")
    db_max_overflow: int = Field(default=12, ge=0, le=100, alias="AVENQO_DB_MAX_OVERFLOW")
    db_pool_timeout: float = Field(default=5.0, ge=1.0, le=60.0, alias="AVENQO_DB_POOL_TIMEOUT")
    # statement_timeout applies only to running SQL, not to LLM HTTP awaits.
    # After Central AI releases the pooled connection, a slow model cannot trip it.
    db_statement_timeout_ms: int = Field(default=15000, ge=0, le=120000, alias="AVENQO_DB_STATEMENT_TIMEOUT_MS")
    # idle_in_transaction applies only while a transaction is open. Central AI
    # commits and returns the connection before awaiting a provider.
    db_idle_in_transaction_timeout_ms: int = Field(
        default=60000, ge=0, le=300000, alias="AVENQO_DB_IDLE_IN_TRANSACTION_TIMEOUT_MS"
    )
    http_sync_thread_limit: int = Field(default=40, ge=8, le=256, alias="AVENQO_HTTP_SYNC_THREAD_LIMIT")

    # Sauvegarde/restauration (remédiation post-Phase 34) : répertoire local de
    # stockage des archives et politique de rétention par défaut (technique,
    # pas un engagement commercial) — voir backend/app/services/backup_service.py
    # et docs/backup-and-disaster-recovery.md.
    backup_root: str = Field(default="var/backups", alias="BACKUP_ROOT")
    backup_retention_days: int = Field(default=30, ge=1, alias="BACKUP_RETENTION_DAYS")
    backup_database_url: str | None = Field(default=None, alias="BACKUP_DATABASE_URL")
    # Stockage S3-compatible (Railway Storage Bucket / MinIO / AWS S3) — optionnel.
    # Si non configuré, les backups restent sur le disque local (comportement actuel).
    backup_s3_endpoint_url: str | None = Field(default=None, alias="BACKUP_S3_ENDPOINT_URL")
    backup_s3_bucket: str | None = Field(default=None, alias="BACKUP_S3_BUCKET")
    backup_s3_access_key: str | None = Field(default=None, alias="BACKUP_S3_ACCESS_KEY")
    backup_s3_secret_key: str | None = Field(default=None, alias="BACKUP_S3_SECRET_KEY")
    backup_s3_region: str = Field(default="auto", alias="BACKUP_S3_REGION")
    backup_scheduled_enabled: bool = Field(default=False, alias="BACKUP_SCHEDULED_ENABLED")
    backup_scheduled_interval_hours: int = Field(default=24, ge=1, alias="BACKUP_SCHEDULED_INTERVAL_HOURS")
    backup_scheduled_initial_delay_seconds: float = Field(
        default=15.0, ge=1.0, alias="BACKUP_SCHEDULED_INITIAL_DELAY_SECONDS"
    )

    # Stockage S3 dédié aux datasets et fichiers clients (séparation stricte avec les backups DB).
    dataset_s3_endpoint_url: str | None = Field(default=None, alias="DATASET_S3_ENDPOINT_URL")
    dataset_s3_bucket: str | None = Field(default=None, alias="DATASET_S3_BUCKET")
    dataset_s3_access_key: str | None = Field(default=None, alias="DATASET_S3_ACCESS_KEY")
    dataset_s3_secret_key: str | None = Field(default=None, alias="DATASET_S3_SECRET_KEY")
    dataset_s3_region: str | None = Field(default=None, alias="DATASET_S3_REGION")

    # Bootstrap sécurisé du compte platform_admin propriétaire (scripts/bootstrap_platform_admin.py).
    # Jamais loggé ni exposé via une réponse API. Voir docs/platform-admin-setup.md.
    platform_admin_email: str | None = Field(default=None, alias="PLATFORM_ADMIN_EMAIL")
    platform_admin_password: str | None = Field(default=None, alias="PLATFORM_ADMIN_PASSWORD")
    billing_legal_business_name: str | None = Field(default=None, alias="BILLING_LEGAL_BUSINESS_NAME")
    billing_business_address: str | None = Field(default=None, alias="BILLING_BUSINESS_ADDRESS")
    billing_business_tax_ids: dict[str, str] = Field(default_factory=dict, alias="BILLING_BUSINESS_TAX_IDS")
    billing_support_email: str = Field(default="info@avenqo.ca", alias="BILLING_SUPPORT_EMAIL")
    # Provider Legal Entity & Corporate Verification Gate
    provider_legal_name: str = Field(default="PMC SOLUTIONS AI", alias="PROVIDER_LEGAL_NAME")
    provider_incorporation_status: str = Field(default="UNVERIFIED_PENDING_INCORPORATION", alias="PROVIDER_INCORPORATION_STATUS")
    provider_incorporation_verified: bool = Field(default=False, alias="PROVIDER_INCORPORATION_VERIFIED")
    provider_legal_jurisdiction: str = Field(default="Québec, Canada", alias="PROVIDER_LEGAL_JURISDICTION")
    provider_authorized_signatory_name: str | None = Field(default=None, alias="PROVIDER_AUTHORIZED_SIGNATORY_NAME")
    provider_contracts_published: bool = Field(default=False, alias="PROVIDER_CONTRACTS_PUBLISHED")
    # Independent release switch: provider verification alone never activates signatures.
    legal_signing_enabled: bool = Field(default=False, alias="LEGAL_SIGNING_ENABLED")

    @field_validator("stripe_prices_by_currency", "stripe_addon_prices", mode="before")
    @classmethod
    def parse_stripe_prices_by_currency(cls, value: object) -> object:
        """Tolerate missing or corrupted Railway JSON; fall back to STRIPE_PRICE_*."""

        if value in (None, ""):
            return {}
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return {}
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return {}

    @field_validator("stripe_master_plan_prices", mode="before")
    @classmethod
    def parse_stripe_master_plan_prices(cls, value: object) -> object:
        if value in (None, "", {}):
            return {}
        if isinstance(value, str):
            value = json.loads(value)
        if value == {}:
            return {}
        keys = {f"{plan}:{interval}" for plan in ("base", "professional", "enterprise") for interval in ("month", "year")}
        if not isinstance(value, dict) or set(value) != keys or len(set(value.values())) != len(keys):
            raise ValueError("STRIPE_MASTER_PLAN_PRICES requires six distinct plan/interval prices")
        if any(not isinstance(price_id, str) or not price_id.startswith("price_") for price_id in value.values()):
            raise ValueError("Invalid Master Stripe price ID")
        return value

    @field_validator("stripe_master_local_plan_prices", mode="before")
    @classmethod
    def validate_local_plan_prices(cls, value: object) -> object:
        from payments.master_local_catalog import parse_local_tariffs
        return parse_local_tariffs(value)

    @field_validator("stripe_legacy_plan_prices", mode="before")
    @classmethod
    def parse_stripe_legacy_plan_prices(cls, value: object) -> object:
        if value in (None, ""):
            return {}
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, dict):
            raise ValueError("STRIPE_LEGACY_PLAN_PRICES must map price IDs to plan codes")
        result: dict[str, str] = {}
        for price_id, plan_code in value.items():
            if not isinstance(price_id, str) or not price_id.startswith("price_"):
                raise ValueError("Invalid legacy Stripe price ID")
            if plan_code not in ("base", "demo", "professional"):
                raise ValueError("Invalid legacy Stripe plan code")
            result[price_id] = "base" if plan_code == "demo" else plan_code
        return result

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        """Accepte une liste JSON ou une chaîne séparée par des virgules (`.env`)."""

        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return value
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @field_validator("connector_encryption_keys", "mfa_encryption_keys", "shopify_scopes", mode="before")
    @classmethod
    def parse_string_list(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @field_validator("openai_api_key", "anthropic_api_key", "google_ai_api_key", "xai_api_key", mode="before")
    @classmethod
    def normalize_ai_api_key(cls, value: object) -> object:
        # A copied trailing newline makes HTTP authorization headers invalid.
        if isinstance(value, str):
            return "".join(value.split()) or None
        return value

    @field_validator(
        "email_api_key", "smtp_host", "smtp_username", "smtp_password",
        "stripe_secret_key", "stripe_webhook_secret", "stripe_price_base",
        "stripe_price_demo", "stripe_price_professional", "stripe_price_enterprise",
        "stripe_price_base_annual", "stripe_price_professional_annual", "stripe_price_enterprise_annual",
        "stripe_price_credit_demo", "stripe_price_credit_professional",
        "stripe_price_credit_6500", "stripe_price_credit_25000",
        "stripe_price_credit_65000",
        "stripe_price_credit_professional_6500", "stripe_price_credit_professional_25000",
        "shopify_client_id", "shopify_client_secret", "shopify_redirect_uri",
        "woocommerce_callback_uri", "woocommerce_webhook_uri",
        "google_calendar_client_id", "google_calendar_client_secret", "google_calendar_redirect_uri",
        "microsoft_calendar_client_id", "microsoft_calendar_client_secret", "microsoft_calendar_redirect_uri",
        "google_ads_client_id", "google_ads_client_secret", "google_ads_developer_token", "google_ads_redirect_uri",
        "meta_ads_app_id", "meta_ads_app_secret", "meta_ads_redirect_uri",
        mode="before",
    )
    @classmethod
    def blank_to_none(cls, value: object) -> object:
        """Une valeur vide (ex. `SMTP_HOST=` dans un .env) compte comme absente."""

        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("email_provider")
    @classmethod
    def validate_email_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"smtp", "https_api", "sandbox_capture", "logging"}:
            raise ValueError("EMAIL_PROVIDER doit être 'smtp' ou 'https_api'")
        return normalized

    @field_validator("training_execution_mode")
    @classmethod
    def validate_training_execution_mode(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"auto", "inline", "subprocess"}:
            raise ValueError(
                "TRAINING_EXECUTION_MODE doit être 'auto', 'inline' ou 'subprocess'"
            )
        return normalized

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: object) -> object:
        """Accepte aussi les noms d'environnement courants."""

        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"release", "production", "prod"}:
                return False
            if normalized in {"development", "dev"}:
                return True
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if isinstance(value, str) and value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql://", 1)
        if isinstance(value, str) and value.strip().lower() == "sqlite:///:memory:":
            return "sqlite://"
        return value

    @model_validator(mode="after")
    def validate_production_auth(self) -> "Settings":
        env = self.environment.lower()
        local_ids = {str(entry["price_id"]) for offers in self.stripe_master_local_plan_prices.values() for entry in offers.values()}
        if local_ids and (not self.stripe_master_plan_prices or local_ids.intersection(self.stripe_master_plan_prices.values()) or local_ids.intersection(self.stripe_legacy_plan_prices)):
            raise ValueError("Local Master prices require distinct, configured CAD anchor prices and cannot reuse legacy prices")
        if self.sandbox_card_first_signup_enabled and (
            env != "sandbox"
            or not (self.stripe_secret_key or "").startswith("sk_test_")
            or not (self.stripe_webhook_secret or "").strip()
            or self.trial_duration_days != 7
        ):
            raise ValueError("Card-first signup requires Sandbox, Stripe Test, a webhook secret and seven trial days")
        if env in {"production", "prod"}:
            missing: list[str] = []
            if not self.database_url.strip() or self.database_url == "sqlite:///./var/avenqo.db":
                missing.append("DATABASE_URL")
            if (
                not self.auth_jwt_secret.strip()
                or self.auth_jwt_secret in {
                    "development-only-change-this-jwt-secret",
                    "replace-with-at-least-32-random-characters",
                }
                or len(self.auth_jwt_secret.strip()) < 32
            ):
                missing.append("AUTH_JWT_SECRET")
            for name, value in (
                ("STRIPE_SECRET_KEY", self.stripe_secret_key),
                ("STRIPE_WEBHOOK_SECRET", self.stripe_webhook_secret),
                ("STRIPE_PRICE_DEMO", self.stripe_price_demo),
                ("STRIPE_PRICE_PROFESSIONAL", self.stripe_price_professional),
            ):
                if not value or not str(value).strip():
                    missing.append(name)
            clean_frontend = self.frontend_url.strip().rstrip("/")
            if clean_frontend not in {
                "https://avenqo.ca",
                "https://www.avenqo.ca",
            }:
                missing.append("FRONTEND_URL")
            if not self.cors_origins or any(
                not origin.startswith("https://") or "*" in origin for origin in self.cors_origins
            ):
                missing.append("CORS_ORIGINS")
            if not self.allowed_hosts or "*" in self.allowed_hosts:
                missing.append("ALLOWED_HOSTS")
            if self.email_provider == "sandbox_capture":
                raise ValueError("EMAIL_PROVIDER 'sandbox_capture' is strictly prohibited in production")
            if self.sandbox_email_capture_enabled:
                raise ValueError("SANDBOX_EMAIL_CAPTURE_ENABLED is strictly prohibited in production")
            if self._connectors_or_calendar_enabled() and not self.connector_encryption_keys:
                missing.append("CONNECTOR_ENCRYPTION_KEYS")
            if missing:
                raise ValueError(
                    "Configuration production manquante ou non sécurisée : "
                    + ", ".join(missing)
                )
        elif env in {"staging", "sandbox"}:
            missing: list[str] = []
            if (
                not self.auth_jwt_secret.strip()
                or self.auth_jwt_secret in {
                    "development-only-change-this-jwt-secret",
                    "replace-with-at-least-32-random-characters",
                }
                or len(self.auth_jwt_secret.strip()) < 32
            ):
                missing.append("AUTH_JWT_SECRET")
            if missing:
                raise ValueError(
                    "Configuration staging manquante ou non sécurisée : "
                    + ", ".join(missing)
                )
        return self

    @property
    def is_secure_cookie(self) -> bool:
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.environment.lower() in {"production", "prod", "staging", "sandbox"}

    @property
    def commerce_reconciliation_requires_company_opt_in(self) -> bool:
        if self.commerce_reconciliation_company_opt_in is not None:
            return self.commerce_reconciliation_company_opt_in
        return self.environment.lower() in {"sandbox", "staging"}

    @property
    def is_commerce_sync_allowed(self) -> bool:
        env = self.environment.lower()
        if env in {"production", "prod"}:
            return True
        if env in {"sandbox", "staging"}:
            return self.sandbox_commerce_sync_enabled
        return True

    @property
    def is_external_email_allowed(self) -> bool:
        env = self.environment.lower()
        if env in {"production", "prod"}:
            return True
        if env in {"sandbox", "staging"}:
            return self.sandbox_allow_external_email
        return True

    def sandbox_email_allowlist(self) -> set[str]:
        return {
            part.strip().lower()
            for part in (self.sandbox_approved_email_recipients or "").split(",")
            if part.strip() and "@" in part
        }

    def is_sandbox_email_recipient_approved(self, email: str) -> bool:
        """Sandbox may send real mail only to explicitly approved test recipients."""
        env = self.environment.lower()
        if env in {"production", "prod"}:
            return True
        if env not in {"sandbox", "staging"}:
            return True
        if not self.is_external_email_allowed:
            return False
        approved = self.sandbox_email_allowlist()
        if not approved:
            return False
        return (email or "").strip().lower() in approved

    @property
    def email_delivery_configured(self) -> bool:
        if self.email_provider == "sandbox_capture":
            return True
        if self.environment.lower() in {"sandbox", "staging", "test"} and self.sandbox_email_capture_enabled:
            return True
        if self.email_provider == "https_api":
            return self.https_email_delivery_configured
        return self.smtp_delivery_configured

    @property
    def https_email_delivery_configured(self) -> bool:
        return bool(self.email_api_key and self.email_from_email)

    @property
    def smtp_delivery_configured(self) -> bool:
        return bool(
            self.smtp_host
            and self.smtp_username
            and self.smtp_password
            and self.smtp_from_email
        )

    @property
    def billing_enabled(self) -> bool:
        """Facturation self-service Base/Professional pleinement configurée."""

        return bool(
            self.stripe_secret_key
            and self.stripe_webhook_secret
            and (self.stripe_price_base or self.stripe_price_demo)
            and self.stripe_price_professional
        )

    def _connectors_or_calendar_enabled(self) -> bool:
        shopify = bool(self.shopify_client_id and self.shopify_client_secret)
        woocommerce = bool(self.woocommerce_callback_uri or self.woocommerce_webhook_uri)
        calendar = bool(self.google_calendar_client_id and self.google_calendar_client_secret)
        return shopify or woocommerce or calendar

    @property
    def shopify_connector_configured(self) -> bool:
        return bool(
            self.connector_encryption_keys
            and self.shopify_client_id
            and self.shopify_client_secret
            and self.shopify_redirect_uri
        )

    @property
    def woocommerce_connector_configured(self) -> bool:
        return bool(
            self.connector_encryption_keys
            and self.woocommerce_callback_uri
            and self.woocommerce_webhook_uri
        )

    @property
    def resolved_training_execution_mode(self) -> str:
        if self.training_execution_mode != "auto":
            return self.training_execution_mode
        return (
            "inline"
            if self.environment.lower() in {"development", "dev", "test"}
            else "subprocess"
        )

    @property
    def backup_s3_enabled(self) -> bool:
        """Stockage S3 de backup configuré (bucket + clés requis ; endpoint optionnel)."""

        return bool(
            self.backup_s3_bucket
            and self.backup_s3_access_key
            and self.backup_s3_secret_key
        )

    @property
    def dataset_s3_enabled(self) -> bool:
        """Stockage S3 dédié exclusivement aux datasets clients.

        Ne bascule JAMAIS vers backup_s3 pour garantir l'isolation stricte
        entre données clients et sauvegardes d'infrastructure.
        """
        return bool(
            self.dataset_s3_bucket
            and self.dataset_s3_access_key
            and self.dataset_s3_secret_key
        )

    @property
    def dataset_storage_status(self) -> str:
        """Indique le statut précis de la configuration du stockage datasets.

        Valeurs :
        - 'S3_CONFIGURED' : Stockage S3 dédié entièrement configuré.
        - 'LOCAL_PERSISTENCE' : Aucun S3 dataset configuré, stockage local persistant actif.
        - 'STORAGE_CONFIGURATION_MISSING' : Configuration S3 dataset partielle ou incomplète.
        """
        has_any_s3 = bool(
            self.dataset_s3_bucket
            or self.dataset_s3_access_key
            or self.dataset_s3_secret_key
            or self.dataset_s3_endpoint_url
        )
        if not has_any_s3:
            return "LOCAL_PERSISTENCE"
        if self.dataset_s3_enabled:
            return "S3_CONFIGURED"
        return "STORAGE_CONFIGURATION_MISSING"""

    @property
    def app_title(self) -> str:
        return self.app_name

    def stripe_price_id(self, plan_code: str, currency_code: str | None = None, interval: str = "month") -> str | None:
        # Enterprise is CAD-only until other currency tariffs are explicitly approved.
        # Mapping a price does not itself bypass the sales-contact entitlement gate.
        if plan_code.strip().lower() == "enterprise":
            if (currency_code or "CAD").strip().upper() != "CAD":
                return None
            return {
                "month": self.stripe_price_enterprise,
                "year": self.stripe_price_enterprise_annual,
            }.get(interval)
        if interval == "year":
            normalized_plan = plan_code.strip().lower()
            if normalized_plan == "demo":
                normalized_plan = "base"
            return {
                "base": self.stripe_price_base_annual,
                "professional": self.stripe_price_professional_annual,
            }.get(normalized_plan)
        currency = (currency_code or "USD").strip().upper()
        normalized_plan = plan_code.strip().lower()
        if normalized_plan == "demo":
            normalized_plan = "base"
        localized_prices = (
            self.stripe_prices_by_currency.get(currency, {})
            or self.stripe_prices_by_currency.get(currency.lower(), {})
        )
        localized = localized_prices.get(normalized_plan)
        if not localized and normalized_plan == "base":
            localized = localized_prices.get("demo")
        if localized:
            return localized
        base_price = self.stripe_price_base or self.stripe_price_demo
        return {
            "base": base_price,
            "demo": base_price,
            "professional": self.stripe_price_professional,
        }.get(normalized_plan)

    def stripe_master_price_id(self, plan_code: str, interval: str, currency: str = "CAD") -> str | None:
        code = "base" if plan_code.strip().lower() == "demo" else plan_code.strip().lower()
        if currency == "CAD":
            return self.stripe_master_plan_prices.get(f"{code}:{interval}")
        entry = self.stripe_master_local_plan_prices.get(currency, {}).get(f"{code}:{interval}")
        return str(entry["price_id"]) if entry else None

    def stripe_master_plan_code(self, price_id: str) -> str | None:
        cad = next((key.split(":", 1)[0] for key, value in self.stripe_master_plan_prices.items() if value == price_id), None)
        if cad is not None:
            return cad
        return next((key.split(":", 1)[0] for offers in self.stripe_master_local_plan_prices.values() for key, entry in offers.items() if entry["price_id"] == price_id), None)

    def stripe_plan_code(self, price_id: str) -> str | None:
        master = self.stripe_master_plan_code(price_id)
        if master is not None:
            return master
        base_price = self.stripe_price_base or self.stripe_price_demo
        prices = {
            base_price: "base",
            self.stripe_price_demo: "base",
            self.stripe_price_professional: "professional",
            self.stripe_price_base_annual: "base",
            self.stripe_price_professional_annual: "professional",
            self.stripe_price_enterprise: "enterprise",
            self.stripe_price_enterprise_annual: "enterprise",
        }
        for plans in self.stripe_prices_by_currency.values():
            for plan_code, configured_price_id in plans.items():
                prices[configured_price_id] = "base" if plan_code == "demo" else plan_code
        return prices.get(price_id) or self.stripe_legacy_plan_prices.get(price_id)

    def stripe_addon_price_id(self, addon_code: str, interval: str = "month") -> str | None:
        configured = self.stripe_addon_prices.get(addon_code) or self.stripe_addon_prices.get(addon_code.lower())
        if not isinstance(configured, dict):
            return None
        key = "year" if interval == "year" else "month"
        price_id = configured.get(key) or configured.get("one_time")
        return str(price_id) if price_id else None

    def stripe_addon_code(self, price_id: str) -> str | None:
        for addon_code, configured in self.stripe_addon_prices.items():
            if not isinstance(configured, dict):
                continue
            if price_id in {str(value) for value in configured.values() if value}:
                return str(addon_code)
        return None

    def stripe_credit_price_id(self, pack_code: str) -> str | None:
        return {
            "credits_6500": (
                self.stripe_price_credit_6500
                or self.stripe_price_credit_demo
                or self.stripe_price_credit_professional_6500
            ),
            "credits_25000": (
                self.stripe_price_credit_25000
                or self.stripe_price_credit_professional_25000
                or self.stripe_price_credit_professional
            ),
            "credits_65000": (
                self.stripe_price_credit_65000
            ),
            "demo": self.stripe_price_credit_6500 or self.stripe_price_credit_demo,
            "demo_extra": self.stripe_price_credit_6500 or self.stripe_price_credit_demo,
            "professional": (
                self.stripe_price_credit_25000
                or self.stripe_price_credit_professional_25000
                or self.stripe_price_credit_professional
            ),
            "professional_extra": (
                self.stripe_price_credit_25000
                or self.stripe_price_credit_professional_25000
                or self.stripe_price_credit_professional
            ),
            "professional_6500": (
                self.stripe_price_credit_6500
                or self.stripe_price_credit_professional_6500
                or self.stripe_price_credit_demo
            ),
            "professional_25000": (
                self.stripe_price_credit_25000
                or self.stripe_price_credit_professional_25000
                or self.stripe_price_credit_professional
            ),
        }.get(pack_code)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

