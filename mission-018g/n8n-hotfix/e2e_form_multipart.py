import json, urllib.request
from pathlib import Path

payload = {
  "op": "validate_mission",
  "args": {
    "title": "018G hotfix form E2E",
    "goal": "Read-only findings only. Do not modify.",
    "repo": "pmc-validation-scratch",
    "mode": "AUDIT_READ_ONLY",
    "no_modify": True,
  },
}
boundary = "----PMC018GHotfix"
body = (
  f"--{boundary}\r\n"
  f'Content-Disposition: form-data; name="payload_json"\r\n\r\n'
  f"{json.dumps(payload)}\r\n"
  f"--{boundary}--\r\n"
).encode()
req = urllib.request.Request(
  "http://127.0.0.1:5678/form/pmc-autonomous-015",
  data=body,
  method="POST",
  headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
)
out = {}
try:
  with urllib.request.urlopen(req, timeout=60) as resp:
    out = {"status": resp.status, "body": resp.read()[:1500].decode("utf-8", "replace")}
except Exception as e:
  import urllib.error
  if isinstance(e, urllib.error.HTTPError):
    out = {"status": e.code, "body": e.read()[:1500].decode("utf-8", "replace")}
  else:
    out = {"error": type(e).__name__, "msg": str(e)[:300]}
Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\n8n-hotfix\e2e-form-multipart.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print(json.dumps(out, indent=2)[:2000])
