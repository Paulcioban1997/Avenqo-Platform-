"""ChatGPT tool profiles shrink tools/list for Plus-safe / Command Center discovery."""
from pathlib import Path

from test_mcp import call, rpc, server  # noqa: F401

from pmc_ai.mcp_server import COMMAND_CENTER_TOOLS, PLUS_READONLY_TOOLS

DOC = Path(__file__).resolve().parents[1] / "docs" / "CHATGPT_CONNECTION.md"
EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "pmc-ai.chatgpt-oauth.example.json"


def _names(s, who="admin"):
    return {t["name"] for t in rpc(s["url"], s["tokens"][who], "tools/list")[1]["result"]["tools"]}


def test_default_profile_is_full(server):
    assert server["app"].chatgpt_tool_profile == "full"
    names = _names(server)
    assert "health" in names and "system_health" in names
    assert "submit_mission" in names and "authorize_publish" in names
    assert len(names) >= 30


def test_plus_readonly_hides_writes_and_aliases(server):
    server["app"].chatgpt_tool_profile = "plus_readonly"
    names = _names(server, "admin")
    assert names == PLUS_READONLY_TOOLS
    assert "submit_mission" not in names and "cancel_mission" not in names
    assert "authorize_publish" not in names and "health" not in names
    assert call(server, "admin", "system_health", {})["isError"] is False
    err = call(server, "admin", "health", {})
    assert err["error"]["code"] == -32601
    assert call(server, "admin", "submit_mission", {"title": "t", "goal": "g", "repo": "proj"})["error"]["code"] == -32601


def test_command_center_profile_is_brief_set(server):
    server["app"].chatgpt_tool_profile = "command_center"
    names = _names(server, "admin")
    assert names == COMMAND_CENTER_TOOLS
    assert "list_agents" not in names and "mission_progress" not in names
    assert call(server, "ro", "system_health", {})["isError"] is False


def test_healthz_reports_profile_without_secrets(server):
    import json
    import urllib.request

    raw = urllib.request.urlopen(server["url"] + "/healthz", timeout=5).read()
    body = json.loads(raw)
    assert body["ok"] is True and body["service"] == "pmc-ai-engineering"
    assert body["chatgpt_tool_profile"] == "full"
    assert isinstance(body["tools_listed"], int) and body["tools_listed"] >= 30
    assert "oauth_enabled" in body and "auth_mode" in body
    blob = raw.decode().lower()
    assert "pmc_" not in blob and "pmca_" not in blob and "pin" not in blob


def test_docs_and_example_mention_profiles():
    text = DOC.read_text(encoding="utf-8")
    assert "plus_readonly" in text and "chatgpt_tool_profile" in text
    assert "PMCAutonomous015" in text or "Published" in text
    assert "connecteur existant" in text.lower() or "existing" in text.lower() or "CONNECTOR_RETARGET" in text
    # Must not claim Plus plan FAIL without proof wording that blocks investigation.
    assert "Rétractation" in text or "retract" in text.lower() or "NOT_RUN" in text
    ex = EXAMPLE.read_text(encoding="utf-8")
    assert "oauth_only" in ex and "plus_readonly" in ex and "YOUR_PUBLIC_HOST" in ex
    retarget = Path(__file__).resolve().parents[1] / "docs" / "CONNECTOR_RETARGET.md"
    assert retarget.is_file() and "same-origin" in retarget.read_text(encoding="utf-8").lower()
