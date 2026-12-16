"""Phase 3 ChatGPT Command Center: brief tool names + schema doc stay aligned with the server."""
from pathlib import Path

from test_mcp import call, server  # noqa: F401

BRIEF_TOOLS = {
    "submit_mission", "mission_status", "list_missions", "mission_logs", "mission_errors",
    "diff_preview", "qa_results", "resume_mission", "cancel_mission", "publication_preview",
    "authorize_publish", "system_health", "agent_status", "model_status",
}
DOC = Path(__file__).resolve().parents[1] / "docs" / "MCP_COMMAND_CENTER.md"


def test_brief_command_center_tools_are_registered(server):
    names = set(server["app"].tools)
    assert BRIEF_TOOLS <= names, BRIEF_TOOLS - names
    assert server["app"].tools["system_health"].fn is server["app"].tools["health"].fn
    assert server["app"].tools["agent_status"].fn is server["app"].tools["agents"].fn
    assert server["app"].tools["model_status"].fn is server["app"].tools["models"].fn


def test_command_center_doc_lists_every_brief_tool():
    text = DOC.read_text(encoding="utf-8")
    for name in BRIEF_TOOLS:
        assert f"`{name}`" in text, name


def test_system_health_alias_matches_health(server):
    a = call(server, "ro", "health", {})
    b = call(server, "ro", "system_health", {})
    assert a["isError"] is False and b["isError"] is False
    assert a["data"]["version"] == b["data"]["version"]
    assert "missions_by_status" in a["data"] and "auth" in a["data"]
