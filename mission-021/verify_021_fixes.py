from pathlib import Path
from unittest.mock import patch

from pmc_ai import git_ops
from pmc_ai.context_engine import build_context
from pmc_ai.engines import workspace
from pmc_ai.engines.adapters import AiderEngine, build_prompt
from pmc_ai.engines.common import EngineTask

wt = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4\data\work\m-3fa585abd249")
with patch.object(
    workspace,
    "_git_bytes",
    side_effect=git_ops.GitError("git ls-files --others failed rc=128: (no stderr/stdout)"),
):
    assert workspace.strip_artifacts(wt) == []
print("strip_artifacts_ok")

pack = build_context(
    wt,
    query="Enterprise Intelligence dashboard frontend web loading empty",
    time_budget_s=8.0,
    token_budget=4000,
    max_files=15,
)
paths = [f["path"] for f in pack.files]
print("context_top", paths[:10])
assert any("enterprise-intelligence" in p and p.startswith("web/") for p in paths), paths
print("context_ok")

task = EngineTask(
    mission_id="t",
    goal="fix EI",
    workdir=wt,
    files_hint=["web/src/app/enterprise-intelligence/page.tsx"],
    context=pack.render(),
)
prompt = build_prompt(task)
assert "web/src/" in prompt and "Never invent" in prompt
print("prompt_ok")

av = AiderEngine(
    {
        "models": ["qwen2.5-coder:7b"],
        "endpoint": {"kind": "ollama", "base_url": "http://127.0.0.1:11434", "local": True},
    },
    installed=lambda: {"qwen2.5-coder:7b"},
).detect(force=True)
print("aider", av.available, av.path)
assert av.available
print("ALL_OK")
