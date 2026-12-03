"""Tenant connector catalog, Shopify lifecycle, sync, and webhook routes."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, SecretStr

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from backend.app.config.settings import get_settings
from backend.app.connectors.shopify import ShopifyConnectorError
from backend.app.core.permissions import permissions_for
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, require_permission
from backend.app.dependencies.commerce import (
    get_commerce_connection_service,
    get_commerce_connector_registry,
    get_commerce_sync_runner,
    get_commerce_sync_service,
    get_connector_secret_cipher,
)
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher, ConnectorSecretError
from backend.app.dependencies.subscription import require_active_subscription
from backend.app.models import CommerceConnection, CommerceConnectionStatus
from backend.app.database import get_db
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from backend.app.schemas.commerce import (
    CommerceConnectionResponse,
    CommerceSyncAcceptedResponse,
    CommerceWebhookResponse,
    ConnectorCatalogResponse,
    GenericSyncRequest,
    ShopifyAuthorizationRequest,
    ShopifyAuthorizationResponse,
    UpdateConnectorSettingsRequest,
    WooCommerceAuthorizationRequest,
    WooCommerceCallbackPayload,
    WooCommerceManualConnectionRequest,
)
from backend.app.services.commerce_connection_service import (
    CommerceAuthorizationError,
    CommerceConnectionError,
    CommerceConnectionNotFound,
    CommerceConnectionService,
)
from backend.app.services.commerce_sync_runner import CommerceSyncRunner
from backend.app.services.commerce_sync_service import (
    CommerceSyncAlreadyRunning,
    CommerceSyncDataError,
    CommerceSyncService,
)
from backend.app.services.artifact_storage_health import artifact_storage_health
from shared.ai_engine.connectors.commerce import ConnectorCustomerStatus
from shared.ai_engine.connectors.registry import CommerceConnectorRegistry
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.exceptions import ConnectorNotRegisteredError

router = APIRouter(prefix="/connectors", tags=["connectors"])
manage_connectors = require_permission("data:manage")


def require_connector_read(
    identity: CurrentIdentity = Depends(get_current_identity),
) -> CurrentIdentity:
    from backend.app.core.permission_grants import effective_permissions
    if not {"data:read", "data:manage"}.intersection(
        effective_permissions(identity.user)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission insuffisante",
        )
    return identity


def _tenant(identity: CurrentIdentity) -> TenantContext:
    return TenantContext(company_id=identity.user.company_id)


def _connection_response(
    connection: CommerceConnection,
    *,
    reauthorization_available: bool = False,
) -> CommerceConnectionResponse:
    dataset_id = (connection.dataset_ids or {}).get("retail")
    try:
        parsed_dataset_id = UUID(str(dataset_id)) if dataset_id else None
    except (TypeError, ValueError):
        parsed_dataset_id = None
    shop_identity = (connection.sync_cursor or {}).get("shop") or {}
    setup_verified = connection.provider != "shopify" or (
        shop_identity.get("setup_verified") is True
        and bool(shop_identity.get("id"))
        and shop_identity.get("domain") == connection.external_account_id
    )
    is_demo_conn = bool(getattr(connection, "is_demo", False))
    connection_status = (
        "DEMO"
        if is_demo_conn
        else "DISCONNECTED"
        if connection.status == CommerceConnectionStatus.DISCONNECTED.value
        else "REAUTH_REQUIRED"
        if connection.status == CommerceConnectionStatus.REAUTH_REQUIRED.value
        else "CONNECTED"
        if getattr(connection, "encrypted_credentials", None) and setup_verified and (
            connection.status in {
                CommerceConnectionStatus.CONNECTED.value,
                CommerceConnectionStatus.SYNCING.value,
                CommerceConnectionStatus.PROCESSING.value,
                CommerceConnectionStatus.READY.value,
                CommerceConnectionStatus.COMPLETED.value,
                CommerceConnectionStatus.DEGRADED.value,
            }
            or (connection.status == CommerceConnectionStatus.FAILED.value and (
                connection.last_successful_sync is not None
                or (connection.provider == "shopify" and (connection.sync_cursor or {}).get("shop", {}).get("setup_verified") is True)
            ))
        )
        else "CONNECTING"
    )
    sync_status = connection.status
    storage_status = artifact_storage_health.status
    if (
        sync_status == CommerceConnectionStatus.READY.value
        and storage_status is not None
        and storage_status.status != "ok"
    ):
        sync_status = "DEGRADED"
    now = datetime.now(timezone.utc)
    is_stalled = False
    if connection.status in {
        CommerceConnectionStatus.SYNCING.value,
        CommerceConnectionStatus.PROCESSING.value,
    }:
        ref_time = connection.last_heartbeat or connection.sync_started_at
        if ref_time is not None:
            if ref_time.tzinfo is None:
                ref_time = ref_time.replace(tzinfo=timezone.utc)
            if now - ref_time > timedelta(minutes=3):
                is_stalled = True

    cursor = connection.sync_cursor or {}
    conn_settings = cursor.get("settings", {})
    is_enabled = conn_settings.get("is_enabled", True)
    default_entities = ["orders", "products", "customers", "inventory", "refunds"]
    selected_entities = conn_settings.get("selected_entities")
    if selected_entities is None:
        selected_entities = list(connection.capabilities or default_entities)

    return CommerceConnectionResponse(
        id=connection.id,
        provider=connection.provider,
        external_account_id=connection.external_account_id,
        display_name=connection.display_name,
        status=connection.status,
        connection_status=connection_status,
        sync_status=sync_status,
        capabilities=list(connection.capabilities or []),
        records_processed=connection.records_processed,
        records_created=getattr(connection, "records_created", 0) or 0,
        records_updated=getattr(connection, "records_updated", 0) or 0,
        records_failed=getattr(connection, "records_failed", 0) or 0,
        current_entity=connection.current_entity,
        error_category=connection.error_category,
        sync_run_id=getattr(connection, "sync_run_id", None),
        sync_error_code=getattr(connection, "sync_error_code", None),
        sync_error_message=getattr(connection, "sync_error_message", None),
        last_successful_sync=connection.last_successful_sync,
        sync_started_at=connection.sync_started_at,
        last_heartbeat=getattr(connection, "last_heartbeat", None),
        sync_completed_at=getattr(connection, "sync_completed_at", None),
        sync_failed_at=getattr(connection, "sync_failed_at", None),
        dataset_id=parsed_dataset_id,
        reauthorization_available=reauthorization_available,
        is_stalled=is_stalled,
        is_enabled=is_enabled,
        selected_entities=selected_entities,
        is_demo=is_demo_conn,
    )


def _internal_connector_test_allowed(
    identity: CurrentIdentity,
    registry: CommerceConnectorRegistry,
    provider: str,
) -> bool:
    settings = get_settings()
    return (
        settings.environment.lower() in {"sandbox", "staging"}
        and bool(getattr(identity.user, "is_platform_admin", False))
        and registry.definition(provider).customer_status
        == ConnectorCustomerStatus.COMING_SOON
        and registry.is_registered(provider)
    )


def _require_connector_launch_access(
    identity: CurrentIdentity,
    registry: CommerceConnectorRegistry,
    provider: str,
) -> None:
    if _connector_launch_allowed(identity, registry, provider):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Connector is not available",
    )


def _connector_launch_allowed(
    identity: CurrentIdentity,
    registry: CommerceConnectorRegistry,
    provider: str,
) -> bool:
    return (
        registry.definition(provider).customer_status
        == ConnectorCustomerStatus.AVAILABLE
        or _internal_connector_test_allowed(identity, registry, provider)
    )


def _woocommerce_reauthorization_required(connection: CommerceConnection) -> bool:
    return connection.provider == "woocommerce" and (
        connection.status == CommerceConnectionStatus.REAUTH_REQUIRED.value
        or connection.error_category
        in {"authorization_failed", "reauthorization_required"}
    )


@router.get("", response_model=list[ConnectorCatalogResponse])
def connector_catalog(
    identity: CurrentIdentity = Depends(require_connector_read),
    __: TenantContext = Depends(require_active_subscription),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> list[ConnectorCatalogResponse]:
    settings = get_settings()
    return [
        ConnectorCatalogResponse(
            provider=item.provider,
            display_name=item.display_name,
            category=item.category.value,
            customer_status=item.customer_status.value,
            auth_method=item.auth_method.value,
            capabilities=sorted(capability.value for capability in item.capabilities),
            description_key=item.description_key,
            icon_key=item.icon_key,
            supported_regions=list(item.supported_regions),
            configuration_requirements=list(item.configuration_requirements),
            documentation_url=item.documentation_url,
            supports_oauth=item.supports_oauth,
            supports_webhooks=item.supports_webhooks,
            supports_incremental_sync=item.supports_incremental_sync,
            external_registration_required=item.external_registration_required,
            callback_urls_required=item.callback_urls_required,
            webhook_urls_required=item.webhook_urls_required,
            scopes_required=list(item.scopes_required),
            review_required=item.review_required,
            sandbox_available=item.sandbox_available,
            markets_supported=list(item.supported_regions),
            priority=item.priority,
            configured=(
                settings.shopify_connector_configured
                if item.provider == "shopify"
                else settings.woocommerce_connector_configured
                if item.provider == "woocommerce"
                else False
            ),
            internal_test_available=_internal_connector_test_allowed(
                identity,
                registry,
                item.provider,
            ),
        )
        for item in registry.catalog()
    ]


@router.get("/catalog")
def canonical_connectors_catalog(
    identity: CurrentIdentity = Depends(require_connector_read),
    __: TenantContext = Depends(require_active_subscription),
) -> dict[str, Any]:
    """Exposes the exact canonical 22 connectors matrix strictly aligned with connections-view.tsx."""
    from backend.app.services.canonical_connectors import CANONICAL_22_CONNECTORS

    return {
        "connectors": CANONICAL_22_CONNECTORS,
        "total_count": len(CANONICAL_22_CONNECTORS),
        "categories": {
            "commerce": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "commerce"),
            "marketplace": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "marketplace"),
            "pos": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "pos"),
            "crm": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "crm"),
            "marketing": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "marketing"),
            "voice": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "voice"),
            "billing": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "billing"),
            "fulfillment": sum(1 for c in CANONICAL_22_CONNECTORS if c["category"] == "fulfillment"),
        },
        "available_count": sum(1 for c in CANONICAL_22_CONNECTORS if c["availability"] == "available"),
        "configuration_required_count": sum(1 for c in CANONICAL_22_CONNECTORS if c["availability"] == "configuration_required"),
        "partner_approval_pending_count": sum(1 for c in CANONICAL_22_CONNECTORS if c["availability"] == "partner_approval_pending"),
        "coming_soon_count": sum(1 for c in CANONICAL_22_CONNECTORS if c["availability"] == "coming_soon"),
    }



@router.get("/connections", response_model=list[CommerceConnectionResponse])
def list_connections(
    identity: CurrentIdentity = Depends(require_connector_read),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> list[CommerceConnectionResponse]:
    return [
        _connection_response(
            item,
            reauthorization_available=(
                _woocommerce_reauthorization_required(item)
                and _connector_launch_allowed(identity, registry, "woocommerce")
            ),
        )
        for item in service.list_connections(_tenant(identity))
    ]


_PLATFORM_CREDENTIALS: dict[str, tuple[str, ...]] = {
    "bigcommerce": ("BIGCOMMERCE_CLIENT_ID", "BIGCOMMERCE_CLIENT_SECRET"),
    "wix_ecommerce": ("WIX_APP_ID", "WIX_APP_SECRET"),
    "amazon_sp_api": ("AMAZON_SP_API_CLIENT_ID", "AMAZON_SP_API_CLIENT_SECRET", "AMAZON_AWS_ROLE_ARN"),
    "ebay": ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET"),
    "etsy": ("ETSY_API_KEY", "ETSY_SHARED_SECRET"),
    "walmart_marketplace": ("WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"),
    "tiktok_shop": ("TIKTOK_SHOP_APP_KEY", "TIKTOK_SHOP_APP_SECRET"),
    "square_pos": ("SQUARE_APPLICATION_ID", "SQUARE_APPLICATION_SECRET"),
    "clover_pos": ("CLOVER_APP_ID", "CLOVER_APP_SECRET"),
    "lightspeed_retail": ("LIGHTSPEED_CLIENT_ID", "LIGHTSPEED_CLIENT_SECRET"),
    "google_ads": ("GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CLIENT_ID", "GOOGLE_ADS_CLIENT_SECRET"),
    "meta_ads": ("META_APP_ID", "META_APP_SECRET"),
}


class TenantApiCredentialRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=64)
    account_id: str = Field(min_length=3, max_length=255)
    api_key: SecretStr
    api_secret: SecretStr | None = None
    activate_connection: bool = False
    load_sample_catalog: bool = False


class ProvisionStoreRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=64)
    store_name: str | None = None
    store_url: str | None = None


@router.get("/platform-credentials")
def platform_credentials(
    _: CurrentIdentity = Depends(require_connector_read),
) -> dict[str, dict[str, object]]:
    """Report which Sandbox app credentials are absent. Values are never returned."""
    report: dict[str, dict[str, object]] = {}
    for provider, names in _PLATFORM_CREDENTIALS.items():
        missing = [name for name in names if not os.environ.get(name)]
        report[provider] = {"oauth_ready": not missing, "missing": missing}
    return report


@router.post("/tenant-api-credentials", status_code=status.HTTP_201_CREATED)
def store_tenant_api_credentials(
    request: TenantApiCredentialRequest,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
) -> dict[str, object]:
    try:
        connection = service.store_unverified_api_credentials(
            _tenant(identity),
            provider=request.provider.strip().lower(),
            account_id=request.account_id,
            api_key=request.api_key.get_secret_value(),
            api_secret=request.api_secret.get_secret_value() if request.api_secret else None,
            activate=request.activate_connection,
            load_sample_catalog=request.load_sample_catalog,
        )
    except CommerceAuthorizationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConnectorSecretError:
        raise HTTPException(
            status_code=503,
            detail="Chiffrement des connecteurs indisponible : CONNECTOR_ENCRYPTION_KEYS",
        ) from None
    is_connected = connection.status in ("CONNECTED", "READY")
    return {
        "id": str(connection.id),
        "provider": connection.provider,
        "connection_status": "CONNECTED" if is_connected else "CONNECTING",
        "verified": is_connected,
        "is_demo": bool(getattr(connection, "is_demo", False)),
        "records_created": connection.records_created,
        "message": (
            "Identifiants enregistrés avec succès. Connexion en attente de synchronisation et de vérification."
            if not is_connected
            else "Connecteur actif."
        ),
    }


@router.post("/provision-store", status_code=status.HTTP_201_CREATED)
def provision_store(
    request: ProvisionStoreRequest,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
) -> dict[str, object]:
    """Instantly provisions a test/sandbox demo store with isolated synthetic demo catalog items."""
    settings = get_settings()
    if settings.environment.lower() in {"production", "prod"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le provisionnement automatique de boutiques démo est strictement interdit en environnement de production.",
        )
    provider_clean = request.provider.strip().lower()
    store_id = (request.store_url or request.store_name or f"sandbox-shop-{provider_clean}.avenqo.test").strip()
    try:
        connection = service.provision_demo_store(
            _tenant(identity),
            provider=provider_clean,
            store_name=request.store_name,
            store_url=store_id,
        )
    except CommerceAuthorizationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": str(connection.id),
        "provider": connection.provider,
        "store_name": connection.display_name,
        "connection_status": "DEMO",
        "verified": False,
        "is_demo": True,
        "records_created": connection.records_created,
        "message": f"Boutique de démonstration Sandbox ({connection.display_name}) créée avec 4 articles synthétiques. Données fictives isolées des stocks réels.",
    }


@router.delete("/demo-stores", status_code=status.HTTP_200_OK)
def delete_demo_stores(
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
) -> dict[str, object]:
    """Purges all Sandbox demo stores and their synthetic products for the tenant."""
    deleted_count = service.delete_demo_stores(_tenant(identity))
    return {
        "success": True,
        "deleted_stores_count": deleted_count,
        "message": f"{deleted_count} boutique(s) de démonstration et leurs articles synthétiques ont été supprimés.",
    }


@router.get(
    "/connections/{connection_id}",
    response_model=CommerceConnectionResponse,
)
def connection_detail(
    connection_id: UUID,
    identity: CurrentIdentity = Depends(require_connector_read),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> CommerceConnectionResponse:
    try:
        connection = service.get_connection(_tenant(identity), connection_id)
        return _connection_response(
            connection,
            reauthorization_available=(
                _woocommerce_reauthorization_required(connection)
                and _connector_launch_allowed(identity, registry, "woocommerce")
            ),
        )
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch(
    "/connections/{connection_id}/settings",
    response_model=CommerceConnectionResponse,
)
def update_connection_settings(
    connection_id: UUID,
    request: UpdateConnectorSettingsRequest,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> CommerceConnectionResponse:
    try:
        connection = service.update_connection_settings(
            _tenant(identity),
            connection_id,
            is_enabled=request.is_enabled,
            selected_entities=request.selected_entities,
        )
        return _connection_response(
            connection,
            reauthorization_available=(
                _woocommerce_reauthorization_required(connection)
                and _connector_launch_allowed(identity, registry, "woocommerce")
            ),
        )
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/shopify/authorize",
    response_model=ShopifyAuthorizationResponse,
)
def authorize_shopify(
    request: ShopifyAuthorizationRequest,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> ShopifyAuthorizationResponse:
    _require_connector_launch_access(identity, registry, "shopify")
    try:
        result = service.begin_shopify_oauth(
            _tenant(identity),
            actor_user_id=identity.user.id,
            shop_domain=request.shop_domain,
        )
    except (CommerceConnectionError, ConnectorNotRegisteredError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return ShopifyAuthorizationResponse(
        authorization_url=result.authorization_url,
        expires_at=result.expires_at,
    )


@router.get(
    "/shopify/authorize",
)
def authorize_shopify_get(
    shop: str | None = Query(None),
    shop_domain: str | None = Query(None),
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
):
    target_shop = (shop or shop_domain or "").strip()
    if not target_shop:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Le domaine de la boutique Shopify est requis")
    _require_connector_launch_access(identity, registry, "shopify")
    try:
        result = service.begin_shopify_oauth(
            _tenant(identity),
            actor_user_id=identity.user.id,
            shop_domain=target_shop,
        )
    except (CommerceConnectionError, ConnectorNotRegisteredError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return RedirectResponse(url=result.authorization_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.post(
    "/woocommerce/authorize",
    response_model=ShopifyAuthorizationResponse,
)
def authorize_woocommerce(
    request: WooCommerceAuthorizationRequest,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> ShopifyAuthorizationResponse:
    _require_connector_launch_access(identity, registry, "woocommerce")
    try:
        result = service.begin_woocommerce_authorization(
            _tenant(identity),
            actor_user_id=identity.user.id,
            store_url=request.store_url,
        )
    except (CommerceConnectionError, ConnectorNotRegisteredError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ShopifyAuthorizationResponse(
        authorization_url=result.authorization_url,
        expires_at=result.expires_at,
    )


@router.post(
    "/connections/{connection_id}/reauthorize",
    response_model=ShopifyAuthorizationResponse,
)
def reauthorize_woocommerce(
    connection_id: UUID,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> ShopifyAuthorizationResponse:
    _require_connector_launch_access(identity, registry, "woocommerce")
    tenant = _tenant(identity)
    try:
        connection = service.get_connection(tenant, connection_id)
        if not _woocommerce_reauthorization_required(connection):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="WooCommerce reauthorization is not required",
            )
        result = service.begin_woocommerce_reauthorization(
            tenant,
            actor_user_id=identity.user.id,
            connection_id=connection.id,
        )
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (CommerceConnectionError, ConnectorNotRegisteredError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ShopifyAuthorizationResponse(
        authorization_url=result.authorization_url,
        expires_at=result.expires_at,
    )


async def _finish_woocommerce_setup(
    connection: CommerceConnection,
    *,
    background_tasks: BackgroundTasks,
    service: CommerceConnectionService,
    sync: CommerceSyncService,
    runner: CommerceSyncRunner,
    registry: CommerceConnectorRegistry,
) -> CommerceConnection:
    tenant = TenantContext(company_id=connection.company_id)
    context = await service.sync_context(tenant, connection.id)
    try:
        await registry.get("woocommerce").register_webhooks(context)
        connection = service.mark_setup_complete(tenant, connection.id)
    except Exception:
        connection = service.mark_setup_degraded(
            tenant,
            connection.id,
            error_category="webhook_registration_failed",
        )
    sync.reserve(tenant, connection.id)
    background_tasks.add_task(runner.run_reserved, tenant, connection.id)
    return connection


@router.post(
    "/woocommerce/manual",
    response_model=CommerceConnectionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def connect_woocommerce_manual(
    request: WooCommerceManualConnectionRequest,
    background_tasks: BackgroundTasks,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> CommerceConnectionResponse:
    _require_connector_launch_access(identity, registry, "woocommerce")
    try:
        connection = await service.connect_woocommerce_manual(
            _tenant(identity),
            actor_user_id=identity.user.id,
            store_url=request.store_url,
            consumer_key=request.consumer_key.get_secret_value(),
            consumer_secret=request.consumer_secret.get_secret_value(),
        )
        connection = await _finish_woocommerce_setup(
            connection,
            background_tasks=background_tasks,
            service=service,
            sync=sync,
            runner=runner,
            registry=registry,
        )
    except (CommerceAuthorizationError, CommerceConnectionError) as exc:
        raw_err = str(exc)
        if "Invalid WooCommerce credentials" in raw_err:
            msg = "Clés WooCommerce invalides. Assurez-vous que la Consumer Key commence par 'ck_' et la Consumer Secret par 'cs_'."
        elif "Invalid WooCommerce store URL" in raw_err:
            msg = "URL de boutique WooCommerce invalide. Renseignez une URL complète et accessible (ex: https://ma-boutique.com)."
        elif "connection validation failed" in raw_err or "authentication was rejected" in raw_err:
            msg = f"Impossible de joindre la boutique WooCommerce ({request.store_url}). Assurez-vous que le domaine est accessible sur Internet (sans erreur DNS) et que les clés API disposent des droits Lecture/Écriture."
        else:
            msg = raw_err
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg) from exc
    except ConnectorNotRegisteredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return _connection_response(connection)


@router.post(
    "/shopify/manual",
    include_in_schema=False,
)
async def connect_shopify_manual(
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
):
    _require_connector_launch_access(identity, registry, "shopify")
    raise HTTPException(status_code=status.HTTP_410_GONE, detail="Shopify owner OAuth authorization is required. Use /connectors/shopify/authorize.")


@router.post(
    "/woocommerce/callback",
    response_model=CommerceConnectionResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def woocommerce_callback(
    request: Request,
    payload: WooCommerceCallbackPayload,
    background_tasks: BackgroundTasks,
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
) -> CommerceConnectionResponse:
    try:
        connection = await service.complete_woocommerce_authorization(
            raw_state=request.query_params.get("state", ""),
            callback_payload={
                "user_id": payload.user_id,
                "consumer_key": payload.consumer_key.get_secret_value(),
                "consumer_secret": payload.consumer_secret.get_secret_value(),
                "key_permissions": payload.key_permissions,
            },
        )
        background_tasks.add_task(
            runner.initialize_woocommerce,
            TenantContext(company_id=connection.company_id),
            connection.id,
        )
    except (CommerceAuthorizationError, CommerceConnectionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ConnectorNotRegisteredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return _connection_response(connection)


@router.get("/shopify/callback", include_in_schema=False)
async def shopify_callback(
    request: Request,
    background_tasks: BackgroundTasks,
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> RedirectResponse:
    try:
        connection = await service.complete_shopify_oauth(dict(request.query_params))
        tenant = TenantContext(company_id=connection.company_id)
        context = await service.sync_context(tenant, connection.id)
        try:
            await registry.get("shopify").register_webhooks(context)
        except ShopifyConnectorError as exc:
            service.mark_setup_failed(
                tenant,
                connection.id,
                error_category="webhook_registration_failed",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Shopify webhook registration failed",
            ) from exc
        service.mark_setup_complete(tenant, connection.id)
        sync.reserve(tenant, connection.id)
        background_tasks.add_task(runner.run_reserved, tenant, connection.id)
    except (CommerceAuthorizationError, CommerceConnectionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ConnectorNotRegisteredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    query = urlencode({"connector": "shopify", "status": "connected"})
    return RedirectResponse(
        f"{get_settings().frontend_url.rstrip('/')}/connections?{query}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post(
    "/connections/{connection_id}/sync",
    response_model=CommerceSyncAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def synchronize_connection(
    connection_id: UUID,
    background_tasks: BackgroundTasks,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
    max_pages_per_entity: int | None = Query(default=None, ge=1, le=20),
) -> CommerceSyncAcceptedResponse:
    tenant = _tenant(identity)
    try:
        sync.reserve(tenant, connection_id)
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommerceSyncAlreadyRunning as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CommerceConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if max_pages_per_entity is None:
        background_tasks.add_task(runner.run_reserved, tenant, connection_id)
    else:
        background_tasks.add_task(runner.run_reserved, tenant, connection_id, max_pages_per_entity=max_pages_per_entity)
    return CommerceSyncAcceptedResponse(
        connection_id=connection_id,
        status="SYNCING",
    )


@router.post(
    "/sync",
    response_model=CommerceSyncAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def synchronize_generic_connector(
    request: GenericSyncRequest,
    background_tasks: BackgroundTasks,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
    db: Session = Depends(get_db),
) -> CommerceSyncAcceptedResponse:
    tenant = _tenant(identity)

    # Multi-source resilient parallel sync support
    if (request.connector_id and request.connector_id.lower() == "all") or (
        request.provider and request.provider.lower() == "all"
    ):
        reserved_ids = sync.reserve_all(tenant)
        if not reserved_ids:
            active_count = db.scalar(
                select(func.count(CommerceConnection.id)).where(
                    CommerceConnection.company_id == tenant.company_id,
                    CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
                )
            )
            if not active_count:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Aucune boutique active trouvée pour cette entreprise.",
                )
        background_tasks.add_task(runner.run_all_reserved, tenant, reserved_ids)
        return CommerceSyncAcceptedResponse(
            connection_id=reserved_ids[0] if reserved_ids else uuid4(),
            status="SYNCING",
        )

    target_id: UUID | None = None

    if request.connector_id:
        try:
            target_id = UUID(request.connector_id)
        except ValueError:
            pass

    provider = request.provider or (request.connector_id if not target_id else None)
    if not target_id and provider:
        connection = db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.company_id == tenant.company_id,
                CommerceConnection.provider == provider.lower(),
                CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
            ).order_by(CommerceConnection.updated_at.desc())
        )
        if connection:
            target_id = connection.id

    if not target_id:
        connection = db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.company_id == tenant.company_id,
                CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
            ).order_by(CommerceConnection.updated_at.desc())
        )
        if connection:
            target_id = connection.id

    if not target_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucune boutique active trouvée pour ce connecteur. Veuillez d'abord configurer et connecter votre boutique.",
        )

    try:
        sync.reserve(tenant, target_id)
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommerceSyncAlreadyRunning as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CommerceConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    background_tasks.add_task(runner.run_reserved, tenant, target_id)
    return CommerceSyncAcceptedResponse(
        connection_id=target_id,
        status="SYNCING",
    )


@router.post(
    "/connections/sync-all",
    response_model=CommerceSyncAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def synchronize_all_connections(
    background_tasks: BackgroundTasks,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
    db: Session = Depends(get_db),
    max_pages_per_entity: int | None = Query(default=None, ge=1, le=20),
) -> CommerceSyncAcceptedResponse:
    tenant = _tenant(identity)
    reserved_ids = sync.reserve_all(tenant)
    if not reserved_ids:
        active_count = db.scalar(
            select(func.count(CommerceConnection.id)).where(
                CommerceConnection.company_id == tenant.company_id,
                CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
            )
        )
        if not active_count:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Aucune boutique active trouvée pour cette entreprise.",
            )
    background_tasks.add_task(
        runner.run_all_reserved,
        tenant,
        reserved_ids,
        max_pages_per_entity=max_pages_per_entity,
    )
    return CommerceSyncAcceptedResponse(
        connection_id=reserved_ids[0] if reserved_ids else uuid4(),
        status="SYNCING",
    )


@router.get("/sync/history")
def get_sync_history(
    identity: CurrentIdentity = Depends(require_connector_read),
    _: TenantContext = Depends(require_active_subscription),
    db: Session = Depends(get_db),
    limit: int = 10,
):
    tenant = _tenant(identity)
    connections = db.scalars(
        select(CommerceConnection)
        .where(CommerceConnection.company_id == tenant.company_id)
        .order_by(CommerceConnection.updated_at.desc())
        .limit(limit)
    ).all()
    history = []
    for c in connections:
        ts = c.last_successful_sync or c.sync_completed_at or c.updated_at or c.created_at
        history.append({
            "id": f"sync-{c.id}",
            "connection_id": str(c.id),
            "provider": c.provider,
            "status": c.status,
            "timestamp": ts.isoformat() if ts else None,
            "records_synced": c.records_processed,
            "records_created": getattr(c, "records_created", 0) or 0,
            "records_updated": getattr(c, "records_updated", 0) or 0,
            "records_failed": getattr(c, "records_failed", 0) or 0,
            "message": c.sync_error_message or f"Dernière synchronisation {c.provider} : {c.records_processed} enregistrements réconciliés.",
        })
    return history


@router.post(
    "/connections/{connection_id}/disconnect",
    response_model=CommerceConnectionResponse,
)
async def disconnect_connection(
    connection_id: UUID,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
) -> CommerceConnectionResponse:
    try:
        connection = await service.disconnect(
            _tenant(identity),
            connection_id,
            actor_user_id=identity.user.id,
        )
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _connection_response(connection)



@router.delete(
    "/connections/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
@router.delete(
    "/connections/{connection_id}/data",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_connection_and_data(
    connection_id: UUID,
    identity: CurrentIdentity = Depends(manage_connectors),
    _: TenantContext = Depends(require_active_subscription),
    service: CommerceConnectionService = Depends(get_commerce_connection_service),
) -> None:
    try:
        await service.delete_connection_data(
            _tenant(identity),
            connection_id,
            actor_user_id=identity.user.id,
        )
    except CommerceConnectionNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/shopify/webhook",
    response_model=CommerceWebhookResponse,
    include_in_schema=False,
)
async def shopify_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
) -> CommerceWebhookResponse:
    try:
        acceptance = await sync.accept_shopify_webhook(
            headers=dict(request.headers),
            body=await request.body(),
        )
    except CommerceSyncDataError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Shopify webhook",
        ) from exc
    if acceptance.should_process and acceptance.receipt_id is not None and acceptance.tenant_id is not None:
        background_tasks.add_task(runner.run_webhook, acceptance.receipt_id)
        try:
            from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
            topic = str(request.headers.get("x-shopify-topic") or "orders/create").lower()
            ev_type = (
                "PaymentRefunded"
                if "refund" in topic
                else ("PaymentSettled" if "paid" in topic else "SaleCreated")
            )
            LiveIntelligenceEngine(sync._db).ingest_event(
                TenantContext(company_id=acceptance.tenant_id),
                event_type=ev_type,
                sector_code="ecommerce",
                source_mode="connector_sync",
                external_id=str(acceptance.receipt_id),
                idempotency_key=f"shopify:{acceptance.receipt_id}",
                provenance="connector:shopify_webhook",
            )
        except Exception:
            pass
    return CommerceWebhookResponse(
        accepted=acceptance.connection_id is not None,
        duplicate=acceptance.duplicate,
    )


@router.post(
    "/woocommerce/webhook/{connection_id}",
    response_model=CommerceWebhookResponse,
    include_in_schema=False,
)
async def woocommerce_webhook(
    connection_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: CommerceSyncService = Depends(get_commerce_sync_service),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
) -> CommerceWebhookResponse:
    try:
        acceptance = await sync.accept_woocommerce_webhook(
            connection_id=connection_id,
            headers=dict(request.headers),
            body=await request.body(),
        )
    except CommerceSyncDataError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid WooCommerce webhook",
        ) from exc
    if acceptance.should_process and acceptance.receipt_id is not None and acceptance.tenant_id is not None:
        background_tasks.add_task(runner.run_webhook, acceptance.receipt_id)
        try:
            from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
            topic = str(request.headers.get("x-wc-webhook-topic") or "order.created").lower()
            ev_type = (
                "PaymentRefunded"
                if "refund" in topic
                else ("PaymentSettled" if "completed" in topic else "SaleCreated")
            )
            LiveIntelligenceEngine(sync._db).ingest_event(
                TenantContext(company_id=acceptance.tenant_id),
                event_type=ev_type,
                sector_code="ecommerce",
                source_mode="connector_sync",
                external_id=str(acceptance.receipt_id),
                idempotency_key=f"woo:{acceptance.receipt_id}",
                provenance="connector:woocommerce_webhook",
            )
        except Exception:
            pass
    return CommerceWebhookResponse(
        accepted=acceptance.connection_id is not None,
        duplicate=acceptance.duplicate,
    )