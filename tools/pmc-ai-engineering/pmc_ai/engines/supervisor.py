"""Engine supervisor: picks an engine per task, runs it in an isolated worktree, validates, fails over, never loops forever.

Guarantees
- Selection is deterministic and explainable (`select` returns the ordered candidates and why others were skipped).
- Every attempt runs in a throw-away detached worktree; only a validated patch reaches the mission worktree.
- Hard limits per mission: runs, wall-clock seconds, external-service runs, deferrals. They are stored in the mission
  checkpoint, so a restart or a mission retry cannot reset them.
- Quota exhaustion of an external engine (Codex...) is recorded in the shared quota table: later missions skip it and
  use local Ollama-compatible engines until it recovers. Nothing is ever bought.
- An engine that keeps failing is put in cooldown (circuit breaker, persisted in a small JSON file).
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from ..scrub import scrub_secrets
from ..state import Store
from ..util import atomic_write_bytes, backoff_seconds
from . import workspace
from .adapters import AiderEngine, CodexEngine, CustomCliEngine, Engine, OpenCodeEngine
from .common import (BUDGET, EDIT_FORMAT_KINDS, ENDPOINT_UNREACHABLE, ENGINE_ERROR, GIT_CONFLICT, NO_CHANGE, QUOTA,
                     TIMEOUT, TRANSIENT_KINDS, UNAVAILABLE, VALIDATION, EngineResult, EngineTask)
from .structured import StructuredEngine

SIZES = ["S", "M", "L", "XL"]
DEFAULT_PREFERENCE = {
    "S": ["structured", "aider", "opencode"],
    "M": ["aider", "opencode", "structured"],
    "L": ["codex", "opencode", "aider", "structured"],
    "XL": ["codex", "opencode", "aider", "structured"],
}
DEFAULT_LIMITS = {
    "max_runs": 4, "per_engine_runs": 2, "max_seconds": 1800, "max_external_runs": 1, "max_defers": 20,
    "backoff_base_s": 5, "max_inline_backoff_s": 30, "cooldown_after": 3, "cooldown_s": 600, "cooldown_max_s": 3600,
    "defer_min_s": 30, "defer_max_s": 300, "default_timeout_s": 600,
}
# an unavailable reason that can disappear by itself (service restarted, model pulled, quota window ends)
TEMPORARY_REASONS = ("ollama_unreachable", "model_unavailable", "endpoint_unreachable", "no_usable_model")


# ---- persistent engine health (circuit breaker) --------------------------------------------------
class EngineHealth:
    def __init__(self, path: Path | None, clock: Callable[[], float] = time.time, *, cooldown_after: int = 3,
                 cooldown_s: float = 600.0, cooldown_max_s: float = 3600.0) -> None:
        self.path, self.clock = path, clock
        self.cooldown_after, self.cooldown_s, self.cooldown_max_s = cooldown_after, cooldown_s, cooldown_max_s
        self._lock = threading.Lock()
        self._mem: dict[str, Any] = {}

    def _load(self) -> dict[str, Any]:
        if self.path is None:
            return self._mem
        try:
            return json.loads(Path(self.path).read_bytes().decode("utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        if self.path is None:
            self._mem = data
        else:
            atomic_write_bytes(Path(self.path), json.dumps(data, indent=1, sort_keys=True).encode())

    def record(self, name: str, ok: bool, kind: str = "") -> None:
        if not ok and kind in (NO_CHANGE, GIT_CONFLICT, BUDGET):
            return        # task-specific outcomes say nothing about the engine's health
        with self._lock:
            d = self._load()
            e = d.get(name, {"consecutive_failures": 0, "cooldown_until": 0, "last_kind": ""})
            if ok:
                e = {"consecutive_failures": 0, "cooldown_until": 0, "last_kind": ""}
            else:
                e["consecutive_failures"] = int(e.get("consecutive_failures", 0)) + 1
                e["last_kind"] = kind
                over = e["consecutive_failures"] - self.cooldown_after
                if over >= 0:
                    e["cooldown_until"] = self.clock() + min(self.cooldown_max_s, self.cooldown_s * (2 ** over))
            d[name] = e
            self._save(d)

    def cooldown_remaining(self, name: str) -> float:
        e = self._load().get(name) or {}
        return max(0.0, float(e.get("cooldown_until", 0)) - self.clock())

    def snapshot(self) -> dict[str, Any]:
        return self._load()


# ---- selection / outcome ---------------------------------------------------------------------------
@dataclass
class Selection:
    candidates: list[Engine] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    blocked_for_s: float | None = None          # earliest time a temporarily blocked engine may become usable

    def names(self) -> list[str]:
        return [e.name for e in self.candidates]


@dataclass
class Outcome:
    status: str                    # ok | failed | deferred
    engine: str = ""
    model: str = ""
    files: list[str] = field(default_factory=list)
    kind: str = ""
    message: str = ""
    retryable: bool = False
    defer_s: float = 0.0
    attempts: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "engine": self.engine, "model": self.model, "files": self.files[:50], "kind": self.kind,
                "message": self.message[:400], "retryable": self.retryable, "defer_s": self.defer_s, "attempts": self.attempts}


def _new_state() -> dict[str, Any]:
    return {"runs": 0, "seconds": 0.0, "external_runs": 0, "by_engine": {}, "round": {}, "failures": [], "defers": 0, "marker": 0, "last_status": ""}


class EngineSupervisor:
    def __init__(self, engines: dict[str, Engine], *, store: Store | None = None, data_dir: Path | str, cfg: dict[str, Any] | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] | None = None) -> None:
        self.engines = engines
        self.store = store
        self.cfg = cfg or {}
        self.data_dir = Path(data_dir)
        self.sleep = sleep
        self.clock = clock or (store.clock if store else time.time)
        self.limits = {**DEFAULT_LIMITS, **(self.cfg.get("limits") or {})}
        self.preference = {**DEFAULT_PREFERENCE, **(self.cfg.get("preference") or {})}
        self.local_only = bool(self.cfg.get("local_only", False))
        self.external_min_size = str(self.cfg.get("external_min_size", "L"))
        self.health = EngineHealth(self.data_dir / "engine-health.json", self.clock, cooldown_after=int(self.limits["cooldown_after"]),
                                   cooldown_s=float(self.limits["cooldown_s"]), cooldown_max_s=float(self.limits["cooldown_max_s"]))
        self._mem_state: dict[str, dict[str, Any]] = {}

    # ---- state ---------------------------------------------------------------------------------
    def _load_state(self, mid: str) -> dict[str, Any]:
        if self.store is None:
            return self._mem_state.setdefault(mid, _new_state())
        m = self.store.get(mid)
        st = m["checkpoint"].get("engine_state")
        if not isinstance(st, dict) or m["attempts"] < int(st.get("marker", 0)):
            st = _new_state()      # first run, or an operator retry reset the mission attempts: start a new budget epoch
        st["marker"] = m["attempts"]
        return st

    def _save_state(self, mid: str, st: dict[str, Any]) -> None:
        if self.store is None:
            self._mem_state[mid] = st
        else:
            self.store.set_stage(mid, "edit", {"engine_state": st})

    def _event(self, mid: str, event: str, **data: Any) -> None:
        if self.store is not None:
            self.store.add_event(mid, event, data)

    def _quota_keys(self, eng: Engine) -> list[str]:
        key = getattr(eng, "quota_key", eng.name)
        return list(dict.fromkeys([key, f"engine:{eng.name}"]))

    # ---- selection -----------------------------------------------------------------------------
    def select(self, task: EngineTask, state: dict[str, Any] | None = None) -> Selection:
        state = state or _new_state()
        sel = Selection()
        size = task.size if task.size in SIZES else "M"
        if task.edits:
            order = ["structured"]
        else:
            order = list(self.preference[size])
            fmt_fail = any(f["kind"] in EDIT_FORMAT_KINDS for f in state["failures"])
            if fmt_fail and "structured" in order:
                order.remove("structured")
                order.insert(0, "structured")        # unique-match engine repairs edit-format failures of the others
            for name in self.engines:
                if name not in order and name not in DEFAULT_PREFERENCE["L"] and self.engines[name].external:
                    order.append(name)               # extra optional external CLIs (e.g. cursor, claude) go last
        per_engine = int(self.limits["per_engine_runs"])
        blocked: list[float] = []
        for name in order:
            eng = self.engines.get(name)
            if eng is None:
                sel.skipped.append({"engine": name, "reason": "not_configured"})
                continue
            if not eng.enabled:
                sel.skipped.append({"engine": name, "reason": "disabled"})
                continue
            used = int(state["round"].get(name, 0))
            last = next((f for f in reversed(state["failures"]) if f["engine"] == name), None)
            if used >= 1 and not (last and last["kind"] in TRANSIENT_KINDS and used < per_engine):
                sel.skipped.append({"engine": name, "reason": "already_tried_this_mission"})
                continue
            external = bool(getattr(eng, "uses_external_service", eng.external))
            if external:
                if self.local_only:
                    sel.skipped.append({"engine": name, "reason": "local_only"})
                    continue
                if SIZES.index(size) < SIZES.index(self.external_min_size):
                    sel.skipped.append({"engine": name, "reason": f"external_engine_reserved_for_size>={self.external_min_size}"})
                    continue
                if self.store is not None and any(self.store.quota_exhausted(k) for k in self._quota_keys(eng)):
                    until = self._quota_until(eng)
                    blocked.append(max(0.0, until - self.clock()))
                    sel.skipped.append({"engine": name, "reason": "quota_exhausted", "retry_in_s": round(until - self.clock())})
                    continue
                if state["external_runs"] >= int(self.limits["max_external_runs"]):
                    sel.skipped.append({"engine": name, "reason": "external_budget_used"})
                    continue
            cd = self.health.cooldown_remaining(name)
            if cd > 0:
                blocked.append(cd)
                sel.skipped.append({"engine": name, "reason": "cooldown", "retry_in_s": round(cd)})
                continue
            av = eng.detect(task)
            if not av.available:
                sel.skipped.append({"engine": name, "reason": f"unavailable: {av.reason}"})
                if any(av.reason.startswith(r) for r in TEMPORARY_REASONS):
                    blocked.append(float(self.limits["defer_min_s"]))
                continue
            sel.candidates.append(eng)
        sel.blocked_for_s = min(blocked) if blocked else None
        return sel

    def _quota_until(self, eng: Engine) -> float:
        if self.store is None:
            return 0.0
        snap = self.store.quota_snapshot()
        return max([snap[k]["exhausted_until"] for k in self._quota_keys(eng) if k in snap and snap[k]["active"]] or [0.0])

    # ---- one attempt ---------------------------------------------------------------------------
    def _attempt(self, eng: Engine, task: EngineTask, mid: str, n: int, mission_wt: Path, timeout_s: float) -> EngineResult:
        root = workspace.attempts_root(self.data_dir)
        wt: Path | None = None
        try:
            wt, base = workspace.create_attempt(mission_wt, root, mid, n)
            res = eng.run(replace(task, workdir=wt, timeout_s=timeout_s))
            if res.ok:
                rep = workspace.validate_changes(wt, base, allowed_paths=task.allowed_paths, protected_paths=task.protected_paths,
                                                 max_diff_lines=task.max_diff_lines, max_files=task.max_files)
                if not rep.ok:
                    kind = NO_CHANGE if rep.violations and rep.violations[0].rule == "no_change" else VALIDATION
                    res.ok, res.kind, res.message = False, kind, "change rejected: " + rep.summary()
                    res.details["validation"] = rep.as_dict()
                else:
                    try:
                        files = workspace.apply_attempt(mission_wt, wt, base, root / f"{mid}-a{n}.patch")
                        res.details["files"] = files
                        res.details["diff_lines"] = rep.diff_lines
                    except workspace.GitConflict as exc:
                        res.ok, res.kind, res.message = False, GIT_CONFLICT, str(exc)[:300]
            return res
        except Exception as exc:  # noqa: BLE001 - an adapter bug must fail over, never crash the worker
            return EngineResult(engine=eng.name, ok=False, kind=ENGINE_ERROR, message=scrub_secrets(f"{type(exc).__name__}: {exc}")[:300])
        finally:
            if wt is not None:
                try:
                    workspace.remove_attempt(mission_wt, root, wt)
                except Exception:  # noqa: BLE001
                    pass

    # ---- main entry point ----------------------------------------------------------------------
    def run(self, task: EngineTask) -> Outcome:
        """`task.workdir` is the mission worktree; on success its working tree holds the (uncommitted) validated change."""
        mid, mission_wt = task.mission_id, Path(task.workdir)
        state = self._load_state(mid)
        if state.get("last_status") == "failed":
            state["round"] = {}          # a mission-level retry gets a fresh pass over the engines; total runs stay capped
        state["last_status"] = ""
        removed = workspace.cleanup_orphans(mission_wt, workspace.attempts_root(self.data_dir), mid)
        if removed:
            self._event(mid, "engine_orphans_removed", attempts=removed)
        outcome_attempts: list[dict[str, Any]] = []
        lim = self.limits
        while True:
            if state["runs"] >= int(lim["max_runs"]):
                return self._fail(mid, state, outcome_attempts, BUDGET, f"max engine runs reached ({lim['max_runs']})")
            if state["seconds"] >= float(lim["max_seconds"]):
                return self._fail(mid, state, outcome_attempts, BUDGET, f"mission time budget used ({lim['max_seconds']}s)")
            sel = self.select(task, state)
            self._event(mid, "engine_selection", size=task.size, candidates=sel.names(), skipped=sel.skipped)
            eng = sel.candidates[0] if sel.candidates else None
            if eng is None:
                return self._none_left(mid, state, outcome_attempts, sel, task)
            state["runs"] += 1
            state["by_engine"][eng.name] = state["by_engine"].get(eng.name, 0) + 1
            state["round"][eng.name] = state["round"].get(eng.name, 0) + 1
            if getattr(eng, "uses_external_service", eng.external):
                state["external_runs"] += 1
            self._save_state(mid, state)      # persisted BEFORE running: a crash mid-run still consumes the budget
            timeout_s = min(eng.timeout_s, float(task.timeout_s), max(1.0, float(lim["max_seconds"]) - state["seconds"]))
            res = self._attempt(eng, task, mid, state["runs"], mission_wt, timeout_s)
            state["seconds"] += res.duration_s
            self.health.record(eng.name, res.ok, res.kind)
            rec = {"engine": eng.name, "ok": res.ok, "kind": res.kind, "model": res.model, "duration_s": round(res.duration_s, 2),
                   "version": res.version, "message": scrub_secrets(res.message)[:200]}
            outcome_attempts.append(rec)
            self._event(mid, "engine_attempt", **rec)
            if res.ok:
                self._save_state(mid, state)
                return Outcome("ok", engine=eng.name, model=res.model, files=list(res.details.get("files", [])), attempts=outcome_attempts)
            state["failures"].append({"engine": eng.name, "kind": res.kind, "msg": rec["message"][:120]})
            state["failures"] = state["failures"][-20:]
            if res.kind == QUOTA and getattr(eng, "uses_external_service", eng.external) and self.store is not None:
                until = self.clock() + float(res.retry_after_s or 5 * 3600)
                for k in self._quota_keys(eng):
                    self.store.mark_quota_exhausted(k, until, res.message[:200])
            task = replace(task, feedback=f"{eng.name} failed with {res.kind}: {res.message[:300]}")
            self._save_state(mid, state)
            if res.kind in TRANSIENT_KINDS and state["round"][eng.name] < int(lim["per_engine_runs"]):
                delay = backoff_seconds(state["round"][eng.name], base=float(lim["backoff_base_s"]), cap=float(lim["max_inline_backoff_s"]) * 4)
                if delay > float(lim["max_inline_backoff_s"]):
                    return self._defer(mid, state, outcome_attempts, delay, f"{eng.name} {res.kind}; backing off")
                self.sleep(delay)
        # unreachable

    def _fail(self, mid: str, state: dict[str, Any], attempts: list[dict[str, Any]], kind: str, message: str, retryable: bool = False) -> Outcome:
        state["last_status"] = "failed"
        self._save_state(mid, state)
        self._event(mid, "engine_failed", kind=kind, message=message[:300])
        return Outcome("failed", kind=kind, message=message, retryable=retryable, attempts=attempts)

    def _defer(self, mid: str, state: dict[str, Any], attempts: list[dict[str, Any]], seconds: float, why: str) -> Outcome:
        state["defers"] += 1
        if state["defers"] > int(self.limits["max_defers"]):
            return self._fail(mid, state, attempts, BUDGET, f"deferred too many times ({self.limits['max_defers']}): {why}")
        seconds = max(float(self.limits["defer_min_s"]), min(float(self.limits["defer_max_s"]), seconds))
        self._save_state(mid, state)
        self._event(mid, "engine_deferred", seconds=seconds, reason=why[:200])
        return Outcome("deferred", message=why, defer_s=seconds, attempts=attempts)

    def _none_left(self, mid: str, state: dict[str, Any], attempts: list[dict[str, Any]], sel: Selection, task: EngineTask) -> Outcome:
        kinds = [a["kind"] for a in attempts]
        summary = "; ".join(f"{a['engine']}:{a['kind']}" for a in attempts) or "no engine tried"
        skipped = "; ".join(f"{s['engine']}={s['reason']}" for s in sel.skipped)
        if not attempts:
            if sel.blocked_for_s is not None:
                return self._defer(mid, state, attempts, sel.blocked_for_s, f"no engine usable right now ({skipped})")
            return self._fail(mid, state, attempts, UNAVAILABLE, f"no engine available ({skipped})")
        retryable = all(k in (TIMEOUT, ENDPOINT_UNREACHABLE, ENGINE_ERROR, GIT_CONFLICT, UNAVAILABLE, QUOTA) for k in kinds)
        return self._fail(mid, state, attempts, kinds[-1], f"all engines failed: {summary}. skipped: {skipped}", retryable=retryable)

    def status(self, size: str = "M") -> dict[str, Any]:
        """Operator view: availability of every engine and the plan for a task of `size` (no side effects)."""
        task = EngineTask(mission_id="status", goal="", workdir=Path("."), size=size)
        engines = {}
        for name, e in self.engines.items():
            av = e.detect(task, force=True)
            engines[name] = {**e.describe(), **av.as_dict(), "external_service": bool(getattr(e, "uses_external_service", e.external)),
                             "cooldown_s": round(self.health.cooldown_remaining(name))}
        sel = self.select(task)
        return {"engines": engines, "plan": {size: sel.names()}, "skipped": sel.skipped, "limits": self.limits, "local_only": self.local_only}


def build_supervisor(cfg: dict[str, Any], store: Store | None, *, router: Any, providers: dict[str, Any],
                     installed: Callable[[], "set[str] | None"] | None, sleep: Callable[[float], None] = time.sleep) -> EngineSupervisor:
    ec = cfg.get("engines") or {}
    engines: dict[str, Engine] = {
        "opencode": OpenCodeEngine(ec.get("opencode"), installed=installed),
        "aider": AiderEngine(ec.get("aider"), installed=installed),
        "codex": CodexEngine(ec.get("codex"), installed=installed),
        "structured": StructuredEngine(ec.get("structured"), router=router, store=store, providers=providers,
                                       repair_rounds=int(cfg["limits"].get("edit_repair_rounds", 2))),
    }
    for name, c in (ec.get("custom") or {}).items():
        engines[name] = CustomCliEngine(name, c, installed=installed)
    return EngineSupervisor(engines, store=store, data_dir=cfg["data_dir"], cfg=ec, sleep=sleep)
