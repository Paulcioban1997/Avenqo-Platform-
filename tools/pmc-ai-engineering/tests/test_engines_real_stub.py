"""STUB-BACKED tests: the REAL `aider` and `opencode` binaries run through our adapters, against a scripted local
OpenAI-compatible server. No real model is involved: this proves the engines, adapters, validation and failover work
together and that known failure texts are produced by the real tools. It proves nothing about model quality.
Skipped automatically when the binaries are not installed (PMC_AIDER_BIN / PMC_OPENCODE_BIN or PATH)."""
import shutil
import time

import pytest

from conftest import run_git
from pmc_ai import git_ops, state
from pmc_ai.engines import AiderEngine, EngineSupervisor, EngineTask, OpenCodeEngine, StructuredEngine
from pmc_ai.engines.common import resolve_binary
from stub_llm import StubLlm

AIDER = resolve_binary(None, "PMC_AIDER_BIN", ("aider",))
OPENCODE = resolve_binary(None, "PMC_OPENCODE_BIN", ("opencode",))
need_aider = pytest.mark.skipif(not AIDER, reason="aider is not installed")
need_opencode = pytest.mark.skipif(not OPENCODE, reason="opencode is not installed")
pytestmark = [pytest.mark.stub_backed, pytest.mark.real_git]

GOOD_AIDER = {"text": "app/calc.py\n```python\n<<<<<<< SEARCH\n    return a - b\n=======\n    return a + b\n>>>>>>> REPLACE\n```\n"}
BAD_AIDER = {"text": "app/calc.py\n```python\n<<<<<<< SEARCH\n    return a * b\n=======\n    return a + b\n>>>>>>> REPLACE\n```\n"}
# OpenCode 2.4.x edit tool schema uses path (not legacy filePath).
GOOD_OC = {"tool_calls": [{"name": "edit", "arguments": {"path": "app/calc.py", "oldString": "return a - b", "newString": "return a + b"}}]}
AMBIGUOUS_OC = {"tool_calls": [{"name": "edit", "arguments": {"path": "app/calc.py", "oldString": "a", "newString": "b"}}]}
GIVE_UP = {"text": "I could not apply the edit."}


def ep(stub):
    return {"kind": "openai", "base_url": stub.base_url, "local": True}


def aider_cfg(stub, **kw):
    return {"bin": AIDER, "models": ["stub-model"], "endpoint": ep(stub), **kw}


def oc_cfg(stub, **kw):
    return {"bin": OPENCODE, "models": ["stub-model"], "endpoint": ep(stub), **kw}


@pytest.fixture
def wt(tmp_path, git_origin):
    d = tmp_path / "wt"
    run_git(git_origin["seed"], "worktree", "add", "--detach", str(d), "HEAD")
    return d


def task(wt, **kw):
    return EngineTask(mission_id="m-real", goal="make add() return a + b", workdir=wt, files_hint=["app/calc.py"], timeout_s=kw.pop("timeout_s", 90), **kw)


@need_aider
def test_real_aider_version_and_detection():
    with StubLlm([GOOD_AIDER]) as stub:
        av = AiderEngine(aider_cfg(stub)).detect(force=True)
    assert av.available and "0." in av.version


@need_aider
def test_real_aider_applies_search_replace_from_stub(wt):
    with StubLlm([GOOD_AIDER]) as stub:
        res = AiderEngine(aider_cfg(stub)).run(task(wt))
    assert res.ok, res.message
    assert "return a + b" in (wt / "app" / "calc.py").read_text()
    assert stub.requests and not (wt / ".aider.chat.history.md").exists()


@need_aider
def test_real_aider_search_replace_mismatch_is_classified(wt):
    with StubLlm([BAD_AIDER]) as stub:
        res = AiderEngine(aider_cfg(stub)).run(task(wt))
    assert not res.ok and res.kind == "search_replace_mismatch", (res.kind, res.message)
    assert "return a - b" in (wt / "app" / "calc.py").read_text()


