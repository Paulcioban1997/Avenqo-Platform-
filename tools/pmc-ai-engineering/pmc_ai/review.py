"""Deterministic review gate run on every mission diff before anything can be published."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

from . import git_ops
from .scrub import contains_secret, is_secret_path

_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*\.py$|\.(test|spec)\.[jt]sx?$")
_DISABLE = re.compile(
    r"@pytest\.mark\.(?:skip|xfail)|pytest\.(?:skip|xfail)\(|@unittest\.skip|\b(?:it|test|describe)\.(?:skip|todo)\b|\bxit\(|\bxdescribe\(|"
    r"\bcontinue-on-error:\s*true|--no-verify|\|\|\s*true\b"
)
_PROD = re.compile(r"(?i)\b(?:api|www)\.avenqo\.ca\b|\bfisqora\b")


def review_diff(workdir: Path, base: str, head: str, *, max_diff_lines: int, protected_paths: list[str]) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    stat = git_ops.diff_stat(workdir, base, head)
    if not stat:
        return {"passed": False, "findings": [{"level": "error", "rule": "empty_diff", "detail": "mission produced no changes"}], "files": []}
    total = sum(r["added"] + r["deleted"] for r in stat)
    if total > max_diff_lines:
        findings.append({"level": "error", "rule": "diff_too_large", "detail": f"{total} changed lines > limit {max_diff_lines}"})
    for status, path in git_ops.name_status(workdir, base, head):
        if status == "D" and _TEST_PATH.search(path):
            findings.append({"level": "error", "rule": "test_deleted", "detail": path})
        if status != "D" and is_secret_path(path):
            findings.append({"level": "error", "rule": "secret_file", "detail": path})
        if any(fnmatch.fnmatch(path, pat) for pat in protected_paths):
            findings.append({"level": "error", "rule": "protected_path", "detail": f"{path} requires an owner-made change"})
    patch = git_ops.git(workdir, "diff", "--no-color", "-U0", f"{base}..{head}")
    cur = ""
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            if contains_secret(body):
                findings.append({"level": "error", "rule": "secret_in_diff", "detail": f"{cur}: credential-like text added"})
            if _TEST_PATH.search(cur) or cur.startswith(".github/"):
                if _DISABLE.search(body):
                    findings.append({"level": "error", "rule": "test_or_ci_disabled", "detail": f"{cur}: {body.strip()[:80]}"})
            if _PROD.search(body) and not cur.startswith("docs/"):
                findings.append({"level": "warn", "rule": "production_reference", "detail": f"{cur}: {body.strip()[:80]}"})
    passed = not any(f["level"] == "error" for f in findings)
    return {"passed": passed, "findings": findings[:50], "files": stat, "changed_lines": total}
