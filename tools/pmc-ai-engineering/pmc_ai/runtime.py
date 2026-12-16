from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

import hashlib

from .approvals import ApprovalKey
from .audit import AuditLog
from .mcp_server import McpApp
from .oauth import OAuthServer
from .memory import Memory
from .owner_pin import OwnerPin
from .pipeline import Orchestrator
from .providers import ExternalCliProvider, OllamaProvider, ProviderUnavailable
from .recovery import ServiceSpec, Watchdog
from .router import ModelSpec, Router
from .state import Store
from .util import atomic_write_bytes, load_json_file

SCOPES = {"read", "write", "approve", "orchestrate"}


def watch_specs(cfg: dict[str, Any]) -> list[ServiceSpec]:
    specs = [ServiceSpec.from_dict(s) for s in cfg.get("services", [])]
    known = {s.name for s in specs}
    for p in cfg["ports"]["watch"]:
        n = f"pmc-service-{p}"
        if n not in known:
            specs.append(ServiceSpec(name=n, kind="tcp", port=int(p)))
    return specs


def build(cfg: dict[str, Any]) -> tuple[Store, Orchestrator, McpApp]:
    d = Path(cfg["data_dir"])
    d.mkdir(parents=True, exist_ok=True)
    store = Store(d / "queue.sqlite3")
    pc = cfg["providers"]["ollama"]
    ollama = OllamaProvider(
        pc["base_url"], pc["timeout_s"], pc["num_ctx"], pc["keep_alive"],
        num_gpu=pc.get("num_gpu"), heavy_num_gpu=pc.get("heavy_num_gpu"),
    )
    providers: dict[str, Any] = {"ollama": ollama}
    for name, ec in cfg["providers"].get("external", {}).items():
        providers[name] = ExternalCliProvider(ec["argv"], ec.get("timeout_s", 900))

    def installed() -> set[str] | None:
        try:
            return ollama.list_models()
        except ProviderUnavailable:
            return None

    models = [ModelSpec.from_dict(m) for m in cfg["models"]]
    router = Router(models, store, installed=installed, external_min_size=cfg["routing"]["external_min_size"])
    memory = Memory(d / "memory.jsonl")
    supervisor = None
    if cfg.get("engines", {}).get("enabled"):
        from .engines import build_supervisor
        supervisor = build_supervisor(cfg, store, router=router, providers=providers, installed=installed)
    orch = Orchestrator(cfg, store, router, providers, memory, ApprovalKey(d / "approval.key"), engines=supervisor)
    tokens_path = d / "tokens.json"
    tokens = load_json_file(tokens_path) if tokens_path.exists() else []
    audit, owner_pin = AuditLog(d / "audit.jsonl"), OwnerPin(d / "owner_pin.json")
    oauth_server = OAuthServer(cfg, d, audit, owner_pin)
    app = McpApp(cfg, store, orch, memory, audit, owner_pin, tokens, Watchdog(watch_specs(cfg), d / "watchdog.json"), installed,
                 oauth_server=oauth_server)
    return store, orch, app


def create_token(data_dir: Path, name: str, scopes: list[str]) -> str:
    bad = set(scopes) - SCOPES
    if bad:
        raise ValueError(f"unknown scopes {sorted(bad)}")
    tp = data_dir / "tokens.json"
    tokens = load_json_file(tp) if tp.exists() else []
    if any(t["name"] == name for t in tokens):
        raise ValueError("token name already exists")
    raw = "pmc_" + secrets.token_urlsafe(32)
    tokens.append({"name": name, "sha256": hashlib.sha256(raw.encode()).hexdigest(), "scopes": sorted(scopes)})
    atomic_write_bytes(tp, json.dumps(tokens, indent=1).encode())
    return raw
