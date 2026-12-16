import json
import sqlite3
from pathlib import Path

db = Path(__file__).with_name("database.sqlite")
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
cur = con.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
print("TABLES", tables)

cols = [c[1] for c in cur.execute("PRAGMA table_info(workflow_entity)").fetchall()]
print("workflow_entity cols", cols)
row = cur.execute("SELECT * FROM workflow_entity WHERE id='PMCAutonomous015'").fetchone()
data = dict(zip(cols, row))
for k in ("id", "name", "active", "versionId", "activeVersionId", "versionCounter", "triggerCount", "updatedAt"):
    if k in data:
        print(f"{k}={data.get(k)!r}")

for t in tables:
    if "version" in t.lower() or t.startswith("workflow"):
        tcols = [c[1] for c in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        print(f"TBL {t}: {tcols}")

# Look for workflow_history / workflow_version rows
for t in tables:
    if "history" in t.lower() or t in ("workflow_history", "workflow_version", "shared_workflow"):
        try:
            n = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"COUNT {t}={n}")
            sample = cur.execute(f"SELECT * FROM {t} LIMIT 3").fetchall()
            print(f"SAMPLE {t}", sample[:1])
        except Exception as e:
            print("ERR", t, e)

# Extract Code node allowlist from workflow_entity.nodes (draft surface)
nodes = data.get("nodes")
if isinstance(nodes, str):
    nodes = json.loads(nodes)
for n in nodes or []:
    if n.get("type") == "n8n-nodes-base.code":
        code = (n.get("parameters") or {}).get("jsCode") or ""
        print("ENTITY_CODE_HAS_validate_mission", "validate_mission" in code)
        idx = code.find("allowed=")
        print("ENTITY_ALLOWED_SNIP", code[idx:idx+500] if idx >= 0 else "none")

con.close()
