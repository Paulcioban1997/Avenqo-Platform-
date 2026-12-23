"""Offline self-check run by the updater after swapping code. Needs no config, network or secrets."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path


def run() -> int:
    from . import __version__
    from .edit_engine import EditError, apply_edits
    from .scrub import scrub_secrets
    from .state import Store

    results = {}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
        apply_edits(root, [{"op": "replace", "path": "a.txt", "search": "two", "replace": "2"}])
        results["edit_engine"] = (root / "a.txt").read_text() == "one\n2\n"
        try:
            apply_edits(root, [{"op": "create", "path": ".env", "content": "x"}])
            results["secret_path_blocked"] = False
        except EditError:
            results["secret_path_blocked"] = True
        s = Store(root / "q.sqlite3")
        try:
            mid = s.submit(title="t", goal="g", repo="r")
            results["queue"] = s.claim("w")["id"] == mid
        finally:
            s.close()
        results["scrub"] = "sk-" + "a" * 30 not in scrub_secrets("k sk-" + "a" * 30)
    ok = all(results.values())
    print(json.dumps({"selftest": "ok" if ok else "FAILED", "version": __version__, "checks": results}))
    return 0 if ok else 1
