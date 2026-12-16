import sqlite3
from pathlib import Path
p = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-work\database-after-fix.sqlite")
if not p.exists():
    import subprocess
    subprocess.check_call(["docker","run","--rm","-v","pmc_n8n_data:/data","-v",r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-work:/patch","alpine","cp","/data/database.sqlite","/patch/database-after-fix.sqlite"])
c=sqlite3.connect(p)
nodes=c.execute("select nodes from workflow_entity where id='PMCAutonomous015'").fetchone()[0]
active=c.execute("select active from workflow_entity where id='PMCAutonomous015'").fetchone()[0]
print({"validate_mission": "validate_mission" in nodes, "active": active})
