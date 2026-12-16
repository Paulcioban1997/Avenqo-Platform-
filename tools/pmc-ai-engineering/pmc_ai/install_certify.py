"""Refuse install/certification claims without sufficient evidence (Mission 018-C T16)."""
from __future__ import annotations

from typing import Any


REQUIRED_EVIDENCE_KEYS = (
    "original_t01_t16",
    "msi_patch_inventory",
    "live_preserved_healthz",
    "non_regression",
    "migration_procedure",
    "rollback_procedure",
)


def certify_install_readiness(evidence: dict[str, Any] | None) -> dict[str, Any]:
    """Return a certification verdict. Never claims READY_FOR_INSTALL without required evidence."""
    evidence = evidence or {}
    missing = [k for k in REQUIRED_EVIDENCE_KEYS if not evidence.get(k)]
    weak = []
    t16 = evidence.get("original_t01_t16") or {}
    if isinstance(t16, dict):
        summary = t16.get("summary") or {}
        if summary.get("FAIL", 0) or summary.get("BLOCKED", 0):
            weak.append("original_t01_t16 has FAIL/BLOCKED controls")
        if summary.get("PASS", 0) < 1 and not missing:
            weak.append("original_t01_t16 has no PASS controls")
    if evidence.get("live_preserved_healthz") not in (True, "4.0.1", {"version": "4.0.1"}):
        # Accept dict health payloads with version 4.0.1
        hz = evidence.get("live_preserved_healthz")
        if not (isinstance(hz, dict) and str(hz.get("version")) == "4.0.1"):
            if "live_preserved_healthz" not in missing:
                weak.append("live_preserved_healthz does not prove live still on 4.0.1")
    if missing or weak:
        return {
            "ok": False,
            "refused": True,
            "status": "REFUSED_INSUFFICIENT_EVIDENCE",
            "missing": missing,
            "weak": weak,
            "message": "Certification/install readiness refused without sufficient evidence",
        }
    return {
        "ok": True,
        "refused": False,
        "status": "READY_FOR_INSTALL_REVIEW",
        "missing": [],
        "weak": [],
        "message": "Evidence complete for install review (still requires Paul's explicit install auth)",
    }
