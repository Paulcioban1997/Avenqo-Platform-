"""Politique CORE d'import de données — indépendante des modules optionnels.

L'ingestion de données (Connections / "Charger mes données") est une
capacité de plateforme disponible dès l'offre Demo, sans activer aucun
module métier optionnel (retail/crm/accounting). Seules des limites
dépendant du plan (nombre de datasets, taille de fichier) s'appliquent ici.
L'activation d'un module optionnel reste requise uniquement pour EXÉCUTER
une capacité métier sur un dataset déjà importé (voir
`CapabilityExecutionGate`).
"""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Company, Dataset
from payments.plans import BYTES_PER_GIB, BYTES_PER_MIB, data_import_limits_for
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


def _limit_file_bytes(limits: object) -> int:
    value = getattr(limits, "max_file_bytes", None)
    if isinstance(value, int):
        return value
    return int(getattr(limits, "max_file_mb")) * BYTES_PER_MIB


def _optional_storage_bytes(limits: object) -> int | None:
    value = getattr(limits, "max_storage_bytes", None)
    if isinstance(value, int):
        return value
    storage_gb = getattr(limits, "max_storage_gb", None)
    if isinstance(storage_gb, bool) or storage_gb is None:
        return None
    if isinstance(storage_gb, (int, float)) and storage_gb > 0:
        return int(storage_gb * BYTES_PER_GIB)
    return None


def _cumulative_quota_enforced(limits: object) -> bool:
    """Cumulative plan storage is enforced only after commercial activation.

    Isolated fixtures may still set an explicit byte ceiling without the
    commercial flag. The live catalog keeps `storage_commercially_approved`
    false, so the 10 GiB / 50 GiB targets stay inactive.
    """

    explicit = getattr(limits, "cumulative_quota_enforced", None)
    if isinstance(explicit, bool):
        return explicit
    approved = getattr(limits, "storage_commercially_approved", None)
    if approved is False:
        return False
    if approved is True:
        return _optional_storage_bytes(limits) is not None
    return _optional_storage_bytes(limits) is not None


class DataImportQuotaExceeded(ValueError):
    """Le nombre de datasets ou le volume de stockage cumulé dépasse la limite de l'offre."""


class DataImportFileTooLargeError(DataImportQuotaExceeded):
    """La taille du fichier unitaire dépasse la limite autorisée par l'offre."""


class DataImportStorageUnavailableError(DataImportQuotaExceeded):
    """La capacité physique du volume de stockage hôte (ex. Railway) est insuffisante."""


