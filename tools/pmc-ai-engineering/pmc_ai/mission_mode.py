"""Intelligent Mission Router (V4.0.2).

Classifies each mission into a deterministic mode with deny-by-default capabilities.
AUDIT_READ_ONLY and MONITOR never receive write/edit permissions — they must not
systematically enter the edit stage.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

AUDIT_READ_ONLY = "AUDIT_READ_ONLY"
DEVELOP = "DEVELOP"
MONITOR = "MONITOR"
MODES = (AUDIT_READ_ONLY, DEVELOP, MONITOR)

# Capabilities — deny by default; each mode opts in explicitly.
CAP_READ = "read"
CAP_EDIT = "edit"
CAP_COMMIT = "commit"
CAP_QA = "qa"
CAP_PUBLISH = "publish"
CAP_DEPLOY = "deploy"
CAP_MONITOR = "monitor"

MODE_CAPS: dict[str, frozenset[str]] = {
    AUDIT_READ_ONLY: frozenset({CAP_READ, CAP_QA}),
    DEVELOP: frozenset({CAP_READ, CAP_EDIT, CAP_COMMIT, CAP_QA, CAP_PUBLISH, CAP_DEPLOY}),
    MONITOR: frozenset({CAP_READ, CAP_MONITOR}),
}

_EXPLICIT = re.compile(r"(?i)\b(mode|mission[_\s-]?type)\s*[:=]\s*(AUDIT_READ_ONLY|DEVELOP|MONITOR|AUDIT|DEV|MONITORING)\b")
_AUDIT = re.compile(
    r"(?i)\b(audit|read[-\s]?only|readonly|security\s+review|code\s+review|inspect|analyse|analyze|"
    r"findings?\s+only|no[-\s]?mod(?:ify|ification)?|sans\s+modif)\b"
)
_MONITOR = re.compile(
    r"(?i)\b(monitor|health\s*check|watchdog|status\s+check|uptime|probe\s+services?|"
    r"doctor|integrity\s+check|heartbeat)\b"
)
_DEVELOP = re.compile(
    r"(?i)\b(implement|fix|patch|refactor|migrate|add\s+feature|bug\s*fix|develop|"
    r"edit|change\s+code|write\s+code|commit)\b"
)


@dataclass(frozen=True)
class MissionPlan:
    mode: str
    capabilities: frozenset[str]
    reason: str
    source: str  # explicit_payload | explicit_goal | heuristic
    allow_edit: bool
    allow_commit: bool
    require_integrity: bool
    no_modify: bool

    def allows(self, cap: str) -> bool:
        return cap in self.capabilities


def _normalize_token(raw: str) -> str | None:
    t = (raw or "").strip().upper().replace("-", "_").replace(" ", "_")
    aliases = {
        "AUDIT": AUDIT_READ_ONLY,
        "AUDIT_READONLY": AUDIT_READ_ONLY,
        "AUDIT_READ_ONLY": AUDIT_READ_ONLY,
        "READONLY": AUDIT_READ_ONLY,
        "READ_ONLY": AUDIT_READ_ONLY,
        "DEV": DEVELOP,
        "DEVELOP": DEVELOP,
        "DEVELOPMENT": DEVELOP,
        "MONITOR": MONITOR,
        "MONITORING": MONITOR,
    }
    return aliases.get(t)


def classify_mission(*, title: str = "", goal: str = "", payload: Mapping[str, Any] | None = None) -> MissionPlan:
    """Deterministic mode classification. Explicit payload.mode always wins."""
    payload = payload or {}
    explicit = payload.get("mode") or payload.get("mission_mode") or payload.get("mission_type")
    if isinstance(explicit, str) and explicit.strip():
        mode = _normalize_token(explicit)
        if mode is None:
            raise ValueError(f"unknown mission mode {explicit!r}; expected one of {list(MODES)}")
        return _plan(mode, reason=f"explicit payload.mode={mode}", source="explicit_payload")

    text = f"{title}\n{goal}"
    m = _EXPLICIT.search(text)
    if m:
        mode = _normalize_token(m.group(2))
        if mode:
            return _plan(mode, reason=f"explicit marker in goal/title ({m.group(2)})", source="explicit_goal")

    # Deny-by-default bias: audit/monitor cues beat develop when both appear.
    audit_hit = bool(_AUDIT.search(text))
    monitor_hit = bool(_MONITOR.search(text))
    develop_hit = bool(_DEVELOP.search(text))
    if payload.get("edits"):
        return _plan(DEVELOP, reason="structured edits provided", source="heuristic")
    if payload.get("no_modify") or payload.get("read_only"):
        return _plan(AUDIT_READ_ONLY, reason="payload.no_modify/read_only", source="heuristic")
    if audit_hit and not (develop_hit and "fix" in text.lower() and "audit" not in text.lower()):
        # Prefer audit when audit language is present (even if 'review' co-occurs with develop words).
        return _plan(AUDIT_READ_ONLY, reason="audit/read-only language in goal/title", source="heuristic")
    if monitor_hit and not develop_hit:
        return _plan(MONITOR, reason="monitor/health language in goal/title", source="heuristic")
    if develop_hit:
        return _plan(DEVELOP, reason="develop/edit language in goal/title", source="heuristic")
    # Default: DEVELOP for backward compatibility with Missions 015/016/017 submitters,
    # unless the goal is empty/status-like.
    if not (title or goal).strip():
        return _plan(MONITOR, reason="empty goal defaults to MONITOR", source="heuristic")
    return _plan(DEVELOP, reason="default DEVELOP (compat with pre-4.0.2 submitters)", source="heuristic")


def _plan(mode: str, *, reason: str, source: str) -> MissionPlan:
    caps = MODE_CAPS[mode]
    no_modify = mode in (AUDIT_READ_ONLY, MONITOR)
    return MissionPlan(
        mode=mode,
        capabilities=caps,
        reason=reason,
        source=source,
        allow_edit=CAP_EDIT in caps,
        allow_commit=CAP_COMMIT in caps,
        require_integrity=True,
        no_modify=no_modify,
    )


def enforce_capability(plan: MissionPlan, cap: str) -> None:
    """Deny-by-default gate used by the pipeline before privileged stages."""
    if not plan.allows(cap):
        raise PermissionError(f"mode {plan.mode} denies capability {cap} (deny-by-default)")
