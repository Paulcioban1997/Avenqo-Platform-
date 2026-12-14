"""Unit tests of the OAuth 2.1 authorization core (pmc_ai/oauth.py), driven directly with a fake clock.

The real-HTTP flow tests live in test_oauth_http.py. No secret literal here: PIN, verifiers and tokens are generated at run time.
"""
import json
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import FakeClock
from oauth_fixtures import CALLBACK, new_pin, pkce
from pmc_ai import oauth
from pmc_ai.audit import AuditLog
from pmc_ai.oauth import AuthorizeError, OAuthError, OAuthServer, TokenRejected
from pmc_ai.owner_pin import OwnerPin

ISSUER = "https://pmc.example.com"
RESOURCE = ISSUER + "/mcp"


def make(tmp_path, clock=None, set_pin=True, **over):
    clock = clock or FakeClock(1_700_000_000.0)
    cfg = {"mcp": {"oauth": {"enabled": True, "issuer": ISSUER, "allowed_scopes": ["read", "write", "approve", "orchestrate"], **over}}}
    pin = new_pin()
    op = OwnerPin(tmp_path / "pin.json", clock)
    if set_pin:
        op.set(pin)
    audit = AuditLog(tmp_path / "audit.jsonl", clock)
    return OAuthServer(cfg, tmp_path, audit, op, clock), pin, clock


def register(oa, redirect=CALLBACK, ip="1.1.1.1"):
    return oa.register_client({"client_name": "ChatGPT", "redirect_uris": [redirect], "grant_types": ["authorization_code", "refresh_token"],
                               "response_types": ["code"]}, ip)["client_id"]


def authorize(oa, cid, challenge, scope="read write", redirect=CALLBACK, **extra):
    q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect, "state": "st", "code_challenge": challenge,
         "code_challenge_method": "S256", "scope": scope, **extra}
    return oa.begin_authorization(q, "1.1.1.1")


def approve(oa, view, pin, scopes=None):
    out = oa.consent(view["request_id"], "approve", pin, view["scopes"] if scopes is None else scopes, "1.1.1.1")
    return out


def code_of(out):
    return parse_qs(urlsplit(out["redirect"]).query)["code"][0]


def full(oa, pin, scope="read write"):
    cid = register(oa)
    verifier, challenge = pkce()
    code = code_of(approve(oa, authorize(oa, cid, challenge, scope), pin))
    tok = oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK}, "1.1.1.1")
    return cid, verifier, challenge, code, tok


# ---- configuration -----------------------------------------------------------------------------------------------------

def test_default_config_is_disabled_and_valid():
    oauth.validate_config({})
    assert not oauth.enabled({})


@pytest.mark.parametrize("mcp,fragment", [
    ({"auth_mode": "nonsense"}, "auth_mode"),
    ({"auth_mode": "oauth_only"}, "oauth.enabled"),
    ({"oauth": {"enabled": True, "issuer": "http://pmc.example.com"}}, "https"),
    ({"oauth": {"enabled": True, "issuer": ""}}, "issuer"),
    ({"oauth": {"enabled": True, "issuer": ISSUER + "/path"}}, "bare origin"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "resource": "https://other.example/mcp"}}, "issuer origin"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "allowed_scopes": ["read", "root"]}}, "unknown scopes"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "default_scopes": ["approve"]}}, "default_scopes"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "access_token_ttl_s": 86400}}, "access_token_ttl_s"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "redirect_uri_patterns": [r"https://.*"]}}, "too broad"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "redirect_uri_patterns": [r"https://chatgpt\.com.*"]}}, "too broad"),
    ({"oauth": {"enabled": True, "issuer": ISSUER, "redirect_uri_patterns": ["("]}}, "invalid pattern"),
    ({"allowed_hosts": "pmc.example.com"}, "allowed_hosts"),
])
def test_unsafe_config_is_refused(mcp, fragment):
    with pytest.raises(ValueError, match=fragment):
        oauth.validate_config({"mcp": mcp})


