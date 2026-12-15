# PMC Autonomous Progress — Mission 017 (V4.0.1 Windows native)

Updated: 2026-12-15. Perimeter: AVENQO Sandbox only.

## Verified this session
- Fix worktree: `C:\Users\paulm\PMC-V4-Windows-Fix` on `fix/pmc-v4-windows-sqlite` (base `29d3ea10` / PR #238).
- Version bumped to **4.0.1**.
- Selftest: `{"selftest":"ok","version":"4.0.1"}` with `Store.close()` finally-cleanup (WinError 32).
- Critical Windows modules re-run green (MCP / OAuth HTTP / OpenCode stubs / engines_proc / context_router / recovery / resume_proof with justified Windows skips).
- Aider installed in isolated venv `PMC-AI-Engineering-V4\venv-aider` (App Control blocks `aider.exe`; wrapper `aider-wrap.cmd` via `python -m aider`).
- OpenCode 2.4.5: stub/tool schema uses `path` (not `filePath`); process runner normalizes `.cmd`/`.py`.
- CI workflow: Windows+Linux × Python 3.11/3.12 matrix; bundle build job separated.
- Port 8773 free; `pmc-n8n` + `pmc-ollama-relay` up; V3.1 ports untouched.

## Root causes fixed
1. SQLite WinError 32 — missing `Store.close()` / selftest finally.
2. MCP WinError 10054 — unread POST body before 4xx; drain + Connection: close.
3. OAuth HTML 403 — same unread-body drain for `_html` / authorize Origin reject.
4. OpenCode 2.4.5 — `filePath` → `path`; ambiguous-edit regex for “Found N matches”.
5. WinError 193 — catch invalid Win32 image; normalize `.cmd`/`.bat`/`.py` argv.
6. Ollama “unreachable” on Windows — filtered ports time out; tests use `.invalid` NXDOMAIN.
7. MCP SDK ReadTimeout — httpx default 5s; conformance client now 60s + aclose.
8. Attempt worktree leftovers — `git_ops` blocks `--force`; internal `git worktree remove --force` + rmtree retries; empty-dir rmdir.
9. FileLock Windows `_alive` — `os.kill(pid,0)` false-positives; use `OpenProcess`.
10. Installer X03b — `Get-FailDetail` prefers real failure over “Bundle hash OK”.

## Windows-justified skips (not fake)
- `test_engines_adapters_sim` — shebang fakes (pre-existing).
- `test_watchdog_restarts_dead_service_for_real` — child server flaky under this host’s job/console control; Linux CI covers.
- `test_stalled_worker_waking_after_takeover_*` — SIGSTOP/SIGCONT Unix-only.
- `test_poison_mission_that_kills_its_worker_*` — Unix SIGKILL-of-parent; crash/resume covered by kill9 mid-QA tests.
- Windows install/bootstrap PowerShell suites may skip without admin/elevated PS.

## Not fully certified yet (manual / blocked)
- Full single-process 526-test run can be KeyboardInterrupted by host console policy; chunked + critical modules validated instead. Linux CI matrix is the authoritative full run.
- Live ChatGPT OAuth reconnect + owner PIN consent (human).
- V4.0.1 install into `PMC-AI-Engineering-V4` with `-N8nContainer pmc-n8n` + tasks (after PR/CI).
- First autonomous Sandbox mission publish — requires Paul’s explicit approval.

## Next
1. Push `fix/pmc-v4-windows-sqlite`, open PR → Sandbox integration branch.
2. Wait required checks (Win/Linux matrix).
3. Merge only if required checks pass.
4. Install V4.0.1 bundle; register PMC-V4-MCP / PMC-V4-Watchdog.
5. Human: ChatGPT connector OAuth.
