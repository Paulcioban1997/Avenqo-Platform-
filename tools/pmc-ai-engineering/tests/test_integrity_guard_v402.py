"""V4.0.2 integrity guard — before/after snapshots and dirty detection."""
from pathlib import Path

from pmc_ai import integrity_guard


def test_snapshot_and_compare_unchanged(tmp_path: Path):
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    before = integrity_guard.snapshot(tmp_path)
    after = integrity_guard.snapshot(tmp_path)
    cmp = integrity_guard.compare(before, after)
    assert cmp.unchanged
    assert before.tree_hash == after.tree_hash


def test_snapshot_detects_change(tmp_path: Path):
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    before = integrity_guard.snapshot(tmp_path)
    (tmp_path / "a.txt").write_text("bye", encoding="utf-8")
    after = integrity_guard.snapshot(tmp_path)
    cmp = integrity_guard.compare(before, after)
    assert not cmp.unchanged
    assert "a.txt" in cmp.changed_paths


def test_detect_preexisting_mods_git(tmp_path: Path, git_origin):
    seed = git_origin["seed"]
    (seed / "dirty.txt").write_text("x", encoding="utf-8")
    info = integrity_guard.detect_preexisting_mods(seed)
    assert info["git_available"] is True
    assert info["has_local_mods"] is True
    assert info["head_sha"]
    assert any("dirty.txt" in p for p in (info["untracked"] + info["modified"] + info["porcelain"]))


def test_no_invented_head_without_git(tmp_path: Path):
    (tmp_path / "f").write_text("1", encoding="utf-8")
    info = integrity_guard.detect_preexisting_mods(tmp_path)
    assert info["git_available"] is False
    assert info["head_sha"] is None