def test_loopback_http_issuer_is_allowed_for_local_tests_and_secure_one_normalised():
    oauth.validate_config({"mcp": {"oauth": {"enabled": True, "issuer": "http://127.0.0.1:8765"}}})
    assert oauth.normalize_issuer("HTTPS://PMC.Example.com:443/") == ISSUER
    assert oauth.normalize_resource("https://pmc.example.com/mcp/") == RESOURCE


def test_disabled_server_creates_no_database_and_rejects_everything(tmp_path):
    oa = OAuthServer({}, tmp_path, AuditLog(tmp_path / "a.jsonl"), OwnerPin(tmp_path / "p.json"))
    assert not oa.enabled and not (tmp_path / "oauth.sqlite3").exists()
    with pytest.raises(TokenRejected):
        oa.verify_access(oauth.ACCESS_PREFIX + "x")
    assert oa.list_grants() == []


# ---- metadata ----------------------------------------------------------------------------------------------------------

def test_metadata_documents(tmp_path):
    oa, _, _ = make(tmp_path)
    prm = oa.protected_resource_metadata()
    assert prm["resource"] == RESOURCE and prm["authorization_servers"] == [ISSUER] and prm["bearer_methods_supported"] == ["header"]
    asm = oa.authorization_server_metadata()
    assert asm["issuer"] == ISSUER
    assert asm["code_challenge_methods_supported"] == ["S256"]
    assert asm["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert asm["token_endpoint_auth_methods_supported"] == ["none"]
    assert asm["authorization_response_iss_parameter_supported"] is True
    for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint", "revocation_endpoint"):
        assert asm[k].startswith(ISSUER + "/oauth/")
    assert "resource_metadata=" in oa.www_authenticate() and 'error="invalid_token"' in oa.www_authenticate("invalid_token")


def test_s256_matches_the_rfc7636_test_vector():
    verifier = "-".join(["dBjftJeZ4CVP", "mB92K27uhbUJU1p1r_wW1gFWFOEjXk"])
    challenge = "-".join(["E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw", "cM"])
    assert oauth.s256(verifier) == challenge


# ---- dynamic client registration ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("uri", [
    "https://evil.example/cb", "https://chatgpt.com.evil.example/connector/oauth/abc", "http://chatgpt.com/connector/oauth/abc",
    "https://chatgpt.com/connector/oauth/abc/../../x", "https://chatgpt.com/connector/oauth/abc#frag", "https://user@chatgpt.com/connector/oauth/abc",
    "https://chatgpt.com/connector/oauth/abc?x=1", "javascript:alert(1)", "https://chatgpt.com/connector/oauth/" + "a" * 600,
])
def test_registration_refuses_redirects_outside_the_allow_list(tmp_path, uri):
    oa, _, _ = make(tmp_path)
    with pytest.raises(OAuthError) as e:
        oa.register_client({"redirect_uris": [uri]}, "1.1.1.1")
    assert e.value.error == "invalid_redirect_uri"
    assert oa.audit.verify()[0]
    assert any(r["outcome"] == "refused" for r in oa.audit.tail(10))


def test_registration_accepts_chatgpt_redirects_and_registers_a_public_client_whatever_auth_method_was_asked(tmp_path):
    oa, _, _ = make(tmp_path)
    for uri in (CALLBACK, "https://chatgpt.com/connector_platform_oauth_redirect"):
        r = oa.register_client({"redirect_uris": [uri], "client_name": "Chat<script>GPT\n", "token_endpoint_auth_method": "client_secret_post"}, "1.1.1.1")
        assert r["redirect_uris"] == [uri] and r["token_endpoint_auth_method"] == "none" and "client_secret" not in r
        assert "<" not in r["client_name"] and "\n" not in r["client_name"]
        assert r["scope"] == "read"


