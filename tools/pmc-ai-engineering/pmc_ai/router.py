"""Model routing by task size with quota failover. Never buys anything."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .state import Store

SIZES = ["S", "M", "L", "XL"]
TIER = {s: i for i, s in enumerate(SIZES)}
HEAVY_LOCK = "heavy-model"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str          # "ollama" or an external provider id (e.g. "codex")
    tier: str              # largest task size this model is expected to handle: S|M|L|XL
    heavy: bool = False    # only one heavy model may be loaded at a time
    ctx: int = 8192
    external: bool = False
    requires_purchase: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ModelSpec":
        if d.get("tier") not in TIER:
            raise ValueError(f"model {d.get('name')!r}: tier must be one of {SIZES}")
        return cls(name=d["name"], provider=d["provider"], tier=d["tier"], heavy=bool(d.get("heavy", False)),
                   ctx=int(d.get("ctx", 8192)), external=bool(d.get("external", False)),
                   requires_purchase=bool(d.get("requires_purchase", False)))


@dataclass
class Candidate:
    model: ModelSpec
    degraded: bool = False
    note: str = ""


@dataclass
class Plan:
    size: str
    candidates: list[Candidate] = field(default_factory=list)
    split_recommended: bool = False
    skipped: list[dict[str, str]] = field(default_factory=list)


def classify_size(*, files: int = 0, est_lines: int = 0, goal_chars: int = 0, explicit: str | None = None) -> str:
    if explicit in TIER:
        return explicit  # type: ignore[return-value]
    score = 0
    score += 0 if files <= 1 else 1 if files <= 3 else 2 if files <= 8 else 3
    score += 0 if est_lines <= 30 else 1 if est_lines <= 150 else 2 if est_lines <= 500 else 3
    score += 0 if goal_chars <= 400 else 1 if goal_chars <= 1500 else 2
    return SIZES[min(3, (score + 1) // 2)]


class Router:
    def __init__(self, models: list[ModelSpec], store: Store, *, installed: Callable[[], set[str] | None] | None = None,
                 external_min_size: str = "L") -> None:
        self.models = models
        self.store = store
        self.installed = installed
        self.external_min = TIER[external_min_size]

    def plan(self, size: str) -> Plan:
        need = TIER[size]
        installed = self.installed() if self.installed else None
        plan = Plan(size=size)
        usable: list[ModelSpec] = []
        for m in self.models:
            if m.requires_purchase:
                plan.skipped.append({"model": m.name, "reason": "requires_purchase (never used automatically)"})
            elif m.external and self.store.quota_exhausted(m.provider):
                plan.skipped.append({"model": m.name, "reason": "quota_exhausted"})
            elif not m.external and installed is not None and m.name not in installed:
                plan.skipped.append({"model": m.name, "reason": "not_installed"})
            else:
                usable.append(m)
        local = [m for m in usable if not m.external]
        ext = [m for m in usable if m.external]
        sufficient_local = sorted((m for m in local if TIER[m.tier] >= need), key=lambda m: (TIER[m.tier], m.heavy, m.name))
        weaker_local = sorted((m for m in local if TIER[m.tier] < need), key=lambda m: (-TIER[m.tier], m.name))
        sufficient_ext = sorted((m for m in ext if TIER[m.tier] >= need), key=lambda m: (TIER[m.tier], m.name))
        order: list[Candidate] = []
        # credit economy: external only for big tasks, last for small ones
        if need >= self.external_min:
            order += [Candidate(m, note="external (big task)") for m in sufficient_ext]
            order += [Candidate(m) for m in sufficient_local]
        else:
            order += [Candidate(m) for m in sufficient_local]
            order += [Candidate(m, note="external fallback") for m in sufficient_ext]
        order += [Candidate(m, degraded=True, note="weaker than task size") for m in weaker_local]
        plan.candidates = order
        plan.split_recommended = not any(not c.degraded for c in order)
        return plan

    def acquire_model(self, model: ModelSpec, owner: str, ttl: float = 1800.0) -> bool:
        """Only one heavy model at a time across all missions/agents."""
        if not model.heavy:
            return True
        return self.store.acquire_lock(HEAVY_LOCK, owner, ttl)

    def release_model(self, model: ModelSpec, owner: str) -> None:
        if model.heavy:
            self.store.release_lock(HEAVY_LOCK, owner)
