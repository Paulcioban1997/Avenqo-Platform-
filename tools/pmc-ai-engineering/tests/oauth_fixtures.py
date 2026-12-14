"""Shared helpers for the OAuth tests: a real MCP server on a real socket plus a small raw-HTTP OAuth client.

No secret literal lives here: the owner PIN and every token are generated at run time.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from conftest import FakeClock
from pmc_ai import runtime
from pmc_ai.config import DEFAULTS, _merge, validate
from pmc_ai.mcp_server import make_server
from pmc_ai.oauth import DEFAULT_REDIRECT_PATTERNS
from pmc_ai.owner_pin import OwnerPin

CALLBACK = "https://chatgpt.com/connector/oauth/" + "cb" + "x" * 10
LOOPBACK_CB = r"http://127\.0\.0\.1:\d+/cb"
ALL_SCOPES = ("read", "write", "approve", "orchestrate")


def new_pin() -> str:
    return secrets.token_urlsafe(12)


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class Resp:
    status: int
    headers: dict[str, str]
    text: str

    def json(self) -> Any:
        return json.loads(self.text)


def http_req(base: str, method: str, path: str, *, headers: dict[str, str] | None = None, form: Any = None, js: Any = None,
             body: bytes | None = None) -> Resp:
    u = urlsplit(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=15)
    h = dict(headers or {})
    data = body
    if form is not None:
        data = urlencode(form, doseq=True).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif js is not None:
        data = json.dumps(js).encode()
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    text = r.read().decode("utf-8", "replace")
    out = Resp(r.status, {k.lower(): v for k, v in r.getheaders()}, text)
    conn.close()
    return out


def rpc(srv: dict[str, Any], token: str | None, method: str, params: dict[str, Any] | None = None, path: str = "/mcp",
        headers: dict[str, str] | None = None) -> Resp:
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    return http_req(srv["url"], "POST", path, headers=h, body=body)


@dataclass
class Flow:
    srv: dict[str, Any]
    client_id: str = ""
    redirect_uri: str = CALLBACK
    verifier: str = ""
    challenge: str = ""
    state: str = field(default_factory=lambda: secrets.token_urlsafe(8))

    def register(self, redirect: str | None = None, **extra: Any) -> Resp:
        self.redirect_uri = redirect or self.redirect_uri
        r = http_req(self.srv["url"], "POST", "/oauth/register",
                     js={"client_name": "Test client", "redirect_uris": [self.redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
                         "response_types": ["code"], "token_endpoint_auth_method": "none", **extra})
        if r.status == 201:
            self.client_id = r.json()["client_id"]
        return r

    def authorize_params(self, **over: Any) -> dict[str, str]:
        if not self.verifier:
            self.verifier, self.challenge = pkce()
        p = {"response_type": "code", "client_id": self.client_id, "redirect_uri": self.redirect_uri, "state": self.state,
             "code_challenge": self.challenge, "code_challenge_method": "S256", "scope": "read write",
             "resource": self.srv["resource"], **over}
        return {k: v for k, v in p.items() if v is not None}

    def authorize(self, **over: Any) -> Resp:
        return http_req(self.srv["url"], "GET", "/oauth/authorize?" + urlencode(self.authorize_params(**over)))

    def decide(self, page: Resp, *, pin: str | None = None, decision: str = "approve", scopes: list[str] | None = None) -> Resp:
        rid = re.search(r'name="request_id" value="([^"]+)"', page.text).group(1)
        offered = re.findall(r'name="scope" value="([a-z]+)"', page.text)
        form: dict[str, Any] = {"request_id": rid, "pin": self.srv["pin"] if pin is None else pin, "decision": decision,
                                "scope": offered if scopes is None else scopes}
        return http_req(self.srv["url"], "POST", "/oauth/authorize", form=form, headers={"Origin": self.srv["url"]})

    @staticmethod
    def redirect_params(resp: Resp) -> dict[str, str]:
        assert resp.status == 302, (resp.status, resp.text[:200])
        return {k: v[0] for k, v in parse_qs(urlsplit(resp.headers["location"]).query).items()}

    def get_code(self, **over: Any) -> str:
        page = self.authorize(**over)
        assert page.status == 200 and "<form" in page.text, page.text[:300]
        q = self.redirect_params(self.decide(page))
        assert q["state"] == self.state and q["iss"] == self.srv["url"]
        return q["code"]

    def token(self, **form: Any) -> Resp:
        base = {"grant_type": "authorization_code", "client_id": self.client_id, "redirect_uri": self.redirect_uri,
                "code_verifier": self.verifier, "resource": self.srv["resource"]}
        return http_req(self.srv["url"], "POST", "/oauth/token", form={**base, **form})

    def full(self, scope: str = "read write", **over: Any) -> dict[str, Any]:
        if not self.client_id:
            assert self.register().status == 201
        code = self.get_code(scope=scope, **over)
        r = self.token(code=code)
        assert r.status == 200, r.text
        return r.json()

    def refresh(self, refresh_token: str, **extra: Any) -> Resp:
        return http_req(self.srv["url"], "POST", "/oauth/token",
                        form={"grant_type": "refresh_token", "client_id": self.client_id, "refresh_token": refresh_token, **extra})

    def revoke(self, token: str) -> Resp:
        return http_req(self.srv["url"], "POST", "/oauth/revoke", form={"client_id": self.client_id, "token": token})


@pytest.fixture
def make_oauth(tmp_path):
    started: list[Any] = []

    def make(mcp_extra: dict[str, Any] | None = None, oauth_extra: dict[str, Any] | None = None, *, set_pin: bool = True,
             url_secret_path: bool = False, auth_mode: str | None = None) -> dict[str, Any]:
        port = free_port()
        issuer = f"http://127.0.0.1:{port}"
        oauth_cfg = {"enabled": True, "issuer": issuer, "allowed_scopes": list(ALL_SCOPES), "default_scopes": ["read"],
                     "redirect_uri_patterns": [*DEFAULT_REDIRECT_PATTERNS, LOOPBACK_CB], **(oauth_extra or {})}
        mcp = {"oauth": oauth_cfg, **({"auth_mode": auth_mode} if auth_mode else {}), **(mcp_extra or {})}
        data = tmp_path / f"data{len(started)}"
        cfg = validate(_merge(DEFAULTS, {"data_dir": str(data), "mcp": mcp}))
        data.mkdir(parents=True, exist_ok=True)
        tokens = {"rw": runtime.create_token(data, "rw", ["read", "write"]), "ro": runtime.create_token(data, "ro", ["read"])}
        pin = new_pin()
        if set_pin:
            OwnerPin(data / "owner_pin.json").set(pin)
        store, orch, app = runtime.build(cfg)
        clock = FakeClock(time.time())
        app.oauth.clock = clock
        app.oauth.windows.clock = clock
        srv = make_server(app, "127.0.0.1", port, url_secret_path=url_secret_path)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        started.append(srv)
        return {"url": issuer, "resource": issuer + "/mcp", "app": app, "oauth": app.oauth, "cfg": cfg, "data": data, "pin": pin, "clock": clock,
                "tokens": tokens, "store": store}

    yield make
    for s in started:
        s.shutdown()
        s.server_close()


@pytest.fixture
def oauth_srv(make_oauth):
    return make_oauth()
