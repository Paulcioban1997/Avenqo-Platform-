import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / "n8n").glob("*.json"))


def test_workflows_present():
    assert len(WORKFLOWS) >= 3


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_structure(path):
    wf = json.loads(path.read_text("utf-8"))
    names = [n["name"] for n in wf["nodes"]]
    ids = [n["id"] for n in wf["nodes"]]
    assert len(set(names)) == len(names) and len(set(ids)) == len(ids)
    assert wf["active"] is False
    triggers = [n for n in wf["nodes"] if n["type"].endswith(("scheduleTrigger", "webhook"))]
    assert triggers
    for src, outs in wf["connections"].items():
        assert src in names
        for branch in outs["main"]:
            for c in branch:
                assert c["node"] in names
    connected = set(wf["connections"]) | {c["node"] for o in wf["connections"].values() for b in o["main"] for c in b}
    assert connected >= set(names) - {"Healthy"} or connected >= set(names)
    for n in wf["nodes"]:
        assert isinstance(n["position"], list) and len(n["position"]) == 2
        assert "parameters" in n and n["typeVersion"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_has_no_secrets_and_no_exec(path):
    text = path.read_text("utf-8")
    assert not re.search(r"Bearer\s+[A-Za-z0-9_\-]{12,}", text)
    wf = json.loads(text)
    for n in wf["nodes"]:
        assert "executeCommand" not in n["type"] and "ssh" not in n["type"].lower()
        if n["type"].endswith("httpRequest"):
            assert n["parameters"]["url"].startswith("http://host.docker.internal:8772/")
            assert n["parameters"]["authentication"] == "genericCredentialType"
            assert "Authorization" not in json.dumps(n["parameters"])


def test_intake_only_forwards_submit_fields():
    wf = json.loads((ROOT / "n8n" / "pmc-01-mission-intake.json").read_text("utf-8"))
    code = next(n for n in wf["nodes"] if n["name"] == "Validate and build RPC")["parameters"]["jsCode"]
    allowed = re.search(r"const allowed = \[(.*?)\]", code).group(1)
    forwarded = set(re.findall(r"'(\w+)'", allowed))
    assert "owner_pin" not in forwarded and "challenge" not in forwarded
    assert {"title", "goal", "repo"} <= forwarded


def test_example_config_is_valid_and_sandbox_only():
    from pmc_ai.config import _merge, DEFAULTS, validate
    cfg = json.loads((ROOT / "config" / "pmc-ai.example.json").read_text("utf-8"))
    merged = validate(_merge(DEFAULTS, cfg))
    assert merged["repos"]["avenqo-sandbox"]["integration_branch"].startswith("integration/avenqo-sandbox")
    assert merged["ports"]["mcp"] == 8772 and 8772 not in merged["ports"]["watch"]