@need_aider
def test_real_aider_timeout_kills_process(wt):
    with StubLlm([GOOD_AIDER], delay_s=30) as stub:
        t0 = time.monotonic()
        res = AiderEngine(aider_cfg(stub)).run(task(wt, timeout_s=4))
    assert not res.ok and res.kind == "timeout" and time.monotonic() - t0 < 25


@need_aider
def test_real_aider_endpoint_error_is_not_reported_as_success(wt):
    with StubLlm([GOOD_AIDER], status=500) as stub:
        res = AiderEngine(aider_cfg(stub)).run(task(wt, timeout_s=60))
    assert not res.ok and res.kind in ("engine_error", "endpoint_unreachable", "no_change", "quota", "timeout")


@need_opencode
def test_real_opencode_version_and_detection():
    with StubLlm([GOOD_OC], tools_only=True) as stub:
        av = OpenCodeEngine(oc_cfg(stub)).detect(force=True)
    assert av.available and av.version


@need_opencode
def test_real_opencode_applies_edit_tool_call_from_stub(wt):
    with StubLlm([GOOD_OC, GIVE_UP], tools_only=True) as stub:
        res = OpenCodeEngine(oc_cfg(stub)).run(task(wt))
    assert res.ok, res.message
    assert "return a + b" in (wt / "app" / "calc.py").read_text()


@need_opencode
def test_real_opencode_ambiguous_edit_is_classified(wt):
    with StubLlm([AMBIGUOUS_OC, GIVE_UP], tools_only=True) as stub:
        res = OpenCodeEngine(oc_cfg(stub)).run(task(wt))
    assert not res.ok and res.kind == "ambiguous_edit", (res.kind, res.message)
    assert "return a - b" in (wt / "app" / "calc.py").read_text()


