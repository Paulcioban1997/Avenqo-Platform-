"""Conformance: the real MCP SDK client talks to the V4 server with OAuth access tokens.

Two levels:
* a token minted by our raw-HTTP OAuth client is used by the SDK transport (tool surface, scope filtering, revocation);
* the SDK's own ``OAuthClientProvider`` runs the whole dance by itself (401 challenge -> protected-resource metadata -> authorization-server
  metadata -> dynamic client registration -> authorization code + PKCE -> token -> MCP session), with a callback handler that plays the owner
  (browser page + PIN). That is the closest we can get to a real connector without ChatGPT itself.

Skipped when the ``mcp`` package is not installed.
"""
import asyncio
import json

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession  # noqa: E402
from mcp.client.auth import OAuthClientProvider  # noqa: E402
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthClientMetadata, OAuthToken  # noqa: E402

from oauth_fixtures import CALLBACK, Flow, http_req, make_oauth, oauth_srv  # noqa: E402,F401
from test_mcp_conformance import REQUIRED_TOOLS, _client, payload, run  # noqa: E402

try:
    import httpx2 as httpx_mod  # mcp >= 2
except ImportError:  # pragma: no cover
    import httpx as httpx_mod

try:
    from mcp.client.streamable_http import streamable_http_client as _open
except ImportError:  # pragma: no cover
    from mcp.client.streamable_http import streamablehttp_client as _open


def test_sdk_client_with_an_oauth_access_token_sees_the_full_scoped_tool_surface(make_oauth):
    srv = make_oauth()
    t = Flow(srv).full(scope="read write")

    async def go(session, init):
        return await session.list_tools(), init

    (tools, init) = run(srv["resource"], t["access_token"], go)
    names = {x.name for x in tools.tools}
    assert init.server_info.name and "health" in names and "submit_mission" in names
    assert "authorize_publish" not in names and "run_orchestrator" not in names
    assert {"health", "agents", "models", "mission_status"} <= REQUIRED_TOOLS & names
    for x in tools.tools:
        assert x.input_schema["type"] == "object" and x.input_schema.get("additionalProperties") is False and x.annotations is not None


def test_sdk_client_calls_tools_with_oauth_and_gets_structured_results(make_oauth):
    srv = make_oauth()
    t = Flow(srv).full(scope="read")

    async def go(session, init):
        h = await session.call_tool("health", {})
        a = await session.call_tool("agents", {})
        return payload(h), payload(a)

    health, agents = run(srv["resource"], t["access_token"], go)
    assert health["auth"]["mode"] == "bearer_or_oauth" and health["auth"]["oauth_active_grants"] == 1
    assert isinstance(agents, (dict, list))


def test_sdk_client_cannot_call_a_tool_outside_the_oauth_scope(make_oauth):
    srv = make_oauth()
    t = Flow(srv).full(scope="read")

    async def go(session, init):
        return await session.call_tool("submit_mission", {"repo": "x", "title": "t", "description": "d"})

    with pytest.raises(Exception) as e:
        run(srv["resource"], t["access_token"], go)
    assert "token lacks scope 'write'" in repr(e.value)


def test_sdk_client_loses_access_the_moment_the_grant_is_revoked(make_oauth):
    srv = make_oauth()
    f = Flow(srv)
    t = f.full()

    async def go(session, init):
        await session.call_tool("health", {})
        srv["oauth"].revoke_all()
        return await session.call_tool("health", {})

    with pytest.raises(Exception):
        run(srv["resource"], t["access_token"], go)
    with pytest.raises(Exception):
        run(srv["resource"], t["access_token"], lambda s, i: s.list_tools())


def test_sdk_client_rejected_without_a_token_and_with_a_legacy_token_in_oauth_only_mode(make_oauth):
    srv = make_oauth(auth_mode="oauth_only")
    for token in (None, srv["tokens"]["rw"]):
        with pytest.raises(Exception):
            run(srv["resource"], token, lambda s, i: s.list_tools())


def test_legacy_bearer_still_works_through_the_sdk_when_oauth_is_optional(make_oauth):
    srv = make_oauth()

    async def go(session, init):
        return {t.name for t in (await session.list_tools()).tools}

    assert "health" in run(srv["resource"], srv["tokens"]["ro"], go)


