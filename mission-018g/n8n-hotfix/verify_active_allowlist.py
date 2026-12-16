import json
import sqlite3
from pathlib import Path

db = Path(__file__).with_name("database-live-after.sqlite")
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
cur = con.cursor()
ent = cur.execute(
    "SELECT versionId, activeVersionId, nodes, active FROM workflow_entity WHERE id='PMCAutonomous015'"
).fetchone()
pub = cur.execute(
    "SELECT publishedVersionId FROM workflow_published_version WHERE workflowId='PMCAutonomous015'"
).fetchone()[0]
hist = cur.execute(
    "SELECT nodes FROM workflow_history WHERE workflowId=? AND versionId=?",
    ("PMCAutonomous015", ent[1]),
).fetchone()[0]

def check(blob: str) -> dict:
    return {
        "validate": ('"validate"' in blob) or ("'validate'" in blob),
        "validate_mission": "validate_mission" in blob,
        "prevalidate": "prevalidate" in blob,
    }

entity_ops = check(ent[2] or "")
hist_ops = check(hist or "")
# stricter: parse Code node allowed array
nodes = json.loads(hist)


def allowed_from(nodes):
    for n in nodes:
        if n.get("type") == "n8n-nodes-base.code":
            code = (n.get("parameters") or {}).get("jsCode") or ""
            start = code.find("allowed=[")
            end = code.find("];", start)
            return code[start:end + 1]
    return ""

allowed = allowed_from(nodes)
out = {
    "active": bool(ent[3]),
    "versionId": ent[0],
    "activeVersionId": ent[1],
    "publishedVersionId": pub,
    "aligned": ent[0] == ent[1] == pub,
    "entity_ops": entity_ops,
    "active_history_ops": hist_ops,
    "allowed_snippet": allowed[:400],
    "ok": bool(ent[3])
    and ent[0] == ent[1] == pub
    and hist_ops["validate_mission"]
    and hist_ops["prevalidate"]
    and ("\"validate\"" in allowed or "'validate'" in allowed),
}
Path(__file__).with_name("verify-active-result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
print(json.dumps(out, indent=2))
raise SystemExit(0 if out["ok"] else 1)
