"""Persistent mission queue and state machine (SQLite, WAL).

Guarantees:
- every transition is validated against TRANSITIONS and recorded in `events`;
- claiming a mission is atomic (BEGIN IMMEDIATE) and takes a lease; an expired lease
  means the worker died, the mission is resumed from its last checkpoint;
- failures go to RETRY_WAIT with exponential backoff until max_attempts, then FAILED;
- named locks (with TTL) protect shared resources (repo, heavy model).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .scrub import scrub_secrets
from .util import Clock, backoff_seconds, now

QUEUED = "QUEUED"
RUNNING = "RUNNING"
RETRY_WAIT = "RETRY_WAIT"
SUSPENDED = "SUSPENDED"
READY_FOR_REVIEW = "READY_FOR_REVIEW"
PUBLISH_APPROVED = "PUBLISH_APPROVED"
PUBLISHED = "PUBLISHED"
DEPLOY_APPROVED = "DEPLOY_APPROVED"
DONE = "DONE"
FAILED = "FAILED"
CANCELLED = "CANCELLED"

TERMINAL = {DONE, FAILED, CANCELLED}
ALL_STATES = {
    QUEUED, RUNNING, RETRY_WAIT, SUSPENDED, READY_FOR_REVIEW, PUBLISH_APPROVED,
    PUBLISHED, DEPLOY_APPROVED, DONE, FAILED, CANCELLED,
}

TRANSITIONS: dict[str, set[str]] = {
    QUEUED: {RUNNING, SUSPENDED, CANCELLED},
    RUNNING: {RETRY_WAIT, READY_FOR_REVIEW, DONE, FAILED, SUSPENDED, CANCELLED, PUBLISHED, QUEUED, DEPLOY_APPROVED},
    RETRY_WAIT: {RUNNING, SUSPENDED, CANCELLED, FAILED},
    SUSPENDED: {QUEUED, CANCELLED},
    READY_FOR_REVIEW: {PUBLISH_APPROVED, SUSPENDED, CANCELLED, QUEUED},
    PUBLISH_APPROVED: {RUNNING, SUSPENDED, CANCELLED},
    PUBLISHED: {DEPLOY_APPROVED, DONE, CANCELLED},
    DEPLOY_APPROVED: {RUNNING, DONE, FAILED, CANCELLED},
    FAILED: {QUEUED},
    DONE: set(),
    CANCELLED: set(),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  goal TEXT NOT NULL,
  repo TEXT NOT NULL,
  status TEXT NOT NULL,
  stage TEXT NOT NULL DEFAULT '',
  priority INTEGER NOT NULL DEFAULT 5,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  next_run_at REAL NOT NULL DEFAULT 0,
  lease_owner TEXT,
  lease_expires REAL,
  payload TEXT NOT NULL DEFAULT '{}',
  checkpoint TEXT NOT NULL DEFAULT '{}',
  last_error TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  prev_status TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_missions_status ON missions(status, next_run_at);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mission_id TEXT NOT NULL,
  ts REAL NOT NULL,
  kind TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_events_mission ON events(mission_id, id);
CREATE TABLE IF NOT EXISTS locks (
  name TEXT PRIMARY KEY,
  owner TEXT NOT NULL,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS quota (
  provider TEXT PRIMARY KEY,
  exhausted_until REAL NOT NULL,
  reason TEXT NOT NULL DEFAULT ''
);
"""


class InvalidTransition(Exception):
    pass


class NotFound(Exception):
    pass


