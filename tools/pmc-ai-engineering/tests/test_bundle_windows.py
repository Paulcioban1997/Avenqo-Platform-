import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_bundle  # noqa: E402

PWSH = shutil.which("pwsh") or ("/opt/pwsh/pwsh" if Path("/opt/pwsh/pwsh").exists() else None)
needs_pwsh = pytest.mark.skipif(PWSH is None, reason="PowerShell (pwsh) not available")
STRICT = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|sk_live_[A-Za-z0-9]{10,}"
                    r"|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_\-]{30,}|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}"
                    r"|postgres(?:ql)?://[^\s:/]+:[^\s@]{3,}@")
PS1 = sorted((ROOT / "windows").glob("*.ps1"))


def test_bundle_is_deterministic_and_manifest_correct(tmp_path):
    z1, h1 = make_bundle.build(tmp_path / "a", "9.9.9")
    z2, h2 = make_bundle.build(tmp_path / "b", "9.9.9")
    assert h1 == h2 == hashlib.sha256(z1.read_bytes()).hexdigest()
    with zipfile.ZipFile(z1) as z:
        names = z.namelist()
        assert names[0] == "MANIFEST.json"
        manifest = json.loads(z.read("MANIFEST.json"))
        assert set(manifest["files"]) == set(names) - {"MANIFEST.json"}
        for n, digest in manifest["files"].items():
            assert hashlib.sha256(z.read(n)).hexdigest() == digest
        assert not any(".." in n or n.startswith("/") or "\\" in n for n in names)
        assert not any(n.startswith(("tests/", "data/", ".git")) for n in names)
        assert "windows/Update-PmcAi.ps1" in names and "pmc_ai/pipeline.py" in names


def test_bundle_never_contains_secrets_or_data(tmp_path):
    from pmc_ai.scrub import is_secret_path
    z, _ = make_bundle.build(tmp_path, "9.9.9")
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            assert not is_secret_path(n), n
            text = zf.read(n).decode("utf-8", "replace")
            if n == "MANIFEST.json" or n.startswith("pmc_ai/scrub"):
                continue
            assert not STRICT.search(text), n


@pytest.mark.parametrize("path", PS1, ids=lambda p: p.name)
def test_ps1_ascii_no_bom(path):
    data = path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    data.decode("ascii")
    assert b"\r\n" not in data


@needs_pwsh
@pytest.mark.parametrize("path", PS1, ids=lambda p: p.name)
def test_ps1_parses(path):
    cmd = ("$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$t,[ref]$e);"
           "if($e.Count){$e|%%{$_.Message};exit 1}" % path)
    r = subprocess.run([PWSH, "-NoProfile", "-Command", cmd], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def _update(bundle, expected, root, approve):
    env = {**os.environ, "HOME": str(root)}
    return subprocess.run(
        [PWSH, "-NoProfile", "-File", str(ROOT / "windows" / "Update-PmcAi.ps1"), "-Bundle", str(bundle), "-ExpectedSha256", expected,
         "-Root", str(root), "-Approve", approve, "-SkipTasks"], capture_output=True, text=True, env=env, timeout=180)


@needs_pwsh
def test_update_flow(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    bundle, h = make_bundle.build(tmp_path / "dist", "4.0.0")
    phrase = "APPLY-" + h[:8]

    r = _update(bundle, "0" * 64, root, phrase)
    assert r.returncode != 0 and "HASH MISMATCH" in (r.stdout + r.stderr)
    assert not (root / "app").exists()

    r = _update(bundle, h, root, "yes")
    assert r.returncode == 2 and not (root / "app").exists()

    r = _update(bundle, h, root, phrase)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (root / "app" / "pmc_ai" / "pipeline.py").exists()
    assert "selftest" in r.stdout or "ok" in r.stdout

    (root / "config").mkdir()
    (root / "config" / "pmc-ai.json").write_text("{}", encoding="utf-8")
    r = _update(bundle, h, root, phrase)
    assert r.returncode == 0
    assert (root / "config" / "pmc-ai.json").read_text() == "{}"
    assert any((root / "backups").iterdir())


@needs_pwsh
def test_update_rejects_tampered_bundle_with_matching_outer_hash(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    bundle, _ = make_bundle.build(tmp_path / "dist", "4.0.0")
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(tampered, "w") as dst:
        for n in src.namelist():
            data = src.read(n)
            if n == "pmc_ai/util.py":
                data += b"\n# injected\n"
            dst.writestr(n, data)
    h = hashlib.sha256(tampered.read_bytes()).hexdigest()
    r = _update(tampered, h, root, "APPLY-" + h[:8])
    assert r.returncode != 0 and "File hash mismatch inside bundle" in (r.stdout + r.stderr)
    assert not (root / "app").exists()


@needs_pwsh
def test_update_rolls_back_when_selftest_fails(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    good, h = make_bundle.build(tmp_path / "good", "4.0.0")
    assert _update(good, h, root, "APPLY-" + h[:8]).returncode == 0
    before = (root / "app" / "pmc_ai" / "util.py").read_bytes()

    broken_src = tmp_path / "broken.zip"
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(broken_src, "w") as dst:
        manifest = json.loads(src.read("MANIFEST.json"))
        for n in src.namelist():
            data = src.read(n)
            if n == "pmc_ai/selftest.py":
                data = b"import sys\nsys.exit(7)\n"
                manifest["files"][n] = hashlib.sha256(data).hexdigest()
            if n != "MANIFEST.json":
                dst.writestr(n, data)
        dst.writestr("MANIFEST.json", json.dumps(manifest))
    h2 = hashlib.sha256(broken_src.read_bytes()).hexdigest()
    r = _update(broken_src, h2, root, "APPLY-" + h2[:8])
    assert r.returncode == 1 and "rolling back" in r.stdout
    assert (root / "app" / "pmc_ai" / "util.py").read_bytes() == before
    assert "return 7" not in (root / "app" / "pmc_ai" / "selftest.py").read_text()


def test_no_python_bytecode_or_secrets_in_tool_dir():
    for p in ROOT.rglob("*"):
        if not p.is_file() or "__pycache__" in p.parts or ".pytest_cache" in p.parts or p.suffix == ".pyc":
            continue
        if "tests" in p.relative_to(ROOT).parts or p.name == "scrub.py":
            continue
        text = p.read_text("utf-8", "replace")
        assert not STRICT.search(text), p
