"""V4.0.3 fail-closed mission validation (no queue / no execution).

``validate_mission`` and the submit/exec gates share this module so AUDIT_READ_ONLY
cannot race past a weaker check. Never mutates the target repository.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from . import git_ops, integrity_guard
from .edit_engine import EditError, _is_windows_junction_or_symlink, safe_relpath
from .mission_mode import (
    AUDIT_READ_ONLY,
    DEVELOP,
    MONITOR,
    AmbiguousMission,
    MissionPlan,
    classify_mission,
)
from .scrub import scrub_secrets

SCHEMA = "pmc.validate_mission.v1"

# Mutating / write-adjacent args that AUDIT_READ_ONLY must never carry.
AUDIT_FORBIDDEN_ARGS = frozenset({"edits", "commit_message"})
# Affirmative mutate language only (negations like "do not commit" are allowed in audit goals).
AUDIT_FORBIDDEN_GOAL = (
    r"(?i)(?<!do not )(?<!don't )(?<!dont )(?<!no )"
    r"\b(implement|apply\s+a?\s*patch|refactor|force-?push|write\s+code|"
    r"edit\s+files?|apply\s+fix|mutate|deploy\s+to\s+prod)\b"
)


class ValidationRefused(ValueError):
    """Fail-closed refusal — caller must not queue or execute."""

    def __init__(self, code: str, message: str, *, checks: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.checks = list(checks or [])


def _check(name: str, ok: bool, detail: str = "", **extra: Any) -> dict[str, Any]:
    row = {"name": name, "ok": bool(ok), "detail": detail}
    row.update(extra)
    return row


def _truthy_no_modify(payload: Mapping[str, Any]) -> bool:
    v = payload.get("no_modify")
    if v is True:
        return True
    if isinstance(v, str) and v.strip().lower() in ("1", "true", "yes"):
        return True
    return False


def build_payload_from_args(a: Mapping[str, Any]) -> dict[str, Any]:
    """Mirror mcp_server._t_submit payload construction (without side effects)."""
    payload: dict[str, Any] = {}
    for k in ("qa_profile", "base_ref", "size", "role", "commit_message"):
        if k in a:
            payload[k] = a[k]
    if "mode" in a:
        payload["mode"] = a["mode"]
    if a.get("no_modify") is True or _truthy_no_modify(a):
        payload["no_modify"] = True
    if "files_hint" in a:
        payload["files_hint"] = a["files_hint"]
    if "est_lines" in a:
        payload["est_lines"] = a["est_lines"]
    if "edits" in a:
        payload["edits"] = a["edits"]
    return payload


def probe_repo_baseline(repo_path: Path | str) -> dict[str, Any]:
    """Fail-closed Git/integrity baseline probe. Never invents HEAD. Never mutates."""
    root = Path(repo_path)
    checks: list[dict[str, Any]] = []
    blockers: list[str] = []

    if not root.exists():
        checks.append(_check("repo_exists", False, f"missing path: {root}"))
        return {"ok": False, "checks": checks, "blockers": ["repo_missing"], "snapshot": None}
    checks.append(_check("repo_exists", True, str(root.resolve())))

    git_dir = root / ".git"
    if not git_dir.exists():
        checks.append(_check("git_available", False, "no .git directory"))
        blockers.append("git_unavailable")
    else:
        checks.append(_check("git_available", True))

    head_sha = None
    if git_dir.exists():
        try:
            head_sha = git_ops.head_sha(root)
            if not head_sha or len(head_sha) < 7:
                checks.append(_check("git_head", False, "empty or short HEAD"))
                blockers.append("git_head_unavailable")
            else:
                checks.append(_check("git_head", True, head_sha[:12]))
        except git_ops.GitError as exc:
            checks.append(_check("git_head", False, scrub_secrets(str(exc))[:200]))
            blockers.append("git_head_unavailable")

    try:
        snap = integrity_guard.snapshot(root, include_file_digests=False)
    except Exception as exc:  # noqa: BLE001 — fail closed on any probe error
        checks.append(_check("integrity_snapshot", False, scrub_secrets(f"{type(exc).__name__}: {exc}")[:200]))
        blockers.append("integrity_unavailable")
        return {"ok": False, "checks": checks, "blockers": blockers, "snapshot": None, "head_sha": head_sha}

    if snap.kind == "missing":
        checks.append(_check("integrity_baseline", False, "snapshot kind=missing"))
        blockers.append("integrity_baseline_missing")
    elif not snap.git_available:
        checks.append(_check("integrity_baseline", False, "integrity requires Git for AUDIT fail-closed"))
        blockers.append("integrity_git_required")
    elif not snap.head_sha:
        checks.append(_check("integrity_baseline", False, "HEAD unavailable; refusing incomplete baseline"))
        blockers.append("integrity_baseline_incomplete")
    elif not snap.tree_hash:
        checks.append(_check("integrity_baseline", False, "empty tree_hash"))
        blockers.append("integrity_baseline_invalid")
    else:
        checks.append(_check("integrity_baseline", True, f"kind={snap.kind} tree={snap.tree_hash[:12]}"))

    # Escape probes: top-level symlink/junction that leaves the repo.
    escape_hits: list[str] = []
    try:
        root_r = root.resolve()
        for child in list(root.iterdir())[:200]:
            if _is_windows_junction_or_symlink(child) or child.is_symlink():
                try:
                    target = child.resolve()
                except OSError:
                    escape_hits.append(f"{child.name}:unresolvable")
                    continue
                if root_r != target and root_r not in target.parents:
                    escape_hits.append(child.name)
    except OSError as exc:
        checks.append(_check("symlink_junction_scan", False, scrub_secrets(str(exc))[:200]))
        blockers.append("path_escape_scan_failed")
    else:
        if escape_hits:
            checks.append(_check("symlink_junction_scan", False, f"escape: {escape_hits[:20]}"))
            blockers.append("symlink_junction_escape")
        else:
            checks.append(_check("symlink_junction_scan", True))

    return {
        "ok": not blockers,
        "checks": checks,
        "blockers": blockers,
        "snapshot": snap.to_dict(),
        "head_sha": head_sha,
    }


def _validate_files_hint(repo_path: Path, files_hint: list[Any], checks: list[dict[str, Any]], blockers: list[str]) -> None:
    if not files_hint:
        checks.append(_check("files_hint", True, "none"))
        return
    bad: list[str] = []
    for item in files_hint:
        if not isinstance(item, str):
            bad.append(f"non-string:{type(item).__name__}")
            continue
        try:
            safe_relpath(repo_path, item)
        except EditError as exc:
            bad.append(f"{item}:{exc.code}")
    if bad:
        checks.append(_check("files_hint", False, "; ".join(bad[:20])))
        blockers.append("files_hint_path_escape")
    else:
        checks.append(_check("files_hint", True, f"{len(files_hint)} path(s)"))


def _reports_outside_repo(data_dir: Path | str | None, repo_path: Path, checks: list[dict[str, Any]], blockers: list[str]) -> None:
    if not data_dir:
        checks.append(_check("reports_outside_repo", False, "data_dir unset"))
        blockers.append("reports_path_unconfigured")
        return
    data = Path(data_dir).resolve()
    reports = (data / "reports").resolve()
    repo = repo_path.resolve()
    try:
        reports.relative_to(repo)
        inside = True
    except ValueError:
        inside = False
    if inside:
        checks.append(_check("reports_outside_repo", False, f"reports under audited repo: {reports}"))
        blockers.append("reports_inside_audited_repo")
    else:
        checks.append(_check("reports_outside_repo", True, str(reports)))


def validate_mission_args(
    *,
    title: str,
    goal: str,
    repo: str,
    cfg: Mapping[str, Any],
    args: Mapping[str, Any] | None = None,
    phase: str = "validate",
) -> dict[str, Any]:
    """Structured fail-closed verdict. Never creates a mission or touches the repo working tree."""
    args = dict(args or {})
    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    title_s = scrub_secrets(title)[:200]
    goal_s = scrub_secrets(goal)[:8000]

    repos = cfg.get("repos") or {}
    if repo not in repos:
        checks.append(_check("repo_alias", False, f"unknown alias; configured={sorted(repos)}"))
        blockers.append("unknown_repo_alias")
        return _verdict(False, checks, blockers, phase=phase, title=title_s, goal=goal_s, repo=repo)

    checks.append(_check("repo_alias", True, repo))
    repo_cfg = repos[repo]
    repo_path = Path(repo_cfg["path"])

    payload = build_payload_from_args(args)
    if "qa_profile" in payload and payload["qa_profile"] not in (cfg.get("qa_profiles") or {}):
        checks.append(_check("qa_profile", False, f"unknown profile {payload['qa_profile']!r}"))
        blockers.append("unknown_qa_profile")
    elif "qa_profile" in payload:
        checks.append(_check("qa_profile", True, str(payload["qa_profile"])))

    # Classify first (may raise AmbiguousMission / ValueError).
    try:
        plan = classify_mission(title=title_s, goal=goal_s, payload=payload)
        checks.append(_check("classify", True, f"{plan.mode} ({plan.source})"))
    except AmbiguousMission as exc:
        checks.append(_check("classify", False, str(exc)))
        blockers.append("ambiguous_mission")
        return _verdict(False, checks, blockers, phase=phase, title=title_s, goal=goal_s, repo=repo)
    except ValueError as exc:
        checks.append(_check("classify", False, str(exc)))
        blockers.append("invalid_mode")
        return _verdict(False, checks, blockers, phase=phase, title=title_s, goal=goal_s, repo=repo)

    # Never auto-switch AUDIT → DEVELOP
    explicit_mode = payload.get("mode")
    if isinstance(explicit_mode, str) and explicit_mode.strip().upper().replace("-", "_") in (
        "AUDIT", "AUDIT_READ_ONLY", "AUDIT_READONLY", "READONLY", "READ_ONLY",
    ):
        if plan.mode != AUDIT_READ_ONLY:
            checks.append(_check("no_auto_develop", False, f"explicit AUDIT routed to {plan.mode}"))
            blockers.append("auto_mode_switch_refused")
        else:
            checks.append(_check("no_auto_develop", True))

    if plan.mode == AUDIT_READ_ONLY:
        _enforce_audit_fail_closed(
            plan=plan,
            payload=payload,
            args=args,
            title=title_s,
            goal=goal_s,
            repo_path=repo_path,
            cfg=cfg,
            checks=checks,
            blockers=blockers,
        )
    elif plan.mode == DEVELOP:
        if payload.get("edits") is not None and plan.no_modify:
            checks.append(_check("develop_edits", False, "no_modify forbids edits"))
            blockers.append("edits_forbidden")
        else:
            checks.append(_check("develop_ok", True))
        # Baseline probe is soft for DEVELOP (compat) — still surface Git status.
        probe = probe_repo_baseline(repo_path)
        checks.extend(probe["checks"])
        # Do not fail DEVELOP solely on dirty tree; only hard failures (missing repo).
        if "repo_missing" in probe["blockers"]:
            blockers.append("repo_missing")
    elif plan.mode == MONITOR:
        checks.append(_check("monitor_ok", True, "no_modify implied"))
        probe = probe_repo_baseline(repo_path)
        checks.extend(probe["checks"])
        if "repo_missing" in probe["blockers"]:
            blockers.append("repo_missing")

    _reports_outside_repo(cfg.get("data_dir"), repo_path, checks, blockers)

    ok = not blockers
    return _verdict(
        ok,
        checks,
        blockers,
        phase=phase,
        title=title_s,
        goal=goal_s,
        repo=repo,
        plan=plan,
        payload=payload,
    )


def _enforce_audit_fail_closed(
    *,
    plan: MissionPlan,
    payload: dict[str, Any],
    args: Mapping[str, Any],
    title: str,
    goal: str,
    repo_path: Path,
    cfg: Mapping[str, Any],
    checks: list[dict[str, Any]],
    blockers: list[str],
) -> None:
    # Explicit dual requirement
    mode_ok = str(payload.get("mode") or "").strip().upper().replace("-", "_") in (
        "AUDIT_READ_ONLY", "AUDIT", "AUDIT_READONLY", "READONLY", "READ_ONLY",
    )
    nm_ok = _truthy_no_modify(payload) or _truthy_no_modify(args)
    if not mode_ok:
        checks.append(_check("audit_mode_required", False, "mode=AUDIT_READ_ONLY required"))
        blockers.append("audit_mode_required")
    else:
        checks.append(_check("audit_mode_required", True, "AUDIT_READ_ONLY"))
    if not nm_ok:
        checks.append(_check("audit_no_modify_required", False, "no_modify=true required"))
        blockers.append("audit_no_modify_required")
    else:
        checks.append(_check("audit_no_modify_required", True))

    # Contradictory / mutating args
    for key in AUDIT_FORBIDDEN_ARGS:
        if key in payload and payload[key] not in (None, "", False):
            checks.append(_check("audit_no_mutate_args", False, f"forbidden arg: {key}"))
            blockers.append(f"forbidden_arg_{key}")
    if "edits" not in payload and "commit_message" not in payload:
        checks.append(_check("audit_no_mutate_args", True))

    if plan.allow_edit or plan.allow_commit:
        checks.append(_check("audit_capabilities", False, "edit/commit must be denied"))
        blockers.append("audit_caps_leak")
    else:
        checks.append(_check("audit_capabilities", True, "read+qa only"))

    import re
    if re.search(AUDIT_FORBIDDEN_GOAL, f"{title}\n{goal}") and mode_ok:
        # Explicit mode wins for classification, but contradictory develop language is still refused fail-closed.
        checks.append(_check("audit_goal_contradiction", False, "develop/mutate language with AUDIT"))
        blockers.append("audit_goal_contradiction")
    else:
        checks.append(_check("audit_goal_contradiction", True))

    probe = probe_repo_baseline(repo_path)
    checks.extend(probe["checks"])
    for b in probe["blockers"]:
        if b not in blockers:
            blockers.append(b)

    hints = payload.get("files_hint") or []
    if isinstance(hints, list):
        _validate_files_hint(repo_path, hints, checks, blockers)
    elif hints:
        checks.append(_check("files_hint", False, "must be array"))
        blockers.append("files_hint_invalid")


def _verdict(
    ok: bool,
    checks: list[dict[str, Any]],
    blockers: list[str],
    *,
    phase: str,
    title: str,
    goal: str,
    repo: str,
    plan: MissionPlan | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "schema": SCHEMA,
        "ok": ok,
        "verdict": "PASS" if ok else "REFUSED",
        "phase": phase,
        "mission_created": False,
        "would_queue": False,
        "worker_launched": False,
        "target_repo_modified": False,
        "title": title,
        "goal": goal[:500],
        "repo": repo,
        "blockers": blockers,
        "checks": checks,
        "engine_version": _engine_version(),
    }
    if plan is not None:
        out.update({
            "mode": plan.mode,
            "mode_reason": plan.reason,
            "mode_source": plan.source,
            "no_modify": plan.no_modify,
            "capabilities": sorted(plan.capabilities),
            "require_integrity": plan.require_integrity,
            "allow_edit": plan.allow_edit,
        })
    if payload is not None:
        out["payload_keys"] = sorted(payload.keys())
    return out


def _engine_version() -> str:
    try:
        from . import __version__
        return __version__
    except Exception:  # noqa: BLE001
        return "unknown"


def assert_audit_exec_gate(m: Mapping[str, Any], plan: MissionPlan, cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Re-run fail-closed checks immediately before AUDIT execution. Raises ValidationRefused."""
    if plan.mode != AUDIT_READ_ONLY:
        raise ValidationRefused("not_audit", f"exec gate called for mode {plan.mode}")
    if plan.allow_edit or plan.allow_commit:
        raise ValidationRefused("audit_caps_leak", "AUDIT must deny edit/commit")
    payload = dict(m.get("payload") or {})
    checks: list[dict[str, Any]] = []
    mode_raw = str(payload.get("mode") or "").strip().upper().replace("-", "_")
    if mode_raw not in ("AUDIT_READ_ONLY", "AUDIT", "AUDIT_READONLY", "READONLY", "READ_ONLY"):
        raise ValidationRefused(
            "audit_mode_required",
            "pre-exec requires payload.mode=AUDIT_READ_ONLY",
            checks=[_check("audit_mode_required", False, repr(payload.get("mode")))],
        )
    checks.append(_check("audit_mode_required", True))
    if not _truthy_no_modify(payload):
        raise ValidationRefused(
            "audit_no_modify_required",
            "pre-exec requires payload.no_modify=true",
            checks=[_check("audit_no_modify_required", False)],
        )
    checks.append(_check("audit_no_modify_required", True))
    if payload.get("edits") or payload.get("commit_message"):
        raise ValidationRefused(
            "forbidden_arg_edits",
            "AUDIT_READ_ONLY forbids edits/commit_message at execution",
            checks=[_check("audit_no_mutate_args", False)],
        )
    checks.append(_check("audit_no_mutate_args", True))

    repo_key = str(m.get("repo") or "")
    repo_cfg = (cfg.get("repos") or {}).get(repo_key)
    if not repo_cfg:
        raise ValidationRefused("unknown_repo_alias", f"unknown repo {repo_key!r}")
    repo_path = Path(repo_cfg["path"])
    probe = probe_repo_baseline(repo_path)
    checks.extend(probe["checks"])
    if not probe["ok"]:
        raise ValidationRefused(
            "integrity_unavailable",
            f"AUDIT refused: integrity/Git baseline unavailable ({probe['blockers']})",
            checks=checks,
        )
    hints = payload.get("files_hint") or []
    blockers: list[str] = []
    if isinstance(hints, list) and hints:
        _validate_files_hint(repo_path, hints, checks, blockers)
        if blockers:
            raise ValidationRefused(blockers[0], f"files_hint refused: {blockers}", checks=checks)
    _reports_outside_repo(cfg.get("data_dir"), repo_path, checks, blockers)
    if blockers:
        raise ValidationRefused(blockers[0], f"reports path refused: {blockers}", checks=checks)
    return {
        "schema": SCHEMA,
        "ok": True,
        "verdict": "PASS",
        "phase": "pre_exec",
        "blockers": [],
        "checks": checks,
        "pre_exec_baseline": probe,
        "mode": AUDIT_READ_ONLY,
        "no_modify": True,
    }
