"""Shopify OAuth and Admin GraphQL connector."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from backend.app.core.request_context import get_request_id
from shared.ai_engine.connectors.catalog import COMMERCE_CONNECTOR_CATALOG
from shared.ai_engine.connectors.commerce import (
    CommerceConnector,
    ConnectorPage,
    ConnectorSyncContext,
)

_SHOP_DOMAIN = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")
logger = logging.getLogger(__name__)


class ShopifyConnectorError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        graphql_errors: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.graphql_errors = tuple(dict(error) for error in graphql_errors)


class ShopifyAuthenticationError(ShopifyConnectorError):
    pass


class ShopifyTemporaryError(ShopifyConnectorError):
    pass


class ShopifyConnector(CommerceConnector):
    definition = next(
        item for item in COMMERCE_CONNECTOR_CATALOG if item.provider == "shopify"
    )

    _ORDERS_QUERY = """
      query AvenqoOrders($first: Int!, $after: String, $query: String) {
        orders(first: $first, after: $after, sortKey: UPDATED_AT, query: $query) {
          nodes {
            id name createdAt updatedAt currencyCode email sourceName
            displayFinancialStatus
            displayFulfillmentStatus
            customer { id email firstName lastName }
            shippingAddress { countryCodeV2 city address1 latitude longitude }
            currentSubtotalPriceSet { shopMoney { amount currencyCode } }
            currentTotalPriceSet { shopMoney { amount currencyCode } }
            currentTotalTaxSet { shopMoney { amount currencyCode } }
            totalDiscountsSet { shopMoney { amount currencyCode } }
            totalShippingPriceSet { shopMoney { amount currencyCode } }
            lineItems(first: 250) {
              nodes {
                id quantity
                originalUnitPriceSet { shopMoney { amount currencyCode } }
                discountedTotalSet { shopMoney { amount currencyCode } }
                product { id title productType }
                variant { id sku title inventoryQuantity }
                discountAllocations {
                  allocatedAmountSet { shopMoney { amount currencyCode } }
                }
              }
                            pageInfo { hasNextPage endCursor }
            }
                        refunds {
                            id createdAt processedAt updatedAt
              totalRefundedSet { shopMoney { amount currencyCode } }
                            refundLineItems(first: 250) {
                                nodes {
                                    quantity
                                    subtotalSet { shopMoney { amount currencyCode } }
                                    lineItem { id }
                                }
                                pageInfo { hasNextPage endCursor }
              }
            }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    """
    _ORDER_LINE_ITEMS_QUERY = """
            query AvenqoOrderLineItems($id: ID!, $first: Int!, $after: String) {
                node(id: $id) {
                    ... on Order {
                        lineItems(first: $first, after: $after) {
                            nodes {
                                id quantity
                                originalUnitPriceSet { shopMoney { amount currencyCode } }
                                discountedTotalSet { shopMoney { amount currencyCode } }
                                product { id title productType }
                                variant { id sku title inventoryQuantity }
                                discountAllocations {
                                    allocatedAmountSet { shopMoney { amount currencyCode } }
                                }
                            }
                            pageInfo { hasNextPage endCursor }
                        }
                    }
                }
            }
        """
    _CUSTOMERS_QUERY = """
      query AvenqoCustomers($first: Int!, $after: String, $query: String) {
        customers(first: $first, after: $after, sortKey: UPDATED_AT, query: $query) {
          nodes {
            id email firstName lastName createdAt updatedAt numberOfOrders
            amountSpent { amount currencyCode }
            defaultAddress { countryCodeV2 }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    """
    _REFUND_LINE_ITEMS_QUERY = """
            query AvenqoRefundLineItems($id: ID!, $first: Int!, $after: String) {
                node(id: $id) {
                    ... on Refund {
                        refundLineItems(first: $first, after: $after) {
                            nodes {
                                quantity
                                subtotalSet { shopMoney { amount currencyCode } }
                                lineItem { id }
                            }
                            pageInfo { hasNextPage endCursor }
                        }
                    }
                }
            }
        """
    _PRODUCTS_QUERY = """
      query AvenqoProducts($first: Int!, $after: String, $query: String) {
        products(first: $first, after: $after, sortKey: UPDATED_AT, query: $query) {
          nodes {
            id title productType vendor createdAt updatedAt
            variants(first: 250) {
              nodes { id sku title price inventoryQuantity updatedAt inventoryItem { id } }
                            pageInfo { hasNextPage endCursor }
            }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    """
    _PRODUCT_VARIANTS_QUERY = """
            query AvenqoProductVariants($id: ID!, $first: Int!, $after: String) {
                node(id: $id) {
                    ... on Product {
                        variants(first: $first, after: $after) {
                            nodes { id sku title price inventoryQuantity updatedAt inventoryItem { id } }
                            pageInfo { hasNextPage endCursor }
                        }
                    }
                }
            }
        """
    _INVENTORY_QUERY = """
      query AvenqoInventory($first: Int!, $after: String, $query: String) {
        inventoryItems(first: $first, after: $after, query: $query) {
          nodes {
            id sku updatedAt
                        inventoryLevels(first: 250) {
              nodes {
                id
                quantities(names: ["available"]) { name quantity }
                location { id name }
              }
                            pageInfo { hasNextPage endCursor }
            }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    """
    _INVENTORY_LEVELS_QUERY = """
            query AvenqoInventoryLevels($id: ID!, $first: Int!, $after: String) {
                node(id: $id) {
                    ... on InventoryItem {
                        inventoryLevels(first: $first, after: $after) {
                            nodes {
                                id
                                quantities(names: ["available"]) { name quantity }
                                location { id name }
                            }
                            pageInfo { hasNextPage endCursor }
                        }
                    }
                }
            }
        """
    _WEBHOOK_TOPICS: tuple[str, ...] = (
        "ORDERS_CREATE",
        "ORDERS_UPDATED",
        "ORDERS_DELETE",
        "REFUNDS_CREATE",
        "PRODUCTS_CREATE",
        "PRODUCTS_UPDATE",
        "PRODUCTS_DELETE",
        "INVENTORY_ITEMS_CREATE",
        "INVENTORY_ITEMS_UPDATE",
        "INVENTORY_ITEMS_DELETE",
        "INVENTORY_LEVELS_CONNECT",
        "INVENTORY_LEVELS_DISCONNECT",
        "INVENTORY_LEVELS_UPDATE",
        "CUSTOMERS_CREATE",
        "CUSTOMERS_UPDATE",
        "CUSTOMERS_DELETE",
        "APP_UNINSTALLED",
    )

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        api_version: str,
        scopes: Sequence[str],
        webhook_uri: str,
        http_client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_retries: int = 3,
        base_delay_seconds: float = 1.0,
        blocked_by_sandbox_guard: bool = False,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._api_version = api_version
        self._scopes = tuple(scopes)
        self._webhook_uri = webhook_uri
        self._http_client = http_client
        self._sleep = sleep
        self._max_retries = max_retries
        self._base_delay_seconds = base_delay_seconds
        self._blocked_by_sandbox_guard = blocked_by_sandbox_guard
        self._WEBHOOK_TOPICS: tuple[str, ...] = self._WEBHOOK_TOPICS

    @staticmethod
    def normalize_shop_domain(value: str) -> str:
        normalized = value.strip().lower()
        if "." not in normalized:
            normalized = f"{normalized}.myshopify.com"
        if not _SHOP_DOMAIN.fullmatch(normalized):
            raise ShopifyAuthenticationError("Invalid Shopify shop domain")
        return normalized

    def authenticate(self, *, tenant_id, configuration: Mapping[str, str]) -> str:
        if self._blocked_by_sandbox_guard:
            raise ShopifyAuthenticationError("Shopify OAuth authorization is blocked by Sandbox isolation guard.")
        callback = urlsplit(self._redirect_uri)
        if not self._client_id or not self._client_secret or not self._scopes or callback.scheme != "https" or not callback.hostname:
            raise ShopifyAuthenticationError("Shopify OAuth is not configured")
        shop = self.normalize_shop_domain(configuration.get("shop_domain", ""))
        state = configuration.get("state", "")
        if not state:
            raise ShopifyAuthenticationError("OAuth state is required")
        query = urlencode(
            {
                "client_id": self._client_id,
                "scope": ",".join(self._scopes),
                "redirect_uri": self._redirect_uri,
                "state": state,
            }
        )
        return f"https://{shop}/admin/oauth/authorize?{query}"

    async def handle_oauth_callback(
        self,
        *,
        tenant_id,
        callback_parameters: Mapping[str, str],
    ) -> Mapping[str, Any]:
        self._verify_callback_hmac(callback_parameters)
        shop = self.normalize_shop_domain(callback_parameters.get("shop", ""))
        code = callback_parameters.get("code", "")
        if not code:
            raise ShopifyAuthenticationError("Authorization code is required")
        response = await self._request(
            "POST",
            f"https://{shop}/admin/oauth/access_token",
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "code": code,
                "expiring": "1",
            },
            headers={"Accept": "application/json"},
        )
        if response.status_code >= 400:
            raise ShopifyAuthenticationError("Shopify token exchange failed")
        payload = self._json_object(response)
        access_token = payload.get("access_token")
        refresh_token = payload.get("refresh_token")
        granted_scopes = {
            item.strip() for item in str(payload.get("scope", "")).split(",") if item.strip()
        }
        missing = [scope for scope in self._scopes if scope not in granted_scopes]
        if not access_token or not refresh_token or missing:
            raise ShopifyAuthenticationError("Shopify did not grant the required access")
        return {
            "access_token": str(access_token),
            "refresh_token": str(refresh_token),
            "scope": ",".join(sorted(granted_scopes)),
            "expires_in": int(payload.get("expires_in") or 0),
            "refresh_token_expires_in": int(payload.get("refresh_token_expires_in") or 0),
            "shop": shop,
        }

    def verify_callback_signature(self, parameters: Mapping[str, str]) -> None:
        self._verify_callback_hmac(parameters)

    async def refresh_credentials(
        self, *, shop: str, refresh_token: str
    ) -> Mapping[str, Any]:
        response = await self._request(
            "POST",
            f"https://{self.normalize_shop_domain(shop)}/admin/oauth/access_token",
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            headers={"Accept": "application/json"},
        )
        if response.status_code in {401, 403}:
            raise ShopifyAuthenticationError("Shopify reauthorization is required")
        if response.status_code >= 400:
            raise ShopifyConnectorError("Shopify token refresh failed")
        payload = self._json_object(response)
        if not payload.get("access_token") or not payload.get("refresh_token"):
            raise ShopifyAuthenticationError("Shopify reauthorization is required")
        if "scope" in payload:
            granted = {scope.strip() for scope in str(payload["scope"]).split(",") if scope.strip()}
            if not set(self._scopes).issubset(granted):
                raise ShopifyAuthenticationError("Shopify reauthorization is required")
        return payload

    async def test_connection(self, context: ConnectorSyncContext) -> bool:
        data = await self._graphql(context, "query AvenqoShop { shop { id } }")
        return bool((data.get("shop") or {}).get("id"))

    async def get_shop_metadata(self, context: ConnectorSyncContext) -> Mapping[str, str]:
        data = await self._graphql(context, "query AvenqoShopIdentity { shop { id name myshopifyDomain } }")
        shop = data.get("shop")
        if not isinstance(shop, Mapping) or not shop.get("id") or not isinstance(shop.get("name"), str) or not shop["name"].strip():
            raise ShopifyAuthenticationError("Shopify shop identity is unavailable")
        domain = self.normalize_shop_domain(str(shop.get("myshopifyDomain") or ""))
        if not hmac.compare_digest(domain, self.normalize_shop_domain(context.external_account_id)):
            raise ShopifyAuthenticationError("Shopify shop identity does not match the authorized store")
        return {"id": str(shop["id"]), "name": shop["name"].strip(), "domain": domain}

    async def list_locations(self, context: ConnectorSyncContext) -> Mapping[str, Any]:
        data = await self._graphql(context, "query AvenqoLocations { locations(first: 50) { nodes { id name isActive } pageInfo { hasNextPage endCursor } } }")
        locations = data.get("locations")
        if not isinstance(locations, Mapping) or not isinstance(locations.get("nodes"), list):
            raise ShopifyConnectorError("Shopify locations are unavailable")
        return locations

    async def sync_orders(self, context: ConnectorSyncContext) -> ConnectorPage:
        page = await self._sync_connection(context, "orders", self._ORDERS_QUERY)
        records: list[Mapping[str, Any]] = []
        for raw_record in page.records:
            record = dict(raw_record)
            line_items = record.get("lineItems")
            if isinstance(line_items, Mapping):
                record["lineItems"] = await self._paginate_nested_connection(
                    context,
                    owner_id=record.get("id"),
                    initial=line_items,
                    field="lineItems",
                    query=self._ORDER_LINE_ITEMS_QUERY,
                    page_size=250,
                )
            refunds: list[Mapping[str, Any]] = []
            for raw_refund in record.get("refunds") or ():
                if not isinstance(raw_refund, Mapping):
                    continue
                refund = dict(raw_refund)
                refund_line_items = refund.get("refundLineItems")
                if isinstance(refund_line_items, Mapping):
                    refund["refundLineItems"] = await self._paginate_nested_connection(
                        context,
                        owner_id=refund.get("id"),
                        initial=refund_line_items,
                        field="refundLineItems",
                        query=self._REFUND_LINE_ITEMS_QUERY,
                        page_size=250,
                    )
                refunds.append(refund)
            record["refunds"] = refunds
            records.append(record)
        return ConnectorPage(tuple(records), page.next_cursor)

    async def sync_customers(self, context: ConnectorSyncContext) -> ConnectorPage:
        return await self._sync_connection(context, "customers", self._CUSTOMERS_QUERY)

    async def sync_products(self, context: ConnectorSyncContext) -> ConnectorPage:
        page = await self._sync_connection(context, "products", self._PRODUCTS_QUERY)
        records: list[Mapping[str, Any]] = []
        for raw_record in page.records:
            record = dict(raw_record)
            variants = record.get("variants")
            if isinstance(variants, Mapping):
                record["variants"] = await self._paginate_nested_connection(
                    context,
                    owner_id=record.get("id"),
                    initial=variants,
                    field="variants",
                    query=self._PRODUCT_VARIANTS_QUERY,
                    page_size=250,
                )
            records.append(record)
        return ConnectorPage(tuple(records), page.next_cursor)

    async def sync_inventory(self, context: ConnectorSyncContext) -> ConnectorPage:
        page = await self._sync_connection(context, "inventoryItems", self._INVENTORY_QUERY)
        records: list[Mapping[str, Any]] = []
        for raw_record in page.records:
            record = dict(raw_record)
            levels = record.get("inventoryLevels")
            if isinstance(levels, Mapping):
                record["inventoryLevels"] = await self._paginate_nested_connection(
                    context,
                    owner_id=record.get("id"),
                    initial=levels,
                    field="inventoryLevels",
                    query=self._INVENTORY_LEVELS_QUERY,
                    page_size=250,
                )
            records.append(record)
        return ConnectorPage(tuple(records), page.next_cursor)

    async def sync_refunds(self, context: ConnectorSyncContext) -> ConnectorPage:
        orders = await self.sync_orders(context)
        refunds: list[Mapping[str, Any]] = []
        for order in orders.records:
            for refund in order.get("refunds") or ():
                refunds.append({**refund, "orderId": order.get("id")})
        return ConnectorPage(tuple(refunds), orders.next_cursor)

    async def sync_discounts(self, context: ConnectorSyncContext) -> ConnectorPage:
        orders = await self.sync_orders(context)
        discounted = tuple(
            order
            for order in orders.records
            if self._money(order.get("totalDiscountsSet")) > 0
        )
        return ConnectorPage(discounted, orders.next_cursor)

    async def initial_sync(
        self, context: ConnectorSyncContext
    ) -> Mapping[str, tuple[Mapping[str, Any], ...]]:
        return await self._collect_all(context)

    async def incremental_sync(
        self, context: ConnectorSyncContext
    ) -> Mapping[str, tuple[Mapping[str, Any], ...]]:
        if not context.updated_since:
            raise ShopifyConnectorError("Incremental sync requires an updated timestamp")
        return await self._collect_all(context)

    async def register_webhooks(self, context: ConnectorSyncContext) -> None:
        self._validate_webhook_uri()
        try:
            existing_topics = await self._existing_webhook_topics(context)
        except ShopifyConnectorError as exc:
            self._log_webhook_failure(topic="LIST", error=exc)
            raise ShopifyConnectorError("Shopify webhook registration failed") from exc

        mutation = """
          mutation AvenqoWebhook($topic: WebhookSubscriptionTopic!, $subscription: WebhookSubscriptionInput!) {
            webhookSubscriptionCreate(topic: $topic, webhookSubscription: $subscription) {
              webhookSubscription { id }
              userErrors { field message }
            }
          }
        """
        for topic in self._WEBHOOK_TOPICS:
            if topic in existing_topics:
                continue
            try:
                data = await self._graphql(
                    context,
                    mutation,
                    {
                        "topic": topic,
                        "subscription": {"uri": self._webhook_uri, "format": "JSON"},
                    },
                )
            except ShopifyConnectorError as exc:
                self._log_webhook_failure(topic=topic, error=exc)
                raise ShopifyConnectorError("Shopify webhook registration failed") from exc

            result = data.get("webhookSubscriptionCreate") or {}
            user_errors = self._safe_user_errors(result.get("userErrors"))
            if user_errors:
                # Another concurrent callback may have created the same subscription
                # after the initial listing. Re-list before treating it as a failure.
                try:
                    current_topics = await self._existing_webhook_topics(context)
                except ShopifyConnectorError as exc:
                    self._log_webhook_failure(
                        topic=topic,
                        error=exc,
                        user_errors=user_errors,
                    )
                    raise ShopifyConnectorError("Shopify webhook registration failed") from exc
                if topic in current_topics:
                    existing_topics.add(topic)
                    continue
                self._log_webhook_failure(
                    topic=topic,
                    error=ShopifyConnectorError(
                        user_errors[0]["message"],
                        http_status=200,
                    ),
                    user_errors=user_errors,
                )
                raise ShopifyConnectorError("Shopify webhook registration failed")
            if not result.get("webhookSubscription"):
                error = ShopifyConnectorError(
                    "Shopify returned a null webhook subscription",
                    http_status=200,
                )
                self._log_webhook_failure(topic=topic, error=error)
                raise ShopifyConnectorError("Shopify webhook registration failed") from error
            existing_topics.add(topic)

    async def _existing_webhook_topics(
        self, context: ConnectorSyncContext
    ) -> set[str]:
        listing_query = (
            "query AvenqoWebhooks($first: Int!, $after: String, $uri: String) { "
            "webhookSubscriptions(first: $first, after: $after, "
            "uri: $uri) { nodes { topic uri } "
            "pageInfo { hasNextPage endCursor } } }"
        )
        existing_topics: set[str] = set()
        cursor = None
        seen_cursors: set[str] = set()
        while True:
            data = await self._graphql(
                context,
                listing_query,
                {
                    "first": 250,
                    "after": cursor,
                    "uri": self._webhook_uri,
                },
            )
            subscriptions = data.get("webhookSubscriptions") or {}
            for subscription in subscriptions.get("nodes") or ():
                if isinstance(subscription, Mapping) and subscription.get("uri") == self._webhook_uri:
                    existing_topics.add(str(subscription.get("topic") or ""))
            page_info = subscriptions.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                break
            next_cursor = str(page_info.get("endCursor") or "")
            if not next_cursor or next_cursor in seen_cursors:
                raise ShopifyConnectorError(
                    "Shopify returned invalid webhook pagination data"
                )
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        return existing_topics

    def _validate_webhook_uri(self) -> None:
        parsed = urlsplit(self._webhook_uri)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or bool(parsed.fragment)
        ):
            error = ShopifyConnectorError("Shopify webhook URI must be a public HTTPS URL")
            self._log_webhook_failure(topic="CONFIGURATION", error=error)
            raise error

    @staticmethod
    def _safe_user_errors(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        return [
            {
                "field": list(error.get("field") or []),
                "message": str(error.get("message") or "Unknown Shopify user error")[:500],
            }
            for error in value
            if isinstance(error, Mapping)
        ]

    @staticmethod
    def _safe_graphql_errors(value: Any) -> tuple[dict[str, Any], ...]:
        if not isinstance(value, list):
            return ()
        safe_errors: list[dict[str, Any]] = []
        for error in value:
            if not isinstance(error, Mapping):
                continue
            safe_error: dict[str, Any] = {
                "message": str(error.get("message") or "Unknown Shopify GraphQL error")[:500]
            }
            if isinstance(error.get("path"), list):
                safe_error["path"] = list(error["path"])
            extensions = error.get("extensions")
            if isinstance(extensions, Mapping) and extensions.get("code"):
                safe_error["code"] = str(extensions["code"])[:100]
            safe_errors.append(safe_error)
        return tuple(safe_errors)

    def _log_webhook_failure(
        self,
        *,
        topic: str,
        error: ShopifyConnectorError,
        user_errors: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        logger.error(
            "Shopify webhook registration failed topic=%s http_status=%s "
            "shopify_error=%s graphql_errors=%s user_errors=%s request_id=%s",
            topic,
            error.http_status if error.http_status is not None else "unknown",
            str(error)[:500],
            json.dumps(list(error.graphql_errors), ensure_ascii=True),
            json.dumps(list(user_errors), ensure_ascii=True),
            get_request_id() or "-",
        )

    async def handle_webhook(
        self,
        *,
        tenant_id,
        headers: Mapping[str, str],
        body: bytes,
        credentials: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        supplied = headers.get("x-shopify-hmac-sha256", "")
        expected = base64.b64encode(
            hmac.new(self._client_secret.encode("utf-8"), body, hashlib.sha256).digest()
        ).decode("ascii")
        if not supplied or not hmac.compare_digest(expected, supplied):
            raise ShopifyAuthenticationError("Invalid Shopify webhook signature")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ShopifyConnectorError("Invalid Shopify webhook payload") from exc
        if not isinstance(payload, dict):
            raise ShopifyConnectorError("Invalid Shopify webhook payload")
        return payload

    async def get_sync_status(self, context: ConnectorSyncContext) -> str:
        try:
            return "CONNECTED" if await self.test_connection(context) else "ERROR"
        except ShopifyConnectorError:
            return "ERROR"

    async def disconnect(self, context: ConnectorSyncContext) -> None:
        mutation = "mutation AvenqoDisconnect { appUninstall { userErrors { field message } } }"
        data = await self._graphql(context, mutation)
        errors = (data.get("appUninstall") or {}).get("userErrors") or []
        if errors:
            raise ShopifyConnectorError("Shopify app uninstall failed")

    async def _collect_all(
        self, context: ConnectorSyncContext
    ) -> Mapping[str, tuple[Mapping[str, Any], ...]]:
        methods = {
            "orders": self.sync_orders,
            "customers": self.sync_customers,
            "products": self.sync_products,
            "inventory": self.sync_inventory,
            "refunds": self.sync_refunds,
        }
        result: dict[str, tuple[Mapping[str, Any], ...]] = {}
        for entity, method in methods.items():
            records: list[Mapping[str, Any]] = []
            cursor = None
            while True:
                page = await method(replace(context, cursor=cursor))
                records.extend(page.records)
                cursor = page.next_cursor
                if cursor is None:
                    break
            result[entity] = tuple(records)
        return result

    async def _sync_connection(
        self,
        context: ConnectorSyncContext,
        field: str,
        query: str,
    ) -> ConnectorPage:
        if context.updated_since:
            updated_query = (
                f"status:any updated_at:>='{context.updated_since}'"
                if field == "orders"
                else f"updated_at:>='{context.updated_since}'"
            )
        else:
            updated_query = None
        data = await self._graphql(
            context,
            query,
            {"first": 50, "after": context.cursor, "query": updated_query},
        )
        connection = data.get(field)
        if not isinstance(connection, Mapping) or not isinstance(connection.get("nodes"), list):
            raise ShopifyConnectorError("Shopify returned invalid entity data")
        page_info = connection.get("pageInfo")
        if not isinstance(page_info, Mapping) or not isinstance(page_info.get("hasNextPage"), bool):
            raise ShopifyConnectorError("Shopify returned invalid entity pagination")
        next_cursor = page_info.get("endCursor") if page_info.get("hasNextPage") else None
        if page_info["hasNextPage"] and not next_cursor:
            raise ShopifyConnectorError("Shopify returned invalid entity pagination")
        return ConnectorPage(tuple(connection.get("nodes") or ()), next_cursor)

    async def _paginate_nested_connection(
        self,
        context: ConnectorSyncContext,
        *,
        owner_id: Any,
        initial: Mapping[str, Any],
        field: str,
        query: str,
        page_size: int,
    ) -> dict[str, Any]:
        nodes = list(initial.get("nodes") or ())
        page_info = initial.get("pageInfo") or {}
        seen_cursors: set[str] = set()
        while page_info.get("hasNextPage"):
            cursor = str(page_info.get("endCursor") or "")
            if not owner_id or not cursor or cursor in seen_cursors:
                raise ShopifyConnectorError(
                    f"Shopify returned invalid {field} pagination data"
                )
            seen_cursors.add(cursor)
            data = await self._graphql(
                context,
                query,
                {"id": owner_id, "first": page_size, "after": cursor},
            )
            owner = data.get("node")
            connection = owner.get(field) if isinstance(owner, Mapping) else None
            if not isinstance(connection, Mapping):
                raise ShopifyConnectorError(
                    f"Shopify returned invalid {field} pagination data"
                )
            nodes.extend(connection.get("nodes") or ())
            page_info = connection.get("pageInfo") or {}
        return {**initial, "nodes": nodes, "pageInfo": dict(page_info)}

    async def _graphql(
        self,
        context: ConnectorSyncContext,
        query: str,
        variables: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = (
            f"https://{self.normalize_shop_domain(context.external_account_id)}"
            f"/admin/api/{self._api_version}/graphql.json"
        )
        for attempt in range(self._max_retries + 1):
            response = await self._request(
                "POST",
                url,
                json={"query": query, "variables": dict(variables or {})},
                headers={
                    "Content-Type": "application/json",
                    "X-Shopify-Access-Token": context.access_token,
                },
            )
            if response.status_code in {401, 403}:
                raise ShopifyAuthenticationError(
                    "Shopify reauthorization is required",
                    http_status=response.status_code,
                )
            if response.status_code >= 400:
                raise ShopifyConnectorError(
                    "Shopify Admin API request failed",
                    http_status=response.status_code,
                )
            payload = self._json_object(response)
            errors = self._safe_graphql_errors(payload.get("errors"))
            retryable = any(
                error.get("code") in {"THROTTLED", "INTERNAL_SERVER_ERROR"}
                for error in errors
            )
            if retryable and attempt < self._max_retries:
                await self._sleep(self._delay(attempt))
                continue
            if errors:
                raise ShopifyConnectorError(
                    errors[0]["message"],
                    http_status=response.status_code,
                    graphql_errors=errors,
                )
            data = payload.get("data")
            if not isinstance(data, dict):
                raise ShopifyConnectorError("Shopify Admin API returned invalid data")
            await self._respect_throttle(payload)
            return data
        raise ShopifyTemporaryError("Shopify Admin API is temporarily unavailable")

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if self._blocked_by_sandbox_guard:
            raise ShopifyAuthenticationError("Shopify API network execution is blocked by Sandbox isolation guard.")
        for attempt in range(self._max_retries + 1):
            try:
                if self._http_client is not None:
                    response = await self._http_client.request(method, url, timeout=30.0, **kwargs)
                else:
                    async with httpx.AsyncClient(timeout=30.0) as client:
                        response = await client.request(method, url, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt >= self._max_retries:
                    raise ShopifyTemporaryError("Shopify is temporarily unreachable") from exc
                await self._sleep(self._delay(attempt))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= self._max_retries:
                    raise ShopifyTemporaryError("Shopify is temporarily unavailable")
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else self._delay(attempt)
                await self._sleep(min(delay, 30.0))
                continue
            return response
        raise ShopifyTemporaryError("Shopify is temporarily unavailable")

    async def _respect_throttle(self, payload: Mapping[str, Any]) -> None:
        throttle = (((payload.get("extensions") or {}).get("cost") or {}).get("throttleStatus") or {})
        available = float(throttle.get("currentlyAvailable") or 0)
        restore_rate = float(throttle.get("restoreRate") or 0)
        if restore_rate > 0 and available < 50:
            await self._sleep(min((50 - available) / restore_rate, 2.0))

    def _verify_callback_hmac(self, parameters: Mapping[str, str]) -> None:
        supplied = parameters.get("hmac", "")
        message = "&".join(
            f"{key}={value}"
            for key, value in sorted(parameters.items())
            if key != "hmac"
        )
        expected = hmac.new(
            self._client_secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not supplied or not hmac.compare_digest(expected, supplied):
            raise ShopifyAuthenticationError("Invalid Shopify callback signature")

    def _delay(self, attempt: int) -> float:
        return min(self._base_delay_seconds * (2**attempt), 30.0)

    @staticmethod
    def _json_object(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise ShopifyConnectorError("Shopify returned an invalid response") from exc
        if not isinstance(payload, dict):
            raise ShopifyConnectorError("Shopify returned an invalid response")
        return payload

    @staticmethod
    def _money(value: Any) -> float:
        try:
            return float(((value or {}).get("shopMoney") or {}).get("amount") or 0)
        except (AttributeError, TypeError, ValueError):
            return 0.0