"""Tenant-safe lifecycle for commerce provider connections."""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.connectors.shopify import ShopifyAuthenticationError, ShopifyConnector, ShopifyConnectorError
from backend.app.connectors.woocommerce import (
    WooCommerceAuthenticationError,
    WooCommerceConnector,
    WooCommerceConnectorError,
    WooCommercePermissionError,
)
from backend.app.core.security import hash_token
from backend.app.core.permissions import permissions_for
from backend.app.dependencies.subscription import ALLOWED_SUBSCRIPTION_STATUSES
from backend.app.models import (
    CommerceConnection,
    CommerceConnectionStatus,
    CommerceOAuthState,
    CommerceWebhookReceipt,
    Dataset,
    NormalizedCommerceRecord,
    RetailActiveSource,
    CompanyMembership,
    User,
    BillingAccount,
)
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher
from shared.ai_engine.connectors.catalog import COMMERCE_CONNECTOR_CATALOG
from shared.ai_engine.connectors.commerce import ConnectorAuthMethod, ConnectorSyncContext
from shared.ai_engine.connectors.registry import CommerceConnectorRegistry
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


class CommerceConnectionError(RuntimeError):
    pass


class CommerceConnectionNotFound(CommerceConnectionError):
    pass


class CommerceAuthorizationError(CommerceConnectionError):
    pass


@dataclass(frozen=True, slots=True)
class CommerceAuthorizationStart:
    authorization_url: str
    state: str
    expires_at: datetime


