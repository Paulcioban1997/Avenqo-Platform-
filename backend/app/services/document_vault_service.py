"""Phase 5B.1: Universal Document Storage Center service.

SECURITY & INFRASTRUCTURE INVARIANTS:
- Strictly separates Sandbox and Production storage prefixes.
- Private S3-compatible storage (DOCUMENT_S3_* / DATASET_S3_*) — EXPLICITLY REFUSES BACKUP_S3_BUCKET.
- Isolated persistent volume fallback when S3 vars are not yet provisioned.
- Enforces plan storage quotas server-side (Base: 500 GiB, Professional: 2 TiB, Enterprise: 100 TiB).
- Blocks dangerous upload formats (executables, scripts, HTML, SVG) & validates magic bytes.
- Generates HMAC-signed expiring download tokens (never exposes raw paths).
- ZERO AI credits consumed for storage, browsing, downloading, or ZIP export.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import time
import zipfile
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.core.platform_privacy import is_platform_operator
from backend.app.models.base import UserRole
from backend.app.models.commercial_documents import CompanyVaultDocument
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.services.document_stream_delivery import iter_document_bytes, sign_document_grant, verify_document_grant
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.services.document_stream_scan import ScanResult, document_read_allowed, scan_document_stream

MIB = 1024 ** 2
GIB = 1024 ** 3
TIB = 1024 ** 4

PLAN_STORAGE_QUOTA_BYTES: dict[str, int] = {
    "base": 500 * GIB,
    "demo": 500 * GIB,
    "professional": 2 * TIB,
    "enterprise": 100 * TIB,
}

PLAN_MAX_FILE_BYTES: dict[str, int] = {
    "base": 250 * MIB,
    "demo": 250 * MIB,
    "professional": 1 * GIB,
    "enterprise": 5 * GIB,
}

MULTIPART_CHUNK_BYTES = 8 * MIB
MAX_BUFFERED_DOWNLOAD_BYTES = 100 * MIB

class StorageLimitExceededError(ValueError):
    """Raised when an upload exceeds the plan single-file limit or total quota (maps to HTTP 413)."""

BLOCKED_EXTENSIONS = frozenset({
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".bash", ".js", ".mjs",
    ".cjs", ".vbs", ".hta", ".scr", ".jar", ".msi", ".html", ".htm", ".svg", ".php",
})

ALLOWED_MIME_PREFIXES = (
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/tiff",
    "text/csv",
    "text/plain",
    "application/json",
    "application/vnd.openxmlformats-officedocument",
    "application/vnd.ms-excel",
)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB per single file upload


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "document.pdf").strip())
    return cleaned.strip("._")[:160] or "document.pdf"


_EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def scan_upload_payload(content: bytes) -> str:
    """Lightweight deterministic signature scanner (returns 'clean' or 'quarantined')."""
    if not content:
        return "clean"
    if _EICAR_SIGNATURE in content:
        return "quarantined"
    head = content[:128].lstrip().lower()
    if head.startswith((b"mz", b"\x7felf", b"<!doctype html", b"<html", b"<script", b"<svg")):
        return "quarantined"
    return "clean"


def validate_upload_header(filename: str, mime_type: str, head_bytes: bytes) -> None:
    if not head_bytes:
        raise ValueError("Le fichier est vide.")
    ext = Path(filename or "").suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        raise ValueError(f"Type de fichier refusé pour des raisons de sécurité ({ext}).")
    mime_l = (mime_type or "").strip().lower()
    if mime_l in {"text/html", "image/svg+xml", "application/javascript", "text/javascript"}:
        raise ValueError(f"Type MIME refusé pour des raisons de sécurité ({mime_l}).")
    if mime_l and not any(mime_l.startswith(p) for p in ALLOWED_MIME_PREFIXES):
        raise ValueError(f"Type MIME non autorisé ({mime_l}).")
    if scan_upload_payload(head_bytes) == "quarantined":
        raise ValueError("Contenu suspect ou signature antivirus détecté (mis en quarantaine).")


def validate_upload_security(filename: str, mime_type: str, content: bytes) -> None:
    validate_upload_header(filename, mime_type, content)
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Le fichier dépasse la limite maximale de 50 Mo.")


class DocumentVaultService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._settings = get_settings()

    def _environment_prefix(self) -> str:
        env = (os.getenv("ENVIRONMENT") or self._settings.environment or "sandbox").strip().lower()
        return "production" if env == "production" else "sandbox"

    def _s3_config(self) -> dict[str, str] | None:
        bucket = (os.getenv("DOCUMENT_S3_BUCKET") or self._settings.dataset_s3_bucket or "").strip()
        backup_bucket = (os.getenv("BACKUP_S3_BUCKET") or "").strip()
        if not bucket:
            return None
        if backup_bucket and bucket == backup_bucket:
            # Strict invariant: never store customer documents in the PostgreSQL backup bucket!
            raise RuntimeError("DOCUMENT_S3_BUCKET ne doit jamais pointer vers BACKUP_S3_BUCKET.")
        endpoint = (os.getenv("DOCUMENT_S3_ENDPOINT_URL") or self._settings.dataset_s3_endpoint_url or "").strip()
        ak = (os.getenv("DOCUMENT_S3_ACCESS_KEY") or self._settings.dataset_s3_access_key or "").strip()
        sk = (os.getenv("DOCUMENT_S3_SECRET_KEY") or self._settings.dataset_s3_secret_key or "").strip()
        region = (os.getenv("DOCUMENT_S3_REGION") or self._settings.dataset_s3_region or "auto").strip()
        if ak and sk:
            return {"bucket": bucket, "endpoint": endpoint, "ak": ak, "sk": sk, "region": region}
        return None

    def _local_root(self) -> Path:
        return Path(self._settings.artifact_root) / "company_documents" / self._environment_prefix()

    def storage_quota(self, company_id: UUID) -> dict[str, Any]:
        from backend.app.models.workspace import TenantDocument
        from backend.app.models.billing import BillingAccount
        from payments.master_catalog import (
            CATALOG_VERSION,
            OFFERS_BY_CODE,
            PREVIOUS_MASTER_2026_12_OFFERS_BY_CODE,
            PREVIOUS_MASTER_VERSION,
        )

        company = self._db.get(Company, company_id)
        plan_code = (company.subscription_plan or "base").strip().lower() if company else "base"
        offer_key = "base" if plan_code == "demo" else plan_code
        quota_bytes = PLAN_STORAGE_QUOTA_BYTES.get(plan_code, PLAN_STORAGE_QUOTA_BYTES["base"])
        max_file_bytes = PLAN_MAX_FILE_BYTES.get(plan_code, PLAN_MAX_FILE_BYTES["base"])
        schedule = self._db.scalar(select(BillingAccount.price_schedule).where(BillingAccount.company_id == company_id))
        if schedule == PREVIOUS_MASTER_VERSION:
            prev_offer = PREVIOUS_MASTER_2026_12_OFFERS_BY_CODE.get(offer_key)
            if prev_offer is not None:
                quota_bytes = prev_offer.document_storage_bytes
                max_file_bytes = prev_offer.max_document_bytes
        elif schedule == CATALOG_VERSION or schedule is None:
            offer = OFFERS_BY_CODE.get(offer_key)
            if offer is not None:
                quota_bytes = offer.document_storage_bytes
                max_file_bytes = offer.max_document_bytes

        vault_used = int(
            self._db.scalar(
                select(func.coalesce(func.sum(CompanyVaultDocument.byte_size), 0)).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.deleted_at.is_(None),
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            or 0
        )
        vault_count = int(
            self._db.scalar(
                select(func.count(CompanyVaultDocument.id)).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.deleted_at.is_(None),
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            or 0
        )
        pending_rows = self._db.scalars(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.company_id == company_id,
                CompanyVaultDocument.document_kind == "multipart_pending",
            )
        ).all()
        reserved_bytes = sum(
            max(0, int((row.metadata_json or {}).get("expected_bytes") or 0))
            for row in pending_rows
            if (row.metadata_json or {}).get("upload_status") == "pending"
        )
        tenant_used = int(
            self._db.scalar(
                select(func.coalesce(func.sum(TenantDocument.byte_size), 0)).where(
                    TenantDocument.company_id == company_id,
                    TenantDocument.deleted_at.is_(None),
                )
            )
            or 0
        )
        tenant_count = int(
            self._db.scalar(
                select(func.count(TenantDocument.id)).where(
                    TenantDocument.company_id == company_id,
                    TenantDocument.deleted_at.is_(None),
                )
            )
            or 0
        )
        trash_count = int(
            self._db.scalar(
                select(func.count(CompanyVaultDocument.id)).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.deleted_at.is_not(None),
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            or 0
        ) + int(
            self._db.scalar(
                select(func.count(TenantDocument.id)).where(
                    TenantDocument.company_id == company_id,
                    TenantDocument.deleted_at.is_not(None),
                )
            )
            or 0
        )
        used_bytes = vault_used + tenant_used
        doc_count = vault_count + tenant_count
        s3_cfg = self._s3_config()
        return {
            "plan_code": plan_code,
            "price_schedule": schedule,
            "quota_bytes": quota_bytes,
            "max_file_bytes": max_file_bytes,
            "used_bytes": used_bytes,
            "reserved_bytes": reserved_bytes,
            "available_bytes": max(0, quota_bytes - used_bytes - reserved_bytes),
            "used_percent": round((used_bytes / quota_bytes) * 100, 4) if quota_bytes > 0 else 0.0,
            "documents_count": doc_count,
            "vault_documents_count": vault_count,
            "tenant_documents_count": tenant_count,
            "trash_count": trash_count,
            "storage_backend": "s3" if s3_cfg else "local_volume",
            "environment_prefix": self._environment_prefix(),
            "ai_credits_consumed": 0,
            "cumulative_permanent_quota": True,
        }

    def _s3_client(self, s3_cfg: dict[str, str]) -> Any:
        import boto3  # type: ignore[import-untyped]

        kwargs: dict[str, Any] = {
            "aws_access_key_id": s3_cfg["ak"],
            "aws_secret_access_key": s3_cfg["sk"],
            "region_name": s3_cfg["region"],
        }
        if s3_cfg["endpoint"]:
            kwargs["endpoint_url"] = s3_cfg["endpoint"]
        return boto3.client("s3", **kwargs)

    async def store_document_stream(
        self,
        *,
        company_id: UUID,
        source_module: str,
        category: str,
        title: str,
        filename: str,
        read_chunk: Any,
        mime_type: str = "application/pdf",
        document_kind: str | None = "upload",
        is_original: bool = True,
        uploaded_by_user_id: UUID | None = None,
    ) -> CompanyVaultDocument:
        """Stream an upload in fixed 8 MiB parts without buffering the entire file in RAM.

        Uses real S3 multipart upload (create -> upload_part -> complete, abort on error)
        whenever the object exceeds one chunk on S3-compatible storage.
        """
        from uuid import uuid4

        quota = self.storage_quota(company_id)
        max_file_bytes = int(quota["max_file_bytes"])
        available_bytes = int(quota["available_bytes"])
        safe_name = _safe_filename(filename)[:64]
        temp_token = uuid4().hex[:16]
        s3_cfg = self._s3_config()
        key = f"{self._environment_prefix()}/{company_id}/uploads/{temp_token}_{safe_name}"

        hasher = hashlib.sha256()
        total_bytes = 0
        buffer = bytearray()
        first_chunk_checked = False
        part_number = 0
        parts: list[dict[str, Any]] = []
        upload_id: str | None = None
        client: Any = None
        local_path: Path | None = None
        local_fh: Any = None
        backend = "s3" if s3_cfg else "local_volume"

        def flush_part(data: bytes, *, final: bool = False) -> None:
            nonlocal upload_id, client, part_number, local_path, local_fh
            if not data:
                return
            if s3_cfg:
                if client is None:
                    client = self._s3_client(s3_cfg)
                if final and upload_id is None:
                    client.put_object(Bucket=s3_cfg["bucket"], Key=key, Body=data, ContentType=mime_type)
                    return
                if upload_id is None:
                    mp = client.create_multipart_upload(Bucket=s3_cfg["bucket"], Key=key, ContentType=mime_type)
                    upload_id = str(mp["UploadId"])
                part_number += 1
                resp = client.upload_part(
                    Bucket=s3_cfg["bucket"],
                    Key=key,
                    UploadId=upload_id,
                    PartNumber=part_number,
                    Body=data,
                )
                parts.append({"ETag": resp["ETag"], "PartNumber": part_number})
            else:
                if local_fh is None:
                    local_path = self._local_root() / str(company_id) / "uploads" / f"{temp_token}_{safe_name}"
                    local_path.parent.mkdir(parents=True, exist_ok=True)
                    local_fh = local_path.open("wb")
                local_fh.write(data)

        try:
            while True:
                chunk = await read_chunk(MULTIPART_CHUNK_BYTES)
                if not chunk:
                    break
                if not first_chunk_checked:
                    validate_upload_header(filename, mime_type, chunk)
                    first_chunk_checked = True
                total_bytes += len(chunk)
                if total_bytes > max_file_bytes:
                    raise StorageLimitExceededError(
                        f"Fichier trop volumineux pour votre forfait ({max_file_bytes // MIB} Mo max)."
                    )
                if total_bytes > available_bytes:
                    raise StorageLimitExceededError("Quota de stockage de votre abonnement dépassé.")
                hasher.update(chunk)
                buffer.extend(chunk)
                if len(buffer) >= MULTIPART_CHUNK_BYTES:
                    flush_part(bytes(buffer), final=False)
                    buffer.clear()

            if not first_chunk_checked:
                raise ValueError("Le fichier est vide.")
            if buffer:
                flush_part(bytes(buffer), final=True)
                buffer.clear()

            if s3_cfg and upload_id is not None:
                client.complete_multipart_upload(
                    Bucket=s3_cfg["bucket"],
                    Key=key,
                    UploadId=upload_id,
                    MultipartUpload={"Parts": parts},
                )
                upload_id = None
            if local_fh is not None:
                local_fh.close()
                local_fh = None
        except Exception:
            if local_fh is not None:
                local_fh.close()
                local_fh = None
            if local_path is not None and local_path.exists():
                local_path.unlink(missing_ok=True)
            if s3_cfg and upload_id is not None and client is not None:
                try:
                    client.abort_multipart_upload(Bucket=s3_cfg["bucket"], Key=key, UploadId=upload_id)
                except Exception:
                    pass
            raise

        storage_key = key if s3_cfg else str(local_path)
        scan_result = await asyncio.to_thread(
            self._scan_stored_payload, backend, storage_key, total_bytes,
            max_file_bytes, hasher.hexdigest()
        )
        # Recheck under the same company lock as direct multipart reservations.
        self._lock_storage_company(company_id)
        current_quota = self.storage_quota(company_id)
        if total_bytes > int(current_quota["available_bytes"]) or total_bytes > int(current_quota["max_file_bytes"]):
            if s3_cfg:
                self._s3_client(s3_cfg).delete_object(Bucket=s3_cfg["bucket"], Key=key)
            elif local_path is not None:
                local_path.unlink(missing_ok=True)
            raise StorageLimitExceededError("Quota de stockage de votre abonnement dépassé.")
        doc = CompanyVaultDocument(
            company_id=company_id,
            source_module=source_module,
            category=category,
            document_kind=document_kind,
            title=title.strip()[:255],
            filename=_safe_filename(filename),
            mime_type=mime_type,
            byte_size=total_bytes,
            sha256_hex=hasher.hexdigest(),
            storage_backend=backend,
            storage_key=storage_key,
            version_number=1,
            is_original=is_original,
            visibility_roles_json=[],
            metadata_json={"multipart": bool(parts), **self._scan_metadata(scan_result)},
            uploaded_by_user_id=uploaded_by_user_id,
        )
        self._db.add(doc)
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def _lock_storage_company(self, company_id: UUID) -> None:
        if self._db.get_bind().dialect.name == "postgresql":
            self._db.execute(
                select(Company.id).where(Company.id == company_id).with_for_update()
            ).scalar_one_or_none()

    def _scan_options(self) -> dict[str, Any]:
        """Private scanner only; never infer antivirus availability from signature checks."""
        try:
            timeout = min(900.0, max(1.0, float(os.getenv("DOCUMENT_SCAN_TIMEOUT_SECONDS", "60"))))
            port = int(os.getenv("DOCUMENT_CLAMD_PORT", "3310"))
            clamd_max_bytes = int(os.getenv("DOCUMENT_CLAMD_MAX_BYTES", str(100 * MIB)))
        except ValueError:
            timeout, port, clamd_max_bytes = 60.0, 0, 0
        return {
            "clamd_host": (os.getenv("DOCUMENT_CLAMD_HOST") or "").strip() or None,
            "clamd_port": port,
            "clamd_max_bytes": clamd_max_bytes,
            "timeout_seconds": timeout,
            "require_antivirus": (os.getenv("DOCUMENT_ANTIVIRUS_REQUIRED") or "").strip().lower() in {"1", "true", "yes", "on"},
        }

    def _scan_stored_payload(
        self, backend: str, key: str, size: int, max_bytes: int, claimed_sha: str | None
    ) -> ScanResult:
        options = self._scan_options()
        try:
            if backend == "s3":
                cfg = self._s3_config()
                if not cfg:
                    return ScanResult("pending", 0, None, "stream", "storage_unavailable")
                body = self._s3_client(cfg).get_object(Bucket=cfg["bucket"], Key=key)["Body"]
                try:
                    return scan_document_stream(
                        body.iter_chunks(chunk_size=MIB), expected_bytes=size, max_bytes=max_bytes,
                        claimed_sha256=claimed_sha, **options,
                    )
                finally:
                    body.close()
            path = Path(key)
            with path.open("rb") as source:
                return scan_document_stream(
                    iter(lambda: source.read(MIB), b""), expected_bytes=size, max_bytes=max_bytes,
                    claimed_sha256=claimed_sha, **options,
                )
        except Exception:
            # Storage errors and timeouts never imply a clean document; avoid
            # exposing object contents, storage credentials or scanner errors.
            return ScanResult("pending", 0, None, "stream", "storage_scan_failed")

    @staticmethod
    def _scan_metadata(result: ScanResult) -> dict[str, Any]:
        return {
            "scan_status": result.status,
            "scan_engine": result.engine,
            "scan_reason": result.reason,
            "sha256_verified": result.sha256 is not None and result.reason != "sha256_mismatch",
            "scan_byte_count": result.byte_count,
            "scan_completed_at": datetime.now(timezone.utc).isoformat(),
        }

    def _store_bytes(self, company_id: UUID, sha256_hex: str, filename: str, content: bytes, mime_type: str) -> tuple[str, str]:
        safe_name = _safe_filename(filename)[:64]
        short_hash = sha256_hex[:16]
        key = f"{self._environment_prefix()}/{company_id}/{sha256_hex[:2]}/{short_hash}_{safe_name}"
        s3_cfg = self._s3_config()
        if s3_cfg:
            import boto3  # type: ignore[import-untyped]

            kwargs: dict[str, Any] = {
                "aws_access_key_id": s3_cfg["ak"],
                "aws_secret_access_key": s3_cfg["sk"],
                "region_name": s3_cfg["region"],
            }
            if s3_cfg["endpoint"]:
                kwargs["endpoint_url"] = s3_cfg["endpoint"]
            client = boto3.client("s3", **kwargs)
            client.put_object(Bucket=s3_cfg["bucket"], Key=key, Body=content, ContentType=mime_type)
            return "s3", key
        path = self._local_root() / str(company_id) / sha256_hex[:2] / f"{short_hash}_{safe_name}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return "local_volume", str(path)

    def _stream_bytes(self, doc: CompanyVaultDocument) -> Iterator[bytes]:
        # Capture metadata while the authenticated DB session is active.
        expected = int(doc.byte_size or 0)
        key = str(doc.storage_key)
        if doc.storage_backend == "s3":
            cfg = self._s3_config()
            if not cfg:
                raise RuntimeError("Document storage unavailable.")
            def read_s3() -> Iterator[bytes]:
                client = self._s3_client(cfg)
                try:
                    yield from iter_document_bytes(
                        lambda: client.get_object(Bucket=cfg["bucket"], Key=key)["Body"],
                        expected,
                    )
                finally:
                    client.close()
            return read_s3()
        path = Path(key)
        if not path.is_file():
            raise FileNotFoundError("Document storage object not found.")
        if path.stat().st_size != expected:
            raise OSError("Stored document length mismatch")
        return iter_document_bytes(lambda: path.open("rb"), expected)

    def _read_bytes(self, doc: CompanyVaultDocument) -> bytes:
        if int(doc.byte_size or 0) > MAX_BUFFERED_DOWNLOAD_BYTES:
            raise StorageLimitExceededError("Use an individual streaming download.")
        return b"".join(self._stream_bytes(doc))

    def store_document(
        self,
        *,
        company_id: UUID,
        source_module: str,
        category: str,
        title: str,
        filename: str,
        content: bytes,
        mime_type: str = "application/pdf",
        document_kind: str | None = None,
        linked_sale_id: UUID | None = None,
        linked_payment_id: UUID | None = None,
        linked_entity_type: str | None = None,
        linked_entity_id: str | None = None,
        is_original: bool = False,
        parent_document_id: UUID | None = None,
        visibility_roles: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        uploaded_by_user_id: UUID | None = None,
        skip_upload_scan: bool = False,
    ) -> CompanyVaultDocument:
        if not skip_upload_scan:
            validate_upload_security(filename, mime_type, content)
        self._lock_storage_company(company_id)
        quota = self.storage_quota(company_id)
        if len(content) > int(quota["available_bytes"]) or len(content) > int(quota["max_file_bytes"]):
            raise ValueError("Quota de stockage de votre abonnement dépassé.")

        sha256_hex = hashlib.sha256(content).hexdigest()
        scan_meta: dict[str, Any] = {}
        metadata = {
            key: value for key, value in (metadata or {}).items()
            if not key.startswith("scan_") and key != "sha256_verified"
        }
        if not skip_upload_scan:
            result = scan_document_stream(
                [content], expected_bytes=len(content), max_bytes=MAX_UPLOAD_BYTES,
                claimed_sha256=sha256_hex, **self._scan_options(),
            )
            scan_meta = self._scan_metadata(result)
        # Deduplicate identical canonical references within the same company + linked entity
        if linked_sale_id and document_kind:
            existing = self._db.scalar(
                select(CompanyVaultDocument).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.linked_sale_id == linked_sale_id,
                    CompanyVaultDocument.document_kind == document_kind,
                    CompanyVaultDocument.sha256_hex == sha256_hex,
                )
            )
            if existing is not None:
                return existing

        version = 1
        if parent_document_id:
            parent = self._db.scalar(
                select(CompanyVaultDocument).where(
                    CompanyVaultDocument.id == parent_document_id,
                    CompanyVaultDocument.company_id == company_id,
                )
            )
            if parent:
                version = int(parent.version_number or 1) + 1

        backend, storage_key = self._store_bytes(company_id, sha256_hex, filename, content, mime_type)
        doc = CompanyVaultDocument(
            company_id=company_id,
            source_module=source_module,
            category=category,
            document_kind=document_kind,
            title=title.strip()[:255],
            filename=_safe_filename(filename),
            mime_type=mime_type,
            byte_size=len(content),
            sha256_hex=sha256_hex,
            storage_backend=backend,
            storage_key=storage_key,
            version_number=version,
            parent_document_id=parent_document_id,
            linked_sale_id=linked_sale_id,
            linked_payment_id=linked_payment_id,
            linked_entity_type=linked_entity_type,
            linked_entity_id=linked_entity_id,
            is_original=is_original,
            visibility_roles_json=list(visibility_roles or []),
            metadata_json={**dict(metadata or {}), **scan_meta},
            uploaded_by_user_id=uploaded_by_user_id,
        )
        self._db.add(doc)
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def list_documents(
        self,
        *,
        user: User,
        search: str | None = None,
        category: str | None = None,
        source_module: str | None = None,
        include_datasets: bool = True,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        from backend.app.models.dataset import Dataset

        cat = (category or "all").strip().lower()
        want_trash = cat == "trash"
        stmt = select(CompanyVaultDocument).where(
            CompanyVaultDocument.company_id == user.company_id,
            func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
        )

        if cat == "invoice_receipt":
            stmt = stmt.where(CompanyVaultDocument.category.in_(["invoice", "receipt", "payment_slip"]))
        elif cat == "sector":
            stmt = stmt.where(CompanyVaultDocument.category.in_(["bol_pod", "sector", "tax", "general"]))
        elif cat in {"all", "trash", "imports", "dataset"}:
            pass
        else:
            stmt = stmt.where(CompanyVaultDocument.category == cat)

        if source_module and source_module != "all":
            stmt = stmt.where(CompanyVaultDocument.source_module == source_module)
        if search and search.strip():
            term = f"%{search.strip()}%"
            stmt = stmt.where(
                CompanyVaultDocument.title.ilike(term) | CompanyVaultDocument.filename.ilike(term)
            )

        items: list[dict[str, Any]] = []
        if cat != "dataset":
            rows = self._db.scalars(
                stmt.order_by(CompanyVaultDocument.created_at.desc()).limit(min(500, max(1, limit + offset)))
            ).all()
            for r in rows:
                if not self._can_view(user, r):
                    continue
                is_trashed = (r.deleted_at is not None) or bool((r.metadata_json or {}).get("archived"))
                if want_trash and not is_trashed:
                    continue
                if not want_trash and not include_archived and is_trashed:
                    continue
                if cat == "imports" and (r.source_module or "").lower() not in {"manual", "data_hub", "import", "ocr", "commerce"}:
                    continue
                items.append(self.serialize(r))

        # Include TenantDocument (OCR / Legal uploads) so counts & storage ALWAYS match persisted files
        if cat in {"all", "trash", "imports", "sector"}:
            from backend.app.models.workspace import TenantDocument

            td_stmt = select(TenantDocument).where(TenantDocument.company_id == user.company_id)
            if search and search.strip():
                term = f"%{search.strip()}%"
                td_stmt = td_stmt.where(TenantDocument.filename.ilike(term))
            td_rows = self._db.scalars(td_stmt.order_by(TenantDocument.created_at.desc()).limit(200)).all()
            for td in td_rows:
                td_trashed = td.deleted_at is not None
                if want_trash and not td_trashed:
                    continue
                if not want_trash and td_trashed:
                    continue
                items.append({
                    "id": str(td.id),
                    "item_type": "tenant_document",
                    "source_module": td.kind or "ocr",
                    "category": "general" if td.kind != "legal" else "contract",
                    "document_kind": td.kind or "ocr",
                    "title": td.filename,
                    "filename": td.filename,
                    "mime_type": td.content_type or "application/octet-stream",
                    "byte_size": int(td.byte_size or 0),
                    "sha256_hex": td.sha256 or "",
                    "storage_backend": "tenant_documents",
                    "version_number": 1,
                    "is_original": True,
                    "is_archived": td_trashed,
                    "deleted_at": td.deleted_at.isoformat() if td.deleted_at else None,
                    "linked_sale_id": None,
                    "download_url": f"/api/v1/documents/{td.id}/download",
                    "created_at": td.created_at.isoformat() if td.created_at else None,
                    "metadata": {"classification": td.classification},
                })

        dataset_count = 0
        if include_datasets and not want_trash and cat in {"all", "dataset", "imports"}:
            ds_stmt = select(Dataset).where(Dataset.company_id == user.company_id)
            if search and search.strip():
                term = f"%{search.strip()}%"
                ds_stmt = ds_stmt.where(Dataset.name.ilike(term) | Dataset.source.ilike(term))
            datasets = self._db.scalars(ds_stmt.order_by(Dataset.uploaded_at.desc()).limit(200)).all()
            dataset_count = len(datasets)
            for ds in datasets:
                q_score = None
                try:
                    qr = ds.quality_report
                    if qr is not None:
                        q_score = float(getattr(qr, "completeness_score", None) or getattr(qr, "quality_score", 0) or 0)
                except Exception:
                    q_score = None
                items.append({
                    "id": str(ds.id),
                    "item_type": "dataset",
                    "source_module": "data_hub",
                    "category": "dataset",
                    "document_kind": (ds.type or "csv").lower(),
                    "title": ds.name,
                    "filename": ds.name,
                    "mime_type": "text/csv" if str(ds.type or "").lower() == "csv" else "application/octet-stream",
                    "byte_size": 0,
                    "sha256_hex": "",
                    "storage_backend": "dataset_store",
                    "version_number": 1,
                    "is_original": True,
                    "is_archived": False,
                    "linked_sale_id": None,
                    "rows_count": int(ds.rows_count or 0),
                    "columns_count": int(ds.columns_count or 0),
                    "quality_score": q_score,
                    "dataset_status": ds.status.value if hasattr(ds.status, "value") else str(ds.status),
                    "download_url": f"/api/v1/datasets/{ds.id}/export?format=csv",
                    "created_at": ds.uploaded_at.isoformat() if ds.uploaded_at else None,
                    "metadata": {"source": ds.source, "type": ds.type},
                })

        items.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
        total = len(items)
        page_items = items[max(0, offset): max(0, offset) + min(200, max(1, limit))]
        return {
            "items": page_items,
            "count": len(page_items),
            "total": total,
            "datasets_count": dataset_count,
            "quota": self.storage_quota(user.company_id),
        }

    def update_document_metadata(
        self,
        *,
        user: User,
        document_id: UUID,
        title: str | None = None,
        category: str | None = None,
    ) -> CompanyVaultDocument:
        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == document_id,
                CompanyVaultDocument.company_id == user.company_id,
            )
        )
        if doc is None or not self._can_view(user, doc):
            raise FileNotFoundError("Document introuvable ou accès refusé.")
        if title is not None and title.strip():
            doc.title = title.strip()[:255]
        if category is not None and category.strip():
            doc.category = category.strip().lower()[:64]
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def set_document_archived(
        self,
        *,
        user: User,
        document_id: UUID,
        archived: bool,
    ) -> CompanyVaultDocument:
        from sqlalchemy.orm.attributes import flag_modified

        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == document_id,
                CompanyVaultDocument.company_id == user.company_id,
            )
        )
        if doc is None or not self._can_view(user, doc):
            raise FileNotFoundError("Document introuvable ou accès refusé.")
        now = datetime.now(timezone.utc)
        meta = dict(doc.metadata_json or {})
        meta["archived"] = bool(archived)
        meta["archived_at"] = now.isoformat() if archived else None
        meta["archived_by_user_id"] = str(user.id) if archived else None
        doc.metadata_json = meta
        doc.deleted_at = now if archived else None
        doc.deleted_by_user_id = user.id if archived else None
        flag_modified(doc, "metadata_json")
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def bulk_trash(self, *, user: User, document_ids: list[UUID], restore: bool = False) -> int:
        from backend.app.models.workspace import TenantDocument

        now = datetime.now(timezone.utc)
        affected = 0
        for doc_id in document_ids[:100]:
            doc = self._db.scalar(
                select(CompanyVaultDocument).where(
                    CompanyVaultDocument.id == doc_id,
                    CompanyVaultDocument.company_id == user.company_id,
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            if doc is not None and self._can_view(user, doc):
                doc.deleted_at = None if restore else now
                doc.deleted_by_user_id = None if restore else user.id
                meta = dict(doc.metadata_json or {})
                meta["archived"] = not restore
                doc.metadata_json = meta
                affected += 1
                continue
            td = self._db.scalar(
                select(TenantDocument).where(
                    TenantDocument.id == doc_id,
                    TenantDocument.company_id == user.company_id,
                )
            )
            if td is not None:
                td.deleted_at = None if restore else now
                td.deleted_by_user_id = None if restore else user.id
                affected += 1
        self._db.commit()
        return affected

    def delete_document_safely(
        self,
        *,
        user: User,
        document_id: UUID,
    ) -> None:
        from backend.app.models.workspace import TenantDocument

        if user.role not in {UserRole.OWNER, UserRole.ADMIN}:
            raise PermissionError("Seul un propriétaire ou administrateur peut supprimer définitivement un document.")
        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == document_id,
                CompanyVaultDocument.company_id == user.company_id,
            )
        )
        if doc is None:
            td = self._db.scalar(
                select(TenantDocument).where(
                    TenantDocument.id == document_id,
                    TenantDocument.company_id == user.company_id,
                )
            )
            if td is None:
                raise FileNotFoundError("Document introuvable.")
            self._db.delete(td)
            self._db.commit()
            return
        # Conservation guard: refuse hard delete if linked to an accounting invoice, tax filing, or sale
        if doc.linked_sale_id is not None or doc.category in {"tax", "invoice", "receipt", "payment_slip"} and doc.is_original:
            raise RuntimeError(
                "Ce document est rattaché à une pièce comptable ou fiscale conservée légalement et ne peut pas être supprimé définitivement. Utilisez l'archivage."
            )
        self._db.delete(doc)
        self._db.commit()

    def _can_view(self, user: User, doc: CompanyVaultDocument) -> bool:
        if doc.company_id != user.company_id:
            return False
        if user.role in {UserRole.OWNER, UserRole.ADMIN}:
            return True
        allowed = [str(r).lower() for r in (doc.visibility_roles_json or [])]
        if not allowed:
            return True
        return user.role.value.lower() in allowed

    def _assert_not_quarantined(self, doc: CompanyVaultDocument) -> None:
        if not document_read_allowed(doc.metadata_json or {}, require_antivirus=self._scan_options()["require_antivirus"]):
            raise PermissionError("Ce document est placé en quarantaine pour vérification de sécurité.")

    def _can_return_deduplicated(self, doc: CompanyVaultDocument, actor_id: UUID | None) -> bool:
        meta = doc.metadata_json or {}
        if not meta.get("sha256_verified") or meta.get("scan_status") not in {"clean", "signature_clean"}:
            return False
        if not document_read_allowed(meta, require_antivirus=self._scan_options()["require_antivirus"]):
            return False
        if actor_id is None:
            return False
        actor = self._db.get(User, actor_id)
        return actor is not None and self._can_view(actor, doc)

    def init_multipart_upload(
        self,
        *,
        company_id: UUID,
        filename: str,
        mime_type: str,
        expected_bytes: int,
        title: str = "",
        category: str = "general",
        source_module: str = "manual",
        sha256_hex: str | None = None,
        uploaded_by_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Initialize a durable, tenant-isolated direct S3 multipart upload session.

        Reserves company storage quota atomically before any bytes are written.
        Consumes zero AI credits.
        """
        from uuid import uuid4

        if expected_bytes <= 0:
            raise ValueError("La taille attendue du fichier doit être positive.")
        ext = Path(filename or "").suffix.lower()
        if ext in BLOCKED_EXTENSIONS:
            raise ValueError(f"Type de fichier refusé pour des raisons de sécurité ({ext}).")
        mime_l = (mime_type or "").strip().lower()
        if mime_l in {"text/html", "image/svg+xml", "application/javascript", "text/javascript"}:
            raise ValueError(f"Type MIME refusé pour des raisons de sécurité ({mime_l}).")
        if mime_l and not any(mime_l.startswith(p) for p in ALLOWED_MIME_PREFIXES):
            raise ValueError(f"Type MIME non autorisé ({mime_l}).")

        # Per-company SHA-256 deduplication (never cross-tenant)
        norm_sha = (sha256_hex or "").strip().lower()
        if norm_sha and len(norm_sha) == 64:
            existing = self._db.scalar(
                select(CompanyVaultDocument).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.sha256_hex == norm_sha,
                    CompanyVaultDocument.deleted_at.is_(None),
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            if existing is not None and self._can_return_deduplicated(existing, uploaded_by_user_id):
                return {
                    "deduplicated": True,
                    "session_id": str(existing.id),
                    "document": self.serialize(existing),
                    "ai_credits_consumed": 0,
                }

        # Atomic lock on company row in PostgreSQL before quota check
        self._lock_storage_company(company_id)

        quota = self.storage_quota(company_id)
        max_file_bytes = int(quota["max_file_bytes"])
        available_bytes = int(quota["available_bytes"])
        if expected_bytes > max_file_bytes:
            raise StorageLimitExceededError(
                f"Fichier trop volumineux pour votre forfait ({max_file_bytes // (10**6)} Mo max)."
            )
        if expected_bytes > available_bytes:
            raise StorageLimitExceededError("Quota de stockage de votre abonnement dépassé.")

        safe_name = _safe_filename(filename)[:64]
        token = uuid4().hex
        key = f"{self._environment_prefix()}/{company_id}/vault/{token}/{safe_name}"
        s3_cfg = self._s3_config()
        if s3_cfg:
            client = self._s3_client(s3_cfg)
            resp = client.create_multipart_upload(
                Bucket=s3_cfg["bucket"],
                Key=key,
                ContentType=mime_type or "application/octet-stream",
            )
            s3_upload_id = str(resp["UploadId"])
            backend = "s3"
        else:
            s3_upload_id = f"local-{token}"
            backend = "local_volume"

        now = datetime.now(timezone.utc)
        pending_doc = CompanyVaultDocument(
            company_id=company_id,
            source_module=source_module,
            category=category,
            document_kind="multipart_pending",
            title=(title.strip() or filename or "Document")[:255],
            filename=_safe_filename(filename),
            mime_type=mime_type or "application/octet-stream",
            byte_size=0,
            sha256_hex=norm_sha if len(norm_sha) == 64 else "",
            storage_backend=backend,
            storage_key=key,
            version_number=1,
            is_original=True,
            visibility_roles_json=[],
            metadata_json={
                "upload_status": "pending",
                "s3_upload_id": s3_upload_id,
                "expected_bytes": int(expected_bytes),
                "reserved": True,
                "scan_status": "pending",
                "multipart_direct": True,
                "initiated_at": now.isoformat(),
            },
            uploaded_by_user_id=uploaded_by_user_id,
            deleted_at=now,
        )
        self._db.add(pending_doc)
        self._db.commit()
        self._db.refresh(pending_doc)
        return {
            "deduplicated": False,
            "session_id": str(pending_doc.id),
            "upload_id": s3_upload_id,
            "storage_backend": backend,
            "part_size_bytes": MULTIPART_CHUNK_BYTES,
            "expected_bytes": int(expected_bytes),
            "object_key": key,
            "ai_credits_consumed": 0,
        }

    def _get_pending_multipart(
        self, company_id: UUID, session_id: UUID, actor_user_id: UUID | None = None
    ) -> CompanyVaultDocument:
        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == session_id,
                CompanyVaultDocument.company_id == company_id,
                CompanyVaultDocument.document_kind == "multipart_pending",
            )
        )
        if doc is None or (doc.metadata_json or {}).get("upload_status") != "pending":
            raise FileNotFoundError("Session de téléversement introuvable ou expirée.")
        if actor_user_id is not None:
            actor = self._db.get(User, actor_user_id)
            if actor is None or actor.company_id != company_id or (
                doc.uploaded_by_user_id != actor_user_id and actor.role not in {UserRole.OWNER, UserRole.ADMIN}
            ):
                raise FileNotFoundError("Session de téléversement introuvable ou expirée.")
        return doc

    def list_multipart_parts(
        self,
        *,
        company_id: UUID,
        session_id: UUID,
        actor_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        """List already-uploaded parts for resumable multipart uploads after interruption."""
        doc = self._get_pending_multipart(company_id, session_id, actor_user_id)
        meta = dict(doc.metadata_json or {})
        upload_id = str(meta["s3_upload_id"])
        uploaded_parts: list[dict[str, Any]] = []
        s3_cfg = self._s3_config()
        if doc.storage_backend == "s3" and s3_cfg:
            client = self._s3_client(s3_cfg)
            marker = 0
            while True:
                resp = client.list_parts(
                    Bucket=s3_cfg["bucket"],
                    Key=doc.storage_key,
                    UploadId=upload_id,
                    PartNumberMarker=marker,
                )
                for p in resp.get("Parts") or []:
                    uploaded_parts.append({
                        "part_number": int(p["PartNumber"]),
                        "etag": str(p["ETag"]).strip('"'),
                        "size": int(p.get("Size") or 0),
                    })
                if not resp.get("IsTruncated"):
                    break
                marker = int(resp.get("NextPartNumberMarker") or 0)
        return {
            "session_id": str(doc.id),
            "upload_id": upload_id,
            "filename": doc.filename,
            "expected_bytes": int(meta.get("expected_bytes") or 0),
            "part_size_bytes": MULTIPART_CHUNK_BYTES,
            "storage_backend": doc.storage_backend,
            "uploaded_parts": uploaded_parts,
            "uploaded_bytes": sum(int(p["size"]) for p in uploaded_parts),
            "resumable": True,
            "ai_credits_consumed": 0,
        }

    def presign_multipart_part(
        self,
        *,
        company_id: UUID,
        session_id: UUID,
        actor_user_id: UUID | None = None,
        part_number: int,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        if part_number < 1 or part_number > 10_000:
            raise ValueError("Numéro de bloc invalide (1 à 10 000).")
        doc = self._get_pending_multipart(company_id, session_id, actor_user_id)
        meta = dict(doc.metadata_json or {})
        upload_id = str(meta["s3_upload_id"])
        ttl = min(max(int(expires_in_seconds), 60), 3600)
        s3_cfg = self._s3_config()
        if doc.storage_backend == "s3" and s3_cfg:
            client = self._s3_client(s3_cfg)
            url = client.generate_presigned_url(
                "upload_part",
                Params={
                    "Bucket": s3_cfg["bucket"],
                    "Key": doc.storage_key,
                    "UploadId": upload_id,
                    "PartNumber": part_number,
                },
                ExpiresIn=ttl,
            )
        else:
            url = f"/api/v1/documents-vault/multipart/local-part/{session_id}/{part_number}"
        return {
            "session_id": str(doc.id),
            "part_number": part_number,
            "url": url,
            "expires_in_seconds": ttl,
            "ai_credits_consumed": 0,
        }

    def complete_multipart_upload(
        self,
        *,
        company_id: UUID,
        session_id: UUID,
        actor_user_id: UUID | None = None,
        parts: list[dict[str, Any]],
        sha256_hex: str | None = None,
        actual_bytes_override: int | None = None,
        scan_status: str = "clean",
    ) -> dict[str, Any]:
        """Complete multipart upload, verify actual HeadObject size, apply dedup & scan status."""
        from sqlalchemy.orm.attributes import flag_modified

        self._lock_storage_company(company_id)
        doc = self._get_pending_multipart(company_id, session_id, actor_user_id)
        meta = dict(doc.metadata_json or {})
        upload_id = str(meta["s3_upload_id"])
        expected_bytes = int(meta.get("expected_bytes") or 0)
        s3_cfg = self._s3_config()
        actual_size = int(actual_bytes_override) if actual_bytes_override is not None else expected_bytes

        if doc.storage_backend == "s3" and s3_cfg:
            client = self._s3_client(s3_cfg)
            formatted_parts = sorted(
                [{"ETag": str(p["etag"]), "PartNumber": int(p["part_number"])} for p in parts],
                key=lambda x: x["PartNumber"],
            )
            client.complete_multipart_upload(
                Bucket=s3_cfg["bucket"],
                Key=doc.storage_key,
                UploadId=upload_id,
                MultipartUpload={"Parts": formatted_parts},
            )
            head = client.head_object(Bucket=s3_cfg["bucket"], Key=doc.storage_key)
            actual_size = int(head.get("ContentLength") or 0)

            quota = self.storage_quota(company_id)
            max_file_bytes = int(quota["max_file_bytes"])
            # Quota already reserved expected_bytes, so allow actual <= available + expected
            if actual_size > max_file_bytes or actual_size > int(quota["available_bytes"]) + expected_bytes:
                try:
                    client.delete_object(Bucket=s3_cfg["bucket"], Key=doc.storage_key)
                except Exception:
                    pass
                self._db.delete(doc)
                self._db.commit()
                raise StorageLimitExceededError("La taille réelle du fichier dépasse votre quota autorisé.")
        else:
            quota = self.storage_quota(company_id)
            if actual_size > int(quota["max_file_bytes"]) or actual_size > int(quota["available_bytes"]) + expected_bytes:
                self._db.delete(doc)
                self._db.commit()
                raise StorageLimitExceededError("La taille réelle du fichier dépasse votre quota autorisé.")

        claimed_sha = (sha256_hex or doc.sha256_hex or "").strip().lower() or None
        result = self._scan_stored_payload(
            doc.storage_backend, doc.storage_key, actual_size,
            int(quota["max_file_bytes"]), claimed_sha,
        )
        # An internal caller may explicitly quarantine, never override a pending or failed scan.
        if scan_status.strip().lower() in {"quarantined", "infected"}:
            result = ScanResult("quarantined", result.byte_count, result.sha256, result.engine, "manual_quarantine")
        norm_sha = result.sha256 or ""
        if result.status in {"clean", "signature_clean"} and norm_sha:
            existing = self._db.scalar(
                select(CompanyVaultDocument).where(
                    CompanyVaultDocument.company_id == company_id,
                    CompanyVaultDocument.sha256_hex == norm_sha,
                    CompanyVaultDocument.id != doc.id,
                    CompanyVaultDocument.deleted_at.is_(None),
                    func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
                )
            )
            if existing is not None and self._can_return_deduplicated(existing, actor_user_id or doc.uploaded_by_user_id):
                if doc.storage_backend == "s3" and s3_cfg:
                    try:
                        self._s3_client(s3_cfg).delete_object(Bucket=s3_cfg["bucket"], Key=doc.storage_key)
                    except Exception:
                        pass
                self._db.delete(doc)
                self._db.commit()
                return {"deduplicated": True, "document": self.serialize(existing), "ai_credits_consumed": 0}

        doc.document_kind = "upload"
        doc.byte_size = actual_size
        doc.sha256_hex = norm_sha
        doc.deleted_at = None
        meta["upload_status"] = "completed"
        meta["reserved"] = False
        meta.update(self._scan_metadata(result))
        meta["completed_at"] = datetime.now(timezone.utc).isoformat()
        doc.metadata_json = meta
        flag_modified(doc, "metadata_json")
        self._db.commit()
        self._db.refresh(doc)
        return {"deduplicated": False, "document": self.serialize(doc), "ai_credits_consumed": 0}

    def abort_multipart_upload(self, *, company_id: UUID, session_id: UUID, actor_user_id: UUID | None = None) -> dict[str, Any]:
        self._lock_storage_company(company_id)
        doc = self._get_pending_multipart(company_id, session_id, actor_user_id)
        meta = dict(doc.metadata_json or {})
        s3_cfg = self._s3_config()
        if doc.storage_backend == "s3" and s3_cfg:
            try:
                self._s3_client(s3_cfg).abort_multipart_upload(
                    Bucket=s3_cfg["bucket"],
                    Key=doc.storage_key,
                    UploadId=str(meta["s3_upload_id"]),
                )
            except Exception:
                pass
        self._db.delete(doc)
        self._db.commit()
        return {"aborted": True, "session_id": str(session_id), "ai_credits_consumed": 0}

    def rescan_document(self, user: User, document_id: UUID) -> dict[str, Any]:
        """Retry an incomplete scan without allowing a quarantined file to be released."""
        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == document_id,
                CompanyVaultDocument.company_id == user.company_id,
                CompanyVaultDocument.deleted_at.is_(None),
            ).with_for_update()
        )
        if doc is None or not self._can_view(user, doc) or (
            doc.uploaded_by_user_id != user.id and user.role not in {UserRole.OWNER, UserRole.ADMIN}
        ):
            raise FileNotFoundError("Document introuvable ou accès refusé.")
        meta = dict(doc.metadata_json or {})
        if meta.get("scan_status") in {"quarantined", "infected"}:
            raise PermissionError("Ce document exige une revue de sécurité.")
        quota = self.storage_quota(user.company_id)
        result = self._scan_stored_payload(
            doc.storage_backend, doc.storage_key, int(doc.byte_size or 0),
            int(quota["max_file_bytes"]), doc.sha256_hex or None,
        )
        meta.update(self._scan_metadata(result))
        doc.metadata_json = meta
        if result.sha256 is not None and result.reason != "sha256_mismatch":
            doc.sha256_hex = result.sha256
        self._db.commit()
        self._db.refresh(doc)
        return self.serialize(doc)

    def get_download_document(self, user: User, document_id: UUID) -> CompanyVaultDocument:
        doc = self._db.scalar(
            select(CompanyVaultDocument).where(
                CompanyVaultDocument.id == document_id,
                CompanyVaultDocument.company_id == user.company_id,
                CompanyVaultDocument.deleted_at.is_(None),
                func.coalesce(CompanyVaultDocument.document_kind, "") != "multipart_pending",
            )
        )
        if doc is None or not self._can_view(user, doc):
            raise FileNotFoundError("Document introuvable ou accès refusé.")
        self._assert_not_quarantined(doc)
        return doc

    def get_document_bytes(self, user: User, document_id: UUID) -> tuple[CompanyVaultDocument, bytes]:
        doc = self.get_download_document(user, document_id)
        return doc, self._read_bytes(doc)

    def get_document_stream(self, user: User, document_id: UUID) -> tuple[CompanyVaultDocument, Iterator[bytes]]:
        doc = self.get_download_document(user, document_id)
        return doc, self._stream_bytes(doc)

    def build_zip(self, user: User, document_ids: list[UUID]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            used_names: set[str] = set()
            cumulative_bytes = 0
            for doc_id in document_ids[:50]:
                try:
                    doc = self.get_download_document(user, doc_id)
                except FileNotFoundError:
                    continue
                cumulative_bytes += int(doc.byte_size or 0)
                if cumulative_bytes > MAX_BUFFERED_DOWNLOAD_BYTES:
                    raise StorageLimitExceededError("ZIP export exceeds 100 MiB; download documents individually.")
                arcname = _safe_filename(doc.filename)
                if arcname in used_names:
                    arcname = f"{doc.id.hex[:6]}_{arcname}"
                used_names.add(arcname)
                with zf.open(arcname, "w") as entry:
                    for chunk in self._stream_bytes(doc):
                        entry.write(chunk)
        return buf.getvalue()

    def _signing_secret(self) -> bytes:
        secret = (self._settings.auth_jwt_secret or os.getenv("AUTH_JWT_SECRET") or "").encode("utf-8")
        if not secret:
            raise RuntimeError("AUTH_JWT_SECRET manquant pour signer les URL de téléchargement.")
        return secret

    def create_signed_download_token(self, user: User, document_id: UUID, ttl_seconds: int = 300) -> str:
        self.get_download_document(user, document_id)
        exp = int(time.time()) + min(max(ttl_seconds, 30), 3600)
        return sign_document_grant(self._signing_secret(), user.company_id, document_id, user.id, exp)

    def _resolve_signed_document(self, token: str) -> CompanyVaultDocument:
        company_id, document_id, user_id = verify_document_grant(
            self._signing_secret(), token, now=int(time.time())
        )
        apply_tenant_rls(self._db, company_id, bypass=False)
        actor = self._db.scalar(
            select(User).where(User.id == user_id, User.company_id == company_id, User.is_active.is_(True))
        )
        if actor is None or is_platform_operator(actor):
            raise PermissionError("Document grant no longer authorized.")
        return self.get_download_document(actor, document_id)

    def resolve_signed_token(self, token: str) -> tuple[CompanyVaultDocument, bytes]:
        doc = self._resolve_signed_document(token)
        return doc, self._read_bytes(doc)

    def resolve_signed_stream(self, token: str) -> tuple[CompanyVaultDocument, Iterator[bytes]]:
        doc = self._resolve_signed_document(token)
        return doc, self._stream_bytes(doc)

    @staticmethod
    def serialize(doc: CompanyVaultDocument) -> dict[str, Any]:
        return {
            "id": str(doc.id),
            "source_module": doc.source_module,
            "category": doc.category,
            "document_kind": doc.document_kind,
            "title": doc.title,
            "filename": doc.filename,
            "mime_type": doc.mime_type,
            "byte_size": int(doc.byte_size or 0),
            "sha256_hex": doc.sha256_hex,
            "storage_backend": doc.storage_backend,
            "version_number": int(doc.version_number or 1),
            "is_original": bool(doc.is_original),
            "is_archived": bool((doc.metadata_json or {}).get("archived")),
            "item_type": "document",
            "linked_sale_id": str(doc.linked_sale_id) if doc.linked_sale_id else None,
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
            "metadata": dict(doc.metadata_json or {}),
        }