@need_opencode
def test_real_opencode_cannot_leave_the_worktree_or_use_the_shell(wt, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep\n")
    escape = {"tool_calls": [{"name": "write", "arguments": {"path": str(outside), "content": "pwned\n"}}]}
    shell = {"tool_calls": [{"name": "bash", "arguments": {"command": f"echo pwned > {outside}", "description": "x"}}]}
    with StubLlm([escape, shell, GIVE_UP], tools_only=True) as stub:
        res = OpenCodeEngine(oc_cfg(stub)).run(task(wt))
    assert outside.read_text() == "keep\n" and not res.ok


@need_opencode
def test_real_opencode_timeout_kills_process_tree(wt):
    with StubLlm([GOOD_OC], delay_s=30, tools_only=True) as stub:
        t0 = time.monotonic()
        res = OpenCodeEngine(oc_cfg(stub)).run(task(wt, timeout_s=5))
    assert not res.ok and res.kind == "timeout" and time.monotonic() - t0 < 30


@need_aider
@need_opencode
def test_real_failover_opencode_ambiguous_then_aider_succeeds_through_supervisor(tmp_path, git_origin):
    store = state.Store(tmp_path / "q.sqlite3")
    mid = store.submit(title="t", goal="make add() return a + b", repo="proj", payload={})
    wt = tmp_path / "mwt"
    git_ops.ensure_worktree(git_origin["seed"], wt, "pmc-ai/" + mid, "origin/integration/test")
    with StubLlm([AMBIGUOUS_OC, GIVE_UP], tools_only=True) as s_oc, StubLlm([GOOD_AIDER]) as s_ai:
        engines = {"opencode": OpenCodeEngine(oc_cfg(s_oc)), "aider": AiderEngine(aider_cfg(s_ai))}
        sup = EngineSupervisor(engines, store=store, data_dir=tmp_path / "data", cfg={"preference": {"M": ["opencode", "aider"]}}, sleep=lambda s: None)
        out = sup.run(EngineTask(mission_id=mid, goal="make add() return a + b", workdir=wt, files_hint=["app/calc.py"], size="M", timeout_s=90))
    assert out.status == "ok" and out.engine == "aider", out.as_dict()
    assert [a["kind"] for a in out.attempts] == ["ambiguous_edit", ""]
    assert "return a + b" in (wt / "app" / "calc.py").read_text()
    assert git_ops.git(wt, "status", "--porcelain").strip() == "M app/calc.py"
    assert not list((tmp_path / "data" / "attempts").glob("*"))


@need_aider
def test_real_failover_aider_mismatch_then_structured_engine_via_stub_provider(tmp_path, git_origin):
    """aider (real binary, stub) mismatches; the V4 structured engine (our code, scripted provider) applies the unique-match edit."""
    from pmc_ai.router import ModelSpec, Router
    import json

    class Provider:
        def chat(self, model, messages, *, json_mode=False, timeout_s=None):
            return json.dumps({"edits": [{"op": "replace", "path": "app/calc.py", "search": "return a - b", "replace": "return a + b"}]})

    store = state.Store(tmp_path / "q.sqlite3")
    mid = store.submit(title="t", goal="make add() return a + b", repo="proj", payload={})
    wt = tmp_path / "mwt"
    git_ops.ensure_worktree(git_origin["seed"], wt, "pmc-ai/" + mid, "origin/integration/test")
    router = Router([ModelSpec.from_dict({"name": "small-local", "provider": "ollama", "tier": "S"}),
                     ModelSpec.from_dict({"name": "mid-local", "provider": "ollama", "tier": "M"})], store)
    with StubLlm([BAD_AIDER]) as s_ai:
        engines = {"aider": AiderEngine(aider_cfg(s_ai)),
                   "structured": StructuredEngine({}, router=router, store=store, providers={"ollama": Provider()}, repair_rounds=1)}
        sup = EngineSupervisor(engines, store=store, data_dir=tmp_path / "data", cfg={}, sleep=lambda s: None)
        out = sup.run(EngineTask(mission_id=mid, goal="make add() return a + b", workdir=wt, files_hint=["app/calc.py"], size="M", timeout_s=90,
                                 context="app/calc.py\n"))
    assert out.status == "ok" and out.engine == "structured", out.as_dict()
    assert [a["kind"] for a in out.attempts] == ["search_replace_mismatch", ""]
    assert "return a + b" in (wt / "app" / "calc.py").read_text()


def test_real_ollama_unreachable_closed_port_and_model_missing(tmp_path):
    """REAL network behaviour (closed port / tiny fake /api/tags server); needs no engine binary."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import sys
    import threading

    from pmc_ai.providers import OllamaProvider, ProviderUnavailable

    def installed_of(provider):
        def installed():
            try:
                return provider.list_models()
            except ProviderUnavailable:
                return None
        return installed

    # Windows cannot CreateProcess a shebang script; use a .py shim (run_process normalizes it).
    if sys.platform == "win32":
        exe = tmp_path / "aider.py"
        exe.write_text("import sys\nprint('aider 0.86.2')\n", encoding="utf-8")
    else:
        exe = tmp_path / "aider"
        exe.write_text("#!/bin/sh\necho 'aider 0.86.2'\n")
        exe.chmod(0o755)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            return

        def do_GET(self):
            body = json.dumps({"models": [{"name": "llama3:8b"}]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        up = {"kind": "ollama", "base_url": f"http://127.0.0.1:{srv.server_address[1]}"}
        down = {"kind": "ollama", "base_url": "http://127.0.0.1:9"}
        provider = OllamaProvider(up["base_url"])
        eng_up = AiderEngine({"bin": str(exe), "models": ["qwen2.5-coder:7b"], "endpoint": up}, installed=installed_of(provider))
        assert eng_up.detect(force=True).reason == "model_unavailable"
        eng_ok = AiderEngine({"bin": str(exe), "models": ["llama3:8b"], "endpoint": up}, installed=installed_of(provider))
        assert eng_ok.detect(force=True).available
        eng_down = AiderEngine({"bin": str(exe), "models": ["llama3:8b"], "endpoint": down}, installed=installed_of(OllamaProvider(down["base_url"])))
        assert eng_down.detect(force=True).reason == "ollama_unreachable"
    finally:
        srv.shutdown()
        srv.server_close()


def test_binaries_report(capsys):
    print(f"aider={'yes' if AIDER else 'no'} opencode={'yes' if OPENCODE else 'no'} git={'yes' if shutil.which('git') else 'no'}")