@pytest.mark.parametrize("body,err", [
    ("nope", "invalid_client_metadata"), ({}, "invalid_redirect_uri"), ({"redirect_uris": []}, "invalid_redirect_uri"),
    ({"redirect_uris": [CALLBACK] * 6}, "invalid_redirect_uri"), ({"redirect_uris": [1]}, "invalid_redirect_uri"),
    ({"redirect_uris": [CALLBACK], "grant_types": ["password"]}, "invalid_client_metadata"),
    ({"redirect_uris": [CALLBACK], "grant_types": ["client_credentials"]}, "invalid_client_metadata"),
    ({"redirect_uris": [CALLBACK], "response_types": ["token"]}, "invalid_client_metadata"),
    ({"redirect_uris": [CALLBACK], "token_endpoint_auth_method": "weird"}, "invalid_client_metadata"),
    ({"redirect_uris": [CALLBACK], "scope": "read root"}, "invalid_client_metadata"),
    ({"redirect_uris": [CALLBACK], "client_name": 5}, "invalid_client_metadata"),
])
def test_registration_validates_metadata(tmp_path, body, err):
    oa, _, _ = make(tmp_path)
    with pytest.raises(OAuthError) as e:
        oa.register_client(body, "1.1.1.1")
    assert e.value.error == err


def test_registration_is_rate_limited_per_ip_and_capped(tmp_path):
    oa, _, clock = make(tmp_path, max_clients=3)
    for _ in range(3):
        register(oa, ip="2.2.2.2")
    with pytest.raises(OAuthError) as e:
        register(oa, ip="2.2.2.2")
    assert e.value.error == "temporarily_unavailable" and e.value.status == 503
    (tmp_path / "x").mkdir()
    oa2, _, _ = make(tmp_path / "x")
    for _ in range(10):
        register(oa2, ip="3.3.3.3")
    with pytest.raises(OAuthError) as e:
        register(oa2, ip="3.3.3.3")
    assert e.value.status == 429 and e.value.retry_after


# ---- authorization request ---------------------------------------------------------------------------------------------

def test_authorization_requires_pkce_s256(tmp_path):
    oa, _, _ = make(tmp_path)
    cid = register(oa)
    _, challenge = pkce()
    base = {"response_type": "code", "client_id": cid, "redirect_uri": CALLBACK, "state": "s"}
    for q, frag in (({**base}, "PKCE is required"), ({**base, "code_challenge": challenge}, "S256"),
                    ({**base, "code_challenge": challenge, "code_challenge_method": "plain"}, "S256"),
                    ({**base, "code_challenge": "short", "code_challenge_method": "S256"}, "valid S256")):
        with pytest.raises(AuthorizeError, match=frag) as e:
            oa.begin_authorization(q, "1.1.1.1")
        assert e.value.redirect_uri == CALLBACK and e.value.state == "s"


def test_authorization_never_redirects_to_an_unregistered_redirect_uri(tmp_path):
    oa, _, _ = make(tmp_path)
    cid = register(oa)
    _, challenge = pkce()
    for redirect in ("https://evil.example/cb", CALLBACK + "x", CALLBACK + "?a=b"):
        with pytest.raises(AuthorizeError) as e:
            authorize(oa, cid, challenge, redirect=redirect)
        assert e.value.redirect_uri is None
    with pytest.raises(AuthorizeError) as e:
        oa.begin_authorization({"client_id": "pmc-c-unknown", "redirect_uri": CALLBACK}, "1.1.1.1")
    assert e.value.error == "invalid_client" and e.value.redirect_uri is None


