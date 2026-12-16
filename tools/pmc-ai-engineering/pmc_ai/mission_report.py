"""Structured mission reports (V4.0.2) with evidence paths, blockers, and timeouts."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .scrub import scrub_secrets
from .util import now


def build_report(
    *,
    mission: dict[str, Any],
    mode: str,
    mode_reason: str,
    integrity: dict[str, Any] | None = None,
    findings: list[dict[str, Any]] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    blockers: list[str] | None = None,
    timeouts: list[dict[str, Any]] | None = None,
    events_tail: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cp = mission.get("checkpoint") or {}
    report = {
        "schema": "pmc.mission_report.v1",
        "ts": now(),
        "mission_id": mission.get("id"),
        "title": mission.get("title"),
        "repo": mission.get("repo"),
        "status": mission.get("status"),
        "stage": mission.get("stage"),
        "mode": mode,
        "mode_reason": mode_reason,
        "no_modify": mode in ("AUDIT_READ_ONLY", "MONITOR"),
        "attempts": mission.get("attempts"),
        "last_error": mission.get("last_error") or "",
        "model": cp.get("model"),
        "qa_passed": (cp.get("qa") or {}).get("passed"),
        "review_passed": (cp.get("review") or {}).get("passed"),
        "integrity": integrity or cp.get("integrity"),
        "findings": findings if findings is not None else cp.get("findings") or [],
        "evidence": evidence if evidence is not None else cp.get("evidence") or [],
        "blockers": blockers if blockers is not None else cp.get("blockers") or [],
        "timeouts": timeouts if timeouts is not None else cp.get("timeouts") or [],
        "events_tail": events_tail or [],
        "files_changed": (cp.get("preview") or {}).get("files") or [],
        "head_sha": cp.get("edit_head"),
        "base_sha": cp.get("base"),
    }
    if extra:
        report["extra"] = extra
    return json.loads(scrub_secrets(json.dumps(report, default=str)))


def write_report(path: Path | str, report: dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return path
