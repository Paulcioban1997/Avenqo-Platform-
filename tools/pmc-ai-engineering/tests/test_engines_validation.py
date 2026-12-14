"""Change validation and isolated attempt worktrees. REAL git, no engine involved."""
import pytest

from conftest import run_git
from engine_fakes import commit_in, fake_secret
from pmc_ai import git_ops
from pmc_ai.engines import workspace as ws

pytestmark = pytest.mark.real_git


@pytest.fixture
def env(tmp_path, git_origin):
    seed = git_origin["seed"]
    root = ws.attempts_root(tmp_path / "data")
    wt, base = ws.create_attempt(seed, root, "m-test", 1)
    return {"seed": seed, "root": root, "wt": wt, "base": base}


def validate(env, **kw):
    return ws.validate_changes(env["wt"], env["base"], **kw)


def rules(rep):
    return {v.rule for v in rep.violations}


def test_attempt_worktree_is_isolated_and_removable(env):
    (env["wt"] / "app" / "calc.py").write_text("changed\n")
    assert "a - b" in (env["seed"] / "app" / "calc.py").read_text()          # mission worktree untouched
    assert (env["wt"] / ".git").exists() and env["wt"].parent == env["root"]
    ws.remove_attempt(env["seed"], env["root"], env["wt"])
    assert not env["wt"].exists()
    assert "m-test-a1" not in run_git(env["seed"], "worktree", "list")


def test_remove_attempt_refuses_paths_outside_root(env, tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    with pytest.raises(git_ops.GitError):
        ws.remove_attempt(env["seed"], env["root"], victim)
    assert victim.exists()


def test_no_change_is_rejected(env):
    rep = validate(env)
    assert not rep.ok and rules(rep) == {"no_change"}


def test_valid_change_passes_and_reports_files(env):
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    rep = validate(env)
    assert rep.ok and rep.changed_files == ["app/calc.py"] and rep.diff_lines == 2


def test_allowed_paths_and_protected_paths(env):
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (env["wt"] / "docs").mkdir()
    (env["wt"] / "docs" / "x.md").write_text("hello\n")
    assert rules(validate(env, allowed_paths=["app/"])) == {"path_not_allowed"}
    assert validate(env, allowed_paths=["app/", "docs/*.md"]).ok
    assert rules(validate(env, protected_paths=["docs/*"])) == {"protected_path"}


def test_secret_file_and_secret_in_diff_are_rejected(env):
    (env["wt"] / ".env").write_text("A=1\n")
    assert "secret_file" in rules(validate(env))
    (env["wt"] / ".env").unlink()
    (env["wt"] / "app" / "cfg.py").write_text(f'TOKEN = "{fake_secret()}"\n')
    assert "secret_in_diff" in rules(validate(env))


def test_utf8_without_bom_enforced(env):
    (env["wt"] / "app" / "new.py").write_bytes(b"\xef\xbb\xbfx = 1\n")
    assert rules(validate(env)) == {"bom_introduced"}
    (env["wt"] / "app" / "new.py").write_bytes(b"x = \xff\xfe\n")
    assert rules(validate(env)) == {"not_utf8"}


def test_existing_bom_must_be_preserved(tmp_path, git_origin):
    seed = git_origin["seed"]
    commit_in(seed, "app/bom.py", "\ufeffx = 1\n")
    run_git(seed, "status")
    wt, base = ws.create_attempt(seed, ws.attempts_root(tmp_path / "d"), "m-bom", 1)
    (wt / "app" / "bom.py").write_bytes(b"x = 2\n")                          # engine silently dropped the BOM
    assert rules(ws.validate_changes(wt, base)) == {"bom_removed"}
    (wt / "app" / "bom.py").write_bytes(b"\xef\xbb\xbfx = 2\n")              # BOM kept: fine
    assert ws.validate_changes(wt, base).ok


def test_diff_size_and_file_count_limits(env):
    (env["wt"] / "app" / "big.py").write_text("x = 1\n" * 50)
    assert rules(validate(env, max_diff_lines=10)) == {"diff_too_large"}
    assert validate(env, max_diff_lines=100).ok
    for i in range(4):
        (env["wt"] / "app" / f"f{i}.py").write_text("y = 1\n")
    assert "too_many_files" in rules(validate(env, max_files=3, max_diff_lines=1000))


def test_leaked_search_replace_markers_and_conflict_markers(env):
    (env["wt"] / "app" / "calc.py").write_text("<<<<<<< SEARCH\nreturn a - b\n=======\nreturn a + b\n>>>>>>> REPLACE\n")
    assert rules(validate(env)) == {"markers_in_file"}
    (env["wt"] / "app" / "calc.py").write_text("<<<<<<< HEAD\na\n=======\nb\n>>>>>>> branch\n")
    assert rules(validate(env)) == {"markers_in_file"}


def test_symlink_and_binary_and_traversal(env):
    (env["wt"] / "link").symlink_to("/etc/passwd")
    assert "symlink" in rules(validate(env))
    (env["wt"] / "link").unlink()
    (env["wt"] / "blob.bin").write_bytes(bytes(range(256)) * 4)
    assert "binary_file" in rules(validate(env))


def test_tool_artifacts_never_reach_a_change(env):
    (env["wt"] / ".aider.chat.history.md").write_text("x\n")
    (env["wt"] / ".aider.tags.cache.v4").mkdir()
    (env["wt"] / ".aider.tags.cache.v4" / "c").write_text("x")
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    rep = validate(env)
    assert rep.ok and rep.changed_files == ["app/calc.py"]


def test_apply_attempt_transfers_patch_without_commit(env, tmp_path):
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (env["wt"] / "app" / "new.py").write_text("z = 1\n")
    assert validate(env).ok
    files = ws.apply_attempt(env["seed"], env["wt"], env["base"], env["root"] / "p.patch")
    assert files == ["app/calc.py", "app/new.py"]
    assert "a + b" in (env["seed"] / "app" / "calc.py").read_text()
    assert git_ops.git(env["seed"], "log", "--oneline").count("\n") == 1     # nothing committed by the adapter layer
    assert not (env["root"] / "p.patch").exists()


def test_git_conflict_when_mission_worktree_moved(env):
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    assert validate(env).ok
    commit_in(env["seed"], "app/calc.py", "def add(a, b):\n    return 42\n")   # someone else changed the same lines
    with pytest.raises(ws.GitConflict):
        ws.apply_attempt(env["seed"], env["wt"], env["base"], env["root"] / "p.patch")
    assert "return 42" in (env["seed"] / "app" / "calc.py").read_text()       # mission worktree not corrupted
    assert git_ops.git(env["seed"], "status", "--porcelain").strip() == ""


def test_cleanup_orphans_after_crash(env):
    (env["wt"] / "app" / "calc.py").write_text("half-done\n")                 # worker died here
    removed = ws.cleanup_orphans(env["seed"], env["root"], "m-test")
    assert removed == ["m-test-a1"] and not env["wt"].exists()
    assert "m-test-a1" not in run_git(env["seed"], "worktree", "list")


def test_new_gitignore_that_only_hides_tool_files_is_stripped(env):
    (env["wt"] / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (env["wt"] / ".gitignore").write_text(".aider*\n", encoding="utf-8")
    rep = validate(env)
    assert rep.ok and rep.changed_files == ["app/calc.py"] and not (env["wt"] / ".gitignore").exists()
    (env["wt"] / ".gitignore").write_text("secret.txt\n", encoding="utf-8")           # a real .gitignore edit is kept (and reviewed)
    assert ".gitignore" in validate(env).changed_files