class CommerceConnectionService:
    _STATE_TTL = timedelta(minutes=10)
    _WOOCOMMERCE_STATE_TTL = timedelta(minutes=30)
    _REFRESH_MARGIN = timedelta(minutes=2)

    def __init__(
        self,
        db: Session,
        registry: CommerceConnectorRegistry,
        cipher: ConnectorSecretCipher,
        audit: AuditLogService | None = None,
    ) -> None:
        self._db = db
        self._registry = registry
        self._cipher = cipher
        self._audit = audit or AuditLogService(db)

    def begin_shopify_oauth(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        shop_domain: str,
    ) -> CommerceAuthorizationStart:
        connector = self._shopify()
        shop = connector.normalize_shop_domain(shop_domain)
        self._assert_store_tenant(tenant, "shopify", shop)
        for previous in self._db.scalars(select(CommerceOAuthState).where(
            CommerceOAuthState.company_id == tenant.company_id,
            CommerceOAuthState.provider == "shopify",
            CommerceOAuthState.external_account_id == shop,
            CommerceOAuthState.consumed_at.is_(None),
        )).all():
            previous.consumed_at = self._now()
        raw_state = secrets.token_urlsafe(48)
        try:
            authorization_url = connector.authenticate(
                tenant_id=tenant.company_id, configuration={"shop_domain": shop, "state": raw_state}
            )
        except ShopifyConnectorError as exc:
            raise CommerceConnectionError("Shopify OAuth is not configured") from exc
        expires_at = self._now() + self._STATE_TTL
        oauth_state = CommerceOAuthState(
            company_id=tenant.company_id,
            actor_user_id=actor_user_id,
            provider="shopify",
            external_account_id=shop,
            state_hash=hash_token(raw_state),
            expires_at=expires_at,
        )
        self._db.add(oauth_state)
        self._db.commit()
        self._audit.record(
            actor_user_id=actor_user_id,
            action="connector.connection_created",
            target_type="CommerceOAuthState",
            target_id=str(oauth_state.id),
            company_id=tenant.company_id,
            metadata={"provider": "shopify"},
        )
        return CommerceAuthorizationStart(
            authorization_url=authorization_url,
            state=raw_state,
            expires_at=expires_at,
        )

    def begin_woocommerce_authorization(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        store_url: str,
    ) -> CommerceAuthorizationStart:
        connector = self._woocommerce()
        normalized_store = connector.normalize_store_url(store_url)
        self._assert_store_tenant(tenant, "woocommerce", normalized_store)
        now = self._now()
        previous_states = self._db.scalars(
            select(CommerceOAuthState).where(
                CommerceOAuthState.company_id == tenant.company_id,
                CommerceOAuthState.provider == "woocommerce",
                CommerceOAuthState.external_account_id == normalized_store,
                CommerceOAuthState.consumed_at.is_(None),
            )
        ).all()
        for previous_state in previous_states:
            previous_state.consumed_at = now
        raw_state = secrets.token_urlsafe(48)
        expires_at = now + self._WOOCOMMERCE_STATE_TTL
        oauth_state = CommerceOAuthState(
            company_id=tenant.company_id,
            actor_user_id=actor_user_id,
            provider="woocommerce",
            external_account_id=normalized_store,
            state_hash=hash_token(raw_state),
            expires_at=expires_at,
        )
        connection = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == "woocommerce",
                CommerceConnection.external_account_id == normalized_store,
                CommerceConnection.company_id == tenant.company_id,
            )
        )
        if connection is None:
            connection = CommerceConnection(
                company_id=tenant.company_id,
                provider="woocommerce",
                external_account_id=normalized_store,
                display_name=self._store_display_name(normalized_store),
                status=CommerceConnectionStatus.AUTHORIZING.value,
            )
            self._db.add(connection)
        else:
            previous_status = connection.status
            connection.status = CommerceConnectionStatus.AUTHORIZING.value
            connection.error_category = None
            connection.disconnected_at = None
            if previous_status in {
                CommerceConnectionStatus.FAILED.value,
                CommerceConnectionStatus.REAUTH_REQUIRED.value,
                CommerceConnectionStatus.DISCONNECTED.value,
            }:
                connection.encrypted_credentials = None
        self._db.add(oauth_state)
        self._db.commit()
        self._audit.record(
            actor_user_id=actor_user_id,
            action="connector.connection_created",
            target_type="CommerceOAuthState",
            target_id=str(oauth_state.id),
            company_id=tenant.company_id,
            metadata={"provider": "woocommerce"},
        )
        return CommerceAuthorizationStart(
            authorization_url=connector.authenticate(
                tenant_id=tenant.company_id,
                configuration={"store_url": normalized_store, "state": raw_state},
            ),
            state=raw_state,
            expires_at=expires_at,
        )

    def begin_woocommerce_reauthorization(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        connection_id: UUID,
    ) -> CommerceAuthorizationStart:
        connection = self.get_connection(tenant, connection_id)
        if connection.provider != "woocommerce":
            raise CommerceConnectionError("Connection is not a WooCommerce connection")
        return self.begin_woocommerce_authorization(
            tenant,
            actor_user_id=actor_user_id,
            store_url=connection.external_account_id,
        )

    async def complete_woocommerce_authorization(
        self,
        *,
        raw_state: str,
        callback_payload: Mapping[str, str],
    ) -> CommerceConnection:
        oauth_state = self._validate_woocommerce_state(raw_state, callback_payload)
        connector = self._woocommerce()
        try:
            returned = await connector.handle_oauth_callback(
                tenant_id=oauth_state.company_id,
                callback_parameters=callback_payload,
            )
            return self._persist_woocommerce_credentials(
                TenantContext(company_id=oauth_state.company_id),
                actor_user_id=oauth_state.actor_user_id,
                store_url=oauth_state.external_account_id,
                consumer_key=str(returned["consumer_key"]),
                consumer_secret=str(returned["consumer_secret"]),
                oauth_state=oauth_state,
            )
        except WooCommerceConnectorError as exc:
            self._mark_woocommerce_authorization_failed(
                oauth_state.company_id,
                oauth_state.external_account_id,
                exc,
            )
            raise CommerceAuthorizationError(self._woocommerce_auth_message(exc)) from exc

    async def connect_woocommerce_manual(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        store_url: str,
        consumer_key: str,
        consumer_secret: str,
    ) -> CommerceConnection:
        connector = self._woocommerce()
        normalized_store = connector.normalize_store_url(store_url)
        if not consumer_key.strip().startswith("ck_") or not consumer_secret.strip().startswith(
            "cs_"
        ):
            raise CommerceAuthorizationError("Invalid WooCommerce credentials")
        self._assert_store_tenant(tenant, "woocommerce", normalized_store)
        try:
            return await self._authorize_woocommerce_credentials(
                tenant,
                actor_user_id=actor_user_id,
                store_url=normalized_store,
                consumer_key=consumer_key.strip(),
                consumer_secret=consumer_secret.strip(),
            )
        except WooCommerceConnectorError as exc:
            raise CommerceAuthorizationError(self._woocommerce_auth_message(exc)) from exc

    def store_unverified_api_credentials(
        self,
        tenant: TenantContext,
        *,
        provider: str,
        account_id: str,
        api_key: str,
        api_secret: str | None = None,
        activate: bool = False,
        load_sample_catalog: bool = False,
    ) -> CommerceConnection:
        """Store tenant-supplied API credentials in CONNECTING status pending verification."""
        provider_clean = provider.strip().lower()
        if not provider_clean or len(provider_clean) < 2:
            raise CommerceAuthorizationError("Provider identifier is required")

        provider_aliases = {
            "shopify": "shopify",
            "woocommerce": "woocommerce",
            "bigcommerce": "bigcommerce",
            "adobe_commerce": "adobe-commerce",
            "adobe-commerce": "adobe-commerce",
            "magento": "adobe-commerce",
            "wix_ecommerce": "wix-ecommerce",
            "wix-ecommerce": "wix-ecommerce",
            "squarespace_commerce": "squarespace-commerce",
            "squarespace-commerce": "squarespace-commerce",
            "prestashop": "prestashop",
            "amazon_sp_api": "amazon-seller-central",
            "amazon-seller-central": "amazon-seller-central",
            "amazon": "amazon-seller-central",
            "ebay": "ebay",
            "etsy": "etsy",
            "walmart_marketplace": "walmart-marketplace",
            "walmart-marketplace": "walmart-marketplace",
            "tiktok_shop": "tiktok-shop",
            "tiktok-shop": "tiktok-shop",
            "square_pos": "square",
            "square": "square",
            "clover_pos": "clover",
            "clover": "clover",
            "lightspeed_retail": "lightspeed-retail",
            "lightspeed-retail": "lightspeed-retail",
            "stripe": "stripe-commerce",
            "stripe-commerce": "stripe-commerce",
            "shipstation": "shipstation",
            "google_calendar": "google-calendar",
            "outlook_calendar": "outlook-calendar",
            "google_ads": "google-ads",
            "meta_ads": "meta-ads",
            # Transport / logistics / ERP / accounting / POS / payment / custom API keys
            "samsara": "samsara",
            "isaac": "isaac-instruments",
            "isaac_instruments": "isaac-instruments",
            "isaac-instruments": "isaac-instruments",
            "geotab": "geotab",
            "poc_connect": "poc-connect",
            "poc-connect": "poc-connect",
            "quickbooks": "quickbooks",
            "xero": "xero",
            "sage": "sage",
            "odoo": "odoo",
            "odoo_pos": "odoo-pos",
            "sap": "sap",
            "microsoft_dynamics": "microsoft-dynamics",
            "lightspeed_restaurant": "lightspeed-restaurant",
            "toast": "toast",
            "touchbistro": "touchbistro",
            "revel": "revel",
            "revel_systems": "revel",
            "epos_now": "epos-now",
            "sumup": "sumup",
            "loyverse": "loyverse",
            "stripe_terminal": "stripe-terminal",
            "moneris": "moneris",
            "adyen": "adyen",
            "worldpay": "worldpay",
            "global_payments": "global-payments",
            "elavon": "elavon",
            "paypal": "paypal",
            "shein": "shein",
            "temu": "temu",
            "aliexpress": "aliexpress",
            "fashion_nova": "fashion-nova",
            "monat": "monat",
            "oracle_micros": "oracle-micros",
            "ncr_voyix": "ncr-voyix",
            "sap_customer_checkout": "sap-customer-checkout",
            "custom_api": "custom-api",
            "custom_webhook": "custom-webhook",
            "avenqo_api": "avenqo-api",
        }
        canonical_key = provider_aliases.get(provider_clean, provider_clean)

        catalog_entry = next((item for item in COMMERCE_CONNECTOR_CATALOG if item.provider == canonical_key), None)
        oauth_auth_methods = {
            ConnectorAuthMethod.OAUTH1,
            ConnectorAuthMethod.OAUTH2,
            ConnectorAuthMethod.OAUTH2_PKCE,
            ConnectorAuthMethod.PARTNER_AUTHORIZATION,
        }
        if catalog_entry is not None:
            if catalog_entry.auth_method in oauth_auth_methods or catalog_entry.supports_oauth:
                raise CommerceAuthorizationError(
                    f"Le fournisseur '{catalog_entry.display_name}' utilise l'authentification OAuth / Partenaire officielle. "
                    "Veuillez utiliser le flux d'autorisation OAuth dédié pour connecter cette boutique en toute sécurité."
                )

        account = account_id.strip().lower()
        secret = api_key.strip()
        if len(account) < 3 or not secret:
            raise CommerceAuthorizationError("L'identifiant de boutique et la clé API sont requis.")

        if len(secret) < 8:
            raise CommerceAuthorizationError("La clé API fournie est invalide ou trop courte (minimum 8 caractères).")
        bogus_keys = {"test", "sandbox", "dummy", "123456", "apikey", "secret", "fake", "mock", "password", "none", "null", "12345678"}
        if (
            secret.lower() in bogus_keys
            or any(k in secret.lower() for k in ("dummy", "fake", "test", "sandbox", "mock"))
            or all(c == secret[0] for c in secret)
        ):
            raise CommerceAuthorizationError("La clé API fournie semble être une valeur de test fictive et a été rejetée.")

        existing = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == provider_clean,
                CommerceConnection.external_account_id == account,
            )
        )
        if existing is not None and existing.company_id != tenant.company_id:
            raise CommerceAuthorizationError("Ce compte de boutique est déjà rattaché à une autre entreprise.")
        if (
            existing is not None
            and existing.status == CommerceConnectionStatus.CONNECTED.value
            and existing.encrypted_credentials
            and not existing.is_demo
        ):
            raise CommerceAuthorizationError("Une connexion vérifiée existe déjà pour ce compte de boutique.")

        payload: dict[str, Any] = {"api_key": secret}
        if api_secret and api_secret.strip():
            payload["api_secret"] = api_secret.strip()
        encrypted = self._cipher.encrypt(payload)

        # Real credentials must ALWAYS start in CONNECTING status until verified by real sync.
        target_status = CommerceConnectionStatus.CONNECTING.value

        if existing is None:
            existing = CommerceConnection(
                company_id=tenant.company_id,
                provider=provider_clean,
                external_account_id=account,
                display_name=account,
                status=target_status,
                encrypted_credentials=encrypted,
                granted_scopes=[],
                capabilities=["products", "orders", "inventory"],
                sync_cursor={},
                dataset_ids={},
                last_successful_sync=None,
                sync_completed_at=None,
                is_demo=False,
            )
            self._db.add(existing)
            self._db.flush()
        else:
            existing.encrypted_credentials = encrypted
            existing.status = target_status
            existing.display_name = account
            existing.is_demo = False
            if existing.records_created == 0:
                existing.last_successful_sync = None
                existing.sync_completed_at = None

        self._db.commit()
        self._db.refresh(existing)
        return existing

    def provision_demo_store(
        self,
        tenant: TenantContext,
        *,
        provider: str,
        store_name: str | None = None,
        store_url: str | None = None,
    ) -> CommerceConnection:
        """Provision a dedicated Sandbox demo store with 4 synthetic demo items."""
        provider_clean = provider.strip().lower()
        if not provider_clean:
            raise CommerceAuthorizationError("Le nom du fournisseur est requis pour la boutique de démonstration.")

        store_id = (store_url or store_name or f"demo-shop-{provider_clean}.avenqo.test").strip().lower()
        clean_name = store_name or f"Boutique {provider_clean.replace('_', ' ').title()}"
        display_label = f"{clean_name} (Boutique de démonstration — données fictives)"

        existing = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == provider_clean,
                CommerceConnection.external_account_id == store_id,
                CommerceConnection.company_id == tenant.company_id,
            )
        )
        fake_payload = {"api_key": f"demo-key-{uuid4().hex[:12]}", "is_demo": True}
        encrypted = self._cipher.encrypt(fake_payload)
        now = datetime.now(timezone.utc)

        if existing is None:
            existing = CommerceConnection(
                company_id=tenant.company_id,
                provider=provider_clean,
                external_account_id=store_id,
                display_name=display_label,
                status=CommerceConnectionStatus.CONNECTED.value,
                encrypted_credentials=encrypted,
                granted_scopes=["demo_catalog_read"],
                capabilities=["products", "inventory"],
                sync_cursor={"demo": True},
                dataset_ids={},
                last_successful_sync=None,  # NEVER invent last_successful_sync for demo stores!
                sync_completed_at=None,
                is_demo=True,
            )
            self._db.add(existing)
            self._db.flush()
        else:
            existing.display_name = display_label
            existing.is_demo = True
            existing.status = CommerceConnectionStatus.CONNECTED.value
            existing.last_successful_sync = None
            existing.sync_completed_at = None

        # Sample demo items strictly marked as demo
        store_label = provider_clean.replace("_", " ").title()
        sample_items = [
            {
                "product_id": f"demo-{provider_clean}-prod-101",
                "title": f"Planche All-Mountain {store_label} Pro",
                "product_name": f"Planche All-Mountain {store_label} Pro",
                "price": 549.99,
                "currency": "CAD",
                "sku": f"DEMO-{provider_clean.upper()[:3]}-AMP-01",
                "category": "Snowboard",
                "status": "demo_synthetic",
                "inventory_level": 25,
                "description": f"Planche polyvalente haute performance (données de démonstration {store_label}).",
                "is_demo": True,
                "is_live_stock": False,
                "stock_status": "demo_synthetic",
            },
            {
                "product_id": f"demo-{provider_clean}-prod-102",
                "title": f"Fixations Freeride {store_label} Elite",
                "product_name": f"Fixations Freeride {store_label} Elite",
                "price": 229.50,
                "currency": "CAD",
                "sku": f"DEMO-{provider_clean.upper()[:3]}-FIX-02",
                "category": "Fixations",
                "status": "demo_synthetic",
                "inventory_level": 18,
                "description": f"Fixations en aluminium renforcé (données de démonstration {store_label}).",
                "is_demo": True,
                "is_live_stock": False,
                "stock_status": "demo_synthetic",
            },
            {
                "product_id": f"demo-{provider_clean}-prod-103",
                "title": f"Bottes Thermiques {store_label} Apex",
                "product_name": f"Bottes Thermiques {store_label} Apex",
                "price": 289.00,
                "currency": "CAD",
                "sku": f"DEMO-{provider_clean.upper()[:3]}-BOT-03",
                "category": "Bottes",
                "status": "demo_synthetic",
                "inventory_level": 14,
                "description": f"Chausson thermique et serrage micro-métrique (données de démonstration {store_label}).",
                "is_demo": True,
                "is_live_stock": False,
                "stock_status": "demo_synthetic",
            },
            {
                "product_id": f"demo-{provider_clean}-prod-104",
                "title": f"Casque Protection {store_label} MIPS",
                "product_name": f"Casque Protection {store_label} MIPS",
                "price": 175.00,
                "currency": "CAD",
                "sku": f"DEMO-{provider_clean.upper()[:3]}-CSQ-04",
                "category": "Accessoires",
                "status": "demo_synthetic",
                "inventory_level": 32,
                "description": f"Norme de sécurité renforcée (données de démonstration {store_label}).",
                "is_demo": True,
                "is_live_stock": False,
                "stock_status": "demo_synthetic",
            },
        ]
        for pdata in sample_items:
            pid = pdata["product_id"]
            rec = self._db.scalar(
                select(NormalizedCommerceRecord).where(
                    NormalizedCommerceRecord.company_id == tenant.company_id,
                    NormalizedCommerceRecord.connection_id == existing.id,
                    NormalizedCommerceRecord.entity_type == "products",
                    NormalizedCommerceRecord.source_record_id == pid,
                )
            )
            if rec is None:
                rec = NormalizedCommerceRecord(
                    company_id=tenant.company_id,
                    connection_id=existing.id,
                    provider=provider_clean,
                    entity_type="products",
                    source_record_id=pid,
                    source_updated_at=now,
                    normalized_data=pdata,
                    deleted=False,
                    is_demo=True,
                )
                self._db.add(rec)
            else:
                rec.normalized_data = pdata
                rec.source_updated_at = now
                rec.deleted = False
                rec.is_demo = True

        existing.records_processed = len(sample_items)
        existing.records_created = len(sample_items)
        existing.records_failed = 0

        self._db.commit()
        self._db.refresh(existing)
        return existing

    def delete_demo_stores(self, tenant: TenantContext) -> int:
        """Purge all demo stores and synthetic records for the tenant company."""
        demo_connections = self._db.scalars(
            select(CommerceConnection).where(
                CommerceConnection.company_id == tenant.company_id,
                CommerceConnection.is_demo.is_(True),
            )
        ).all()
        conn_ids = [c.id for c in demo_connections]

        if conn_ids:
            self._db.execute(
                delete(NormalizedCommerceRecord).where(
                    NormalizedCommerceRecord.company_id == tenant.company_id,
                    NormalizedCommerceRecord.connection_id.in_(conn_ids),
                )
            )
        self._db.execute(
            delete(NormalizedCommerceRecord).where(
                NormalizedCommerceRecord.company_id == tenant.company_id,
                NormalizedCommerceRecord.is_demo.is_(True),
            )
        )
        self._db.execute(
            delete(CommerceConnection).where(
                CommerceConnection.company_id == tenant.company_id,
                CommerceConnection.is_demo.is_(True),
            )
        )
        self._db.commit()
        return len(demo_connections)

    async def complete_shopify_oauth(
        self,
        callback_parameters: Mapping[str, str],
    ) -> CommerceConnection:
        raw_state = callback_parameters.get("state", "")
        oauth_state = self._db.scalar(
            select(CommerceOAuthState).where(
                CommerceOAuthState.provider == "shopify",
                CommerceOAuthState.state_hash == hash_token(raw_state),
                CommerceOAuthState.consumed_at.is_(None),
            ).with_for_update()
        )
        now = self._now()
        if oauth_state is None or not raw_state or self._as_utc(oauth_state.expires_at) <= now:
            raise CommerceAuthorizationError("OAuth state is invalid or expired")

        connector = self._shopify()
        try:
            connector.verify_callback_signature(callback_parameters)
        except ShopifyConnectorError as exc:
            raise CommerceAuthorizationError("Shopify OAuth signature is invalid") from exc
        self._validate_shopify_actor(oauth_state)
        callback_shop = connector.normalize_shop_domain(
            callback_parameters.get("shop", "")
        )
        if not secrets.compare_digest(callback_shop, oauth_state.external_account_id):
            raise CommerceAuthorizationError("OAuth shop does not match the authorization request")

        oauth_state.consumed_at = now
        self._db.add(oauth_state)
        self._db.commit()

        credentials = await connector.handle_oauth_callback(
            tenant_id=oauth_state.company_id,
            callback_parameters=callback_parameters,
        )
        self._validate_shopify_actor(oauth_state)
        connection = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == "shopify",
                CommerceConnection.external_account_id == callback_shop,
            )
        )
        if connection is not None and connection.company_id != oauth_state.company_id:
            raise CommerceAuthorizationError("This Shopify store already belongs to another tenant")
        if connection is None:
            connection = CommerceConnection(
                company_id=oauth_state.company_id,
                provider="shopify",
                external_account_id=callback_shop,
                encrypted_credentials="",
            )
            self._db.add(connection)
            self._db.flush()

        secret_payload = {
            "access_token": str(credentials["access_token"]),
            "refresh_token": str(credentials["refresh_token"]),
        }
        connection.encrypted_credentials = self._cipher.encrypt(secret_payload)
        connection.granted_scopes = [
            scope for scope in str(credentials.get("scope") or "").split(",") if scope
        ]
        connection.capabilities = sorted(
            capability.value for capability in connector.definition.capabilities
        )
        connection.status = CommerceConnectionStatus.CONNECTING.value
        connection.error_category = None
        connection.disconnected_at = None
        connection.access_token_expires_at = self._expires_at(
            now, credentials.get("expires_in")
        )
        connection.refresh_token_expires_at = self._expires_at(
            now, credentials.get("refresh_token_expires_in")
        )
        self._db.commit()

        context = self._context(connection, secret_payload)
        try:
            connected = await connector.test_connection(context)
            if not connected:
                connection.status = CommerceConnectionStatus.ERROR.value
                connection.error_category = "connection_test_failed"
                self._db.commit()
                raise CommerceAuthorizationError("Shopify connection test failed")
            shop_metadata = await connector.get_shop_metadata(context)
        except ShopifyConnectorError as exc:
            connection.status = CommerceConnectionStatus.ERROR.value
            connection.error_category = "connection_test_failed"
            self._db.commit()
            raise CommerceAuthorizationError("Shopify connection test failed") from exc

        connection.display_name = shop_metadata.get("name") or connection.external_account_id
        connection.sync_cursor = {**dict(connection.sync_cursor or {}), "shop": dict(shop_metadata)}
        self._validate_shopify_actor(oauth_state)
        self._db.commit()

        self._audit.record(
            actor_user_id=oauth_state.actor_user_id,
            action="connector.connection_authorized",
            target_type="CommerceConnection",
            target_id=str(connection.id),
            company_id=connection.company_id,
            metadata={"provider": "shopify", "status": connection.status},
        )
        return connection

    def _validate_shopify_actor(self, oauth_state: CommerceOAuthState) -> None:
        actor = self._db.scalar(select(User).where(User.id == oauth_state.actor_user_id).execution_options(populate_existing=True))
        membership = self._db.scalar(select(CompanyMembership).where(
            CompanyMembership.company_id == oauth_state.company_id,
            CompanyMembership.user_id == oauth_state.actor_user_id,
            CompanyMembership.is_active.is_(True),
        ).execution_options(populate_existing=True))
        if actor is None or not actor.is_active or membership is None or "data:manage" not in permissions_for(membership.role):
            raise CommerceAuthorizationError("Shopify OAuth actor is no longer authorized")
        account = self._db.scalar(select(BillingAccount).where(BillingAccount.company_id == oauth_state.company_id).execution_options(populate_existing=True))
        if account is None or account.status.strip().lower() not in ALLOWED_SUBSCRIPTION_STATUSES:
            raise CommerceAuthorizationError("Shopify OAuth tenant subscription is not active")

    def mark_setup_complete(
        self, tenant: TenantContext, connection_id: UUID
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        if connection.status != CommerceConnectionStatus.CONNECTING.value:
            raise CommerceConnectionError("Commerce connection setup is not in progress")
        connection.status = CommerceConnectionStatus.CONNECTED.value
        connection.error_category = None
        if connection.provider == "shopify":
            cursor = dict(connection.sync_cursor or {})
            cursor["shop"] = {**dict(cursor.get("shop") or {}), "setup_verified": True}
            connection.sync_cursor = cursor
        self._db.commit()
        return connection

    def list_connections(self, tenant: TenantContext) -> tuple[CommerceConnection, ...]:
        return tuple(
            self._db.scalars(
                select(CommerceConnection)
                .where(CommerceConnection.company_id == tenant.company_id)
                .order_by(CommerceConnection.created_at.desc())
            ).all()
        )

    def get_connection(
        self, tenant: TenantContext, connection_id: UUID
    ) -> CommerceConnection:
        connection = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.id == connection_id,
                CommerceConnection.company_id == tenant.company_id,
            )
        )
        if connection is None:
            raise CommerceConnectionNotFound("Commerce connection not found")
        return connection

    def update_connection_settings(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        is_enabled: bool | None = None,
        selected_entities: list[str] | None = None,
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        cursor = dict(connection.sync_cursor or {})
        settings = dict(cursor.get("settings", {}))
        if is_enabled is not None:
            settings["is_enabled"] = is_enabled
        if selected_entities is not None:
            settings["selected_entities"] = selected_entities
        cursor["settings"] = settings
        connection.sync_cursor = cursor
        self._db.commit()
        self._db.refresh(connection)
        return connection

    def mark_setup_failed(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        error_category: str,
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        connection.status = CommerceConnectionStatus.ERROR.value
        connection.error_category = error_category
        connection.current_entity = None
        connection.sync_started_at = None
        self._db.commit()
        return connection

    def mark_setup_degraded(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        error_category: str,
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        connection.status = CommerceConnectionStatus.DEGRADED.value
        connection.error_category = error_category
        connection.current_entity = None
        connection.sync_started_at = None
        self._db.commit()
        return connection

    def mark_woocommerce_setup_failed(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        error_category: str,
        reauth_required: bool = False,
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        if connection.provider != "woocommerce":
            raise CommerceConnectionError("Connection is not a WooCommerce connection")
        connection.status = (
            CommerceConnectionStatus.REAUTH_REQUIRED.value
            if reauth_required
            else CommerceConnectionStatus.FAILED.value
        )
        connection.error_category = error_category
        connection.current_entity = None
        connection.sync_started_at = None
        self._db.commit()
        return connection

    async def sync_context(
        self, tenant: TenantContext, connection_id: UUID
    ) -> ConnectorSyncContext:
        connection = self.get_connection(tenant, connection_id)
        if connection.provider == "shopify":
            import asyncio
            connection = await asyncio.to_thread(self._db.scalar, select(CommerceConnection).where(
                CommerceConnection.id == connection_id,
                CommerceConnection.company_id == tenant.company_id,
            ).with_for_update().execution_options(populate_existing=True))
            if connection is None:
                raise CommerceConnectionNotFound("Commerce connection not found")
            if connection.status == CommerceConnectionStatus.REAUTH_REQUIRED.value:
                raise CommerceAuthorizationError("Shopify reauthorization is required")
        if (
            connection.status == CommerceConnectionStatus.DISCONNECTED.value
            or not connection.encrypted_credentials
        ):
            raise CommerceConnectionError("Commerce connection is disconnected")
        credentials = self._cipher.decrypt(connection.encrypted_credentials)
        if connection.provider == "woocommerce":
            if not credentials.get("consumer_key") or not credentials.get(
                "consumer_secret"
            ):
                raise CommerceAuthorizationError(
                    "WooCommerce reauthorization is required"
                )
            return self._context(connection, credentials)
        access_token = str(credentials.get("access_token") or "")
        refresh_token = str(credentials.get("refresh_token") or "")
        if connection.provider != "shopify":
            raise CommerceConnectionError("Commerce connector is not configured")
        if not access_token:
            raise CommerceConnectionError("Commerce connection credentials are missing")
        if (
            connection.access_token_expires_at is not None
            and self._as_utc(connection.access_token_expires_at)
            <= self._now() + self._REFRESH_MARGIN
        ):
            if not refresh_token or (
                connection.refresh_token_expires_at is not None
                and self._as_utc(connection.refresh_token_expires_at) <= self._now()
            ):
                connection.status = CommerceConnectionStatus.REAUTH_REQUIRED.value
                connection.error_category = "reauthorization_required"
                self._db.commit()
                raise CommerceAuthorizationError("Shopify reauthorization is required")
            try:
                refreshed = await self._shopify().refresh_credentials(
                    shop=connection.external_account_id,
                    refresh_token=refresh_token,
                )
            except ShopifyAuthenticationError as exc:
                connection.status = CommerceConnectionStatus.REAUTH_REQUIRED.value
                connection.error_category = "reauthorization_required"
                self._db.commit()
                raise CommerceAuthorizationError("Shopify reauthorization is required") from exc
            access_token = str(refreshed.get("access_token") or "")
            refresh_token = str(refreshed.get("refresh_token") or "")
            if not access_token or not refresh_token:
                connection.status = CommerceConnectionStatus.REAUTH_REQUIRED.value
                connection.error_category = "reauthorization_required"
                self._db.commit()
                raise CommerceAuthorizationError("Shopify reauthorization is required")
            connection.encrypted_credentials = self._cipher.encrypt(
                {"access_token": access_token, "refresh_token": refresh_token}
            )
            now = self._now()
            connection.access_token_expires_at = self._expires_at(
                now, refreshed.get("expires_in")
            )
            connection.refresh_token_expires_at = self._expires_at(
                now, refreshed.get("refresh_token_expires_in")
            )
            self._db.commit()
        context = self._context(
            connection,
            {"access_token": access_token, "refresh_token": refresh_token},
        )
        self._db.commit()
        return context

    async def disconnect(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        actor_user_id: UUID,
    ) -> CommerceConnection:
        connection = self.get_connection(tenant, connection_id)
        if connection.encrypted_credentials:
            credentials = self._cipher.decrypt(connection.encrypted_credentials)
            try:
                await self._registry.get(connection.provider).disconnect(
                    self._context(connection, credentials)
                )
            except (ShopifyConnectorError, WooCommerceConnectorError):
                logger.warning(
                    "Provider disconnect failed company=%s provider=%s connection=%s",
                    connection.company_id,
                    connection.provider,
                    connection.id,
                )
        connection.encrypted_credentials = None
        connection.status = CommerceConnectionStatus.DISCONNECTED.value
        connection.current_entity = None
        connection.disconnected_at = self._now()
        self._db.commit()
        self._audit.record(
            actor_user_id=actor_user_id,
            action="connector.connection_disconnected",
            target_type="CommerceConnection",
            target_id=str(connection.id),
            company_id=connection.company_id,
            metadata={"provider": connection.provider},
        )
        return connection

    async def delete_connection_data(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        *,
        actor_user_id: UUID,
    ) -> None:
        """Transactionally purges all records, webhooks, dataset, and connection for a store."""
        connection = self.get_connection(tenant, connection_id)

        # 1. Disconnect upstream credentials
        if connection.status != CommerceConnectionStatus.DISCONNECTED.value:
            await self.disconnect(tenant, connection_id, actor_user_id=actor_user_id)

        # 2. Delete normalized commerce records
        self._db.execute(
            delete(NormalizedCommerceRecord).where(
                NormalizedCommerceRecord.connection_id == connection.id,
                NormalizedCommerceRecord.company_id == tenant.company_id,
            )
        )

        # 3. Delete webhook receipts
        self._db.execute(
            delete(CommerceWebhookReceipt).where(
                CommerceWebhookReceipt.connection_id == connection.id,
                CommerceWebhookReceipt.company_id == tenant.company_id,
            )
        )

        # 4. Delete OAuth states
        self._db.execute(
            delete(CommerceOAuthState).where(
                CommerceOAuthState.company_id == tenant.company_id,
                CommerceOAuthState.provider == connection.provider,
                CommerceOAuthState.external_account_id == connection.external_account_id,
            )
        )

        # 5. Delete materialized retail dataset if present
        retail_dataset_id_str = (connection.dataset_ids or {}).get("retail")
        if retail_dataset_id_str:
            try:
                ds_uuid = UUID(str(retail_dataset_id_str))
                dataset = self._db.scalar(
                    select(Dataset).where(
                        Dataset.id == ds_uuid,
                        Dataset.company_id == tenant.company_id,
                    )
                )
                if dataset is not None:
                    self._db.delete(dataset)
            except Exception:
                logger.warning("Failed to delete materialized dataset for connection %s", connection_id)

        # 6. Reset RetailActiveSource if it pointed to this connection
        active_source = self._db.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id,
                RetailActiveSource.connection_id == connection.id,
            )
        )
        if active_source is not None:
            self._db.delete(active_source)

        # 7. Delete connection record
        self._db.delete(connection)
        self._db.commit()

        # 8. Invalidate tenant cache
        from backend.app.core.cache import tenant_cache
        tenant_cache.invalidate_tenant(tenant.company_id)

        self._audit.record(
            actor_user_id=actor_user_id,
            action="connector.connection_deleted",
            target_type="CommerceConnection",
            target_id=str(connection_id),
            company_id=tenant.company_id,
            metadata={"provider": connection.provider},
        )

    def _shopify(self) -> ShopifyConnector:
        connector = self._registry.get("shopify")
        if not isinstance(connector, ShopifyConnector):
            raise CommerceConnectionError("Shopify connector is not configured")
        return connector

    def _woocommerce(self) -> WooCommerceConnector:
        connector = self._registry.get("woocommerce")
        if not isinstance(connector, WooCommerceConnector):
            raise CommerceConnectionError("WooCommerce connector is not configured")
        return connector

    async def _authorize_woocommerce_credentials(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        store_url: str,
        consumer_key: str,
        consumer_secret: str,
    ) -> CommerceConnection:
        connector = self._woocommerce()
        self._assert_store_tenant(tenant, "woocommerce", store_url)
        credentials = {
            "consumer_key": consumer_key,
            "consumer_secret": consumer_secret,
            "webhook_secret": secrets.token_urlsafe(48),
        }
        existing = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == "woocommerce",
                CommerceConnection.external_account_id == store_url,
                CommerceConnection.company_id == tenant.company_id,
            )
        )
        connection_id = existing.id if existing is not None else uuid4()
        context = ConnectorSyncContext(
            tenant_id=tenant.company_id,
            connection_id=connection_id,
            access_token="",
            external_account_id=store_url,
            credentials=credentials,
        )
        if not await connector.test_connection(context):
            raise WooCommerceAuthenticationError(
                "WooCommerce connection validation failed"
            )
        return self._persist_woocommerce_credentials(
            tenant,
            actor_user_id=actor_user_id,
            store_url=store_url,
            consumer_key=consumer_key,
            consumer_secret=consumer_secret,
            connection_id=connection_id,
        )

    def _persist_woocommerce_credentials(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID,
        store_url: str,
        consumer_key: str,
        consumer_secret: str,
        connection_id: UUID | None = None,
        oauth_state: CommerceOAuthState | None = None,
    ) -> CommerceConnection:
        connector = self._woocommerce()
        self._assert_store_tenant(tenant, "woocommerce", store_url)
        credentials = {
            "consumer_key": consumer_key,
            "consumer_secret": consumer_secret,
            "webhook_secret": secrets.token_urlsafe(48),
        }
        existing = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == "woocommerce",
                CommerceConnection.external_account_id == store_url,
                CommerceConnection.company_id == tenant.company_id,
            )
        )
        resolved_connection_id = (
            existing.id if existing is not None else connection_id or uuid4()
        )
        connection = existing or CommerceConnection(
            id=resolved_connection_id,
            company_id=tenant.company_id,
            provider="woocommerce",
            external_account_id=store_url,
        )
        if existing is None:
            self._db.add(connection)
        connection.display_name = self._store_display_name(store_url)
        connection.encrypted_credentials = self._cipher.encrypt(credentials)
        connection.granted_scopes = ["read_write"]
        connection.capabilities = sorted(
            capability.value for capability in connector.definition.capabilities
        )
        connection.status = CommerceConnectionStatus.CONNECTING.value
        connection.error_category = None
        connection.disconnected_at = None
        connection.access_token_expires_at = None
        connection.refresh_token_expires_at = None
        if oauth_state is not None:
            oauth_state.consumed_at = self._now()
            self._db.add(oauth_state)
        self._db.commit()
        self._audit.record(
            actor_user_id=actor_user_id,
            action="connector.connection_authorized",
            target_type="CommerceConnection",
            target_id=str(connection.id),
            company_id=tenant.company_id,
            metadata={"provider": "woocommerce", "status": connection.status},
        )
        return connection

    def _validate_woocommerce_state(
        self,
        raw_state: str,
        callback_payload: Mapping[str, str],
    ) -> CommerceOAuthState:
        oauth_state = self._db.scalar(
            select(CommerceOAuthState).where(
                CommerceOAuthState.provider == "woocommerce",
                CommerceOAuthState.state_hash == hash_token(raw_state),
                CommerceOAuthState.consumed_at.is_(None),
            ).with_for_update()
        )
        now = self._now()
        returned_state = str(callback_payload.get("user_id") or "")
        if (
            oauth_state is None
            or not raw_state
            or not secrets.compare_digest(returned_state, raw_state)
            or self._as_utc(oauth_state.expires_at) <= now
        ):
            raise CommerceAuthorizationError("Authorization state is invalid or expired")
        return oauth_state

    def _assert_store_tenant(
        self,
        tenant: TenantContext,
        provider: str,
        external_account_id: str,
    ) -> None:
        connection = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == provider,
                CommerceConnection.external_account_id == external_account_id,
            )
        )
        if connection is not None and connection.company_id != tenant.company_id:
            raise CommerceAuthorizationError(
                "This WooCommerce store already belongs to another tenant"
            )

    def _mark_woocommerce_authorization_failed(
        self,
        company_id: UUID,
        store_url: str,
        error: WooCommerceConnectorError,
    ) -> None:
        connection = self._db.scalar(
            select(CommerceConnection).where(
                CommerceConnection.provider == "woocommerce",
                CommerceConnection.external_account_id == store_url,
                CommerceConnection.company_id == company_id,
            )
        )
        if connection is None:
            return
        connection.status = (
            CommerceConnectionStatus.REAUTH_REQUIRED.value
            if isinstance(error, WooCommerceAuthenticationError)
            else CommerceConnectionStatus.FAILED.value
        )
        connection.error_category = (
            "insufficient_permissions"
            if isinstance(error, WooCommercePermissionError)
            else "authorization_failed"
        )
        self._db.commit()

    @staticmethod
    def _woocommerce_auth_message(error: WooCommerceConnectorError) -> str:
        if isinstance(error, WooCommercePermissionError):
            return "WooCommerce permissions are insufficient"
        if isinstance(error, WooCommerceAuthenticationError):
            return "WooCommerce authentication was rejected"
        return "WooCommerce connection validation failed"

    @staticmethod
    def _store_display_name(store_url: str) -> str:
        parsed = urlsplit(store_url)
        return f"{parsed.hostname or ''}{parsed.path.rstrip('/')}"

    @staticmethod
    def _context(
        connection: CommerceConnection,
        credentials: Mapping[str, Any],
    ) -> ConnectorSyncContext:
        return ConnectorSyncContext(
            tenant_id=connection.company_id,
            connection_id=connection.id,
            access_token=str(credentials.get("access_token") or ""),
            external_account_id=connection.external_account_id,
            credentials=dict(credentials),
        )

    @staticmethod
    def _expires_at(now: datetime, seconds: Any) -> datetime | None:
        try:
            duration = int(seconds or 0)
        except (TypeError, ValueError):
            return None
        return now + timedelta(seconds=duration) if duration > 0 else None

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)