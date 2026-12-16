import json
import sqlite3
import subprocess
from pathlib import Path

out = Path(__file__).resolve().parent
db = r"C:\Users\paulm\PMC-AI-Engineering-V4\data\queue.sqlite3"
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
row = dict(con.execute("SELECT * FROM missions WHERE id='m-3fa585abd249'").fetchone())
cp = json.loads(row["checkpoint"] or "{}")
ev = [dict(e) for e in con.execute("SELECT * FROM events WHERE mission_id='m-3fa585abd249' ORDER BY id")]
locks = [dict(x) for x in con.execute("SELECT * FROM locks")]
con.close()
wt = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4\data\work\m-3fa585abd249")


def run(*a):
    r = subprocess.run(["git", *a], cwd=str(wt), capture_output=True, text=True)
    return {"rc": r.returncode, "out": (r.stdout or "")[:500], "err": (r.stderr or "")[:300]}


ls = subprocess.run(["git", "ls-files"], cwd=str(wt), capture_output=True, text=True)
others = subprocess.run(
    ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=str(wt), capture_output=True
)
events = []
for e in ev:
    d = e.get("data")
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except Exception:
            pass
    events.append({"ts": e["ts"], "kind": e["kind"], "data": d})

ro = {
    "mission_id": "m-3fa585abd249",
    "status": row["status"],
    "stage": row["stage"],
    "attempts": row["attempts"],
    "max_attempts": row["max_attempts"],
    "lease_owner": row["lease_owner"],
    "lease_expires": row["lease_expires"],
    "last_error": row["last_error"],
    "prev_status": row["prev_status"],
    "workdir": str(wt),
    "workdir_exists": wt.exists(),
    "git": {
        "head": run("rev-parse", "HEAD"),
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "status_sb": run("status", "-sb"),
        "ls_files_n": len(ls.stdout.splitlines()),
        "others_rc": others.returncode,
    },
    "locks": locks,
    "events": events,
    "checkpoint_keys": sorted(cp.keys()),
    "safe_ro": row["status"] == "FAILED" and not row["lease_owner"] and not locks,
}
for k in ("engine", "engine_state", "qa", "attempt_results", "engine_attempts", "base", "integrity_before", "workdir"):
    if k in cp:
        ro["cp_" + k] = cp[k]
(out / "ro-inspect-m-3fa585abd249.json").write_text(json.dumps(ro, indent=2, default=str), encoding="utf-8")
print("status", ro["status"], "safe_ro", ro["safe_ro"])
print("ls_files", ro["git"]["ls_files_n"], "others_rc", ro["git"]["others_rc"])
print("last_error", (ro["last_error"] or "")[:500])
print("event_kinds", [e["kind"] for e in events])
print("engine_state", json.dumps(cp.get("engine_state") or {}, indent=2, default=str)[:4000])
