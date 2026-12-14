"""Real-HTTP OAuth tests: a real MCP server on a real socket, a raw-HTTP OAuth client doing DCR + authorization code + PKCE.

No mocks of the server side. The fake clock only moves token/code lifetimes; sockets, threads, SQLite and the MCP handler are real.
"""
import json
import sqlite3

import pytest

from oauth_fixtures import CALLBACK, Flow, http_req, make_oauth, new_pin, oauth_srv, pkce, rpc  # noqa: F401
from pmc_ai import cli, oauth_http
from pmc_ai.mcp_server import make_server


def tool(srv, token, name, args=None, **kw):
    return rpc(srv, token, "tools/call", {"name": name, "arguments": args or {}}, **kw)


def names(resp):
    return {t["name"] for t in resp.json()["result"]["tools"]}


# ---- discovery ---------------------------------------------------------------------------------------------------------

def test_discovery_documents_are_served_and_consistent(oauth_srv):
    base = oauth_srv["url"]
    prm = http_req(base, "GET", "/.well-known/oauth-protected-resource")
    assert prm.status == 200 and prm.headers["content-type"].startswith("application/json")
    assert prm.json()["resource"] == oauth_srv["resource"] and prm.json()["authorization_servers"] == [base]
    assert http_req(base, "GET", "/.well-known/oauth-protected-resource/mcp").json() == prm.json()
    asm = http_req(base, "GET", "/.well-known/oauth-authorization-server").json()
    assert asm["issuer"] == base and asm["code_challenge_methods_supported"] == ["S256"]
    for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint", "revocation_endpoint"):
        assert asm[k].startswith(base + "/oauth/")


def test_unauthenticated_mcp_call_returns_a_401_that_points_at_the_resource_metadata(oauth_srv):
    r = rpc(oauth_srv, None, "tools/list")
    assert r.status == 401
    www = r.headers["www-authenticate"]
    assert www.startswith("Bearer ") and f'resource_metadata="{oauth_srv["url"]}/.well-known/oauth-protected-resource"' in www
    assert 'error="invalid_token"' not in www
    bad = rpc(oauth_srv, "pmca_" + "x" * 43, "tools/list")
    assert bad.status == 401 and 'error="invalid_token"' in bad.headers["www-authenticate"]


