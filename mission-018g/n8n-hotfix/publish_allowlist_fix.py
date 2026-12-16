"""Patch PMCAutonomous015 Code-node allowlist and publish a new active local version."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).with_name("database.sqlite")
OUT = Path(__file__).with_name("publish-result.json")
WF_ID = "PMCAutonomous015"
OPS = ['"validate"', '"validate_mission"', '"prevalidate"']


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def patch_nodes(nodes_raw):
    nodes = json.loads(nodes_raw) if isinstance(nodes_raw, str) else json.loads(json.dumps(nodes_raw))
    changed = False
    for n in nodes:
        params = n.get("parameters") or {}
        if n.get("type") == "n8n-nodes-base.code" and "jsCode" in params:
            code = params["jsCode"]
            if "validate_mission" not in code:
                if '"submit_mission"' in code:
                    code = code.replace(
                        '"submit_mission"',
                        '"submit_mission", "validate", "validate_mission", "prevalidate"',
                        1,
                    )
                elif "'submit_mission'" in code:
                    code = code.replace(
                        "'submit_mission'",
                        "'submit_mission', 'validate', 'validate_mission', 'prevalidate'",
                        1,
                    )
                else:
                    raise RuntimeError("submit_mission not found in allowlist")
                params["jsCode"] = code
                n["parameters"] = params
                changed = True
            # form description optional
        if n.get("type") == "n8n-nodes-base.formTrigger":
            desc = params.get("formDescription") or ""
            if "validate_mission" not in desc:
                for token in ("submit_mission", "submit|submit_mission"):
                    if token in desc:
                        desc = desc.replace(token, token + "|validate|validate_mission|prevalidate", 1)
                        break
                else:
                    desc = (desc + " Ops V4.0.3: validate|validate_mission|prevalidate (no queue).").strip()
                params["formDescription"] = desc
                n["parameters"] = params
                changed = True
    if not changed and "validate_mission" not in json.dumps(nodes):
        raise RuntimeError("no allowlist change applied")
    return nodes


def has_validate(nodes) -> bool:
    blob = json.dumps(nodes)
    return all(op.strip('"') in blob for op in ("validate", "validate_mission", "prevalidate"))


def main() -> None:
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cols = [c[1] for c in cur.execute("PRAGMA table_info(workflow_entity)").fetchall()]
    row = cur.execute(f"SELECT {', '.join(cols)} FROM workflow_entity WHERE id=?", (WF_ID,)).fetchone()
    ent = dict(zip(cols, row))
    old_vid = ent["activeVersionId"] or ent["versionId"]
    old_nodes = ent["nodes"]
    connections = ent["connections"]
    name = ent["name"]

    # Baseline evidence
    old_hist = cur.execute(
        "SELECT nodes FROM workflow_history WHERE workflowId=? AND versionId=?",
        (WF_ID, old_vid),
    ).fetchone()
    before = {
        "entity_has_validate_mission": "validate_mission" in (old_nodes or ""),
        "history_active_has_validate_mission": bool(old_hist and "validate_mission" in (old_hist[0] or "")),
        "versionId": ent["versionId"],
        "activeVersionId": ent["activeVersionId"],
        "publishedVersionId": None,
        "versionCounter": ent.get("versionCounter"),
    }
    pub = cur.execute(
        "SELECT publishedVersionId FROM workflow_published_version WHERE workflowId=?",
        (WF_ID,),
    ).fetchone()
    before["publishedVersionId"] = pub[0] if pub else None

    new_nodes = patch_nodes(old_nodes)
    assert has_validate(new_nodes), "patched nodes missing ops"
    new_vid = str(uuid.uuid4())
    now = utc_now()
    nodes_s = json.dumps(new_nodes, ensure_ascii=False)
    # connections may already be str
    conn_s = connections if isinstance(connections, str) else json.dumps(connections, ensure_ascii=False)

    # Insert new history version (published snapshot)
    hist_cols = [c[1] for c in cur.execute("PRAGMA table_info(workflow_history)").fetchall()]
    # Required: versionId, workflowId, authors, createdAt, updatedAt, nodes, connections
    cur.execute(
        """
        INSERT INTO workflow_history
          (versionId, workflowId, authors, createdAt, updatedAt, nodes, connections, name, autosaved, description, nodeGroups, settings)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            new_vid,
            WF_ID,
            "PMC Mission 018-G Hotfix",
            now,
            now,
            nodes_s,
            conn_s,
            name,
            ent.get("description"),
            ent.get("nodeGroups") or "[]",
            ent.get("settings") if isinstance(ent.get("settings"), str) else json.dumps(ent.get("settings") or {}),
        ),
    )

    # Update entity draft+pointers to new published version
    new_counter = int(ent.get("versionCounter") or 0) + 1
    cur.execute(
        """
        UPDATE workflow_entity
        SET nodes=?, versionId=?, activeVersionId=?, versionCounter=?, updatedAt=?
        WHERE id=?
        """,
        (nodes_s, new_vid, new_vid, new_counter, now, WF_ID),
    )

    # Published version pointer
    if pub:
        cur.execute(
            "UPDATE workflow_published_version SET publishedVersionId=?, updatedAt=? WHERE workflowId=?",
            (new_vid, now, WF_ID),
        )
    else:
        cur.execute(
            "INSERT INTO workflow_published_version (workflowId, publishedVersionId, createdAt, updatedAt) VALUES (?,?,?,?)",
            (WF_ID, new_vid, now, now),
        )

    # Publish history event
    max_id = cur.execute("SELECT COALESCE(MAX(id),0) FROM workflow_publish_history").fetchone()[0]
    cur.execute(
        """
        INSERT INTO workflow_publish_history (id, workflowId, versionId, event, userId, createdAt)
        VALUES (?, ?, ?, 'activated', ?, ?)
        """,
        (int(max_id) + 1, WF_ID, new_vid, "018g-hotfix", now),
    )

    # Also patch old history row? Keep immutable; new version is the active one.
    con.commit()

    # Verify
    ent2 = cur.execute(
        "SELECT versionId, activeVersionId, versionCounter, nodes FROM workflow_entity WHERE id=?",
        (WF_ID,),
    ).fetchone()
    hist2 = cur.execute(
        "SELECT nodes FROM workflow_history WHERE workflowId=? AND versionId=?",
        (WF_ID, ent2[1]),
    ).fetchone()[0]
    pub2 = cur.execute(
        "SELECT publishedVersionId FROM workflow_published_version WHERE workflowId=?",
        (WF_ID,),
    ).fetchone()[0]

    def allowed_ops(nodes_blob: str) -> list[str]:
        nodes = json.loads(nodes_blob)
        for n in nodes:
            if n.get("type") == "n8n-nodes-base.code":
                code = (n.get("parameters") or {}).get("jsCode") or ""
                start = code.find("allowed=[")
                end = code.find("];", start)
                chunk = code[start:end + 1] if start >= 0 and end > start else ""
                # extract quoted tokens
                import re
                return re.findall(r'["\']([a-z0-9_]+)["\']', chunk)
        return []

    hist_ops = allowed_ops(hist2 or "[]")
    ent_ops = allowed_ops(ent2[3] or "[]")
    needed = {"validate", "validate_mission", "prevalidate"}
    after = {
        "versionId": ent2[0],
        "activeVersionId": ent2[1],
        "publishedVersionId": pub2,
        "versionCounter": ent2[2],
        "entity_ops_has_needed": needed.issubset(set(ent_ops)),
        "active_history_ops_has_needed": needed.issubset(set(hist_ops)),
        "active_history_ops": hist_ops,
        "old_versionId": old_vid,
        "new_versionId": new_vid,
        "pointers_aligned": ent2[0] == ent2[1] == pub2 == new_vid,
    }
    result = {"before": before, "after": after, "ok": all([
        after["entity_ops_has_needed"],
        after["active_history_ops_has_needed"],
        after["pointers_aligned"],
    ])}
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    # Save patched export for evidence
    export = {"id": WF_ID, "name": name, "activeVersionId": new_vid, "nodes": new_nodes}
    Path(__file__).with_name("PMCAutonomous015-published-hotfix.json").write_text(
        json.dumps(export, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    con.close()
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