def test_authorization_refuses_scope_escalation_and_foreign_resource(tmp_path):
    oa, _, _ = make(tmp_path, allowed_scopes=["read", "write"])
    cid = register(oa)
    _, challenge = pkce()
    for scope in ("read approve", "orchestrate", "root", "read write admin"):
        with pytest.raises(AuthorizeError) as e:
            authorize(oa, cid, challenge, scope)
        assert e.value.error == "invalid_scope"
    for res in ("https://other.example/mcp", "not a url", ISSUER + "/other"):
        with pytest.raises(AuthorizeError) as e:
            authorize(oa, cid, challenge, resource=res)
        assert e.value.error == "invalid_target"
    with pytest.raises(AuthorizeError) as e:
        authorize(oa, cid, challenge, response_type="token")
    assert e.value.error == "unsupported_response_type"
    assert authorize(oa, cid, challenge, resource=RESOURCE)["scopes"] == ["read", "write"]


def test_authorization_only_parks_the_request_and_issues_no_code(tmp_path):
    oa, _, _ = make(tmp_path)
    cid = register(oa)
    _, challenge = pkce()
    view = authorize(oa, cid, challenge)
    assert "redirect" not in view and view["scopes"] == ["read", "write"]
    db = sqlite3.connect(tmp_path / "oauth.sqlite3")
    assert db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0 and db.execute("SELECT COUNT(*) FROM grants").fetchone()[0] == 0
    assert oa.pending_view(view["request_id"])["client_name"] == "ChatGPT"
    assert oa.pending_view("unknown") is None


def test_pending_requests_are_capped_and_expire(tmp_path):
    oa, pin, clock = make(tmp_path, max_pending=2, pending_ttl_s=60)
    cid = register(oa)
    _, challenge = pkce()
    v = authorize(oa, cid, challenge)
    authorize(oa, cid, challenge)
    with pytest.raises(AuthorizeError, match="too many pending"):
        authorize(oa, cid, challenge)
    clock.advance(61)
    assert oa.pending_view(v["request_id"]) is None
    with pytest.raises(OAuthError, match="expired or is unknown"):
        approve(oa, v, pin)
    authorize(oa, cid, challenge)


# ---- owner consent -----------------------------------------------------------------------------------------------------

def test_no_pin_configured_means_no_code_ever(tmp_path):
    oa, _, _ = make(tmp_path, set_pin=False)
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1])
    assert view["pin_configured"] is False
    for pin in ("", "0000", "anything"):
        out = approve(oa, view, pin)
        assert "retry" in out and "redirect" not in out
    assert sqlite3.connect(tmp_path / "oauth.sqlite3").execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0


def test_wrong_pin_never_grants_and_cancels_the_request_after_the_attempt_limit(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1])
    wrong = new_pin()
    assert "retry" in approve(oa, view, wrong) and "retry" in approve(oa, view, "")
    last = approve(oa, view, wrong)
    q = parse_qs(urlsplit(last["redirect"]).query)
    assert q["error"] == ["access_denied"] and "code" not in q and q["iss"] == [ISSUER]
    with pytest.raises(OAuthError):
        approve(oa, view, pin)  # the request is gone; even the right PIN cannot revive it
    assert sqlite3.connect(tmp_path / "oauth.sqlite3").execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0
    actions = [r["outcome"] for r in oa.audit.tail(50) if r["action"] == "authorize"]
    assert "pin_rejected" in actions and "pin_failed_request_cancelled" in actions


def test_deny_redirects_with_access_denied_and_audits(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1])
    out = oa.consent(view["request_id"], "deny", pin, ["read"], "1.1.1.1")
    q = parse_qs(urlsplit(out["redirect"]).query)
    assert q["error"] == ["access_denied"] and q["state"] == ["st"]
    assert any(r["outcome"] == "denied" for r in oa.audit.tail(10))