class DataImportPolicy:
    """Résout les limites CORE d'import de données pour le plan d'un tenant."""

    def __init__(
        self,
        session: Session,
        artifact_root: Path | None = None,
        s3_storage: Any | None = None,
    ) -> None:
        self._session = session
        if artifact_root is None:
            try:
                from backend.app.config.settings import get_settings
                self._artifact_root = Path(get_settings().artifact_root).resolve()
            except Exception:
                self._artifact_root = Path("./artifacts").resolve()
        else:
            self._artifact_root = Path(artifact_root).resolve()
        self._s3_storage = s3_storage

    def current_storage_bytes(self, tenant: TenantContext) -> int:
        """Calcule la consommation de stockage réelle en octets pour ce tenant de manière unifiée sans double comptage."""
        company_id = tenant.company_id
        company_id_str = str(company_id)

        # 1. Objets S3 (si configurés et client opérationnel)
        canonical_objects: dict[str, int] = {}
        if self._s3_storage is not None and getattr(self._s3_storage, "_s3", None) is not None:
            try:
                s3_objs = self._s3_storage.list_tenant_objects(company_id)
                canonical_objects.update(s3_objs)
            except Exception as exc:
                logger.warning("Échec listing objets S3 pour tenant %s: %s", company_id, exc)

        # 2. Objets locaux sous company_datasets (sans double-comptage avec S3)
        local_company_dir = (self._artifact_root / "company_datasets" / company_id_str).resolve()
        if local_company_dir.exists() and local_company_dir.is_dir():
            for p in local_company_dir.rglob("*"):
                if p.is_file():
                    try:
                        rel = str(p.relative_to(local_company_dir)).replace("\\", "/")
                        if rel not in canonical_objects:
                            canonical_objects[rel] = p.stat().st_size
                    except OSError:
                        pass

        # 3. Artefacts directs sous artifact_root / company_id (legacy ou imports directs)
        direct_artifact_bytes = 0
        direct_dir = (self._artifact_root / company_id_str).resolve()
        if direct_dir.exists() and direct_dir.is_dir():
            for p in direct_dir.rglob("*"):
                if p.is_file():
                    try:
                        direct_artifact_bytes += p.stat().st_size
                    except OSError:
                        pass

        return sum(canonical_objects.values()) + direct_artifact_bytes

    def max_upload_bytes(self, tenant: TenantContext, global_ceiling_bytes: int | None = None) -> int:
        """Le plan définit la taille maximale d'un fichier à charger."""
        limits = data_import_limits_for(self._plan_code(tenant))
        plan_bytes = _limit_file_bytes(limits)
        if global_ceiling_bytes is not None and global_ceiling_bytes > 0:
            return min(global_ceiling_bytes, plan_bytes)
        return plan_bytes

    def storage_quota_for_tenant(self, tenant: TenantContext) -> dict[str, object]:
        """Retourne les quotas d'import et de stockage alloués pour l'abonnement du tenant."""
        plan = self._plan_code(tenant)
        limits = data_import_limits_for(plan)
        count = self._session.scalar(
            select(func.count()).select_from(Dataset).where(Dataset.company_id == tenant.company_id)
        ) or 0
        used_bytes = self.current_storage_bytes(tenant)
        target_bytes = _optional_storage_bytes(limits)
        cumulative_enforced = _cumulative_quota_enforced(limits)
        max_bytes = target_bytes if cumulative_enforced else None
        max_file_bytes = _limit_file_bytes(limits)
        available_bytes = None if max_bytes is None else max(0, max_bytes - used_bytes)

        host_free_bytes: int | None = None
        try:
            if self._artifact_root.exists():
                host_free_bytes = shutil.disk_usage(self._artifact_root).free
        except Exception:
            pass

        return {
            "plan": plan,
            "max_storage_gb": limits.max_storage_gb,
            "max_storage_label": limits.max_storage_label,
            "max_storage_bytes": max_bytes,
            "commercial_storage_target_gib": limits.max_storage_gb,
            "commercial_storage_target_bytes": target_bytes,
            "cumulative_quota_enforced": cumulative_enforced,
            "used_storage_bytes": used_bytes,
            "used_storage_mb": round(used_bytes / BYTES_PER_MIB, 2),
            "used_storage_gb": round(used_bytes / BYTES_PER_GIB, 4),
            "available_storage_bytes": available_bytes,
            "max_file_mb": limits.max_file_mb,
            "max_file_bytes": max_file_bytes,
            "max_file_unit": "MiB",
            "max_storage_unit": "GiB",
            "storage_commercially_approved": bool(getattr(limits, "storage_commercially_approved", False)),
            "max_datasets": limits.max_datasets,
            "max_concurrent_uploads": limits.max_concurrent_uploads,
            "current_datasets_count": count,
            "host_disk_free_bytes": host_free_bytes,
        }

    def check_dataset_quota(self, tenant: TenantContext) -> None:
        limits = data_import_limits_for(self._plan_code(tenant))
        count = self._session.scalar(
            select(func.count()).select_from(Dataset).where(Dataset.company_id == tenant.company_id)
        ) or 0
        if count >= limits.max_datasets:
            raise DataImportQuotaExceeded(
                f"Limite de {limits.max_datasets} jeux de données atteinte."
            )

    def check_storage_quota(self, tenant: TenantContext, incoming_bytes: int = 0) -> None:
        """Vérifie la limite unitaire, le quota cumulé du plan et la capacité physique du volume."""
        plan = self._plan_code(tenant)
        limits = data_import_limits_for(plan)
        max_file_bytes = _limit_file_bytes(limits)

        # 1. Vérification limite unitaire par fichier, distincte du cumul
        if incoming_bytes > max_file_bytes:
            incoming_mb = round(incoming_bytes / BYTES_PER_MIB, 2)
            raise DataImportFileTooLargeError(
                f"La taille du fichier ({incoming_mb} Mio) dépasse le plafond commercial provisoire de {limits.max_file_mb} Mio par fichier."
            )

        # 2. Quota cumulatif seulement après activation commerciale, ou
        # lorsqu'un test fixe explicitement un plafond technique.
        if _cumulative_quota_enforced(limits):
            max_storage_bytes = _optional_storage_bytes(limits)
            used_bytes = self.current_storage_bytes(tenant)
            if max_storage_bytes is not None and (used_bytes + incoming_bytes) > max_storage_bytes:
                incoming_mb = round(incoming_bytes / BYTES_PER_MIB, 2)
                available_mb = round(max(0, max_storage_bytes - used_bytes) / BYTES_PER_MIB, 2)
                raise DataImportQuotaExceeded(
                    f"Capacité de stockage cumulé dépassée : l'import nécessite {incoming_mb} Mio mais l'espace disponible est de {available_mb} Mio."
                )

        # 3. Vérification de la capacité physique de l'hôte (volume Railway / disque)
        try:
            if self._artifact_root.exists():
                free_bytes = shutil.disk_usage(self._artifact_root).free
                if incoming_bytes > free_bytes:
                    incoming_mb = round(incoming_bytes / (1024 * 1024), 2)
                    free_mb = round(free_bytes / (1024 * 1024), 2)
                    raise DataImportStorageUnavailableError(
                        f"Capacité de stockage d'infrastructure temporairement insuffisante ({incoming_mb} Mo requis, {free_mb} Mo réels disponibles sur le volume Railway). Veuillez contacter le support."
                    )
        except (DataImportStorageUnavailableError, DataImportQuotaExceeded):
            raise
        except Exception:
            pass

    def _plan_code(self, tenant: TenantContext) -> str:
        plan = self._session.scalar(
            select(Company.subscription_plan).where(Company.id == tenant.company_id)
        )
        return plan or "demo"
