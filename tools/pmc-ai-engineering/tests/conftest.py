import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pmc_ai.state import Store  # noqa: E402


class FakeClock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def store(tmp_path, clock):
    return Store(tmp_path / "q.sqlite3", clock=clock)


def run_git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout


@pytest.fixture
def git_origin(tmp_path):
    """A bare 'GitHub' remote plus a working clone with an integration branch and a small Python project."""
    bare = tmp_path / "remote.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "integration/test", str(bare))
    seed = tmp_path / "seed"
    run_git(tmp_path, "clone", "-q", str(bare), str(seed))
    run_git(seed, "checkout", "-q", "-b", "integration/test")
    (seed / "app").mkdir()
    (seed / "app" / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (seed / "tests").mkdir()
    (seed / "tests" / "test_calc.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parents[1]))\nfrom app.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8")
    run_git(seed, "add", "-A")
    run_git(seed, "commit", "-q", "-m", "seed")
    run_git(seed, "push", "-q", "origin", "integration/test")
    return {"bare": bare, "seed": seed}


def make_cfg(tmp_path, repo_path, extra=None):
    from pmc_ai.config import DEFAULTS, _merge, validate
    cfg = _merge(DEFAULTS, {
        **LOCAL_BARE_DEPLOY,
        "data_dir": str(tmp_path / "data"),
        "repos": {"proj": {"path": str(repo_path), "base_ref": "origin/integration/test", "integration_branch": "integration/test",
                           "github_repo": "owner/proj"}},
        "qa_profiles": {"unit": [{"name": "pytest", "argv": ["{python}", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], "timeout_s": 120}],
                        "fail": [{"name": "boom", "argv": ["{python}", "-c", "import sys; sys.exit(3)"]}]},
        "models": [
            {"name": "small-local", "provider": "ollama", "tier": "S"},
            {"name": "mid-local", "provider": "ollama", "tier": "M"},
            {"name": "big-local", "provider": "ollama", "tier": "L", "heavy": True},
            {"name": "codex", "provider": "codex", "tier": "XL", "external": True},
        ],
    })
    if extra:
        cfg = _merge(cfg, extra)
    return validate(cfg)


LOCAL_BARE_DEPLOY = {"publish": {"deploy_mode": "fast_forward", "allow_direct_integration_push": True}}


@pytest.fixture(autouse=True)
def _no_real_github_token(monkeypatch):
    """Unit tests must never be able to reach the real GitHub API, even on a developer machine that has a token."""
    monkeypatch.delenv("PMC_GITHUB_TOKEN", raising=False)