def test_anything_but_an_explicit_approve_is_not_an_approval(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    for decision in ("", "APPROVE", "yes", "1", "approve "):
        view = authorize(oa, cid, pkce()[1])
        out = oa.consent(view["request_id"], decision, pin, view["scopes"], "1.1.1.1")
        assert "code" not in parse_qs(urlsplit(out["redirect"]).query)


def test_owner_can_downscale_but_never_widen_at_consent(tmp_path):
    oa, pin, _ = make(tmp_path, allowed_scopes=["read", "write", "approve"])
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1], "read write")
    code = code_of(approve(oa, view, pin, ["read", "write", "approve"]))
    row = sqlite3.connect(tmp_path / "oauth.sqlite3").execute("SELECT scopes FROM codes").fetchone()
    assert row[0] == "read write" and code
    view = authorize(oa, cid, pkce()[1], "read write")
    approve(oa, view, pin, ["read"])
    assert sqlite3.connect(tmp_path / "oauth.sqlite3").execute("SELECT scopes FROM grants ORDER BY created_at DESC, rowid DESC").fetchall()[0][0] == "read"
    view = authorize(oa, cid, pkce()[1], "read write")
    assert "retry" in approve(oa, view, pin, [])  # nothing ticked is not a grant


def test_consent_attempts_are_rate_limited(tmp_path):
    oa, pin, _ = make(tmp_path, consent_pin_attempts=1000)
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1])
    bad = new_pin()
    for _ in range(12):
        oa.consent(view["request_id"], "approve", bad, ["read"], "9.9.9.9")
    with pytest.raises(OAuthError) as e:
        oa.consent(view["request_id"], "approve", pin, ["read"], "9.9.9.9")
    assert e.value.status == 429


# ---- token endpoint ----------------------------------------------------------------------------------------------------

def test_full_flow_issues_short_lived_audience_bound_scoped_tokens(tmp_path):
    oa, pin, clock = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    assert tok["token_type"] == "Bearer" and tok["scope"] == "read write" and tok["expires_in"] == 900
    assert tok["access_token"].startswith(oauth.ACCESS_PREFIX) and tok["refresh_token"].startswith(oauth.REFRESH_PREFIX)
    p = oa.verify_access(tok["access_token"])
    assert p["scopes"] == ["read", "write"] and p["via"] == "oauth" and p["client_id"] == cid
    clock.advance(899)
    oa.verify_access(tok["access_token"])
    clock.advance(2)
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])
    assert e.value.reason == "expired"


def test_wrong_pkce_verifier_fails_and_revokes_the_grant(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    verifier, challenge = pkce()
    code = code_of(approve(oa, authorize(oa, cid, challenge), pin))
    with pytest.raises(OAuthError, match="PKCE"):
        oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": pkce()[0], "redirect_uri": CALLBACK}, "1.1.1.1")
    with pytest.raises(OAuthError):  # the right verifier no longer works: the code is burnt
        oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK}, "1.1.1.1")
    assert oa.list_grants()[0]["status"] == "revoked" and oa.list_grants()[0]["revoked_reason"] == "pkce_failed"


@pytest.mark.parametrize("verifier", ["", "short", "a b" * 20, "é" * 50, "x" * 200])
def test_malformed_verifiers_are_refused(tmp_path, verifier):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    code = code_of(approve(oa, authorize(oa, cid, pkce()[1]), pin))
    with pytest.raises(OAuthError):
        oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK}, "1.1.1.1")


def test_replayed_code_is_refused_and_revokes_everything_issued_from_it(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, verifier, _, code, tok = full(oa, pin)
    with pytest.raises(OAuthError, match="already used"):
        oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK}, "1.1.1.1")
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])
    assert e.value.reason == "revoked"
    with pytest.raises(OAuthError):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, "1.1.1.1")


