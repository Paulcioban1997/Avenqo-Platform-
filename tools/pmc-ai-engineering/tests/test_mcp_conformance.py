"""Conformance: the real MCP SDK client drives the V4 server over streamable HTTP.

Skipped when the ``mcp`` package is not installed. The raw-HTTP tests (no SDK) live in
``test_mcp_http.py`` and always run.
"""
import asyncio
import json
from contextlib import asynccontextmanager

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession  # noqa: E402

from pmc_ai.mcp_server import DEFAULT_PROTOCOL, SUPPORTED_PROTOCOLS  # noqa: E402
from test_mcp import FIX, server  # noqa: E402,F401

try:
    import httpx2 as httpx_mod  # mcp >= 2
except ImportError:  # pragma: no cover - mcp 1.x
    import httpx as httpx_mod

try:
    from mcp.client.streamable_http import streamable_http_client as _open
except ImportError:  # pragma: no cover - mcp 1.x
    from mcp.client.streamable_http import streamablehttp_client as _open

REQUIRED_TOOLS = {"health", "agents", "models", "submit_mission", "mission_status", "mission_report", "qa_results", "diff_preview",
                  "retry", "publication_preview", "deployment_preview", "suspend_mission", "cancel_mission", "mission_logs",
                  "mission_errors", "list_missions", "resume_mission", "authorize_publish"}
LEGACY_TOOLS = {"list_agents", "list_models", "mission_progress", "mission_diff", "retry_mission", "github_publish_preview", "deploy_preview"}
# Phase 3 ChatGPT Command Center brief names (aliases of health/agents/models).
COMMAND_CENTER_ALIASES = {"system_health", "agent_status", "model_status"}

# httpx default timeout is 5s; mission tool calls + SDK cleanup on Windows need more headroom.
_HTTP_TIMEOUT = httpx_mod.Timeout(60.0, connect=10.0)


