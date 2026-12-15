"""The documented PowerShell procedure (DryRun / Apply / Rollback) and PowerShell 5.1 compatibility, with a REAL pwsh.

The three one-line commands are read from docs/WINDOWS_INSTALL.md so the docs cannot drift from what is tested.
Only `powershell` (Windows PowerShell 5.1 executable) is swapped for the cloud's `pwsh`; everything else is verbatim.
NOT covered here (NOT_RUN): execution in real Windows PowerShell 5.1, Mark-of-the-Web handling, Windows policies.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from pmc_ai import __version__ as PMC_VERSION
from test_windows_install import (  # noqa: F401  (fixture: bundle)
    PWSH, ROOT, Env, bundle, installer_path, child_env, _kill_pid_tree, _port_busy, _run_captured,
)

pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell (pwsh) not available")
DOC = (ROOT / "docs" / "WINDOWS_INSTALL.md").read_text(encoding="utf-8")
ROLLBACK_DOC = (ROOT / "docs" / "ROLLBACK.md").read_text(encoding="utf-8")
COMMANDS = [l for l in DOC.splitlines() if l.startswith("$z=")]
PLACEHOLDER = "<SHA256_DU_RESUME_CI>"
BUNDLE_ZIP = "pmc-ai-engineering-%s.zip" % PMC_VERSION


def test_docs_give_exactly_three_one_line_commands():
    assert len(COMMANDS) == 3
    dry, apply_, rollback = COMMANDS
    assert dry.endswith("-Bundle $z -ExpectedSha256 $h }")
    assert apply_.endswith("-Bundle $z -ExpectedSha256 $h -Apply }")
    assert rollback.endswith("-Rollback -Apply }")
    assert rollback in ROLLBACK_DOC, "ROLLBACK.md must carry the same Rollback command"
    for c in COMMANDS:
        assert c.count(PLACEHOLDER) == 1
        assert BUNDLE_ZIP in c, "docs must name the current package zip (%s)" % BUNDLE_ZIP


@pytest.mark.parametrize("cmd", COMMANDS)
def test_hash_is_verified_before_any_extraction_or_execution(cmd):
    i_hash = cmd.index("Get-FileHash")
    i_else = cmd.index("} else {")
    for forbidden in ("Expand-Archive", "Unblock-File", "-File ", "Install-PMC-V4.ps1"):
        assert cmd.index(forbidden) > i_hash
        assert cmd.index(forbidden) > i_else, f"{forbidden} must only be reachable when the hash matches"
    assert "-ne $h" in cmd[:i_else] and "Write-Error" in cmd[:i_else]
    assert "Unblock-File" in cmd, "Mark-of-the-Web note kept"
    assert "-ErrorAction Stop" in cmd


@pytest.mark.parametrize("cmd", COMMANDS)
def test_no_recursive_delete_no_machine_wide_policy_change(cmd):
    low = cmd.lower()
    for forbidden in ("remove-item", "-recurse", "-force", "set-executionpolicy", "add-mppreference", "-scope localmachine", "disable"):
        assert forbidden not in low
    assert cmd.count("-ExecutionPolicy Bypass") == 1 and "powershell -NoProfile -ExecutionPolicy Bypass -File" in cmd
    assert "NewGuid()" in cmd and "$env:TEMP" in cmd, "a fresh unique temp directory is used"
    assert cmd.isascii()


def test_optional_cleanup_checks_the_path_and_removes_only_that_directory():
    block = re.search(r"```powershell\n(if \(\(Split-Path -Parent \$s\).*?)\n```", DOC, re.S)
    assert block, "documented cleanup line"
    line = block.group(1)
    assert "-LiteralPath $s" in line and "-match '^pmc-v4-[0-9a-f]{32}$'" in line and "-eq $env:TEMP" in line


class Boot:
    def __init__(self, tmp: Path, bundle_):
        self.tmp = tmp
        self.home = tmp / "home"
        self.temp = tmp / "temp"
        self.downloads = self.home / "Downloads"
        self.downloads.mkdir(parents=True)
        self.temp.mkdir()
        z, self.sha = bundle_
        self.zip = self.downloads / BUNDLE_ZIP
        shutil.copy(z, self.zip)
        # Same docker/ollama/tool shims as Install harness — without them Windows Apply hangs on
        # real Docker Desktop / missing Ollama during validation (CI job timeout / pytest-timeout).
        # Env mkdir(parents=True) creates boot-shims/; explicit mkdir keeps the intent obvious.
        shim_root = tmp / "boot-shims"
        shim_root.mkdir(parents=True, exist_ok=True)
        self._shim_env = Env(shim_root, with_tools=True)

    def env(self):
        proc = installer_path(self._shim_env.bin, mode="full", for_discovery=False)
        discovery = installer_path(self._shim_env.bin, mode="full", for_discovery=True)
        return child_env(
            proc,
            PMC_V4_PATH_OVERRIDE=discovery,
            USERPROFILE=str(self.home),
            HOME=str(self.home),
            TEMP=str(self.temp),
            TMPDIR=str(self.temp),
            FAKE_STATE=str(self._shim_env.state),
        )

    def run(self, cmd, sha=None, timeout=420):
        # Stand-ins: Windows-only Unblock-File; swap Windows PowerShell 5.1 exe name for cloud pwsh.
        # Quote pwsh: Windows runners install it under "C:\Program Files\..." — an unquoted path
        # becomes `C:\Program` + args and the documented one-liner never reaches Install-PMC-V4.
        line = cmd.replace(PLACEHOLDER, sha or self.sha)
        line = line.replace("powershell -NoProfile", '& "%s" -NoProfile' % PWSH)
        if os.name != "nt":
            line = line.replace("\\Downloads\\", "/Downloads/").replace("$s\\windows\\", "$s/windows/")
        # Harness-only flags (docs stay clean): no Task Scheduler, no 15m validation, no leftover MCP.
        if " -Rollback" not in line and " -Apply }" in line:
            line = line.replace(
                " -Apply }",
                " -Apply -SkipTasks -SkipValidation -Start none }",
            )
        line = "function Unblock-File { param([string]$LiteralPath) }; " + line
        return _run_captured(
            [PWSH, "-NoProfile", "-Command", "& { " + line + " }"],
            env=self.env(),
            timeout=timeout,
        )

    def extracted(self):
        return [p for p in self.temp.iterdir() if p.name.startswith("pmc-v4-")]

    @property
    def root(self):
        return self.home / "PMC-AI-Engineering-V4"


@pytest.fixture
def boot(tmp_path, bundle):
    b = Boot(tmp_path, bundle)
    yield b
    for jp in (b.root / "backups").glob("install-*/journal.json") if b.root.exists() else []:
        try:
            for a in json.loads(jp.read_text())["actions"]:
                if a.get("type") == "process":
                    _kill_pid_tree(int(a["pid"]))
        except Exception:
            pass


def test_wrong_hash_aborts_without_extracting_or_running_anything(boot):
    r = boot.run(COMMANDS[1], sha="0" * 64)
    assert "SHA-256 different" in r.stdout + r.stderr
    assert boot.extracted() == [] and not boot.root.exists()
    assert "PMC V4 installer" not in r.stdout


def test_tampered_zip_aborts_without_extracting(boot):
    with open(boot.zip, "ab") as f:
        f.write(b"x")
    r = boot.run(COMMANDS[0])
    assert "SHA-256 different" in r.stdout + r.stderr
    assert boot.extracted() == [] and not boot.root.exists()


def test_missing_zip_aborts_closed(boot):
    boot.zip.unlink()
    r = boot.run(COMMANDS[0])
    assert boot.extracted() == [] and "PMC V4 installer" not in r.stdout


def test_hash_comparison_ignores_case_so_upper_case_sums_work(boot):
    r = boot.run(COMMANDS[0], sha=boot.sha.upper())
    assert "mode: dry-run" in r.stdout, r.stdout + r.stderr


def test_dry_run_command_extracts_to_a_fresh_unique_dir_and_changes_nothing(boot):
    r1 = boot.run(COMMANDS[0])
    assert "mode: dry-run" in r1.stdout and "DRY-RUN: nothing was changed" in r1.stdout, r1.stdout + r1.stderr
    assert "[PASS] B01" in r1.stdout and "[PASS] B02" in r1.stdout
    assert not boot.root.exists()
    d1 = boot.extracted()
    assert len(d1) == 1 and re.fullmatch(r"pmc-v4-[0-9a-f]{32}", d1[0].name)
    assert (d1[0] / "windows" / "Install-PMC-V4.ps1").exists()
    r2 = boot.run(COMMANDS[0])
    assert "mode: dry-run" in r2.stdout
    assert len(boot.extracted()) == 2, "a second run uses a new directory; nothing existing is deleted or reused"
    assert d1[0].exists()


def test_apply_then_rollback_commands_end_to_end(boot):
    if _port_busy(8772):
        pytest.skip("8772 busy on this host")
    # Apply+validation can exceed 7 minutes on Windows runners; keep under pytest-timeout 480s.
    r = boot.run(COMMANDS[1], timeout=400)
    out = r.stdout + r.stderr
    assert "mode: apply" in out, out
    assert (boot.root / "app" / "MANIFEST.json").exists() and (boot.root / "config" / "pmc-ai.json").exists(), out
    assert list((boot.root / "backups").glob("install-*/journal.json"))
    # Prefer the resolved MCP port from install config when 8772 was remapped.
    cfg_path = boot.root / "config" / "pmc-ai.json"
    mcp_port = 8772
    try:
        ports = json.loads(cfg_path.read_text(encoding="utf-8")).get("ports") or {}
        mcp_port = int(ports.get("mcp") or 8772)
    except Exception:
        pass
    rb = boot.run(COMMANDS[2], timeout=180)
    assert "mode: rollback-apply" in rb.stdout, rb.stdout + rb.stderr
    assert not (boot.root / "app").exists() and not (boot.root / "venv").exists()
    assert (boot.root / "data").exists(), "data (missions, logs) is never deleted"
    for _ in range(50):
        if not _port_busy(mcp_port):
            break
        time.sleep(0.2)
    assert not _port_busy(mcp_port)


# ----------------------------------------------------------------------------------------------------------------------
# PowerShell 5.1 compatibility (static)
# ----------------------------------------------------------------------------------------------------------------------
SCRIPTS = sorted((ROOT / "windows").glob("*.ps1"))

CHECK_PS7_ONLY = r'''
param([string]$Path, [string]$Text = '')
$errs = $null; $toks = $null
if ($Text) { $ast = [System.Management.Automation.Language.Parser]::ParseInput($Text, [ref]$toks, [ref]$errs) }
else { $ast = [System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$toks, [ref]$errs) }
$bad = @()
foreach ($e in $errs) { $bad += ('parse error: ' + $e.Message) }
$ps7 = @('QuestionQuestion', 'QuestionQuestionEquals', 'QuestionDot', 'QuestionLBracket', 'AndAnd', 'OrOr')
foreach ($t in $toks) { if ($ps7 -contains $t.Kind.ToString()) { $bad += ('PS7-only token ' + $t.Kind + ' at line ' + $t.Extent.StartLineNumber) } }
$ternary = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.TernaryExpressionAst] }, $true)
foreach ($n in $ternary) { $bad += ('ternary at line ' + $n.Extent.StartLineNumber) }
$pipe = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.PipelineChainAst] }, $true)
foreach ($n in $pipe) { $bad += ('pipeline chain at line ' + $n.Extent.StartLineNumber) }
$bad | ConvertTo-Json -Compress
if ($bad.Count) { exit 1 }
'''


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_scripts_are_ascii_and_have_no_ps7_only_syntax(script, tmp_path):
    data = script.read_bytes()
    assert data.isascii(), f"{script.name} has non-ASCII bytes (PowerShell 5.1 reads BOM-less files as ANSI)"
    assert not data.startswith(b"\xef\xbb\xbf")
    chk = tmp_path / "check.ps1"
    chk.write_text(CHECK_PS7_ONLY, encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-File", str(chk), "-Path", str(script)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("cmd", COMMANDS)
def test_documented_commands_have_no_ps7_only_syntax(cmd, tmp_path):
    chk = tmp_path / "check.ps1"
    chk.write_text(CHECK_PS7_ONLY, encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-File", str(chk), "-Text", cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr


ANALYZER = r'''
param([string[]]$Paths)
Import-Module PSScriptAnalyzer -ErrorAction Stop
$prof = 'win-8_x64_10.0.17763.0_5.1.17763.316_x64_4.0.30319.42000_framework'
$settings = @{ IncludeRules = @('PSUseCompatibleSyntax', 'PSUseCompatibleCommands', 'PSUseCompatibleTypes'); Rules = @{
    PSUseCompatibleSyntax = @{ Enable = $true; TargetVersions = @('5.1') }
    PSUseCompatibleCommands = @{ Enable = $true; TargetProfiles = @($prof) }
    PSUseCompatibleTypes = @{ Enable = $true; TargetProfiles = @($prof) } } }
$out = @()
foreach ($p in $Paths) { $out += @(Invoke-ScriptAnalyzer -Path $p -Settings $settings | ForEach-Object { '{0}:{1}: {2} {3}' -f (Split-Path -Leaf $p), $_.Line, $_.RuleName, $_.Message }) }
$out
if ($out.Count) { exit 1 }
'''


def _have_analyzer():
    r = subprocess.run([PWSH, "-NoProfile", "-Command", "if (Get-Module -ListAvailable PSScriptAnalyzer) { 'yes' }"], capture_output=True, text=True)
    return "yes" in r.stdout


@pytest.mark.skipif(PWSH is None or not _have_analyzer(), reason="PSScriptAnalyzer not installed")
def test_psscriptanalyzer_windows_powershell_5_1_profile_is_clean(tmp_path):
    files = [str(p) for p in SCRIPTS]
    for n, cmd in enumerate(COMMANDS):
        f = tmp_path / f"doc-command-{n}.ps1"
        f.write_text(cmd + "\n", encoding="ascii")
        files.append(str(f))
    chk = tmp_path / "analyze.ps1"
    chk.write_text(ANALYZER, encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-File", str(chk), "-Paths", *files], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr


def test_ci_workflow_publishes_sidecar_and_reverifies_the_downloaded_artifact():
    wf = (ROOT.parent.parent / ".github" / "workflows" / "pmc-ai-engineering.yml").read_text(encoding="utf-8")
    assert "sha256sum -- *.zip > " in wf and "*.zip.sha256" in wf, "sidecar written and uploaded inside the artifact"
    assert "GITHUB_STEP_SUMMARY" in wf and "actions/download-artifact@v4" in wf
    assert "needs: test" in wf and 'test "$actual" = "$EXPECTED_SHA256"' in wf and 'test "$actual" = "$sidecar"' in wf