def test_code_expires_and_is_bound_to_client_and_redirect(tmp_path):
    oa, pin, clock = make(tmp_path, code_ttl_s=30)
    cid = register(oa)
    other = register(oa, "https://chatgpt.com/connector_platform_oauth_redirect")
    verifier, challenge = pkce()
    base = {"grant_type": "authorization_code", "code_verifier": verifier}
    code = code_of(approve(oa, authorize(oa, cid, challenge), pin))
    with pytest.raises(OAuthError, match="authorization code is invalid"):
        oa.token({**base, "client_id": other, "code": code, "redirect_uri": CALLBACK}, "1.1.1.1")
    with pytest.raises(OAuthError, match="redirect_uri"):
        oa.token({**base, "client_id": cid, "code": code, "redirect_uri": "https://chatgpt.com/connector_platform_oauth_redirect"}, "1.1.1.1")
    clock.advance(31)
    with pytest.raises(OAuthError, match="expired"):
        oa.token({**base, "client_id": cid, "code": code, "redirect_uri": CALLBACK}, "1.1.1.1")
    for missing in ("code", "code_verifier", "redirect_uri"):
        p = {**base, "client_id": cid, "code": code, "redirect_uri": CALLBACK}
        p.pop(missing)
        with pytest.raises(OAuthError, match="required"):
            oa.token(p, "1.1.1.1")
    with pytest.raises(OAuthError) as e:
        oa.token({**base, "client_id": "pmc-c-nobody", "code": code, "redirect_uri": CALLBACK}, "1.1.1.1")
    assert e.value.error == "invalid_client" and e.value.status == 401
    with pytest.raises(OAuthError) as e:
        oa.token({"grant_type": "password", "client_id": cid}, "1.1.1.1")
    assert e.value.error == "unsupported_grant_type"


def test_resource_indicator_must_match_the_authorization_request(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    verifier, challenge = pkce()
    code = code_of(approve(oa, authorize(oa, cid, challenge), pin))
    with pytest.raises(OAuthError) as e:
        oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK,
                  "resource": "https://other.example/mcp"}, "1.1.1.1")
    assert e.value.error == "invalid_target"


def test_a_token_minted_for_another_audience_is_rejected(tmp_path):
    oa, pin, _ = make(tmp_path)
    _, _, _, _, tok = full(oa, pin)
    db = sqlite3.connect(tmp_path / "oauth.sqlite3")
    db.execute("UPDATE tokens SET audience='https://other.example/mcp' WHERE kind='access'")
    db.commit()
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])
    assert e.value.reason == "wrong_audience"


def test_a_token_from_a_server_with_a_different_resource_is_not_accepted_here(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, pin_a, _ = make(tmp_path / "a")
    b, _, _ = make(tmp_path / "b", resource=ISSUER + "/other")
    _, _, _, _, tok = full(a, pin_a)
    with pytest.raises(TokenRejected):
        b.verify_access(tok["access_token"])  # unknown there (separate store) ...
    row = sqlite3.connect(tmp_path / "a" / "oauth.sqlite3").execute("SELECT * FROM tokens WHERE kind='access'").fetchone()
    db = sqlite3.connect(tmp_path / "b" / "oauth.sqlite3")  # ... and even copied over, the audience does not match
    db.execute("INSERT INTO grants VALUES('g1','c',?,?,0,9e12,NULL,NULL)", ("read", RESOURCE))
    db.execute("INSERT INTO tokens VALUES(?,?,?,?,?,?,?,NULL,NULL)", (row[0], "access", "g1", RESOURCE, "read", 0, 9e12))
    db.commit()
    with pytest.raises(TokenRejected) as e:
        b.verify_access(tok["access_token"])
    assert e.value.reason == "wrong_audience"


def test_refresh_rotates_and_a_reused_refresh_token_kills_the_grant(tmp_path):
    oa, pin, clock = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    clock.advance(100)
    new = oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, "1.1.1.1")
    assert new["refresh_token"] != tok["refresh_token"] and new["access_token"] != tok["access_token"] and new["scope"] == "read write"
    assert oa.verify_access(new["access_token"])["scopes"] == ["read", "write"]
    with pytest.raises(OAuthError, match="already used"):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, "1.1.1.1")
    for t in (new["access_token"],):
        with pytest.raises(TokenRejected) as e:
            oa.verify_access(t)
        assert e.value.reason == "revoked"
    with pytest.raises(OAuthError):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": new["refresh_token"]}, "1.1.1.1")