def test_oauth_routes_are_absent_when_oauth_is_not_enabled(tmp_path):
    from pmc_ai import runtime
    from pmc_ai.config import DEFAULTS, _merge, validate
    from oauth_fixtures import free_port
    import threading
    cfg = validate(_merge(DEFAULTS, {"data_dir": str(tmp_path / "d")}))
    _, _, app = runtime.build(cfg)
    port = free_port()
    srv = make_server(app, "127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{port}"
        for m, p in oauth_http.routes():
            assert http_req(base, m, p, js={} if m == "POST" else None).status in (404, 405), (m, p)
        assert not (tmp_path / "d" / "oauth.sqlite3").exists()
        assert http_req(base, "POST", "/mcp").headers["www-authenticate"] == 'Bearer realm="pmc-ai"'
    finally:
        srv.shutdown()
        srv.server_close()


# ---- the happy path ----------------------------------------------------------------------------------------------------

def test_full_authorization_code_pkce_flow_then_mcp_calls(oauth_srv):
    f = Flow(oauth_srv)
    reg = f.register()
    assert reg.status == 201 and reg.json()["token_endpoint_auth_method"] == "none" and reg.headers["cache-control"] == "no-store"

    page = f.authorize(scope="read write")
    assert page.status == 200 and "text/html" in page.headers["content-type"] and "location" not in page.headers
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"] and page.headers["x-frame-options"] == "DENY"
    assert 'name="pin" autocomplete="off"' in page.text and "type=\"password\"" in page.text
    assert oauth_srv["pin"] not in page.text

    done = f.decide(page)
    q = Flow.redirect_params(done)
    assert q["state"] == f.state and q["iss"] == oauth_srv["url"] and q["code"].startswith("pmcc_")
    assert done.headers["location"].startswith(CALLBACK + "?")

    tok = f.token(code=q["code"])
    assert tok.status == 200 and tok.headers["cache-control"] == "no-store"
    t = tok.json()
    assert t["token_type"] == "Bearer" and t["scope"] == "read write" and t["expires_in"] == 900 and t["refresh_token"].startswith("pmcr_")

    init = rpc(oauth_srv, t["access_token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                           "clientInfo": {"name": "t", "version": "0"}})
    assert init.status == 200 and "result" in init.json()
    tools = names(rpc(oauth_srv, t["access_token"], "tools/list"))
    assert {"health", "submit_mission", "mission_status"} <= tools
    assert "authorize_publish" not in tools and "run_orchestrator" not in tools  # scopes not granted
    health = tool(oauth_srv, t["access_token"], "health")
    assert health.status == 200 and "error" not in health.json()
    posture = json.loads(health.json()["result"]["content"][0]["text"])
    assert posture["auth"]["mode"] == "bearer_or_oauth" and posture["auth"]["oauth_active_grants"] == 1


def test_consent_page_never_auto_approves_and_get_has_no_side_effects(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    for _ in range(3):
        assert f.authorize().status == 200
    db = sqlite3.connect(oauth_srv["data"] / "oauth.sqlite3")
    assert db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0 and db.execute("SELECT COUNT(*) FROM grants").fetchone()[0] == 0
    # A POST without a PIN, with a wrong PIN, or an empty approval never yields a code.
    page = f.authorize()
    for pin in ("", new_pin()):
        r = f.decide(page, pin=pin)
        assert r.status == 200 and "location" not in r.headers and "PIN refusé" in r.text
    assert db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0


def test_three_wrong_pins_cancel_the_request_with_access_denied(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    page = f.authorize()
    assert f.decide(page, pin=new_pin()).status == 200
    assert f.decide(page, pin=new_pin()).status == 200
    q = Flow.redirect_params(f.decide(page, pin=new_pin()))
    assert q["error"] == "access_denied" and "code" not in q and q["state"] == f.state
    assert f.decide(page).status == 400  # even the right PIN cannot revive a cancelled request


def test_deny_button_redirects_with_access_denied(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    q = Flow.redirect_params(f.decide(f.authorize(), decision="deny"))
    assert q["error"] == "access_denied" and "code" not in q


def test_consent_without_configured_pin_cannot_grant(make_oauth):
    srv = make_oauth(set_pin=False)
    f = Flow(srv)
    f.register()
    page = f.authorize()
    assert "Aucun PIN propriétaire" in page.text
    r = f.decide(page, pin="whatever-pin")
    assert r.status == 200 and "location" not in r.headers


def test_owner_can_downscale_at_consent(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    q = Flow.redirect_params(f.decide(f.authorize(scope="read write"), scopes=["read"]))
    t = f.token(code=q["code"]).json()
    assert t["scope"] == "read"
    assert "submit_mission" not in names(rpc(oauth_srv, t["access_token"], "tools/list"))


def test_refresh_rotation_over_http(oauth_srv):
    f = Flow(oauth_srv)
    t = f.full()
    r = f.refresh(t["refresh_token"])
    assert r.status == 200 and r.json()["refresh_token"] != t["refresh_token"]
    again = f.refresh(t["refresh_token"])
    assert again.status == 400 and again.json()["error"] == "invalid_grant"
    assert rpc(oauth_srv, r.json()["access_token"], "tools/list").status == 401  # reuse detection revoked the whole grant
    assert f.refresh(r.json()["refresh_token"]).status == 400


# ---- negative tests ----------------------------------------------------------------------------------------------------

def test_wrong_verifier_is_rejected(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    code = f.get_code()
    r = f.token(code=code, code_verifier=pkce()[0])
    assert r.status == 400 and r.json()["error"] == "invalid_grant"
    assert f.token(code=code).status == 400  # burnt


def test_replayed_code_is_rejected_and_its_tokens_die(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    code = f.get_code()
    first = f.token(code=code)
    assert first.status == 200
    second = f.token(code=code)
    assert second.status == 400 and second.json()["error"] == "invalid_grant"
    assert rpc(oauth_srv, first.json()["access_token"], "tools/list").status == 401
    assert f.refresh(first.json()["refresh_token"]).status == 400


def test_expired_code_and_expired_access_token(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    code = f.get_code()
    oauth_srv["clock"].advance(121)
    r = f.token(code=code)
    assert r.status == 400 and "expired" in r.json()["error_description"]
    t = f.full()
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 200
    oauth_srv["clock"].advance(901)
    r = rpc(oauth_srv, t["access_token"], "tools/list")
    assert r.status == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]
    fresh = f.refresh(t["refresh_token"])
    assert fresh.status == 200 and rpc(oauth_srv, fresh.json()["access_token"], "tools/list").status == 200


def test_revoked_token_stops_working_immediately(oauth_srv):
    f = Flow(oauth_srv)
    t = f.full()
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 200
    assert f.revoke(t["access_token"]).status == 200
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 401
    assert f.refresh(t["refresh_token"]).status == 400


def test_revocation_by_a_different_client_is_a_no_op(oauth_srv):
    f, g = Flow(oauth_srv), Flow(oauth_srv)
    t = f.full()
    g.register()
    assert g.revoke(t["access_token"]).status == 200
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 200


def test_owner_revocation_through_the_server_object_is_immediate(oauth_srv):
    f = Flow(oauth_srv)
    t = f.full()
    assert oauth_srv["oauth"].revoke_all() == 1
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 401


def test_wrong_audience_token_is_rejected(oauth_srv):
    f = Flow(oauth_srv)
    t = f.full()
    db = sqlite3.connect(oauth_srv["data"] / "oauth.sqlite3")
    db.execute("UPDATE tokens SET audience='https://other.example/mcp' WHERE kind='access'")
    db.commit()
    assert rpc(oauth_srv, t["access_token"], "tools/list").status == 401


def test_resource_indicator_for_another_server_is_refused(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    r = f.authorize(resource="https://other.example/mcp")
    assert r.status == 302 and Flow.redirect_params(r)["error"] == "invalid_target"
    code = f.get_code()
    r = f.token(code=code, resource="https://other.example/mcp")
    assert r.status == 400 and r.json()["error"] == "invalid_target"


def test_scope_escalation_is_refused_everywhere(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    # at authorize: scope outside the server's allow-list
    r = f.authorize(scope="read root")
    assert r.status == 302 and Flow.redirect_params(r)["error"] == "invalid_scope"
    # at consent: a scope that was never requested is ignored even when forced into the POST
    page = f.authorize(scope="read")
    q = Flow.redirect_params(f.decide(page, scopes=["read", "write", "approve", "orchestrate"]))
    t = f.token(code=q["code"]).json()
    assert t["scope"] == "read"
    # at refresh: widening is refused, narrowing is fine
    w = f.refresh(t["refresh_token"], scope="read write")
    assert w.status == 400 and w.json()["error"] == "invalid_scope"
    # at the MCP layer: a read-only OAuth token cannot call a write tool, nor see it
    t2 = f.refresh(t["refresh_token"])
    assert t2.status == 200
    tok = t2.json()["access_token"]
    assert "submit_mission" not in names(rpc(oauth_srv, tok, "tools/list"))
    denied = tool(oauth_srv, tok, "submit_mission", {"repo": "x", "title": "t", "description": "d"})
    assert denied.json()["error"]["code"] == -32001 and "scope" in denied.json()["error"]["message"]


def test_oauth_server_only_offers_the_scopes_it_is_configured_with(make_oauth):
    srv = make_oauth(oauth_extra={"allowed_scopes": ["read"], "default_scopes": ["read"]})
    f = Flow(srv)
    f.register()
    r = f.authorize(scope="read write")
    assert Flow.redirect_params(r)["error"] == "invalid_scope"
    assert http_req(srv["url"], "GET", "/.well-known/oauth-authorization-server").json()["scopes_supported"] == ["read"]


@pytest.mark.parametrize("redirect", [
    "https://evil.example/cb", "https://chatgpt.com.evil.example/connector/oauth/abc", "http://chatgpt.com/connector/oauth/abc",
    "https://chatgpt.com/connector/oauth/abc?next=https://evil.example", "https://chatgpt.com/other/path",
])
def test_registration_with_a_bad_redirect_uri_is_refused(oauth_srv, redirect):
    r = Flow(oauth_srv).register(redirect)
    assert r.status == 400 and r.json()["error"] == "invalid_redirect_uri"


def test_authorize_with_an_unregistered_redirect_never_redirects(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    for redirect in ("https://evil.example/cb", CALLBACK + "x", "https://chatgpt.com/connector_platform_oauth_redirect"):
        r = f.authorize(redirect_uri=redirect)
        assert r.status == 400 and "location" not in r.headers and "text/html" in r.headers["content-type"]
    r = http_req(oauth_srv["url"], "GET", "/oauth/authorize?" + "client_id=pmc-c-unknown&response_type=code")
    assert r.status == 400 and "location" not in r.headers


def test_pkce_is_mandatory_and_plain_is_refused(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    for over, frag in (({"code_challenge": None, "code_challenge_method": None}, "PKCE is required"),
                       ({"code_challenge_method": "plain"}, "S256"), ({"code_challenge_method": None}, "S256"),
                       ({"code_challenge": "tooshort"}, "valid S256")):
        r = f.authorize(**over)
        assert r.status == 302
        q = Flow.redirect_params(r)
        assert q["error"] == "invalid_request" and frag in q["error_description"] and "code" not in q


def test_repeated_parameters_are_refused(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    qs = "client_id=" + f.client_id + "&client_id=" + f.client_id + "&response_type=code"
    assert http_req(oauth_srv["url"], "GET", "/oauth/authorize?" + qs).status == 400
    r = http_req(oauth_srv["url"], "POST", "/oauth/token", form=[("grant_type", "refresh_token"), ("grant_type", "refresh_token")])
    assert r.status == 400 and r.json()["error"] == "invalid_request"


def test_token_endpoint_input_validation(oauth_srv):
    base = oauth_srv["url"]
    assert http_req(base, "POST", "/oauth/token", js={"grant_type": "x"}).status == 400  # wrong content type
    assert http_req(base, "POST", "/oauth/token", form={"grant_type": "x", "client_id": "pmc-c-nobody"}).json()["error"] == "invalid_client"
    f = Flow(oauth_srv)
    f.register()
    assert f.token(grant_type="password").json()["error"] == "unsupported_grant_type"
    assert f.token(grant_type="client_credentials").status == 400
    assert http_req(base, "POST", "/oauth/register", form={"redirect_uris": CALLBACK}).status == 400
    assert http_req(base, "POST", "/oauth/register", body=b"{not json", headers={"Content-Type": "application/json"}).status == 400
    big = http_req(base, "POST", "/oauth/token", body=b"a=" + b"b" * 40000, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert big.status == 413


def test_cross_origin_posts_are_refused(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    evil = {"Origin": "https://evil.example"}
    assert http_req(oauth_srv["url"], "POST", "/oauth/token", form={"grant_type": "x"}, headers=evil).status == 403
    assert http_req(oauth_srv["url"], "POST", "/oauth/register", js={"redirect_uris": [CALLBACK]}, headers=evil).status == 403
    page = f.authorize()
    import re
    rid = re.search(r'name="request_id" value="([^"]+)"', page.text).group(1)
    r = http_req(oauth_srv["url"], "POST", "/oauth/authorize", form={"request_id": rid, "pin": oauth_srv["pin"], "decision": "approve", "scope": "read"},
                 headers=evil)
    assert r.status == 403 and "location" not in r.headers
    assert sqlite3.connect(oauth_srv["data"] / "oauth.sqlite3").execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0


def test_rate_limits_apply_over_http(oauth_srv):
    base = oauth_srv["url"]
    codes = [http_req(base, "POST", "/oauth/register", js={"redirect_uris": ["https://evil.example/x"]}).status for _ in range(12)]
    assert codes[:10] == [400] * 10 and codes[10:] == [429, 429]
    r = http_req(base, "POST", "/oauth/register", js={"redirect_uris": ["https://evil.example/x"]})
    assert r.status == 429 and int(r.headers["retry-after"]) > 0


def test_pin_attempts_are_rate_limited_over_http(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    statuses = []
    for _ in range(14):
        statuses.append(f.decide(f.authorize(), pin=new_pin()).status)
    assert statuses == [200] * 12 + [429] * 2
    page = f.authorize()
    right = f.decide(page, pin=oauth_srv["pin"])
    assert right.status == 429 and "location" not in right.headers  # throttled: even the right PIN gets no code during the window
    oauth_srv["clock"].advance(601)
    locked = f.decide(f.authorize(), pin=oauth_srv["pin"])  # the throttle is over, but the owner PIN itself is locked for 15 min (documented trade-off)
    assert locked.status == 200 and "location" not in locked.headers and "verrouillé" in locked.text


def test_client_ip_header_is_only_honoured_when_configured(make_oauth):
    # Default: the header is ignored, so one noisy caller behind the tunnel throttles everybody.
    srv = make_oauth()
    codes = [http_req(srv["url"], "POST", "/oauth/register", js={"redirect_uris": ["https://evil.example/x"]},
                      headers={"X-Real-Client": f"203.0.113.{i}"}).status for i in range(11)]
    assert codes[-1] == 429
    # Configured: limits are per forwarded client IP (peer is loopback, so the header is trusted).
    srv = make_oauth(mcp_extra={"client_ip_header": "X-Real-Client"})
    codes = [http_req(srv["url"], "POST", "/oauth/register", js={"redirect_uris": ["https://evil.example/x"]},
                      headers={"X-Real-Client": f"203.0.113.{i}"}).status for i in range(11)]
    assert 429 not in codes


# ---- legacy bearer path and secret URL ---------------------------------------------------------------------------------

def test_legacy_bearer_tokens_still_work_alongside_oauth(oauth_srv):
    r = tool(oauth_srv, oauth_srv["tokens"]["ro"], "health")
    assert r.status == 200 and "error" not in r.json()
    assert rpc(oauth_srv, oauth_srv["tokens"]["ro"] + "x", "tools/list").status == 401


def test_oauth_only_mode_rejects_legacy_tokens_and_the_secret_path(make_oauth):
    srv = make_oauth(auth_mode="oauth_only")
    assert rpc(srv, srv["tokens"]["rw"], "tools/list").status == 401
    f = Flow(srv)
    t = f.full()
    assert rpc(srv, t["access_token"], "tools/list").status == 200
    assert srv["app"].auth_posture()["static_tokens_accepted"] is False
    with pytest.raises(ValueError, match="never accepted"):
        make_server(srv["app"], "127.0.0.1", 0, url_secret_path=True)
    assert rpc(srv, None, "tools/list", path="/mcp/" + srv["tokens"]["rw"]).status == 404


def test_the_secret_url_is_not_sufficient_and_never_accepts_oauth_tokens(make_oauth):
    srv = make_oauth(url_secret_path=True)
    ok = rpc(srv, None, "tools/list", path="/mcp/" + srv["tokens"]["ro"])
    assert ok.status == 200  # still a token (legacy), validated and scoped
    assert "submit_mission" not in names(ok)
    assert rpc(srv, None, "tools/list", path="/mcp/" + new_pin()).status == 401
    assert rpc(srv, None, "tools/list", path="/mcp/").status in (401, 404)
    t = Flow(srv).full()
    assert rpc(srv, None, "tools/list", path="/mcp/" + t["access_token"]).status == 401  # OAuth tokens never travel in a URL
    # Discovery stays public, so the URL itself is not a secret in OAuth mode: the docs say so and the server does not rely on it.
    assert http_req(srv["url"], "GET", "/.well-known/oauth-protected-resource").json()["resource"] == srv["resource"]


# ---- transport hardening -----------------------------------------------------------------------------------------------

def test_host_header_allow_list(make_oauth):
    srv = make_oauth(mcp_extra={"allowed_hosts": ["pmc.example.com"]})
    base = srv["url"]
    # the OAuth issuer host (127.0.0.1) is implicitly allowed; unknown hosts are not
    assert http_req(base, "GET", "/.well-known/oauth-authorization-server").status == 200
    assert http_req(base, "GET", "/.well-known/oauth-authorization-server", headers={"Host": "pmc.example.com"}).status == 200
    for h in ("evil.example", "pmc.example.com.evil.example", "localhost.evil.example:80"):
        r = http_req(base, "GET", "/.well-known/oauth-authorization-server", headers={"Host": h})
        assert r.status == 403, h
        assert rpc(srv, srv["tokens"]["ro"], "tools/list", headers={"Host": h}).status == 403
    assert http_req(base, "GET", "/healthz", headers={"Host": "evil.example"}).status == 200  # liveness probe only


def test_default_host_check_blocks_dns_rebinding(oauth_srv):
    r = rpc(oauth_srv, oauth_srv["tokens"]["ro"], "tools/list", headers={"Host": "attacker.example"})
    assert r.status == 403


def test_forwarded_https_requirement(make_oauth):
    srv = make_oauth(mcp_extra={"require_forwarded_https": True})
    assert http_req(srv["url"], "GET", "/.well-known/oauth-authorization-server").status == 403
    assert http_req(srv["url"], "GET", "/.well-known/oauth-authorization-server", headers={"X-Forwarded-Proto": "http"}).status == 403
    assert http_req(srv["url"], "GET", "/.well-known/oauth-authorization-server", headers={"X-Forwarded-Proto": "https"}).status == 200
    assert rpc(srv, srv["tokens"]["ro"], "tools/list").status == 403
    assert rpc(srv, srv["tokens"]["ro"], "tools/list", headers={"X-Forwarded-Proto": "https"}).status == 200


def test_browser_origins_are_refused_on_mcp(oauth_srv):
    t = Flow(oauth_srv).full()
    assert rpc(oauth_srv, t["access_token"], "tools/list", headers={"Origin": "https://evil.example"}).status == 403


def test_fixed_route_surface_and_no_exec_endpoint(oauth_srv):
    assert sorted(oauth_http.routes()) == sorted([
        ("GET", "/.well-known/oauth-protected-resource"), ("GET", "/.well-known/oauth-protected-resource/mcp"),
        ("GET", "/.well-known/oauth-authorization-server"), ("GET", "/oauth/authorize"), ("POST", "/oauth/authorize"),
        ("POST", "/oauth/token"), ("POST", "/oauth/register"), ("POST", "/oauth/revoke")])
    t = Flow(oauth_srv).full()
    for path in ("/exec", "/shell", "/terminal", "/run", "/cmd", "/admin", "/debug", "/oauth/exec", "/oauth/", "/oauth", "/.env", "/mcp/exec",
                 "/oauth/token/../exec", "/%2e%2e/etc/passwd"):
        for method in ("GET", "POST", "DELETE", "PUT"):
            r = http_req(oauth_srv["url"], method, path, headers={"Authorization": f"Bearer {t['access_token']}"}, js={"cmd": "id"} if method == "POST" else None)
            assert r.status in (400, 404, 405, 501), (method, path, r.status)
    listing = names(rpc(oauth_srv, oauth_srv["tokens"]["rw"], "tools/list"))
    assert not {n for n in listing if any(w in n for w in ("exec", "shell", "terminal", "command", "bash", "eval"))}


def test_unsupported_http_verbs_on_oauth_routes(oauth_srv):
    for method, path in (("GET", "/oauth/token"), ("GET", "/oauth/register"), ("GET", "/oauth/revoke"), ("POST", "/.well-known/oauth-authorization-server")):
        assert http_req(oauth_srv["url"], method, path).status in (404, 405)


# ---- secrets never leak ------------------------------------------------------------------------------------------------

def test_no_token_pin_or_verifier_reaches_disk_in_clear_or_the_audit_log(oauth_srv):
    f = Flow(oauth_srv)
    f.register()
    page = f.authorize()
    import re
    rid = re.search(r'name="request_id" value="([^"]+)"', page.text).group(1)
    q = Flow.redirect_params(f.decide(page))
    t = f.token(code=q["code"]).json()
    f.refresh(t["refresh_token"])
    rpc(oauth_srv, t["access_token"], "tools/list")
    f.revoke(t["refresh_token"])
    seen = [t["access_token"], t["refresh_token"], q["code"], rid, f.verifier, oauth_srv["pin"]]
    blob = b""
    for p in oauth_srv["data"].rglob("*"):
        if p.is_file() and p.name not in ("tokens.json",):
            blob += p.read_bytes()
    for s in seen:
        assert s.encode() not in blob, s[:6]
    audit = (oauth_srv["data"] / "audit.jsonl").read_text()
    assert all(a in audit for a in ("grant", "revoke", "register"))
    assert oauth_srv["app"].audit.verify()[0]


# ---- CLI ---------------------------------------------------------------------------------------------------------------

def test_cli_lists_and_revokes_grants_immediately(oauth_srv, tmp_path, capsys):
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps({"data_dir": str(oauth_srv["data"]), "mcp": {"oauth": oauth_srv["cfg"]["mcp"]["oauth"]}}))
    f1, f2 = Flow(oauth_srv), Flow(oauth_srv)
    t1, t2 = f1.full(), f2.full()
    assert cli.main(["--config", str(cfg_path), "oauth-grants"]) == 0
    grants = json.loads(capsys.readouterr().out)
    assert len(grants) == 2 and {g["status"] for g in grants} == {"active"}
    out = json.dumps(grants)
    assert t1["access_token"] not in out and t1["refresh_token"] not in out
    assert cli.main(["--config", str(cfg_path), "oauth-revoke"]) == 2
    capsys.readouterr()
    assert cli.main(["--config", str(cfg_path), "oauth-revoke", "--grant", grants[0]["grant_id"]]) == 0
    assert json.loads(capsys.readouterr().out) == {"revoked": True}
    dead = [t for t in (t1, t2) if rpc(oauth_srv, t["access_token"], "tools/list").status == 401]
    assert len(dead) == 1
    assert cli.main(["--config", str(cfg_path), "oauth-revoke", "--grant", "g-nope"]) == 1
    capsys.readouterr()
    assert cli.main(["--config", str(cfg_path), "oauth-revoke", "--all"]) == 0
    assert json.loads(capsys.readouterr().out) == {"revoked": 1}
    assert rpc(oauth_srv, t1["access_token"], "tools/list").status == 401 and rpc(oauth_srv, t2["access_token"], "tools/list").status == 401


def test_cli_oauth_only_requires_oauth_enabled(tmp_path, capsys):
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps({"data_dir": str(tmp_path / "d")}))
    assert cli.main(["--config", str(cfg_path), "serve", "--oauth-only"]) == 2
    assert "oauth" in capsys.readouterr().err.lower()
