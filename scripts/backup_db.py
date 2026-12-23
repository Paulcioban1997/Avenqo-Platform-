"""CLI opérations : crée une sauvegarde de la base de données Avenqo.

Usage :
    python scripts/backup_db.py

Outil interne admin/opérations uniquement — jamais exposé via HTTP (voir
docs/backup-and-disaster-recovery.md et tests/security/test_backup_restore_security.py).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

# Quand Python exécute directement `scripts/backup_db.py`, sys.path[0] pointe
# vers `/srv/scripts` et non vers la racine `/srv`. Ajouter explicitement la
# racine du projet permet d'importer le package `backend` de façon fiable dans
# le Cron Railway sans dépendre d'un PYTHONPATH externe.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.logging import configure_logging
from backend.app.services.backup_service import (
    BackupEnvironmentError,
    BackupService,
    database_scheme,
    resolve_backup_environment,
)


@dataclass(slots=True)
class BackupRuntimeSettings:
    """Configuration minimale du job de backup.

    Le cron de sauvegarde ne doit pas dépendre de la configuration HTTP,
    d'authentification ou Stripe de l'application principale. Il ne charge que
    les paramètres effectivement utilisés par ``BackupService``.
    """

    database_url: str
    environment: str
    app_version: str
    backup_root: str
    backup_retention_days: int
    backup_s3_endpoint_url: str | None
    backup_s3_bucket: str | None
    backup_s3_access_key: str | None
    backup_s3_secret_key: str | None
    backup_s3_region: str
    artifact_root: str = "var/artifacts"

    @property
    def backup_s3_enabled(self) -> bool:
        return bool(
            self.backup_s3_bucket
            and self.backup_s3_access_key
            and self.backup_s3_secret_key
        )


def _optional_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _load_backup_settings() -> BackupRuntimeSettings:
    app_database_url = os.getenv("DATABASE_URL", "").strip()
    if not app_database_url:
        raise RuntimeError("DATABASE_URL est requis pour exécuter une sauvegarde.")

    # A dedicated backup login may bypass tenant RLS without granting that
    # privilege to the live application login. Never allow a backup credential
    # to silently target a different database or host.
    database_url = os.getenv("BACKUP_DATABASE_URL", "").strip() or app_database_url
    if database_url != app_database_url:
        from sqlalchemy.engine import make_url

        try:
            app_target = make_url(app_database_url)
            backup_target = make_url(database_url)
            same_target = (
                app_target.host == backup_target.host
                and (app_target.port or 5432) == (backup_target.port or 5432)
                and app_target.database == backup_target.database
                and app_target.drivername.split("+", 1)[0]
                == backup_target.drivername.split("+", 1)[0]
            )
        except Exception:
            same_target = False
        if not same_target:
            raise RuntimeError(
                "BACKUP_DATABASE_URL doit cibler le même serveur et la même base que DATABASE_URL."
            )

    retention_raw = os.getenv("BACKUP_RETENTION_DAYS", "30").strip() or "30"
    try:
        retention_days = int(retention_raw)
    except ValueError as exc:
        raise RuntimeError("BACKUP_RETENTION_DAYS doit être un entier positif.") from exc
    if retention_days < 1:
        raise RuntimeError("BACKUP_RETENTION_DAYS doit être supérieur ou égal à 1.")

    try:
        environment = resolve_backup_environment(
            os.getenv("ENVIRONMENT"),
            os.getenv("RAILWAY_ENVIRONMENT_NAME") or os.getenv("RAILWAY_ENVIRONMENT"),
        )
    except BackupEnvironmentError as exc:
        raise RuntimeError(str(exc)) from exc

    return BackupRuntimeSettings(
        database_url=database_url,
        environment=environment,
        app_version=os.getenv("APP_VERSION", "0.1.0").strip() or "0.1.0",
        backup_root=os.getenv("BACKUP_ROOT", "var/backups").strip() or "var/backups",
        backup_retention_days=retention_days,
        backup_s3_endpoint_url=_optional_env("BACKUP_S3_ENDPOINT_URL"),
        backup_s3_bucket=_optional_env("BACKUP_S3_BUCKET"),
        backup_s3_access_key=_optional_env("BACKUP_S3_ACCESS_KEY"),
        backup_s3_secret_key=_optional_env("BACKUP_S3_SECRET_KEY"),
        backup_s3_region=os.getenv("BACKUP_S3_REGION", "auto").strip() or "auto",
        artifact_root=os.getenv("ARTIFACT_ROOT", "var/artifacts").strip() or "var/artifacts",
    )


def main() -> None:
    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    settings = _load_backup_settings()
    # Diagnostic SAFE : ne journalise jamais DATABASE_URL car elle contient des secrets.
    scheme = database_scheme(settings.database_url)
    artifact_dir = Path(settings.artifact_root)
    if not artifact_dir.is_absolute():
        artifact_dir = Path.cwd() / artifact_dir
    artifact_exists = artifact_dir.exists()
    artifact_file_count = 0
    if artifact_exists:
        artifact_file_count = sum(1 for path in artifact_dir.rglob("*") if path.is_file())
    print(
        "Backup démarré : "
        "env_database_url_present=true "
        "settings_database_url_present=true "
        f"database_scheme={scheme or 'unknown'} "
        f"backup_environment={settings.environment} "
        f"s3_prefix={settings.environment}/ "
        f"s3_enabled={settings.backup_s3_enabled} "
        f"artifact_root_configured={bool(settings.artifact_root)} "
        f"artifact_root_exists={artifact_exists} "
        f"artifact_file_count={artifact_file_count}"
    )
    service = BackupService(settings)  # type: ignore[arg-type]
    metadata = service.create_backup()
    print("Sauvegarde créée avec succès :")
    for key, value in metadata.to_safe_dict().items():
        print(f"  {key}: {value}")
    print(f"Répertoire : {service.root}")
    print(
        "artifacts_archived="
        f"{bool(metadata.artifacts_checksum_sha256)}"
    )
    # Fail closed for production: database-only backups are not full platform backups.
    # An operator may explicitly opt out only for a documented database-only job.
    required_setting = os.getenv("BACKUP_REQUIRE_ARTIFACTS")
    require_artifacts = (
        settings.environment.strip().lower() == "production"
        if required_setting is None
        else required_setting.strip().lower() in {"1", "true", "yes"}
    )
    if require_artifacts and not metadata.artifacts_checksum_sha256:
        print(
            "Échec de la sauvegarde : aucun artefact archivé alors que BACKUP_REQUIRE_ARTIFACTS est activé.",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