def test_refresh_cannot_widen_scopes_but_can_narrow(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin, "read")
    with pytest.raises(OAuthError) as e:
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"], "scope": "read write"}, "1.1.1.1")
    assert e.value.error == "invalid_scope"
    cid, _, _, _, tok = full(oa, pin, "read write")
    narrow = oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"], "scope": "read"}, "1.1.1.1")
    assert narrow["scope"] == "read" and oa.verify_access(narrow["access_token"])["scopes"] == ["read"]


def test_refresh_belongs_to_its_client_and_expires(tmp_path):
    oa, pin, clock = make(tmp_path, refresh_token_ttl_s=3600, grant_ttl_s=86400)
    cid, _, _, _, tok = full(oa, pin)
    stranger = register(oa)
    with pytest.raises(OAuthError, match="invalid"):
        oa.token({"grant_type": "refresh_token", "client_id": stranger, "refresh_token": tok["refresh_token"]}, "1.1.1.1")
    with pytest.raises(OAuthError) as e:
        oa.token({"grant_type": "refresh_token", "client_id": cid}, "1.1.1.1")
    assert e.value.error == "invalid_request"
    clock.advance(3601)
    with pytest.raises(OAuthError, match="expired"):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, "1.1.1.1")


def test_access_token_cannot_be_used_as_refresh_token_nor_the_reverse(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    with pytest.raises(OAuthError):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["access_token"]}, "1.1.1.1")
    with pytest.raises(TokenRejected):
        oa.verify_access(tok["refresh_token"])


def test_grant_lifetime_caps_token_lifetime(tmp_path):
    oa, pin, clock = make(tmp_path, grant_ttl_s=3600, access_token_ttl_s=3600)
    _, _, _, _, tok = full(oa, pin)
    clock.advance(1800)
    oa.verify_access(tok["access_token"])
    clock.advance(1801)
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])
    assert e.value.reason == "expired"
    assert oa.list_grants()[0]["status"] == "expired"


def test_token_endpoint_is_rate_limited(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    for _ in range(60):
        with pytest.raises(OAuthError):
            oa.token({"grant_type": "authorization_code", "client_id": cid}, "7.7.7.7")
    with pytest.raises(OAuthError) as e:
        oa.token({"grant_type": "authorization_code", "client_id": cid}, "7.7.7.7")
    assert e.value.status == 429


# ---- revocation ---------------------------------------------------------------------------------------------------------

def test_client_revocation_kills_access_and_refresh_immediately(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    oa.verify_access(tok["access_token"])
    oa.revoke({"client_id": cid, "token": tok["refresh_token"]}, "1.1.1.1")
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])  # no waiting for expiry: the check hits the store on every call
    assert e.value.reason == "revoked"
    with pytest.raises(OAuthError):
        oa.token({"grant_type": "refresh_token", "client_id": cid, "refresh_token": tok["refresh_token"]}, "1.1.1.1")


