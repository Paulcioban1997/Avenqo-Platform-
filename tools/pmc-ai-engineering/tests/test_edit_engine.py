import pytest

from pmc_ai.edit_engine import BOM, EditError, apply_edits, parse_model_edits, safe_relpath


def w(p, text, bom=False, eol="\n"):
    data = text.replace("\n", eol).encode()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((BOM if bom else b"") + data)


def test_unique_replace_applies(tmp_path):
    w(tmp_path / "a.py", "x = 1\ny = 2\n")
    r = apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "y = 2", "replace": "y = 3"}])
    assert (tmp_path / "a.py").read_text() == "x = 1\ny = 3\n" and r.files_changed == ["a.py"]


def test_ambiguous_match_is_rejected_and_nothing_written(tmp_path):
    w(tmp_path / "a.py", "v = 1\nv = 1\n")
    with pytest.raises(EditError) as ei:
        apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "v = 1", "replace": "v = 2"}])
    assert ei.value.code == "ambiguous_match"
    assert (tmp_path / "a.py").read_text() == "v = 1\nv = 1\n"


def test_no_match_reports_closest_line(tmp_path):
    w(tmp_path / "a.py", "def compute_total(x):\n    return x\n")
    with pytest.raises(EditError) as ei:
        apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "def compute_totl(x):", "replace": "z"}])
    assert ei.value.code == "no_match" and "compute_total" in str(ei.value)


def test_all_or_nothing_across_files(tmp_path):
    w(tmp_path / "a.py", "a = 1\n")
    w(tmp_path / "b.py", "b = 1\n")
    with pytest.raises(EditError):
        apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "a = 1", "replace": "a = 2"},
                               {"op": "replace", "path": "b.py", "search": "NOPE", "replace": "b = 2"}])
    assert (tmp_path / "a.py").read_text() == "a = 1\n"


def test_sequential_edits_same_file_see_previous_result(tmp_path):
    w(tmp_path / "a.py", "one\ntwo\n")
    apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "one", "replace": "uno"},
                           {"op": "replace", "path": "a.py", "search": "uno\ntwo", "replace": "uno\ndos"}])
    assert (tmp_path / "a.py").read_text() == "uno\ndos\n"


def test_crlf_and_bom_preserved(tmp_path):
    w(tmp_path / "w.ps1", "a`nb\nc\n", bom=True, eol="\r\n")
    apply_edits(tmp_path, [{"op": "replace", "path": "w.ps1", "search": "b\nc", "replace": "b\nd"}])
    raw = (tmp_path / "w.ps1").read_bytes()
    assert raw.startswith(BOM) and raw.endswith(b"b\r\nd\r\n") and b"\r\r" not in raw


def test_lf_file_stays_lf_when_model_sends_crlf(tmp_path):
    w(tmp_path / "a.txt", "a\nb\n")
    apply_edits(tmp_path, [{"op": "replace", "path": "a.txt", "search": "a\r\nb", "replace": "a\r\nc"}])
    assert (tmp_path / "a.txt").read_bytes() == b"a\nc\n"


def test_trailing_whitespace_tolerance_only_when_unique(tmp_path):
    w(tmp_path / "a.py", "x = 1   \ny = 2\n")
    r = apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "x = 1\ny = 2", "replace": "x = 9\ny = 2"}])
    assert r.applied[0].fuzzy == "trailing_whitespace"
    assert (tmp_path / "a.py").read_text().startswith("x = 9")


def test_create_and_delete_and_create_refuses_overwrite(tmp_path):
    w(tmp_path / "old.py", "1\n")
    apply_edits(tmp_path, [{"op": "create", "path": "pkg/new.py", "content": "print(1)\n"}, {"op": "delete", "path": "old.py"}])
    assert (tmp_path / "pkg/new.py").exists() and not (tmp_path / "old.py").exists()
    with pytest.raises(EditError) as ei:
        apply_edits(tmp_path, [{"op": "create", "path": "pkg/new.py", "content": "x"}])
    assert ei.value.code == "exists"


@pytest.mark.parametrize("bad", ["../x.py", "/etc/passwd", "C:/Windows/x", "a/../../x", ".git/config", ".env", "keys/id_rsa", "a/server.pem"])
def test_paths_confined_and_secrets_blocked(tmp_path, bad):
    with pytest.raises(EditError):
        apply_edits(tmp_path, [{"op": "create", "path": bad, "content": "x"}])


def test_symlink_escape_blocked(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(EditError):
        safe_relpath(repo, "link/evil.py")


def test_schema_validation(tmp_path):
    for bad in ([], [{"op": "patch"}], [{"op": "replace", "path": "a", "search": "", "replace": "x"}],
                [{"op": "replace", "path": "a", "search": "x"}], [{"op": "delete", "path": "a", "extra": 1}], "nope"):
        with pytest.raises(EditError):
            apply_edits(tmp_path, bad)


def test_dry_run_writes_nothing(tmp_path):
    w(tmp_path / "a.py", "a\n")
    r = apply_edits(tmp_path, [{"op": "replace", "path": "a.py", "search": "a", "replace": "b"}], dry_run=True)
    assert r.files_changed == ["a.py"] and (tmp_path / "a.py").read_text() == "a\n"


def test_non_utf8_refused(tmp_path):
    (tmp_path / "b.bin").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(EditError) as ei:
        apply_edits(tmp_path, [{"op": "replace", "path": "b.bin", "search": "x", "replace": "y"}])
    assert ei.value.code == "not_utf8"


def test_parse_model_output_variants():
    edits = '{"edits":[{"op":"delete","path":"a.py"}]}'
    for text in (edits, f"```json\n{edits}\n```", f"Sure! Here you go:\n{edits}\nHope it helps", "\ufeff" + edits,
                 '[{"op":"delete","path":"a.py"}]'):
        assert parse_model_edits(text)[0]["op"] == "delete"
    for bad in ("I cannot do that", "{not json}", '{"edits": []}', '{"edits":[{"op":"rm","path":"x"}]}'):
        with pytest.raises(EditError):
            parse_model_edits(bad)
