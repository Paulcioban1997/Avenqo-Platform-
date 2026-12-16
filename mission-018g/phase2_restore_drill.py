import hashlib, json, sys
from pathlib import Path
# Isolate import path
sys.path = [r"C:\Users\paulm\PMC-backups\restore-drill-v403-20261216\app"] + [p for p in sys.path if "PMC-AI" not in p and "pmc-ai" not in p.lower() and "PMC-backups" not in p]
import pmc_ai
assert pmc_ai.__version__ == "4.0.2", pmc_ai.__version__
assert "restore-drill" in pmc_ai.__file__.replace("\\","/")
from pmc_ai.state import Store
store = Store(r"C:\Users\paulm\PMC-backups\restore-drill-v403-20261216\data\queue.sqlite3")
n = len(store.list(limit=100))
print("missions", n)
h1 = hashlib.sha256(Path(r"C:\Users\paulm\PMC-backups\restore-drill-v403-20261216\app\pmc_ai\__init__.py").read_bytes()).hexdigest()
h2 = hashlib.sha256(Path(r"C:\Users\paulm\PMC-AI-Engineering-V4\app\pmc_ai\__init__.py").read_bytes()).hexdigest()
secrets = sorted(p.name for p in Path(r"C:\Users\paulm\PMC-backups\restore-drill-v403-20261216\data\secrets").glob("*.dpapi"))
exp = list(Path(r"C:\Users\paulm\PMC-backups\pre-v403-20261216-100548\n8n").glob("*Mission_015*export.json"))
out = {
  "ok": n == 11 and pmc_ai.__version__ == "4.0.2" and h1 == h2,
  "restored_version": pmc_ai.__version__,
  "pmc_ai_file": pmc_ai.__file__,
  "missions": n,
  "init_hash_match_live": h1 == h2,
  "secrets_filenames": secrets,
  "n8n_015_export": [p.name for p in exp],
  "backup_path": r"C:\Users\paulm\PMC-backups\pre-v403-20261216-100548",
  "drill_path": r"C:\Users\paulm\PMC-backups\restore-drill-v403-20261216",
}
Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\phase2-restore-drill.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print(json.dumps(out, indent=2))
assert out["ok"], out
