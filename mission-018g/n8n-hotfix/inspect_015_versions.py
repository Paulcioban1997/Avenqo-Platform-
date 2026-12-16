import json
import sqlite3
from pathlib import Path

db = Path(__file__).with_name("database.sqlite")
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
cur = con.cursor()

print("=== workflow_published_version ===")
for row in cur.execute(
    "SELECT * FROM workflow_published_version WHERE workflowId='PMCAutonomous015'"
):
    print(row)

print("=== workflow_publish_history ===")
for row in cur.execute(
    "SELECT id, workflowId, versionId, event, createdAt FROM workflow_publish_history WHERE workflowId='PMCAutonomous015' ORDER BY id"
):
    print(row)

print("=== workflow_history for PMCAutonomous015 ===")
hcols = [c[1] for c in cur.execute("PRAGMA table_info(workflow_history)").fetchall()]
print("cols", hcols)
rows = cur.execute(
    "SELECT versionId, createdAt, updatedAt, autosaved, name FROM workflow_history WHERE workflowId='PMCAutonomous015' ORDER BY createdAt"
).fetchall()
for r in rows:
    print(r)

ent = cur.execute(
    "SELECT versionId, activeVersionId, versionCounter, updatedAt FROM workflow_entity WHERE id='PMCAutonomous015'"
).fetchone()
print("ENTITY versionId/activeVersionId/counter/updatedAt", ent)

# Compare allowlist in each history version vs entity
def allow_snip(nodes_raw):
    nodes = json.loads(nodes_raw) if isinstance(nodes_raw, str) else nodes_raw
    for n in nodes or []:
        if n.get("type") == "n8n-nodes-base.code":
            code = (n.get("parameters") or {}).get("jsCode") or ""
            has = "validate_mission" in code
            idx = code.find("allowed=")
            snip = code[idx : idx + 280] if idx >= 0 else ""
            return has, snip, n.get("name")
    return None, "", None

nodes_e = cur.execute("SELECT nodes FROM workflow_entity WHERE id='PMCAutonomous015'").fetchone()[0]
has_e, snip_e, name_e = allow_snip(nodes_e)
print("ENTITY code node", name_e, "has_validate", has_e)
print("ENTITY snip", snip_e)

for vid, created, updated, autosaved, name in rows:
    nodes = cur.execute(
        "SELECT nodes FROM workflow_history WHERE workflowId=? AND versionId=?",
        ("PMCAutonomous015", vid),
    ).fetchone()[0]
    has, snip, nname = allow_snip(nodes)
    mark = ""
    if vid == ent[0]:
        mark += " [versionId]"
    if vid == ent[1]:
        mark += " [activeVersionId]"
    print(f"HISTORY {vid}{mark} autosaved={autosaved} has_validate={has} node={nname}")
    print("  snip", snip[:200])

con.close()
