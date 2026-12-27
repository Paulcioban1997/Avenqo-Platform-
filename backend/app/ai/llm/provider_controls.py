"""DB-persisted Super Admin governance controls for the 4 AI providers (Phase 9.3).

Allows authorized PLATFORM_SUPER_ADMIN operators to dynamically:
- enable/disable any provider (`openai`, `anthropic`, `gemini`, `xai`) across all workers
- adjust provider priority rank for fallback ordering
- restrict approved models per provider
- set optional per-provider monthly USD caps and governance notes

Uses a short 5s read cache with graceful in-memory fallback when PostgreSQL is
absent (e.g. SQLite unit tests). Never stores or exposes API keys.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

SUPPORTED_PROVIDERS: tuple[str, ...] = ("openai", "anthropic", "gemini", "xai")
_DEFAULT_RANKS: dict[str, int] = {
    "openai": 10,
    "anthropic": 20,
    "gemini": 30,
    "xai": 40,
}
_SYNC_TTL_SECONDS = 5.0


@dataclass(slots=True)
class ProviderControlState:
    provider: str
    enabled: bool = True
    priority_rank: int = 100
    approved_models: list[str] = field(default_factory=list)
    monthly_usd_cap: float | None = None
    note: str | None = None
    updated_by: str | None = None
    updated_at: str | None = None


def _default_states() -> dict[str, ProviderControlState]:
    return {
        code: ProviderControlState(provider=code, enabled=True, priority_rank=_DEFAULT_RANKS[code])
        for code in SUPPORTED_PROVIDERS
    }


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) or None


def _parse_models(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(m).strip() for m in raw if str(m).strip()]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(m).strip() for m in parsed if str(m).strip()]
        except ValueError:
            return []
    return []


class ProviderControlRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, ProviderControlState] = _default_states()
        self._last_sync: float = 0.0

    def invalidate(self) -> None:
        with self._lock:
            self._last_sync = 0.0

    def reset_memory(self) -> None:
        """Test helper: restores defaults in memory without touching the DB."""
        with self._lock:
            self._states = _default_states()
            self._last_sync = time.monotonic()

    def set_override_memory(
        self,
        provider: str,
        *,
        enabled: bool | None = None,
        priority_rank: int | None = None,
        approved_models: list[str] | None = None,
        monthly_usd_cap: float | None = None,
    ) -> None:
        """In-memory override helper (used by unit tests & isolated failover harnesses)."""
        code = provider.casefold()
        with self._lock:
            st = self._states.setdefault(
                code,
                ProviderControlState(provider=code, priority_rank=_DEFAULT_RANKS.get(code, 100)),
            )
            if enabled is not None:
                st.enabled = bool(enabled)
            if priority_rank is not None:
                st.priority_rank = int(priority_rank)
            if approved_models is not None:
                st.approved_models = [m.strip() for m in approved_models if m.strip()]
            if monthly_usd_cap is not None:
                st.monthly_usd_cap = float(monthly_usd_cap)
            self._last_sync = time.monotonic()

    def _sync_from_db_if_stale(self) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last_sync < _SYNC_TTL_SECONDS:
                return
            self._last_sync = now
        try:
            from backend.app.database.session import SessionLocal

            with SessionLocal() as db:
                rows = db.execute(
                    text(
                        "SELECT provider, enabled, priority_rank, approved_models, "
                        "monthly_usd_cap, note, updated_by, updated_at "
                        "FROM platform_ai_provider_controls"
                    )
                ).mappings().all()
        except Exception:
            return

        if not rows:
            return
        with self._lock:
            for r in rows:
                code = str(r["provider"]).casefold()
                updated_at_raw = r.get("updated_at")
                updated_at_iso = _iso(updated_at_raw)
                cap_raw = r.get("monthly_usd_cap")
                self._states[code] = ProviderControlState(
                    provider=code,
                    enabled=bool(r["enabled"]),
                    priority_rank=int(r["priority_rank"]),
                    approved_models=_parse_models(r.get("approved_models")),
                    monthly_usd_cap=float(cap_raw) if cap_raw is not None else None,
                    note=str(r["note"]) if r.get("note") is not None else None,
                    updated_by=str(r["updated_by"]) if r.get("updated_by") is not None else None,
                    updated_at=updated_at_iso,
                )

    def is_enabled(self, provider: str) -> bool:
        self._sync_from_db_if_stale()
        code = provider.casefold()
        with self._lock:
            st = self._states.get(code)
            return True if st is None else bool(st.enabled)

    def priority_rank(self, provider: str) -> int:
        self._sync_from_db_if_stale()
        code = provider.casefold()
        with self._lock:
            st = self._states.get(code)
            return _DEFAULT_RANKS.get(code, 100) if st is None else int(st.priority_rank)

    def has_custom_priority(self) -> bool:
        """True only when a Super Admin changed at least one default priority rank."""
        self._sync_from_db_if_stale()
        with self._lock:
            return any(
                int(st.priority_rank) != _DEFAULT_RANKS.get(code, 100)
                for code, st in self._states.items()
            )

    def approved_models(self, provider: str) -> list[str]:
        self._sync_from_db_if_stale()
        code = provider.casefold()
        with self._lock:
            st = self._states.get(code)
            return list(st.approved_models) if st is not None else []

    def get_all(self, db: Session | None = None) -> dict[str, ProviderControlState]:
        if db is not None:
            try:
                rows = db.execute(
                    text(
                        "SELECT provider, enabled, priority_rank, approved_models, "
                        "monthly_usd_cap, note, updated_by, updated_at "
                        "FROM platform_ai_provider_controls ORDER BY priority_rank, provider"
                    )
                ).mappings().all()
                fresh = _default_states()
                for r in rows:
                    code = str(r["provider"]).casefold()
                    updated_at_raw = r.get("updated_at")
                    cap_raw = r.get("monthly_usd_cap")
                    fresh[code] = ProviderControlState(
                        provider=code,
                        enabled=bool(r["enabled"]),
                        priority_rank=int(r["priority_rank"]),
                        approved_models=_parse_models(r.get("approved_models")),
                        monthly_usd_cap=float(cap_raw) if cap_raw is not None else None,
                        note=str(r["note"]) if r.get("note") is not None else None,
                        updated_by=str(r["updated_by"]) if r.get("updated_by") is not None else None,
                        updated_at=_iso(updated_at_raw),
                    )
                with self._lock:
                    self._states = fresh
                    self._last_sync = time.monotonic()
                return dict(fresh)
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
        self._sync_from_db_if_stale()
        with self._lock:
            return dict(self._states)

    def update_control(
        self,
        db: Session,
        provider: str,
        *,
        enabled: bool,
        priority_rank: int,
        approved_models: list[str] | None,
        monthly_usd_cap: float | None,
        note: str | None,
        updated_by: UUID | str | None,
    ) -> ProviderControlState:
        code = provider.casefold()
        if code not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider: {provider}")
        cleaned_models = [str(m).strip()[:120] for m in (approved_models or []) if str(m).strip()]
        cap_decimal = Decimal(str(monthly_usd_cap)).quantize(Decimal("0.0001")) if monthly_usd_cap is not None else None
        cleaned_note = (note or "").strip()[:500] or None
        now = datetime.now(timezone.utc)
        uid_str = str(updated_by) if updated_by is not None else None
        is_pg = db.get_bind().dialect.name == "postgresql"
        models_payload = json.dumps(cleaned_models)
        if is_pg:
            db.execute(
                text(
                    "INSERT INTO platform_ai_provider_controls "
                    "(provider, enabled, priority_rank, approved_models, monthly_usd_cap, note, updated_by, updated_at) "
                    "VALUES (:prov, :enabled, :rank, CAST(:models AS jsonb), :cap, :note, :uid, :now) "
                    "ON CONFLICT (provider) DO UPDATE SET "
                    "enabled = EXCLUDED.enabled, "
                    "priority_rank = EXCLUDED.priority_rank, "
                    "approved_models = EXCLUDED.approved_models, "
                    "monthly_usd_cap = EXCLUDED.monthly_usd_cap, "
                    "note = EXCLUDED.note, "
                    "updated_by = EXCLUDED.updated_by, "
                    "updated_at = EXCLUDED.updated_at"
                ),
                {
                    "prov": code,
                    "enabled": bool(enabled),
                    "rank": int(priority_rank),
                    "models": models_payload,
                    "cap": cap_decimal,
                    "note": cleaned_note,
                    "uid": uid_str,
                    "now": now,
                },
            )
        else:
            db.execute(
                text(
                    "INSERT INTO platform_ai_provider_controls "
                    "(provider, enabled, priority_rank, approved_models, monthly_usd_cap, note, updated_by, updated_at) "
                    "VALUES (:prov, :enabled, :rank, :models, :cap, :note, :uid, :now) "
                    "ON CONFLICT (provider) DO UPDATE SET "
                    "enabled = EXCLUDED.enabled, "
                    "priority_rank = EXCLUDED.priority_rank, "
                    "approved_models = EXCLUDED.approved_models, "
                    "monthly_usd_cap = EXCLUDED.monthly_usd_cap, "
                    "note = EXCLUDED.note, "
                    "updated_by = EXCLUDED.updated_by, "
                    "updated_at = EXCLUDED.updated_at"
                ),
                {
                    "prov": code,
                    "enabled": bool(enabled),
                    "rank": int(priority_rank),
                    "models": models_payload,
                    "cap": float(cap_decimal) if cap_decimal is not None else None,
                    "note": cleaned_note,
                    "uid": uid_str,
                    "now": now,
                },
            )
        db.commit()
        state = ProviderControlState(
            provider=code,
            enabled=bool(enabled),
            priority_rank=int(priority_rank),
            approved_models=cleaned_models,
            monthly_usd_cap=float(cap_decimal) if cap_decimal is not None else None,
            note=cleaned_note,
            updated_by=uid_str,
            updated_at=now.isoformat(),
        )
        with self._lock:
            self._states[code] = state
            self._last_sync = time.monotonic()
        return state


_global_controls = ProviderControlRegistry()


def get_provider_controls() -> ProviderControlRegistry:
    return _global_controls
