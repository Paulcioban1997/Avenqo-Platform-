"""Service watchdog: probe, restart with backoff and attempt limits, circuit breaker, single-instance lock.

Restart commands come only from the local config (argv lists, no shell).
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .util import Clock, atomic_write_bytes, backoff_seconds, now


@dataclass
class ServiceSpec:
    name: str
    kind: str                      # tcp | http
    host: str = "127.0.0.1"
    port: int = 0
    url: str = ""
    restart: list[str] = field(default_factory=list)
    detached: bool = True
    max_attempts: int = 3
    backoff_base_s: float = 30.0
    cooldown_s: float = 3600.0

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ServiceSpec":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def probe(spec: ServiceSpec, timeout: float = 3.0) -> tuple[bool, str]:
    if spec.kind == "tcp":
        try:
            with socket.create_connection((spec.host, spec.port), timeout=timeout):
                return True, "connected"
        except OSError as exc:
            return False, f"{type(exc).__name__}"
    if spec.kind == "http":
        try:
            with urllib.request.urlopen(spec.url, timeout=timeout) as r:
                return (200 <= r.status < 400), f"HTTP {r.status}"
        except urllib.error.HTTPError as exc:
            return False, f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return False, type(exc).__name__
    return False, f"unknown kind {spec.kind}"


class LockHeld(Exception):
    pass


class FileLock:
    """Single-instance lock; a lock whose pid is dead or older than ttl is stale and taken over."""

    def __init__(self, path: Path, ttl_s: float = 600.0, clock: Clock = now) -> None:
        self.path, self.ttl, self.clock = path, ttl_s, clock

    @staticmethod
    def _alive(pid: int) -> bool:
        if pid <= 0:
            return False
        if sys.platform == "win32":
            # os.kill(pid, 0) is unreliable on Windows (nonexistent PIDs can look alive).
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

    def __enter__(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                with os.fdopen(fd, "w") as fh:
                    json.dump({"pid": os.getpid(), "ts": self.clock()}, fh)
                return self
            except FileExistsError:
                try:
                    info = json.loads(self.path.read_text() or "{}")
                except (json.JSONDecodeError, OSError):
                    info = {}
                stale = self.clock() - info.get("ts", 0) > self.ttl or not self._alive(int(info.get("pid", 0)))
                if not stale:
                    raise LockHeld(str(self.path))
                self.path.unlink(missing_ok=True)
        raise LockHeld(str(self.path))

    def __exit__(self, *exc: object) -> None:
        self.path.unlink(missing_ok=True)


class Watchdog:
    def __init__(self, specs: list[ServiceSpec], state_path: Path, clock: Clock = now) -> None:
        self.specs = specs
        self.state_path = state_path
        self.clock = clock

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_path.read_text("utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, st: dict[str, Any]) -> None:
        atomic_write_bytes(self.state_path, json.dumps(st, indent=1, sort_keys=True).encode())

    def status(self) -> dict[str, Any]:
        return self._load()

    def run_once(self, dry_run: bool = False) -> list[dict[str, Any]]:
        report = []
        with FileLock(self.state_path.with_suffix(".lock"), clock=self.clock):
            st = self._load()
            t = self.clock()
            for spec in self.specs:
                s = st.setdefault(spec.name, {"failures": 0, "attempts": 0, "next_attempt_at": 0, "gave_up_until": 0, "last_ok": 0})
                ok, detail = probe(spec)
                row: dict[str, Any] = {"service": spec.name, "ok": ok, "detail": detail, "action": "none"}
                if ok:
                    s.update(failures=0, attempts=0, next_attempt_at=0, gave_up_until=0, last_ok=t)
                else:
                    s["failures"] += 1
                    if s["gave_up_until"] and t >= s["gave_up_until"]:
                        s.update(attempts=0, gave_up_until=0)
                    if not spec.restart:
                        row["action"] = "no_restart_configured"
                    elif s["gave_up_until"] > t:
                        row["action"] = "gave_up_cooldown"
                    elif s["attempts"] >= spec.max_attempts:
                        s["gave_up_until"] = t + spec.cooldown_s
                        row["action"] = "gave_up"
                    elif t < s["next_attempt_at"]:
                        row["action"] = "backoff_wait"
                    else:
                        s["attempts"] += 1
                        s["next_attempt_at"] = t + backoff_seconds(s["attempts"], spec.backoff_base_s)
                        row["action"] = "would_restart" if dry_run else self._restart(spec)
                    row["attempts"] = s["attempts"]
                report.append(row)
            if not dry_run:
                self._save(st)
        return report

    @staticmethod
    def _restart(spec: ServiceSpec) -> str:
        try:
            if spec.detached:
                kw: dict[str, Any] = {}
                if sys.platform == "win32":
                    # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP — no console flash (ollama/etc.).
                    kw["creationflags"] = 0x08000000 | 0x00000200
                else:
                    kw["start_new_session"] = True
                subprocess.Popen(spec.restart, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, shell=False, **kw)
            else:
                kw2: dict[str, Any] = {}
                if sys.platform == "win32":
                    kw2["creationflags"] = 0x08000000  # CREATE_NO_WINDOW (schtasks/docker)
                subprocess.run(spec.restart, timeout=60, capture_output=True, shell=False, **kw2)
            return "restart_issued"
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"restart_failed:{type(exc).__name__}"
