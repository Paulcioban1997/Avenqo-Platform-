"""OAuth 2.1 authorization server + resource-server token checks for the PMC MCP endpoint (stdlib only).

Design (see docs/CHATGPT_CONNECTION.md for the French operator guide):

* Public clients only (``token_endpoint_auth_method = none``) protected by PKCE ``S256``. ``plain`` is refused.
* Dynamic client registration (RFC 7591) is open but every redirect URI must fully match an allow-list pattern
  (default: the ChatGPT callback URLs). Authorization requests must use a registered redirect URI byte for byte.
* NOTHING is ever auto-approved: an authorization code is only created by :meth:`OAuthServer.consent`, which verifies the
  owner PIN (typed in the browser, not through the chat) on a page served by this server.
* Tokens are opaque random strings. Only SHA-256 digests are stored (access, refresh, code, pending request id).
* Access tokens are short-lived and bound to one audience (RFC 8707 ``resource``). Refresh tokens rotate; reuse of a rotated
  refresh token or replay of an authorization code revokes the whole grant. Revocation takes effect on the next request
  because every request reads the database.
* Every register / consent / grant / refresh / revoke / replay is written to the hash-chained audit log, without secrets.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .audit import AuditLog
from .owner_pin import OwnerPin
from .util import Clock, now

SCOPES = ("read", "write", "approve", "orchestrate")
ACCESS_PREFIX = "pmca_"
REFRESH_PREFIX = "pmcr_"
CODE_PREFIX = "pmcc_"
AUTH_MODES = frozenset({"bearer" + "_or_oauth", "oauth" + "_only"})

DEFAULT_REDIRECT_PATTERNS = (
    r"https://chatgpt\.com/connector/oauth/[A-Za-z0-9_\-]{1,128}",
    r"https://chatgpt\.com/connector_platform_oauth_redirect",
)
DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "issuer": "",
    "resource": "",
    "access_token_ttl_s": 900,
    "refresh_token_ttl_s": 30 * 86400,
    "grant_ttl_s": 90 * 86400,
    "code_ttl_s": 120,
    "pending_ttl_s": 600,
    "allowed_scopes": ["read", "write"],
    "default_scopes": ["read"],
    "redirect_uri_patterns": list(DEFAULT_REDIRECT_PATTERNS),
    "max_clients": 200,
    "max_pending": 20,
    "consent_pin_attempts": 3,
}
SCOPE_HELP = {
    "read": "lire l'état des missions, les diffs, les résultats QA",
    "write": "créer, relancer, suspendre ou annuler des missions",
    "approve": "AUTORISER publication et déploiement Sandbox (le PIN et le défi restent exigés à chaque appel)",
    "orchestrate": "déclencher l'orchestrateur",
}
_VERIFIER = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")  # RFC 7636 section 4.1 (unreserved characters)
_CHALLENGE = re.compile(r"^[A-Za-z0-9_\-]{43}$")
_CLIENT_NAME_BAD = re.compile(r"[\x00-\x1f\x7f<>]")


class OAuthError(Exception):
    """An RFC 6749 / 7591 / 7009 error returned to the client as JSON."""

    def __init__(self, error: str, description: str = "", status: int = 400, retry_after: int | None = None) -> None:
        super().__init__(f"{error}: {description}")
        self.error, self.description, self.status, self.retry_after = error, description, status, retry_after


class AuthorizeError(Exception):
    """Authorization-request error. ``redirect_uri`` is set only when it is safe to send the user agent back to the client."""

    def __init__(self, error: str, description: str, redirect_uri: str | None = None, state: str | None = None) -> None:
        super().__init__(f"{error}: {description}")
        self.error, self.description, self.redirect_uri, self.state = error, description, redirect_uri, state


class TokenRejected(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ---- configuration ---------------------------------------------------------------------------------------------------
def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    over = (cfg.get("mcp") or {}).get("oauth") or {}
    return {**DEFAULT_SETTINGS, **over}


def auth_mode(cfg: dict[str, Any]) -> str:
    return str((cfg.get("mcp") or {}).get("auth_mode", "bearer_or_oauth"))


def enabled(cfg: dict[str, Any]) -> bool:
    return bool(settings(cfg).get("enabled"))


def _is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def normalize_issuer(issuer: str) -> str:
    u = urlsplit(issuer.strip())
    host = (u.hostname or "").lower()
    if u.scheme not in ("https", "http") or not host or u.query or u.fragment or u.path not in ("", "/") or u.username or u.password:
        raise ValueError("issuer must be a bare origin such as https://pmc.example.com (no path, query or credentials)")
    if u.scheme == "http" and not _is_loopback_host(host):
        raise ValueError("issuer must use https (plain http is only accepted for a loopback host)")
    port = u.port
    default = 443 if u.scheme == "https" else 80
    netloc = f"[{host}]" if ":" in host else host
    if port and port != default:
        netloc += f":{port}"
    return f"{u.scheme}://{netloc}"


def normalize_resource(url: str) -> str:
    u = urlsplit(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme not in ("https", "http") or not host or u.query or u.fragment:
        raise ValueError("bad resource")
    default = 443 if u.scheme == "https" else 80
    netloc = f"[{host}]" if ":" in host else host
    if u.port and u.port != default:
        netloc += f":{u.port}"
    path = u.path.rstrip("/")
    return f"{u.scheme}://{netloc}{path}"


def validate_config(cfg: dict[str, Any]) -> None:
    """Raise ValueError for an unsafe or inconsistent ``mcp`` auth configuration."""
    mcp = cfg.get("mcp") or {}
    mode = auth_mode(cfg)
    if mode not in AUTH_MODES:
        raise ValueError(f"mcp.auth_mode must be one of {sorted(AUTH_MODES)}")
    profile = str(mcp.get("chatgpt_tool_profile", "full") or "full").strip().lower()
    # Keep the allowed set here so config validation works without importing mcp_server (circular).
    if profile not in ("full", "command_center", "plus_readonly"):
        raise ValueError("mcp.chatgpt_tool_profile must be one of ['command_center', 'full', 'plus_readonly']")
    s = settings(cfg)
    if mode == "oauth_only" and not s["enabled"]:
        raise ValueError("mcp.auth_mode=oauth_only needs mcp.oauth.enabled=true")
    for k in ("allowed_hosts",):
        v = mcp.get(k, [])
        if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
            raise ValueError(f"mcp.{k} must be a list of strings")
    if not s["enabled"]:
        return
    try:
        normalize_issuer(str(s["issuer"]))
    except ValueError as exc:
        raise ValueError(f"mcp.oauth.issuer: {exc}") from exc
    if s["resource"]:
        try:
            r = normalize_resource(str(s["resource"]))
        except ValueError as exc:
            raise ValueError("mcp.oauth.resource is not a valid URL") from exc
        if not r.startswith(normalize_issuer(str(s["issuer"]))):
            raise ValueError("mcp.oauth.resource must live under the issuer origin")
    bad = (set(s["allowed_scopes"]) | set(s["default_scopes"])) - set(SCOPES)
    if bad:
        raise ValueError(f"mcp.oauth: unknown scopes {sorted(bad)}")
    if not s["allowed_scopes"] or not set(s["default_scopes"]) <= set(s["allowed_scopes"]) or not s["default_scopes"]:
        raise ValueError("mcp.oauth.default_scopes must be a non-empty subset of allowed_scopes")
    for key, lo, hi in (("access_token_ttl_s", 60, 3600), ("refresh_token_ttl_s", 3600, 90 * 86400), ("code_ttl_s", 10, 600),
                        ("grant_ttl_s", 3600, 365 * 86400), ("pending_ttl_s", 30, 3600)):
        if not isinstance(s[key], int) or isinstance(s[key], bool) or not lo <= s[key] <= hi:
            raise ValueError(f"mcp.oauth.{key} must be an integer in [{lo}, {hi}]")
    for p in s["redirect_uri_patterns"]:
        try:
            rx = re.compile(p)
        except re.error as exc:
            raise ValueError(f"mcp.oauth.redirect_uri_patterns: invalid pattern {p!r}") from exc
        for probe in ("https://evil.example/cb", "http://evil.example/cb", "https://chatgpt.com.evil.example/cb", "javascript:alert(1)"):
            if rx.fullmatch(probe):
                raise ValueError(f"mcp.oauth.redirect_uri_patterns: pattern {p!r} is too broad (matches {probe})")


# ---- small helpers ---------------------------------------------------------------------------------------------------
def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()


def _scope_list(raw: str | None) -> list[str]:
    return [x for x in (raw or "").split() if x]


class _Windows:
    """Sliding-window counters, in memory (a restart resets them; the owner PIN lockout is persisted separately)."""

    def __init__(self, clock: Clock) -> None:
        self.clock, self._d, self._lock = clock, {}, threading.Lock()

    def hit(self, key: tuple[str, str], limit: int, per_s: int) -> int:
        """Record a hit. Returns 0 when allowed, otherwise seconds to wait (the hit is not recorded)."""
        t = self.clock()
        with self._lock:
            recent = [x for x in self._d.get(key, []) if t - x < per_s]
            if len(recent) >= limit:
                self._d[key] = recent
                return max(1, int(per_s - (t - recent[0])) + 1)
            recent.append(t)
            self._d[key] = recent
            if len(self._d) > 5000:
                for k in [k for k, v in self._d.items() if not v or t - v[-1] > 3600]:
                    self._d.pop(k, None)
        return 0


SCHEMA = """
CREATE TABLE IF NOT EXISTS clients(client_id TEXT PRIMARY KEY, client_name TEXT NOT NULL, redirect_uris TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pending(id_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL, scopes TEXT NOT NULL,
  state TEXT, code_challenge TEXT NOT NULL, audience TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS grants(grant_id TEXT PRIMARY KEY, client_id TEXT NOT NULL, scopes TEXT NOT NULL, audience TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, revoked_at REAL, revoked_reason TEXT);
CREATE TABLE IF NOT EXISTS codes(code_hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
  code_challenge TEXT NOT NULL, audience TEXT NOT NULL, scopes TEXT NOT NULL, expires_at REAL NOT NULL, used_at REAL);
CREATE TABLE IF NOT EXISTS tokens(token_hash TEXT PRIMARY KEY, kind TEXT NOT NULL, grant_id TEXT NOT NULL, audience TEXT NOT NULL,
  scopes TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL, revoked_at REAL);
CREATE INDEX IF NOT EXISTS tokens_grant ON tokens(grant_id);
"""


class OAuthServer:
    def __init__(self, cfg: dict[str, Any], data_dir: Path | str, audit: AuditLog, owner_pin: OwnerPin, clock: Clock = now) -> None:
        self.cfg, self.audit, self.owner_pin, self.clock = cfg, audit, owner_pin, clock
        self.s = settings(cfg)
        self.enabled = bool(self.s["enabled"])
        self.issuer = normalize_issuer(str(self.s["issuer"])) if self.s["issuer"] else ""
        self.resource = normalize_resource(str(self.s["resource"])) if self.s["resource"] else (self.issuer + "/mcp" if self.issuer else "")
        self.accepted_resources = {r for r in (self.resource, self.issuer) if r}
        self.allowed_scopes = [x for x in SCOPES if x in self.s["allowed_scopes"]]
        self.default_scopes = [x for x in SCOPES if x in self.s["default_scopes"]]
        # Sensitive scopes are never volunteered in the challenge: a client has to ask for them explicitly and the owner has to tick them.
        self.challenge_scopes = [x for x in self.allowed_scopes if x in ("read", "write")] or list(self.default_scopes)
        self.patterns = [re.compile(p) for p in self.s["redirect_uri_patterns"]]
        self.windows = _Windows(clock)
        self._lock = threading.RLock()
        self.db_path = Path(data_dir) / "oauth.sqlite3"
        self._conn_obj: sqlite3.Connection | None = None
        if self.enabled:
            self._conn()

    @property
    def _db(self) -> sqlite3.Connection:
        return self._conn()

    def _conn(self) -> sqlite3.Connection:
        """The SQLite file is only created when OAuth is enabled or the owner CLI manages grants."""
        with self._lock:
            if self._conn_obj is None:
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
                db = sqlite3.connect(str(self.db_path), timeout=15, check_same_thread=False, isolation_level=None)
                db.row_factory = sqlite3.Row
                try:
                    db.execute("PRAGMA journal_mode=WAL")
                except sqlite3.DatabaseError:
                    pass
                db.executescript(SCHEMA)
                self._conn_obj = db
            return self._conn_obj

    # ---- plumbing --------------------------------------------------------------------------------------------------
    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            else:
                self._db.execute("COMMIT")

    def _limit(self, key: tuple[str, str], limit: int, per_s: int) -> None:
        wait = self.windows.hit(key, limit, per_s)
        if wait:
            raise OAuthError("temporarily_unavailable", "too many requests; retry later", 429, retry_after=wait)

    def _rec(self, action: str, outcome: str, **detail: Any) -> None:
        self.audit.record("oauth", action, outcome, {k: v for k, v in detail.items() if v is not None})

    def _purge(self, db: sqlite3.Connection) -> None:
        t = self.clock()
        db.execute("DELETE FROM pending WHERE expires_at < ?", (t,))
        db.execute("DELETE FROM codes WHERE expires_at < ? AND used_at IS NULL", (t - 3600,))
        db.execute("DELETE FROM codes WHERE used_at IS NOT NULL AND used_at < ?", (t - 86400,))
        db.execute("DELETE FROM tokens WHERE expires_at < ?", (t - 86400,))

    def canonical_resource(self, requested: str | None) -> str:
        """Return the audience to bind. Absent -> our canonical resource (lenient); anything else must be ours (RFC 8707)."""
        if not requested:
            return self.resource
        try:
            r = normalize_resource(requested)
        except ValueError:
            raise OAuthError("invalid_target", "resource is not a valid URI") from None
        if r not in self.accepted_resources:
            raise OAuthError("invalid_target", "resource does not identify this MCP server")
        return self.resource

    # ---- metadata (RFC 9728, RFC 8414) -----------------------------------------------------------------------------
    def protected_resource_metadata(self) -> dict[str, Any]:
        return {"resource": self.resource, "authorization_servers": [self.issuer], "scopes_supported": self.allowed_scopes,
                "bearer_methods_supported": ["header"], "resource_name": "PMC AI Engineering (AVENQO Sandbox)"}

    def authorization_server_metadata(self) -> dict[str, Any]:
        return {"issuer": self.issuer, "authorization_endpoint": f"{self.issuer}/oauth/authorize", "token_endpoint": f"{self.issuer}/oauth/token",
                "registration_endpoint": f"{self.issuer}/oauth/register", "revocation_endpoint": f"{self.issuer}/oauth/revoke",
                "response_types_supported": ["code"], "response_modes_supported": ["query"],
                "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"], "revocation_endpoint_auth_methods_supported": ["none"],
                "scopes_supported": self.allowed_scopes, "authorization_response_iss_parameter_supported": True,
                "client_id_metadata_document_supported": False}

    def www_authenticate(self, error: str | None = None) -> str:
        parts = ['Bearer realm="pmc-ai"', f'resource_metadata="{self.issuer}/.well-known/oauth-protected-resource"',
                 f'scope="{" ".join(self.challenge_scopes)}"']
        if error:
            parts.append(f'error="{error}"')
        return ", ".join(parts)

    # ---- dynamic client registration (RFC 7591) --------------------------------------------------------------------
    def redirect_allowed(self, uri: str) -> bool:
        if len(uri) > 512 or any(c in uri for c in " \t\r\n\\") or "#" in uri:
            return False
        u = urlsplit(uri)
        if u.username or u.password:
            return False
        return any(p.fullmatch(uri) for p in self.patterns)

    def register_client(self, body: Any, ip: str) -> dict[str, Any]:
        self._limit(("register", ip), 10, 3600)
        self._limit(("register", "*"), 40, 3600)
        if not isinstance(body, dict):
            raise OAuthError("invalid_client_metadata", "body must be a JSON object")
        uris = body.get("redirect_uris")
        if not isinstance(uris, list) or not 1 <= len(uris) <= 5 or not all(isinstance(x, str) for x in uris):
            raise OAuthError("invalid_redirect_uri", "redirect_uris must list 1 to 5 URIs")
        for u in uris:
            if not self.redirect_allowed(u):
                self._rec("register", "refused", reason="redirect_uri_not_allowed", host=(urlsplit(u).hostname or "")[:80])
                raise OAuthError("invalid_redirect_uri", "redirect URI is not on this server's allow-list")
        method = body.get("token_endpoint_auth_method") or "none"
        if method not in ("none", "client_secret_post", "client_secret_basic", "private_key_jwt"):
            raise OAuthError("invalid_client_metadata", "unknown token_endpoint_auth_method")
        # RFC 7591 section 3.2.1: the server may replace a requested value; the response states what was registered.
        # Every client is a public client protected by PKCE S256, whatever it asked for.
        grants = body.get("grant_types", ["authorization_code"])
        if not isinstance(grants, list) or not grants or not set(grants) <= {"authorization_code", "refresh_token"}:
            raise OAuthError("invalid_client_metadata", "grant_types must be a subset of authorization_code, refresh_token")
        rtypes = body.get("response_types", ["code"])
        if rtypes != ["code"]:
            raise OAuthError("invalid_client_metadata", "response_types must be ['code']")
        name = body.get("client_name", "MCP client")
        if not isinstance(name, str):
            raise OAuthError("invalid_client_metadata", "client_name must be a string")
        name = _CLIENT_NAME_BAD.sub("", name).strip()[:80] or "MCP client"
        scope = body.get("scope")
        if scope is not None:
            if not isinstance(scope, str) or not set(_scope_list(scope)) <= set(self.allowed_scopes):
                raise OAuthError("invalid_client_metadata", "scope contains values this server does not offer")
        cid = "pmc-c-" + secrets.token_urlsafe(18)
        with self._tx() as db:
            if db.execute("SELECT COUNT(*) FROM clients").fetchone()[0] >= int(self.s["max_clients"]):
                raise OAuthError("temporarily_unavailable", "client registry is full; the owner must revoke old clients", 503)
            db.execute("INSERT INTO clients VALUES(?,?,?,?)", (cid, name, json.dumps(list(dict.fromkeys(uris))), self.clock()))
        self._rec("register", "ok", client_id=cid, client_name=name, redirect_uris=list(dict.fromkeys(uris)))
        return {"client_id": cid, "client_id_issued_at": int(self.clock()), "client_name": name, "redirect_uris": list(dict.fromkeys(uris)),
                "grant_types": grants, "response_types": ["code"], "token_endpoint_auth_method": "none",
                "scope": " ".join(_scope_list(scope) or self.default_scopes)}

    def _client(self, cid: str | None) -> sqlite3.Row | None:
        if not cid or len(cid) > 80:
            return None
        with self._lock:
            return self._db.execute("SELECT * FROM clients WHERE client_id=?", (cid,)).fetchone()

    # ---- authorization endpoint ------------------------------------------------------------------------------------
    def begin_authorization(self, q: dict[str, str], ip: str) -> dict[str, Any]:
        """Validate an authorization request and park it until the owner decides. Never issues a code."""
        try:
            self._limit(("authorize", ip), 30, 600)
        except OAuthError as exc:
            raise AuthorizeError("temporarily_unavailable", "too many requests") from exc
        client = self._client(q.get("client_id"))
        if client is None:
            raise AuthorizeError("invalid_client", "unknown client_id")
        registered = json.loads(client["redirect_uris"])
        redirect = q.get("redirect_uri")
        if redirect is None and len(registered) == 1:
            redirect = registered[0]
        if redirect not in registered:
            raise AuthorizeError("invalid_request", "redirect_uri does not exactly match a registered URI")
        state = q.get("state")
        if state is not None and len(state) > 512:
            raise AuthorizeError("invalid_request", "state too long", redirect, None)

        def fail(error: str, desc: str) -> AuthorizeError:
            return AuthorizeError(error, desc, redirect, state)

        if q.get("response_type") != "code":
            raise fail("unsupported_response_type", "only response_type=code is supported")
        challenge = q.get("code_challenge")
        if not challenge:
            raise fail("invalid_request", "PKCE is required: code_challenge is missing")
        if q.get("code_challenge_method") != "S256":
            raise fail("invalid_request", "code_challenge_method must be S256 (plain is not accepted)")
        if not _CHALLENGE.match(challenge):
            raise fail("invalid_request", "code_challenge is not a valid S256 challenge")
        try:
            audience = self.canonical_resource(q.get("resource"))
        except OAuthError as exc:
            raise fail(exc.error, exc.description) from exc
        scopes = _scope_list(q.get("scope")) or list(self.default_scopes)
        if len(scopes) > 8 or not set(scopes) <= set(self.allowed_scopes):
            raise fail("invalid_scope", f"scope must be a subset of: {' '.join(self.allowed_scopes)}")
        scopes = [x for x in SCOPES if x in scopes]
        rid = secrets.token_urlsafe(32)
        t = self.clock()
        with self._tx() as db:
            self._purge(db)
            if db.execute("SELECT COUNT(*) FROM pending").fetchone()[0] >= int(self.s["max_pending"]):
                raise fail("temporarily_unavailable", "too many pending authorizations; try again in a few minutes")
            db.execute("INSERT INTO pending VALUES(?,?,?,?,?,?,?,?,?,0)", (_h(rid), client["client_id"], redirect, " ".join(scopes), state,
                                                                          challenge, audience, t, t + int(self.s["pending_ttl_s"])))
        self._rec("authorize", "pending", client_id=client["client_id"], scopes=scopes)
        return {"request_id": rid, "client_name": client["client_name"], "redirect_uri": redirect, "scopes": scopes,
                "pin_configured": self.owner_pin.configured()}

    def _redirect(self, redirect_uri: str, **params: str | None) -> str:
        u = urlsplit(redirect_uri)
        q = parse_qsl(u.query, keep_blank_values=True) + [(k, v) for k, v in params.items() if v is not None]
        q.append(("iss", self.issuer))
        return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), ""))

    def pending_view(self, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT p.*, c.client_name FROM pending p JOIN clients c USING(client_id) WHERE id_hash=? AND expires_at>=?",
                                   (_h(request_id), self.clock())).fetchone()
        if row is None:
            return None
        return {"request_id": request_id, "client_name": row["client_name"], "redirect_uri": row["redirect_uri"],
                "scopes": _scope_list(row["scopes"]), "pin_configured": self.owner_pin.configured()}

    def consent(self, request_id: str, decision: str, pin: str, chosen_scopes: list[str], ip: str) -> dict[str, Any]:
        """The ONLY place an authorization code is created. Returns {"redirect": url} or {"retry": message} (re-show the form)."""
        self._limit(("consent", ip), 12, 600)
        self._limit(("consent", "*"), 30, 600)
        rid_hash = _h(request_id or "")
        with self._tx() as db:
            self._purge(db)
            row = db.execute("SELECT * FROM pending WHERE id_hash=?", (rid_hash,)).fetchone()
            if row is None:
                raise OAuthError("invalid_request", "this authorization request has expired or is unknown", 400)
            if decision != "approve":
                db.execute("DELETE FROM pending WHERE id_hash=?", (rid_hash,))
                self._rec("authorize", "denied", client_id=row["client_id"])
                return {"redirect": self._redirect(row["redirect_uri"], error="access_denied", state=row["state"],
                                                   error_description="the owner denied the request")}
            if not self.owner_pin.configured():
                return {"retry": "Aucun PIN propriétaire n'est configuré sur l'hôte : exécutez `pmc-ai set-owner-pin`, puis recommencez."}
            if not pin or not self.owner_pin.verify(pin):
                attempts = row["attempts"] + 1
                if attempts >= int(self.s["consent_pin_attempts"]):
                    db.execute("DELETE FROM pending WHERE id_hash=?", (rid_hash,))
                    self._rec("authorize", "pin_failed_request_cancelled", client_id=row["client_id"])
                    return {"redirect": self._redirect(row["redirect_uri"], error="access_denied", state=row["state"],
                                                       error_description="owner verification failed")}
                db.execute("UPDATE pending SET attempts=? WHERE id_hash=?", (attempts, rid_hash))
                self._rec("authorize", "pin_rejected", client_id=row["client_id"], attempts=attempts)
                return {"retry": "PIN refusé (ou verrouillé temporairement)."}
            requested = _scope_list(row["scopes"])
            granted = [x for x in requested if x in chosen_scopes and x in self.allowed_scopes]
            if not granted:
                return {"retry": "Cochez au moins une portée à accorder, ou refusez la demande."}
            t = self.clock()
            grant_id = "g-" + secrets.token_hex(8)
            code = CODE_PREFIX + secrets.token_urlsafe(32)
            db.execute("DELETE FROM pending WHERE id_hash=?", (rid_hash,))
            db.execute("INSERT INTO grants VALUES(?,?,?,?,?,?,NULL,NULL)", (grant_id, row["client_id"], " ".join(granted), row["audience"],
                                                                            t, t + int(self.s["grant_ttl_s"])))
            db.execute("INSERT INTO codes VALUES(?,?,?,?,?,?,?,?,NULL)", (_h(code), grant_id, row["client_id"], row["redirect_uri"],
                                                                         row["code_challenge"], row["audience"], " ".join(granted),
                                                                         t + int(self.s["code_ttl_s"])))
            self._rec("grant", "approved", grant_id=grant_id, client_id=row["client_id"], scopes=granted, downscoped=granted != requested)
            return {"redirect": self._redirect(row["redirect_uri"], code=code, state=row["state"])}

    # ---- token endpoint --------------------------------------------------------------------------------------------
    def token(self, p: dict[str, str], ip: str) -> dict[str, Any]:
        self._limit(("token", ip), 60, 60)
        client = self._client(p.get("client_id"))
        if client is None:
            raise OAuthError("invalid_client", "unknown client_id", 401)
        gt = p.get("grant_type")
        if gt == "authorization_code":
            return self._exchange_code(p, client)
        if gt == "refresh_token":
            return self._refresh(p, client)
        raise OAuthError("unsupported_grant_type", "grant_type must be authorization_code or refresh_token")

    def _issue(self, db: sqlite3.Connection, grant: sqlite3.Row, scopes: list[str]) -> dict[str, Any]:
        t = self.clock()
        access = ACCESS_PREFIX + secrets.token_urlsafe(32)
        refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
        a_exp = min(t + int(self.s["access_token_ttl_s"]), grant["expires_at"])
        r_exp = min(t + int(self.s["refresh_token_ttl_s"]), grant["expires_at"])
        sc = " ".join(scopes)
        db.execute("INSERT INTO tokens VALUES(?,?,?,?,?,?,?,NULL,NULL)", (_h(access), "access", grant["grant_id"], grant["audience"], sc, t, a_exp))
        db.execute("INSERT INTO tokens VALUES(?,?,?,?,?,?,?,NULL,NULL)", (_h(refresh), "refresh", grant["grant_id"], grant["audience"], sc, t, r_exp))
        return {"access_token": access, "token_type": "Bearer", "expires_in": int(a_exp - t), "refresh_token": refresh, "scope": sc}

    def _revoke_grant_tx(self, db: sqlite3.Connection, grant_id: str, reason: str) -> None:
        t = self.clock()
        db.execute("UPDATE grants SET revoked_at=?, revoked_reason=? WHERE grant_id=? AND revoked_at IS NULL", (t, reason, grant_id))
        db.execute("UPDATE tokens SET revoked_at=? WHERE grant_id=? AND revoked_at IS NULL", (t, grant_id))

    def _exchange_code(self, p: dict[str, str], client: sqlite3.Row) -> dict[str, Any]:
        code, verifier, redirect = p.get("code"), p.get("code_verifier"), p.get("redirect_uri")
        if not code or not verifier or not redirect:
            raise OAuthError("invalid_request", "code, code_verifier and redirect_uri are required")
        if not _VERIFIER.match(verifier):
            raise OAuthError("invalid_grant", "code_verifier is not a valid PKCE verifier")
        with self._tx() as db:
            res = self._exchange_code_tx(db, client, code, verifier, redirect, p)
        if isinstance(res, OAuthError):
            raise res
        return res

    def _exchange_code_tx(self, db: sqlite3.Connection, client: sqlite3.Row, code: str, verifier: str, redirect: str,
                          p: dict[str, str]) -> dict[str, Any] | OAuthError:
        row = db.execute("SELECT * FROM codes WHERE code_hash=?", (_h(code),)).fetchone()
        if row is None or row["client_id"] != client["client_id"]:
            self._rec("token", "invalid_code", client_id=client["client_id"])
            return OAuthError("invalid_grant", "authorization code is invalid")
        if row["used_at"] is not None:
            self._revoke_grant_tx(db, row["grant_id"], "code_replay")
            self._rec("token", "code_replay_grant_revoked", grant_id=row["grant_id"], client_id=client["client_id"])
            return OAuthError("invalid_grant", "authorization code was already used")
        if row["expires_at"] < self.clock():
            self._rec("token", "code_expired", grant_id=row["grant_id"])
            return OAuthError("invalid_grant", "authorization code expired")
        if redirect != row["redirect_uri"]:
            self._rec("token", "redirect_mismatch", grant_id=row["grant_id"])
            return OAuthError("invalid_grant", "redirect_uri does not match the authorization request")
        if not hmac.compare_digest(s256(verifier), row["code_challenge"]):
            db.execute("UPDATE codes SET used_at=? WHERE code_hash=?", (self.clock(), row["code_hash"]))
            self._revoke_grant_tx(db, row["grant_id"], "pkce_failed")
            self._rec("token", "pkce_failed_grant_revoked", grant_id=row["grant_id"], client_id=client["client_id"])
            return OAuthError("invalid_grant", "PKCE verification failed")
        if p.get("resource"):
            if self.canonical_resource(p["resource"]) != row["audience"]:
                return OAuthError("invalid_target", "resource differs from the authorization request")
        grant = db.execute("SELECT * FROM grants WHERE grant_id=?", (row["grant_id"],)).fetchone()
        if grant is None or grant["revoked_at"] is not None:
            return OAuthError("invalid_grant", "grant revoked")
        db.execute("UPDATE codes SET used_at=? WHERE code_hash=?", (self.clock(), row["code_hash"]))
        out = self._issue(db, grant, _scope_list(row["scopes"]))
        self._rec("token", "issued", grant_id=grant["grant_id"], client_id=client["client_id"], scopes=_scope_list(row["scopes"]),
                  expires_in=out["expires_in"])
        return out

    def _refresh(self, p: dict[str, str], client: sqlite3.Row) -> dict[str, Any]:
        rt = p.get("refresh_token")
        if not rt:
            raise OAuthError("invalid_request", "refresh_token is required")
        with self._tx() as db:
            res = self._refresh_tx(db, client, rt, p)
        if isinstance(res, OAuthError):
            raise res
        return res

    def _refresh_tx(self, db: sqlite3.Connection, client: sqlite3.Row, rt: str, p: dict[str, str]) -> dict[str, Any] | OAuthError:
        row = db.execute("SELECT t.*, g.client_id AS client_id, g.revoked_at AS g_revoked, g.expires_at AS g_exp "
                         "FROM tokens t JOIN grants g USING(grant_id) WHERE t.token_hash=? AND t.kind='refresh'", (_h(rt),)).fetchone()
        if row is None or row["client_id"] != client["client_id"]:
            self._rec("token", "refresh_unknown", client_id=client["client_id"])
            return OAuthError("invalid_grant", "refresh token is invalid")
        if row["used_at"] is not None:
            self._revoke_grant_tx(db, row["grant_id"], "refresh_reuse")
            self._rec("token", "refresh_reuse_grant_revoked", grant_id=row["grant_id"], client_id=client["client_id"])
            return OAuthError("invalid_grant", "refresh token was already used; the grant has been revoked")
        if row["revoked_at"] is not None or row["g_revoked"] is not None:
            return OAuthError("invalid_grant", "grant revoked")
        if row["expires_at"] < self.clock() or row["g_exp"] < self.clock():
            self._rec("token", "refresh_expired", grant_id=row["grant_id"])
            return OAuthError("invalid_grant", "refresh token expired")
        if p.get("resource") and self.canonical_resource(p["resource"]) != row["audience"]:
            return OAuthError("invalid_target", "resource differs from the grant")
        granted = _scope_list(row["scopes"])
        asked = _scope_list(p.get("scope")) or granted
        if not set(asked) <= set(granted):
            self._rec("token", "scope_escalation_refused", grant_id=row["grant_id"], asked=asked)
            return OAuthError("invalid_scope", "a refresh cannot widen the granted scopes")
        db.execute("UPDATE tokens SET used_at=? WHERE token_hash=?", (self.clock(), row["token_hash"]))
        grant = db.execute("SELECT * FROM grants WHERE grant_id=?", (row["grant_id"],)).fetchone()
        out = self._issue(db, grant, [x for x in SCOPES if x in asked])
        self._rec("token", "refreshed", grant_id=row["grant_id"], client_id=client["client_id"], scopes=asked)
        return out

    # ---- revocation (RFC 7009) -------------------------------------------------------------------------------------
    def revoke(self, p: dict[str, str], ip: str) -> None:
        self._limit(("revoke", ip), 30, 60)
        client = self._client(p.get("client_id"))
        if client is None:
            raise OAuthError("invalid_client", "unknown client_id", 401)
        tok = p.get("token")
        if not tok:
            raise OAuthError("invalid_request", "token is required")
        with self._tx() as db:
            row = db.execute("SELECT t.grant_id, g.client_id FROM tokens t JOIN grants g USING(grant_id) WHERE t.token_hash=?", (_h(tok),)).fetchone()
            if row is not None and row["client_id"] == client["client_id"]:
                self._revoke_grant_tx(db, row["grant_id"], "client_revoked")
                self._rec("revoke", "ok", grant_id=row["grant_id"], client_id=client["client_id"], by="client")

    def revoke_grant(self, grant_id: str, reason: str = "owner_revoked") -> bool:
        with self._tx() as db:
            row = db.execute("SELECT revoked_at FROM grants WHERE grant_id=?", (grant_id,)).fetchone()
            if row is None:
                return False
            self._revoke_grant_tx(db, grant_id, reason)
        self._rec("revoke", "ok", grant_id=grant_id, by="owner", reason=reason)
        return True

    def revoke_all(self, reason: str = "owner_revoked_all") -> int:
        with self._tx() as db:
            ids = [r["grant_id"] for r in db.execute("SELECT grant_id FROM grants WHERE revoked_at IS NULL")]
            for g in ids:
                self._revoke_grant_tx(db, g, reason)
        self._rec("revoke", "ok", count=len(ids), by="owner", reason=reason)
        return len(ids)

    def list_grants(self) -> list[dict[str, Any]]:
        if not self.enabled and not self.db_path.exists():
            return []
        with self._lock:
            rows = self._db.execute("SELECT g.*, c.client_name FROM grants g LEFT JOIN clients c USING(client_id) ORDER BY g.created_at DESC").fetchall()
        t = self.clock()
        return [{"grant_id": r["grant_id"], "client_id": r["client_id"], "client_name": r["client_name"], "scopes": _scope_list(r["scopes"]),
                 "audience": r["audience"], "created_at": r["created_at"], "expires_at": r["expires_at"],
                 "status": "revoked" if r["revoked_at"] is not None else ("expired" if r["expires_at"] < t else "active"),
                 "revoked_reason": r["revoked_reason"]} for r in rows]

    def active_grant_count(self) -> int:
        return sum(1 for g in self.list_grants() if g["status"] == "active")

    # ---- resource-server side --------------------------------------------------------------------------------------
    def verify_access(self, token: str) -> dict[str, Any]:
        """Validate a presented access token on every request. Raises TokenRejected(reason) with a short internal reason."""
        if not self.enabled:
            raise TokenRejected("oauth_disabled")
        with self._lock:
            row = self._db.execute(
                "SELECT t.kind, t.expires_at, t.revoked_at, t.audience, t.scopes, t.grant_id, g.revoked_at AS g_revoked, g.expires_at AS g_exp, "
                "g.client_id AS client_id, g.scopes AS g_scopes FROM tokens t JOIN grants g USING(grant_id) WHERE t.token_hash=?",
                (_h(token),)).fetchone()
        if row is None or row["kind"] != "access":
            raise TokenRejected("unknown")
        t = self.clock()
        if row["revoked_at"] is not None or row["g_revoked"] is not None:
            raise TokenRejected("revoked")
        if row["expires_at"] < t or row["g_exp"] < t:
            raise TokenRejected("expired")
        if row["audience"] != self.resource:
            raise TokenRejected("wrong_audience")
        scopes = [x for x in SCOPES if x in _scope_list(row["scopes"]) and x in self.allowed_scopes and x in _scope_list(row["g_scopes"])]
        if not scopes:
            raise TokenRejected("no_scope")
        return {"name": f"oauth:{row['grant_id']}", "scopes": scopes, "via": "oauth", "grant_id": row["grant_id"], "client_id": row["client_id"]}
