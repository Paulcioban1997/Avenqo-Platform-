"""Tenant-isolated cache and single-flight for prepared READY datasets.

Interactive handlers currently rebuild the same prepared dataset on every
request: reload rows, clean, and profile. Concurrent page loads stampede that
work. This module keeps one in-memory copy per company/dataset/version and
lets waiters share the in-flight rebuild.
"""

from __future__ import annotations

from threading import Lock
from typing import Callable
from uuid import UUID

from backend.app.core.cache import tenant_cache
from shared.ai_engine.dataset_ingestion.prepared_dataset import PreparedCompanyDataset

PREPARED_DATASET_NAMESPACE = "prepared_dataset"
PREPARED_DATASET_TTL_SECONDS = 300

_LOCKS_GUARD = Lock()
_LOCKS: dict[str, Lock] = {}


def prepared_dataset_cache_key(dataset_id: UUID, version: int) -> str:
    return f"{dataset_id}:{version}"


def _lock_for(company_id: UUID, cache_key: str) -> Lock:
    full_key = f"{company_id}:{cache_key}"
    with _LOCKS_GUARD:
        lock = _LOCKS.get(full_key)
        if lock is None:
            lock = Lock()
            _LOCKS[full_key] = lock
        return lock


def get_or_build_prepared_dataset(
    *,
    company_id: UUID,
    dataset_id: UUID,
    version: int,
    builder: Callable[[], PreparedCompanyDataset],
) -> PreparedCompanyDataset:
    cache_key = prepared_dataset_cache_key(dataset_id, version)
    cached = tenant_cache.get(PREPARED_DATASET_NAMESPACE, company_id, cache_key)
    if isinstance(cached, PreparedCompanyDataset) and cached.company_id == company_id:
        return cached

    with _lock_for(company_id, cache_key):
        cached = tenant_cache.get(PREPARED_DATASET_NAMESPACE, company_id, cache_key)
        if isinstance(cached, PreparedCompanyDataset) and cached.company_id == company_id:
            return cached
        prepared = builder()
        if prepared.company_id != company_id or prepared.dataset_id != dataset_id:
            raise ValueError("Prepared dataset tenant mismatch")
        tenant_cache.set(
            PREPARED_DATASET_NAMESPACE,
            company_id,
            cache_key,
            prepared,
            ttl_seconds=PREPARED_DATASET_TTL_SECONDS,
        )
        return prepared
