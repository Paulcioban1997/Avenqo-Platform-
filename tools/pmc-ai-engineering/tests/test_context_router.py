import http.server
import json
import sys
import textwrap
import threading

import pytest

from pmc_ai.context_engine import build_context
from pmc_ai.providers import (ExternalCliProvider, OllamaProvider, ProviderTimeout, ProviderUnavailable,
                              call_with_failover)
from pmc_ai.router import ModelSpec, Router, classify_size


def test_context_excludes_secret_files_and_scrubs_content(tmp_path):
    (tmp_path / ".env").write_text("API_KEY=supersecretvalue123\n")
    (tmp_path / "creds.pem").write_text("-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----")
    (tmp_path / "svc.py").write_text("TOKEN = 'abcdefghijklmnop'\n# invoice totals\nx = 1\n")
    pack = build_context(tmp_path, query="invoice totals", files_hint=[".env", "svc.py"])
    rendered = pack.render()
    assert "supersecretvalue" not in rendered and "abcdefghijklmnop" not in rendered and "BEGIN PRIVATE" not in rendered
    assert [f["path"] for f in pack.files] == ["svc.py"]
    assert any(o["path"] == ".env" for o in pack.omitted)


def test_context_ranks_keyword_matches_and_respects_token_budget(tmp_path):
    for i in range(10):
        (tmp_path / f"f{i}.py").write_text("filler " * 400)
    (tmp_path / "billing.py").write_text("def invoice_total(): pass\n")
    pack = build_context(tmp_path, query="fix invoice_total calculation", token_budget=500)
    assert pack.files[0]["path"] == "billing.py" and pack.tokens <= 520
    assert build_context(tmp_path, query="zzz", files_hint=["../etc/passwd"]).omitted[0]["reason"] == "missing_or_outside_root"


