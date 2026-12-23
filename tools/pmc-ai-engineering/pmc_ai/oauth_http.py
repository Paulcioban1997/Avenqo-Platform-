"""HTTP routes of the OAuth 2.1 authorization server (see oauth.py). Fixed route table; unknown paths are never served here."""
from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from .oauth import SCOPE_HELP, AuthorizeError, OAuthError

MAX_FORM = 16 * 1024
WELL_KNOWN_RESOURCE = ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp")
WELL_KNOWN_AS = ("/.well-known/oauth-authorization-server",)


def routes() -> list[tuple[str, str]]:
    """Every (method, path) pair this module can answer. Used by tests to prove the surface is a fixed allow-list."""
    return ([("GET", p) for p in WELL_KNOWN_RESOURCE + WELL_KNOWN_AS] + [("GET", "/oauth/authorize"), ("POST", "/oauth/authorize"),
            ("POST", "/oauth/token"), ("POST", "/oauth/register"), ("POST", "/oauth/revoke")])


def _form_pairs(raw: str) -> list[tuple[str, str]]:
    return parse_qsl(raw, keep_blank_values=True, max_num_fields=40, strict_parsing=False)


def _single(pairs: list[tuple[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in pairs:
        if k in out:
            raise OAuthError("invalid_request", f"parameter {k[:40]!r} must not be repeated")
        out[k] = v
    return out


def _read_body(h: Any) -> bytes:
    try:
        n = int(h.headers.get("Content-Length", "0"))
    except ValueError:
        raise OAuthError("invalid_request", "bad Content-Length") from None
    if n < 0 or n > MAX_FORM:
        raise OAuthError("invalid_request", "body too large", 413)
    raw = h.rfile.read(n) if n else b""
    # Tell mcp_server._drain_body the POST body is already consumed (avoids hanging re-reads on Windows).
    h._body_consumed = True
    return raw


def _origin_of(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}"


def _html(h: Any, status: int, body: str, form_action: str = "") -> None:
    if status >= 400 and hasattr(h, "_drain_body"):
        # Same Windows rule as mcp_server._send: unread POST bodies → WinError 10054.
        h._drain_body()
    raw = body.encode()
    h.send_response(status)
    h.send_header("Content-Type", "text/html; charset=utf-8")
    h.send_header("Content-Length", str(len(raw)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("X-Frame-Options", "DENY")
    h.send_header("Content-Security-Policy", f"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; "
                                             f"form-action 'self' {form_action}".strip())
    if status >= 400:
        h.send_header("Connection", "close")
        h.close_connection = True
    h.end_headers()
    try:
        h.wfile.write(raw)
    except (ConnectionError, BrokenPipeError, TimeoutError, OSError):
        h.close_connection = True


def _redirect(h: Any, location: str) -> None:
    h.send_response(302)
    h.send_header("Location", location)
    h.send_header("Content-Length", "0")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Referrer-Policy", "no-referrer")
    h.end_headers()


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PMC AI Engineering - autorisation</title><style>body{{font-family:system-ui,sans-serif;max-width:34rem;margin:2rem auto;padding:0 1rem;color:#111}}
.box{{border:1px solid #bbb;border-radius:8px;padding:1rem;margin:1rem 0}}.warn{{color:#8a1c1c;font-weight:600}}
button{{font-size:1rem;padding:.5rem 1rem;margin-right:.5rem}}input[type=password]{{font-size:1rem;width:100%;padding:.4rem;box-sizing:border-box}}</style></head>
<body>{body}</body></html>"""


def _error_page(h: Any, status: int, message: str) -> None:
    _html(h, status, PAGE.format(body=f"<h1>Demande refusée</h1><p>{html.escape(message)}</p><p>Vous pouvez fermer cet onglet.</p>"))


def _consent_page(h: Any, view: dict[str, Any], issuer: str, message: str = "") -> None:
    boxes = []
    for sc in view["scopes"]:
        warn = ' <span class="warn">(sensible)</span>' if sc in ("approve", "orchestrate") else ""
        boxes.append(f'<label><input type="checkbox" name="scope" value="{html.escape(sc)}" {"checked" if sc not in ("approve", "orchestrate") else ""}> '
                     f"<b>{html.escape(sc)}</b>{warn} : {html.escape(SCOPE_HELP.get(sc, ''))}</label><br>")
    host = urlsplit(view["redirect_uri"]).netloc
    err = f'<p class="warn">{html.escape(message)}</p>' if message else ""
    pin_note = "" if view["pin_configured"] else '<p class="warn">Aucun PIN propriétaire configuré : exécutez <code>pmc-ai set-owner-pin</code> sur l\'hôte.</p>'
    body = (f"<h1>Autoriser un client MCP ?</h1><p>Serveur : <code>{html.escape(issuer)}</code> (AVENQO Sandbox uniquement)</p>{err}"
            f'<div class="box"><p>Client : <b>{html.escape(view["client_name"])}</b></p><p>Retour vers : <code>{html.escape(host)}</code></p>'
            f"<p>Portées demandées (décochez pour restreindre) :</p>{''.join(boxes)}</div>{pin_note}"
            '<form method="post" action="/oauth/authorize" autocomplete="off">'
            f'<input type="hidden" name="request_id" value="{html.escape(view["request_id"])}">'
            + "".join(f'<input type="hidden" name="scope_offered" value="{html.escape(sc)}">' for sc in view["scopes"]) +
            '<p><label>PIN propriétaire (saisi ici, jamais dans le chat)<br><input type="password" name="pin" autocomplete="off" required></label></p>'
            '<button type="submit" name="decision" value="approve">Autoriser</button>'
            '<button type="submit" name="decision" value="deny">Refuser</button></form>'
            "<p><small>Si vous n'avez pas lancé cette connexion vous-même, cliquez sur Refuser.</small></p>")
    _html(h, 200, PAGE.format(body=body), _origin_of(view["redirect_uri"]))


def _oauth_error(h: Any, exc: OAuthError) -> None:
    extra = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    h._send(exc.status, {"error": exc.error, "error_description": exc.description}, extra)


def handle(h: Any, method: str) -> bool:
    """Serve an OAuth route. Returns False when the path is not an OAuth route (caller continues with its own routing)."""
    app = h.app
    oa = app.oauth
    path, _, query = h.path.partition("?")
    known = {p for m, p in routes() if m == method}
    if path not in known or oa is None or not oa.enabled:
        return False
    ip = app.client_ip(h)
    try:
        if method == "GET" and path in WELL_KNOWN_RESOURCE:
            h._send(200, oa.protected_resource_metadata())
        elif method == "GET" and path in WELL_KNOWN_AS:
            h._send(200, oa.authorization_server_metadata())
        elif path == "/oauth/authorize" and method == "GET":
            _authorize_get(h, oa, query, ip)
        elif path == "/oauth/authorize":
            _authorize_post(h, oa, ip)
        else:
            origin = h.headers.get("Origin")
            if origin and not app.origin_allowed(origin):
                h._send(403, {"error": "origin not allowed"})
                return True
            if path == "/oauth/register":
                ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    raise OAuthError("invalid_client_metadata", "Content-Type must be application/json")
                try:
                    body = json.loads(_read_body(h).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise OAuthError("invalid_client_metadata", "body is not valid JSON") from None
                h._send(201, oa.register_client(body, ip))
            else:
                ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/x-www-form-urlencoded":
                    raise OAuthError("invalid_request", "Content-Type must be application/x-www-form-urlencoded")
                params = _single(_form_pairs(_read_body(h).decode("utf-8", "replace")))
                if path == "/oauth/token":
                    h._send(200, oa.token(params, ip))
                else:
                    oa.revoke(params, ip)
                    h._send(200, {})
    except OAuthError as exc:
        if exc.status >= 400 and path in ("/oauth/token",) and exc.error not in ("temporarily_unavailable",):
            app.audit.record("oauth", "token", "rejected", {"error": exc.error, "ip": ip})
        _oauth_error(h, exc)
    return True


def _authorize_get(h: Any, oa: Any, query: str, ip: str) -> None:
    try:
        q = _single(_form_pairs(query))
        view = oa.begin_authorization(q, ip)
    except OAuthError as exc:
        return _error_page(h, 400, exc.description)
    except AuthorizeError as exc:
        if exc.redirect_uri:
            return _redirect(h, oa._redirect(exc.redirect_uri, error=exc.error, error_description=exc.description[:200], state=exc.state))
        return _error_page(h, 400, exc.description)
    _consent_page(h, view, oa.issuer)


def _authorize_post(h: Any, oa: Any, ip: str) -> None:
    origin = h.headers.get("Origin")
    if origin and origin.rstrip("/").lower() != oa.issuer.lower():
        return _error_page(h, 403, "Origine non autorisée.")
    try:
        ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/x-www-form-urlencoded":
            raise OAuthError("invalid_request", "unsupported content type")
        pairs = _form_pairs(_read_body(h).decode("utf-8", "replace"))
        form: dict[str, str] = {}
        scopes: list[str] = []
        for k, v in pairs:
            if k == "scope":
                scopes.append(v)
            elif k != "scope_offered":
                if k in form:
                    raise OAuthError("invalid_request", "repeated field")
                form[k] = v
        rid = form.get("request_id", "")
        out = oa.consent(rid, form.get("decision", ""), form.get("pin", ""), scopes, ip)
    except OAuthError as exc:
        return _error_page(h, exc.status if exc.status != 429 else 429, exc.description)
    if "redirect" in out:
        return _redirect(h, out["redirect"])
    view = oa.pending_view(form.get("request_id", ""))
    if view is None:
        return _error_page(h, 400, "Cette demande a expiré ou a été annulée. Relancez la connexion depuis ChatGPT.")
    _consent_page(h, view, oa.issuer, out["retry"])
