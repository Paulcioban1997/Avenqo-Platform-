"""Circuit breaker par fournisseur LLM (partagé multi-workers avec repli mémoire).

Persiste l'état des circuits ouverts dans ``platform_ai_provider_circuits``
(migration 0132) avec un cache lecture court (5 s) pour ne pas ajouter de
latence sur chaque appel LLM. Si la base est indisponible (tests unitaires
isolés ou panne PG transitoire), le fonctionnement en mémoire reste actif.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_log = logging.getLogger(__name__)
_DB_SYNC_TTL_SECONDS = 5.0


@dataclass
class _ProviderState:
    consecutive_failures: int = 0
    opened_at: float | None = None
    opened_until_epoch: float | None = None
    last_error_category: str | None = None


class ProviderCircuitBreaker:
    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 30.0) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._states: dict[str, _ProviderState] = {}
        self._lock = threading.Lock()
        self._last_db_sync: float = 0.0

    def configure(self, failure_threshold: int, cooldown_seconds: float) -> None:
        """Met à jour les seuils sans réinitialiser l'état courant des fournisseurs."""
        with self._lock:
            self._threshold = failure_threshold
            self._cooldown = cooldown_seconds

    def _state(self, provider: str) -> _ProviderState:
        return self._states.setdefault(provider, _ProviderState())

    def _sync_from_db_if_stale(self) -> None:
        now_mono = time.monotonic()
        if now_mono - self._last_db_sync < _DB_SYNC_TTL_SECONDS:
            return
        self._last_db_sync = now_mono
        try:
            from sqlalchemy import text
            from backend.app.database.session import SessionLocal

            now_utc = datetime.now(timezone.utc)
            with SessionLocal() as db:
                rows = db.execute(
                    text(
                        "SELECT candidate_id, consecutive_failures, opened_until, last_error_category "
                        "FROM public.platform_ai_provider_circuits"
                    )
                ).all()
            with self._lock:
                for cid, fails, opened_until, err_cat in rows:
                    st = self._state(str(cid))
                    st.consecutive_failures = int(fails or 0)
                    st.last_error_category = err_cat
                    if opened_until is not None:
                        ou = opened_until if opened_until.tzinfo else opened_until.replace(tzinfo=timezone.utc)
                        if ou > now_utc:
                            st.opened_until_epoch = ou.timestamp()
                            st.opened_at = now_mono - max(0.0, self._cooldown - (ou - now_utc).total_seconds())
                        else:
                            st.opened_until_epoch = None
                            st.opened_at = None
        except Exception:
            # Graceful in-memory fallback when table is absent (e.g. SQLite unit tests)
            return

    def _persist_state(self, candidate_id: str, state: _ProviderState) -> None:
        provider_name = candidate_id.partition(":")[0] or candidate_id
        opened_until_dt = (
            datetime.fromtimestamp(state.opened_until_epoch, tz=timezone.utc)
            if state.opened_until_epoch is not None
            else None
        )
        try:
            from sqlalchemy import text
            from backend.app.database.session import SessionLocal

            with SessionLocal() as db:
                db.execute(
                    text(
                        "INSERT INTO public.platform_ai_provider_circuits "
                        "(candidate_id, provider, consecutive_failures, opened_until, last_error_category, updated_at) "
                        "VALUES (:cid, :prov, :fails, :opened, :err, CURRENT_TIMESTAMP) "
                        "ON CONFLICT (candidate_id) DO UPDATE SET "
                        "consecutive_failures = EXCLUDED.consecutive_failures, "
                        "opened_until = EXCLUDED.opened_until, "
                        "last_error_category = EXCLUDED.last_error_category, "
                        "updated_at = CURRENT_TIMESTAMP"
                    ),
                    {
                        "cid": candidate_id[:128],
                        "prov": provider_name[:32],
                        "fails": state.consecutive_failures,
                        "opened": opened_until_dt,
                        "err": (state.last_error_category or None),
                    },
                )
                db.commit()
        except Exception:
            return

    def is_open(self, provider: str) -> bool:
        self._sync_from_db_if_stale()
        with self._lock:
            state = self._state(provider)
            if state.opened_until_epoch is not None:
                if time.time() >= state.opened_until_epoch:
                    state.opened_at = None
                    state.opened_until_epoch = None
                    state.consecutive_failures = 0
                    return False
                return True
            if state.opened_at is None:
                return False
            if time.monotonic() - state.opened_at >= self._cooldown:
                state.opened_at = None
                state.opened_until_epoch = None
                state.consecutive_failures = 0
                return False
            return True

    def record_success(self, provider: str) -> None:
        with self._lock:
            state = self._state(provider)
            had_state = state.consecutive_failures > 0 or state.opened_at is not None
            state.consecutive_failures = 0
            state.opened_at = None
            state.opened_until_epoch = None
            state.last_error_category = None
        if had_state:
            self._persist_state(provider, state)

    def record_failure(self, provider: str, category: str | None = None) -> None:
        with self._lock:
            state = self._state(provider)
            state.consecutive_failures += 1
            if category:
                state.last_error_category = category[:64]
            if state.consecutive_failures >= self._threshold and state.opened_at is None:
                state.opened_at = time.monotonic()
                state.opened_until_epoch = (datetime.now(timezone.utc) + timedelta(seconds=self._cooldown)).timestamp()
        self._persist_state(provider, state)

    def status_for(self, provider: str) -> str:
        return "open" if self.is_open(provider) else "closed"

    def snapshot(self) -> dict[str, dict[str, object]]:
        self._sync_from_db_if_stale()
        with self._lock:
            return {
                cid: {
                    "status": "open" if (st.opened_until_epoch and time.time() < st.opened_until_epoch) else "closed",
                    "consecutive_failures": st.consecutive_failures,
                    "last_error_category": st.last_error_category,
                }
                for cid, st in self._states.items()
            }


_global_breaker = ProviderCircuitBreaker()


def get_circuit_breaker() -> ProviderCircuitBreaker:
    return _global_breaker