def test_revocation_by_another_client_or_with_garbage_changes_nothing_and_leaks_nothing(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    stranger = register(oa)
    oa.revoke({"client_id": stranger, "token": tok["access_token"]}, "1.1.1.1")
    oa.revoke({"client_id": cid, "token": "garbage"}, "1.1.1.1")  # RFC 7009: unknown token is still a success
    oa.verify_access(tok["access_token"])
    with pytest.raises(OAuthError) as e:
        oa.revoke({"client_id": "pmc-c-nobody", "token": tok["access_token"]}, "1.1.1.1")
    assert e.value.error == "invalid_client"
    with pytest.raises(OAuthError):
        oa.revoke({"client_id": cid}, "1.1.1.1")


def test_owner_revocation_by_grant_and_all(tmp_path):
    oa, pin, _ = make(tmp_path)
    _, _, _, _, t1 = full(oa, pin)
    _, _, _, _, t2 = full(oa, pin)
    g = oa.list_grants()
    assert len(g) == 2 and {x["status"] for x in g} == {"active"} and oa.active_grant_count() == 2
    assert oa.revoke_grant("g-does-not-exist") is False
    first = next(x["grant_id"] for x in g if x["scopes"] == ["read", "write"])
    assert oa.revoke_grant(first)
    assert oa.active_grant_count() == 1
    assert oa.revoke_all() == 1
    for t in (t1, t2):
        with pytest.raises(TokenRejected):
            oa.verify_access(t["access_token"])
    assert oa.active_grant_count() == 0


def test_scope_removed_from_config_takes_effect_on_existing_tokens(tmp_path):
    oa, pin, _ = make(tmp_path)
    _, _, _, _, tok = full(oa, pin, "read write")
    assert oa.verify_access(tok["access_token"])["scopes"] == ["read", "write"]
    oa.allowed_scopes = ["read"]
    assert oa.verify_access(tok["access_token"])["scopes"] == ["read"]
    oa.allowed_scopes = ["approve"]
    with pytest.raises(TokenRejected) as e:
        oa.verify_access(tok["access_token"])
    assert e.value.reason == "no_scope"


# ---- storage hygiene and audit ------------------------------------------------------------------------------------------

def test_tokens_codes_and_request_ids_are_stored_hashed_only(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid = register(oa)
    verifier, challenge = pkce()
    view = authorize(oa, cid, challenge)
    code = code_of(approve(oa, view, pin))
    tok = oa.token({"grant_type": "authorization_code", "client_id": cid, "code": code, "code_verifier": verifier, "redirect_uri": CALLBACK}, "1.1.1.1")
    secrets_seen = [tok["access_token"], tok["refresh_token"], code, view["request_id"], verifier, pin]
    oa._db.commit()
    blob = b"".join(p.read_bytes() for p in tmp_path.glob("oauth.sqlite3*"))
    dump = "\n".join(sqlite3.connect(tmp_path / "oauth.sqlite3").iterdump()).encode()
    audit = (tmp_path / "audit.jsonl").read_bytes()
    for s in secrets_seen:
        assert s.encode() not in blob and s.encode() not in dump and s.encode() not in audit, s[:6]
    assert pin.encode() not in (tmp_path / "pin.json").read_bytes()


def test_every_grant_and_revocation_is_audited_in_a_verifiable_chain(tmp_path):
    oa, pin, _ = make(tmp_path)
    cid, _, _, _, tok = full(oa, pin)
    oa.revoke_grant(oa.list_grants()[0]["grant_id"])
    ok, n, _ = oa.audit.verify()
    assert ok and n >= 5
    rows = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()]
    pairs = {(r["action"], r["outcome"]) for r in rows}
    assert {("register", "ok"), ("grant", "approved"), ("token", "issued"), ("revoke", "ok")} <= pairs
    flat = json.dumps(rows)
    assert tok["access_token"] not in flat and tok["refresh_token"] not in flat and pin not in flat


def test_pin_lockout_of_the_owner_pin_also_blocks_consent(tmp_path):
    oa, pin, clock = make(tmp_path, consent_pin_attempts=50)
    cid = register(oa)
    view = authorize(oa, cid, pkce()[1])
    bad = new_pin()
    for i in range(8):
        out = oa.consent(view["request_id"], "approve", bad, ["read"], f"10.0.0.{i}")
        assert "retry" in out
    out = oa.consent(view["request_id"], "approve", pin, ["read"], "10.0.1.1")
    assert "retry" in out and "redirect" not in out  # the owner PIN lockout is shared with every other PIN check
    clock.advance(1000)  # lockout (900 s) is over; the first request has expired (600 s), so start again
    view = authorize(oa, cid, pkce()[1])
    assert "redirect" in oa.consent(view["request_id"], "approve", pin, ["read"], "10.0.1.2")