@asynccontextmanager
async def _client(url, token):
    """Open a streamable-HTTP transport with a bearer token, whatever the SDK generation."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        http = httpx_mod.AsyncClient(headers=headers, timeout=_HTTP_TIMEOUT)
    except TypeError:  # pragma: no cover - mcp 1.x signature without http_client
        async with _open(url, headers=headers) as streams:
            yield streams
        return
    try:
        async with _open(url, http_client=http) as streams:
            yield streams
    finally:
        await http.aclose()


async def _session(url, token, fn):
    async with _client(url, token) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            init = await session.initialize()
            return await fn(session, init)


def run(url, token, fn):
    return asyncio.run(_session(url, token, fn))


def payload(result):
    assert result.content and result.content[0].type == "text"
    return json.loads(result.content[0].text)


def test_handshake_negotiates_a_supported_protocol_and_advertises_tools(server):
    async def go(session, init):
        return init

    init = run(server["url"] + "/mcp", server["tokens"]["rw"], go)
    assert str(init.protocol_version) in SUPPORTED_PROTOCOLS
    assert init.server_info.name
    assert init.capabilities.tools is not None
    assert init.instructions and "untrusted" in init.instructions.lower()
    assert DEFAULT_PROTOCOL in SUPPORTED_PROTOCOLS


def test_tools_list_exposes_required_and_legacy_names_with_annotations(server):
    async def go(session, init):
        return (await session.list_tools()).tools

    tools = run(server["url"] + "/mcp", server["tokens"]["admin"], go)
    names = {t.name for t in tools}
    assert REQUIRED_TOOLS <= names, REQUIRED_TOOLS - names
    assert LEGACY_TOOLS <= names, LEGACY_TOOLS - names
    assert COMMAND_CENTER_ALIASES <= names, COMMAND_CENTER_ALIASES - names
    by = {t.name: t for t in tools}
    for t in tools:
        assert t.input_schema["type"] == "object" and t.input_schema.get("additionalProperties") is False
        assert t.annotations is not None
    assert by["health"].annotations.read_only_hint is True
    assert by["mission_status"].annotations.read_only_hint is True
    assert by["cancel_mission"].annotations.destructive_hint is True
    assert by["submit_mission"].annotations.read_only_hint is False
    assert by["authorize_publish"].annotations.destructive_hint is True


def test_scope_filtering_is_visible_to_a_real_client(server):
    async def names(session, init):
        return {t.name for t in (await session.list_tools()).tools}

    ro = run(server["url"] + "/mcp", server["tokens"]["ro"], names)
    rw = run(server["url"] + "/mcp", server["tokens"]["rw"], names)
    admin = run(server["url"] + "/mcp", server["tokens"]["admin"], names)
    assert "submit_mission" not in ro and "health" in ro
    assert "submit_mission" in rw and "authorize_publish" not in rw
    assert {"authorize_publish", "authorize_deploy"} <= admin


def test_tools_call_roundtrip_and_tool_errors_are_results_not_crashes(server):
    async def go(session, init):
        health = await session.call_tool("health", {})
        submit = await session.call_tool("submit_mission", {"title": "fix add", "goal": "make add() add", "repo": "proj",
                                                            "qa_profile": "unit", **FIX})
        mid = payload(submit)["mission_id"]
        status = await session.call_tool("mission_status", {"mission_id": mid})
        missing = await session.call_tool("mission_status", {"mission_id": "m-doesnotexist"})
        return health, submit, status, missing

    health, submit, status, missing = run(server["url"] + "/mcp", server["tokens"]["rw"], go)
    assert health.is_error is False and payload(health)["audit_chain"]["ok"] is True
    assert submit.is_error is False
    assert payload(status)["status"] in ("QUEUED", "RUNNING", "READY_FOR_REVIEW")
    assert missing.is_error is True


def test_out_of_scope_tool_call_is_a_protocol_error_for_the_client(server):
    async def go(session, init):
        with pytest.raises(Exception) as ei:
            await session.call_tool("authorize_publish", {"mission_id": "m-x", "head_sha": "0" * 40, "challenge": "x", "pin": "x"})
        return str(ei.value)

    msg = run(server["url"] + "/mcp", server["tokens"]["rw"], go)
    assert "scope" in msg.lower() or "permission" in msg.lower() or "forbidden" in msg.lower() or "-32001" in msg


def test_bad_token_cannot_handshake(server):
    async def go(session, init):  # pragma: no cover - must not be reached
        return init

    with pytest.raises(BaseException):
        run(server["url"] + "/mcp", "pmc_" + "0" * 40, go)


def test_secret_url_path_mode_works_without_a_header(server):
    async def go(session, init):
        return await session.call_tool("health", {})

    res = run(server["url"] + "/mcp/" + server["tokens"]["ro"], None, go)
    assert payload(res)["audit_chain"]["ok"] is True


def test_full_mission_flow_through_the_real_client(server):
    async def go(session, init):
        mid = payload(await session.call_tool("submit_mission", {"title": "fix add", "goal": "make add() add", "repo": "proj",
                                                                 "qa_profile": "unit", **FIX}))["mission_id"]
        return mid

    mid = run(server["url"] + "/mcp", server["tokens"]["admin"], go)
    server["orch"].drain()

    async def after(session, init):
        report = payload(await session.call_tool("mission_report", {"mission_id": mid}))
        diff = payload(await session.call_tool("diff_preview", {"mission_id": mid}))["diff"]
        qa = payload(await session.call_tool("qa_results", {"mission_id": mid}))
        pub = payload(await session.call_tool("publication_preview", {"mission_id": mid}))
        dep = payload(await session.call_tool("deployment_preview", {"mission_id": mid}))
        return report, diff, qa, pub, dep

    report, diff, qa, pub, dep = run(server["url"] + "/mcp", server["tokens"]["admin"], after)
    assert report["mission"]["status"] == "READY_FOR_REVIEW"
    assert "return a + b" in diff
    assert pub["environment"] == "sandbox" and len(pub["head_sha"]) == 40
    assert dep["environment"] == "sandbox"
    assert qa["qa"]["passed"] is True