class _Storage:
    def __init__(self) -> None:
        self.tokens: OAuthToken | None = None
        self.client: OAuthClientInformationFull | None = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.client

    async def set_client_info(self, client_info):
        self.client = client_info


def test_sdk_oauth_provider_performs_discovery_registration_pkce_and_token_exchange_end_to_end(make_oauth):
    srv = make_oauth()
    storage = _Storage()
    seen: dict[str, str] = {}
    result: dict[str, str] = {}

    async def redirect_handler(url: str) -> None:
        seen["authorize_url"] = url
        path = url[len(srv["url"]):]
        page = await asyncio.to_thread(http_req, srv["url"], "GET", path)
        assert page.status == 200, page.text[:200]
        done = await asyncio.to_thread(Flow(srv).decide, page)
        result.update(Flow.redirect_params(done))

    async def callback_handler() -> AuthorizationCodeResult:
        return AuthorizationCodeResult(code=result["code"], state=result.get("state"), iss=result.get("iss"))

    meta = OAuthClientMetadata(client_name="SDK test client", redirect_uris=[CALLBACK], grant_types=["authorization_code", "refresh_token"],
                               response_types=["code"], token_endpoint_auth_method="none", scope="read write")
    auth = OAuthClientProvider(srv["resource"], meta, storage, redirect_handler=redirect_handler, callback_handler=callback_handler)

    async def go():
        http = httpx_mod.AsyncClient(auth=auth, follow_redirects=False)
        async with _open(srv["resource"], http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                tools = {t.name for t in (await session.list_tools()).tools}
                health = payload(await session.call_tool("health", {}))
                return tools, health

    tools, health = asyncio.run(go())
    assert {"health", "submit_mission"} <= tools and "authorize_publish" not in tools
    assert health["auth"]["oauth_active_grants"] == 1
    assert storage.client is not None and storage.client.client_id.startswith("pmc-c-")
    assert storage.tokens is not None and storage.tokens.access_token.startswith("pmca_") and storage.tokens.refresh_token.startswith("pmcr_")
    assert "code_challenge_method=S256" in seen["authorize_url"] and "resource=" in seen["authorize_url"]
    assert "code_verifier" not in seen["authorize_url"]
    grants = srv["oauth"].list_grants()
    assert len(grants) == 1 and grants[0]["status"] == "active" and grants[0]["scopes"] == ["read", "write"]
    assert json.dumps(grants).find(storage.tokens.access_token) == -1


def test_sdk_oauth_provider_refreshes_an_expired_access_token_without_asking_the_owner_again(make_oauth):
    srv = make_oauth()
    storage = _Storage()
    visits: list[str] = []
    result: dict[str, str] = {}

    async def redirect_handler(url: str) -> None:
        visits.append(url)
        page = await asyncio.to_thread(http_req, srv["url"], "GET", url[len(srv["url"]):])
        result.update(Flow.redirect_params(await asyncio.to_thread(Flow(srv).decide, page)))

    async def callback_handler() -> AuthorizationCodeResult:
        return AuthorizationCodeResult(code=result["code"], state=result.get("state"), iss=result.get("iss"))

    meta = OAuthClientMetadata(client_name="SDK test client", redirect_uris=[CALLBACK], grant_types=["authorization_code", "refresh_token"],
                               response_types=["code"], token_endpoint_auth_method="none", scope="read")
    auth = OAuthClientProvider(srv["resource"], meta, storage, redirect_handler=redirect_handler, callback_handler=callback_handler)

    async def go():
        http = httpx_mod.AsyncClient(auth=auth, follow_redirects=False)
        async with _open(srv["resource"], http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                first = storage.tokens.access_token
                srv["clock"].advance(901)  # the access token is now expired server-side
                auth.context.token_expiry_time = 1.0  # and the client knows it
                await session.call_tool("health", {})
                return first

    first = asyncio.run(go())
    assert len(visits) == 1, "the owner was asked again instead of a silent refresh"
    assert storage.tokens.access_token != first