def test_context_skips_vendor_dirs_and_honours_time_budget(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("invoice")
    (tmp_path / "a.py").write_text("invoice")
    assert [f["path"] for f in build_context(tmp_path, query="invoice").files] == ["a.py"]
    assert build_context(tmp_path, query="invoice", time_budget_s=-1).truncated_by_time


def test_classify_size():
    assert classify_size(files=1, est_lines=10, goal_chars=100) == "S"
    assert classify_size(files=12, est_lines=800, goal_chars=2000) == "XL"
    assert classify_size(explicit="L") == "L"


def mk_router(store, installed=None, **kw):
    models = [ModelSpec("small", "ollama", "S"), ModelSpec("mid", "ollama", "M"),
              ModelSpec("big", "ollama", "L", heavy=True), ModelSpec("codex", "codex", "XL", external=True),
              ModelSpec("paid", "paid", "XL", external=True, requires_purchase=True)]
    return Router(models, store, installed=(lambda: installed), **kw)


def names(plan):
    return [c.model.name for c in plan.candidates]


def test_small_tasks_use_cheapest_local_and_never_paid(store):
    r = mk_router(store)
    assert names(r.plan("S"))[0] == "small"
    assert "paid" not in names(r.plan("XL"))
    assert {"model": "paid", "reason": "requires_purchase (never used automatically)"} in r.plan("XL").skipped


def test_big_tasks_prefer_external_then_fail_over_to_local_when_quota_hit(store, clock):
    r = mk_router(store)
    assert names(r.plan("XL"))[0] == "codex"
    store.mark_quota_exhausted("codex", clock() + 3600, "usage limit")
    plan = r.plan("XL")
    assert "codex" not in names(plan) and names(plan)[0] == "big" and plan.candidates[0].degraded
    assert plan.split_recommended


def test_not_installed_models_skipped(store):
    r = mk_router(store, installed={"small"})
    assert names(r.plan("M")) == ["codex", "small"]
    assert {"model": "mid", "reason": "not_installed"} in r.plan("M").skipped


def test_only_one_heavy_model_at_a_time(store):
    r = mk_router(store)
    big = r.models[2]
    assert r.acquire_model(big, "m1") and not r.acquire_model(big, "m2")
    assert r.acquire_model(r.models[0], "m2")  # light models unaffected
    r.release_model(big, "m1")
    assert r.acquire_model(big, "m2")


class FakeOllama(http.server.BaseHTTPRequestHandler):
    mode = "ok"

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps({"models": [{"name": "small:latest"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers["Content-Length"]); req = json.loads(self.rfile.read(n))
        if FakeOllama.mode == "404":
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        body = json.dumps({"message": {"content": "echo:" + req["messages"][-1]["content"] + ":" + str(req["options"]["num_ctx"])}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


@pytest.fixture
def ollama_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    FakeOllama.mode = "ok"
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_ollama_client_protocol(ollama_server):
    p = OllamaProvider(ollama_server, timeout_s=5, num_ctx=4096)
    assert "small" in p.list_models()
    assert p.chat(ModelSpec("small", "ollama", "S", ctx=8192), [{"role": "user", "content": "hi"}]) == "echo:hi:4096"
    FakeOllama.mode = "404"
    with pytest.raises(ProviderUnavailable):
        p.chat(ModelSpec("nope", "ollama", "S"), [{"role": "user", "content": "x"}])


def test_ollama_unreachable_and_timeout():
    # Windows often blackholes unused ports (SYN drop → timeout), so use a guaranteed NXDOMAIN
    # (.invalid) for "unreachable" and a listening-but-silent socket for read/connect timeout.
    with pytest.raises(ProviderUnavailable):
        OllamaProvider("http://ollama.invalid.", timeout_s=2).chat(ModelSpec("m", "ollama", "S"), [{"role": "user", "content": "x"}])
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1)  # accepts TCP, never answers
    with pytest.raises(ProviderTimeout):
        OllamaProvider(f"http://127.0.0.1:{s.getsockname()[1]}", timeout_s=0.5).chat(ModelSpec("m", "ollama", "S"), [{"role": "user", "content": "x"}])
    s.close()


def cli_script(tmp_path, body):
    p = tmp_path / "fakecli.py"
    p.write_text(textwrap.dedent(body))
    return [sys.executable, str(p)]


def test_external_cli_quota_detection_and_failover_to_local(store, clock, tmp_path, ollama_server):
    quota_cli = ExternalCliProvider(cli_script(tmp_path, "import sys; sys.stderr.write('Error: usage limit reached, try later'); sys.exit(1)"))
    providers = {"codex": quota_cli, "ollama": OllamaProvider(ollama_server, 5)}
    r = mk_router(store)
    out = call_with_failover(r, store, "XL", [{"role": "user", "content": "go"}], providers, owner="m1", clock=clock)
    assert out["provider"] == "ollama" and out["model"] == "big" and out["degraded"]
    assert out["attempts"] == [{"model": "codex", "result": "quota_exceeded"}]
    assert store.quota_exhausted("codex")
    out2 = call_with_failover(r, store, "XL", [{"role": "user", "content": "go"}], providers, owner="m2", clock=clock)
    assert out2["attempts"] == []  # codex skipped without being called again


def test_external_cli_success_and_env_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("SOME_SECRET_TOKEN", "leakme")
    cli = cli_script(tmp_path, "import os,sys; print('seen=' + str('SOME_SECRET_TOKEN' in os.environ)); print(sys.stdin.read().strip()[-4:])")
    out = ExternalCliProvider(cli).chat(ModelSpec("c", "codex", "XL", external=True), [{"role": "user", "content": "ping"}])
    assert "seen=False" in out and "ping" in out


def test_all_candidates_failing_raises_and_marks_busy(store, tmp_path):
    r = mk_router(store)
    assert store.acquire_lock("heavy-model", "other", 100)
    with pytest.raises(ProviderUnavailable) as ei:
        call_with_failover(r, store, "L", [{"role": "user", "content": "x"}], {"ollama": OllamaProvider("http://127.0.0.1:9", 1)}, owner="m")
    assert getattr(ei.value, "busy", 0) >= 1