class Store:
    def __init__(self, db_path: Path | str, clock: Clock = now) -> None:
        self.path = str(db_path)
        self.clock = clock
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def close(self) -> None:
        """Close the SQLite connection owned by the current thread."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            del self._local.conn

    def _raw(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, isolation_level=None, timeout=30)
            conn.row_factory = sqlite3.Row
            if self.path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            self._local.conn = conn
        return conn

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        yield self._raw()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._raw()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    # ---- events --------------------------------------------------------------------
    def _event(self, conn: sqlite3.Connection, mission_id: str, kind: str, data: dict[str, Any] | None = None) -> None:
        payload = scrub_secrets(json.dumps(data or {}, sort_keys=True, default=str))
        conn.execute(
            "INSERT INTO events(mission_id, ts, kind, data) VALUES (?,?,?,?)",
            (mission_id, self.clock(), kind, payload),
        )

    def add_event(self, mission_id: str, kind: str, data: dict[str, Any] | None = None) -> None:
        with self._tx() as c:
            self._event(c, mission_id, kind, data)

    def events(self, mission_id: str, after_id: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._raw().execute(
            "SELECT id, ts, kind, data FROM events WHERE mission_id=? AND id>? ORDER BY id LIMIT ?",
            (mission_id, after_id, max(1, min(limit, 1000))),
        ).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "kind": r["kind"], "data": json.loads(r["data"])} for r in rows]

    # ---- missions ------------------------------------------------------------------
    def submit(self, *, title: str, goal: str, repo: str, payload: dict[str, Any] | None = None,
               priority: int = 5, max_attempts: int = 3) -> str:
        mid = "m-" + uuid.uuid4().hex[:12]
        t = self.clock()
        with self._tx() as c:
            c.execute(
                "INSERT INTO missions(id,title,goal,repo,status,priority,max_attempts,next_run_at,payload,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (mid, title, goal, repo, QUEUED, priority, max_attempts, 0, json.dumps(payload or {}), t, t),
            )
            self._event(c, mid, "submitted", {"title": title, "repo": repo, "priority": priority})
        return mid

    @staticmethod
    def _row(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        d["checkpoint"] = json.loads(d["checkpoint"])
        return d

    def get(self, mission_id: str) -> dict[str, Any]:
        r = self._raw().execute("SELECT * FROM missions WHERE id=?", (mission_id,)).fetchone()
        if r is None:
            raise NotFound(mission_id)
        return self._row(r)

    def list(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        q = "SELECT * FROM missions"
        args: list[Any] = []
        if status:
            q += " WHERE status=?"
            args.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(max(1, min(limit, 500)))
        return [self._row(r) for r in self._raw().execute(q, args).fetchall()]

    def _transition(self, c: sqlite3.Connection, mission_id: str, new: str, **fields: Any) -> None:
        r = c.execute("SELECT status FROM missions WHERE id=?", (mission_id,)).fetchone()
        if r is None:
            raise NotFound(mission_id)
        old = r["status"]
        if new not in TRANSITIONS.get(old, set()):
            raise InvalidTransition(f"{old} -> {new}")
        sets = ["status=?", "updated_at=?"]
        vals: list[Any] = [new, self.clock()]
        for k, v in fields.items():
            sets.append(f"{k}=?")
            vals.append(v)
        vals.append(mission_id)
        c.execute(f"UPDATE missions SET {', '.join(sets)} WHERE id=?", vals)
        self._event(c, mission_id, "transition", {"from": old, "to": new, **{k: v for k, v in fields.items() if k in ("stage", "last_error")}})

    def transition(self, mission_id: str, new: str, **fields: Any) -> None:
        with self._tx() as c:
            self._transition(c, mission_id, new, **fields)

    # ---- worker protocol -----------------------------------------------------------
    def recover_expired(self) -> list[str]:
        """Missions whose worker died (lease expired) go back to the queue to be resumed."""
        t = self.clock()
        recovered: list[str] = []
        with self._tx() as c:
            rows = c.execute(
                "SELECT id, attempts, max_attempts FROM missions WHERE status=? AND lease_expires IS NOT NULL AND lease_expires<?",
                (RUNNING, t),
            ).fetchall()
            for r in rows:
                c.execute("DELETE FROM locks WHERE owner=?", (r["id"],))   # a dead worker must not keep the heavy-model lock for its TTL
                attempts = r["attempts"] + 1
                if attempts >= r["max_attempts"]:
                    self._transition(c, r["id"], FAILED, attempts=attempts, lease_owner=None, lease_expires=None,
                                     last_error="lease expired too many times (worker crashed)")
                else:
                    self._transition(c, r["id"], RETRY_WAIT, attempts=attempts, lease_owner=None, lease_expires=None,
                                     next_run_at=t + backoff_seconds(attempts), last_error="lease expired (worker crashed); resuming")
                    recovered.append(r["id"])
        return recovered

    def claim(self, worker: str, lease_seconds: float = 600.0) -> dict[str, Any] | None:
        """Atomically claim the next runnable mission (priority, then oldest)."""
        t = self.clock()
        self.recover_expired()
        with self._tx() as c:
            row = c.execute(
                "SELECT id FROM missions WHERE (status=? OR (status IN (?,?,?) AND next_run_at<=?)) AND next_run_at<=?"
                " ORDER BY priority ASC, created_at ASC LIMIT 1",
                (QUEUED, RETRY_WAIT, PUBLISH_APPROVED, DEPLOY_APPROVED, t, t),
            ).fetchone()
            if row is None:
                return None
            mid = row["id"]
            cur = c.execute("SELECT status FROM missions WHERE id=?", (mid,)).fetchone()["status"]
            self._transition(c, mid, RUNNING, lease_owner=worker, lease_expires=t + lease_seconds, prev_status=cur)
        return self.get(mid)

    def heartbeat(self, mission_id: str, worker: str, lease_seconds: float = 600.0) -> bool:
        with self._tx() as c:
            cur = c.execute(
                "UPDATE missions SET lease_expires=?, updated_at=? WHERE id=? AND lease_owner=? AND status=?",
                (self.clock() + lease_seconds, self.clock(), mission_id, worker, RUNNING),
            )
            return cur.rowcount == 1

    def set_stage(self, mission_id: str, stage: str, checkpoint_update: dict[str, Any] | None = None) -> None:
        with self._tx() as c:
            r = c.execute("SELECT checkpoint FROM missions WHERE id=?", (mission_id,)).fetchone()
            if r is None:
                raise NotFound(mission_id)
            cp = json.loads(r["checkpoint"])
            cp.update(checkpoint_update or {})
            c.execute("UPDATE missions SET stage=?, checkpoint=?, updated_at=? WHERE id=?",
                      (stage, json.dumps(cp, default=str), self.clock(), mission_id))
            self._event(c, mission_id, "stage", {"stage": stage})

    def finish(self, mission_id: str, new: str, **fields: Any) -> None:
        """Leave RUNNING for a non-failure state and release the lease."""
        self.transition(mission_id, new, lease_owner=None, lease_expires=None, **fields)

    def fail_attempt(self, mission_id: str, error: str, retryable: bool = True, count_attempt: bool = True) -> str:
        """Record a failure; schedule a backed-off retry or fail for good. Returns the new status."""
        err = scrub_secrets(error)[:2000]
        with self._tx() as c:
            m = c.execute("SELECT attempts, max_attempts FROM missions WHERE id=?", (mission_id,)).fetchone()
            if m is None:
                raise NotFound(mission_id)
            attempts = m["attempts"] + (1 if count_attempt else 0)
            if not retryable or attempts >= m["max_attempts"]:
                self._transition(c, mission_id, FAILED, attempts=attempts, last_error=err, lease_owner=None, lease_expires=None)
                return FAILED
            delay = backoff_seconds(attempts) if count_attempt else 30.0
            self._transition(c, mission_id, RETRY_WAIT, attempts=attempts, last_error=err, lease_owner=None,
                             lease_expires=None, next_run_at=self.clock() + delay)
            return RETRY_WAIT

    def defer(self, mission_id: str, seconds: float, reason: str) -> None:
        """Put a RUNNING mission back in the queue without consuming an attempt (e.g. heavy model busy)."""
        self.transition(mission_id, QUEUED, lease_owner=None, lease_expires=None,
                        next_run_at=self.clock() + seconds, last_error=reason[:300])

    # ---- operator controls ---------------------------------------------------------
    def retry(self, mission_id: str, reset_attempts: bool = True) -> None:
        with self._tx() as c:
            st = c.execute("SELECT status FROM missions WHERE id=?", (mission_id,)).fetchone()
            if st is None:
                raise NotFound(mission_id)
            if st["status"] not in (FAILED, SUSPENDED, READY_FOR_REVIEW):
                raise InvalidTransition(f"retry not allowed from {st['status']}")
            extra: dict[str, Any] = {"attempts": 0} if reset_attempts else {}
            self._transition(c, mission_id, QUEUED, next_run_at=0, last_error="", **extra)

    def suspend(self, mission_id: str) -> None:
        with self._tx() as c:
            st = c.execute("SELECT status FROM missions WHERE id=?", (mission_id,)).fetchone()
            if st is None:
                raise NotFound(mission_id)
            self._transition(c, mission_id, SUSPENDED, lease_owner=None, lease_expires=None)

    def resume(self, mission_id: str) -> None:
        self.transition(mission_id, QUEUED, next_run_at=0)

    def cancel(self, mission_id: str) -> None:
        self.transition(mission_id, CANCELLED, lease_owner=None, lease_expires=None)

    def holds_lease(self, mission_id: str, worker: str) -> bool:
        r = self._raw().execute("SELECT status, lease_owner FROM missions WHERE id=?", (mission_id,)).fetchone()
        return r is not None and r["status"] == RUNNING and r["lease_owner"] == worker

    def is_interrupted(self, mission_id: str) -> bool:
        """Workers poll this between stages: operator suspended/cancelled a running mission."""
        return self.get(mission_id)["status"] in (SUSPENDED, CANCELLED)

    # ---- locks ---------------------------------------------------------------------
    def acquire_lock(self, name: str, owner: str, ttl: float) -> bool:
        t = self.clock()
        with self._tx() as c:
            r = c.execute("SELECT owner, expires FROM locks WHERE name=?", (name,)).fetchone()
            if r is not None and r["expires"] > t and r["owner"] != owner:
                return False
            c.execute("INSERT OR REPLACE INTO locks(name, owner, expires) VALUES (?,?,?)", (name, owner, t + ttl))
            return True

    def release_lock(self, name: str, owner: str) -> bool:
        with self._tx() as c:
            cur = c.execute("DELETE FROM locks WHERE name=? AND owner=?", (name, owner))
            return cur.rowcount == 1

    def lock_holder(self, name: str) -> str | None:
        r = self._raw().execute("SELECT owner, expires FROM locks WHERE name=?", (name,)).fetchone()
        if r is None or r["expires"] <= self.clock():
            return None
        return r["owner"]

    # ---- provider quota ------------------------------------------------------------
    def mark_quota_exhausted(self, provider: str, until: float, reason: str = "") -> None:
        with self._tx() as c:
            c.execute("INSERT OR REPLACE INTO quota(provider, exhausted_until, reason) VALUES (?,?,?)",
                      (provider, until, scrub_secrets(reason)[:300]))

    def quota_exhausted(self, provider: str) -> bool:
        r = self._raw().execute("SELECT exhausted_until FROM quota WHERE provider=?", (provider,)).fetchone()
        return r is not None and r["exhausted_until"] > self.clock()

    def quota_snapshot(self) -> dict[str, Any]:
        t = self.clock()
        return {r["provider"]: {"exhausted_until": r["exhausted_until"], "active": r["exhausted_until"] > t, "reason": r["reason"]}
                for r in self._raw().execute("SELECT * FROM quota").fetchall()}

