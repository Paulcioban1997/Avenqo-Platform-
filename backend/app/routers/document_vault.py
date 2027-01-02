"""Phase 5B.1: Universal Document Storage Center (« Documents & Stockage ») API."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.document_vault_service import (
    DocumentVaultService,
    StorageLimitExceededError,
)
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/documents-vault", tags=["documents-vault"])


def _download_headers(filename: str, byte_size: int, *, inline: bool = False) -> dict[str, str]:
    # RFC 5987 encoding protects legacy filenames from header injection while preserving Unicode.
    disposition = "inline" if inline else "attachment"
    encoded = quote(filename or "document", safe="")
    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "document")[:160] or "document"
    return {
        "Content-Disposition": f'{disposition}; filename="{fallback}"; filename*=UTF-8' + "''" + encoded,
        "Content-Length": str(byte_size),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-AI-Credits-Consumed": "0",
    }


class BulkZipRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=50)


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=2, max_length=64)


class DocumentArchiveRequest(BaseModel):
    archived: bool = True


class MultipartInitRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(default="application/octet-stream", max_length=120)
    expected_bytes: int = Field(gt=0)
    title: str = Field(default="", max_length=255)
    category: str = Field(default="general", max_length=64)
    source_module: str = Field(default="manual", max_length=64)
    sha256_hex: str | None = Field(default=None, max_length=64)


class MultipartPartUrlRequest(BaseModel):
    session_id: UUID
    part_number: int = Field(ge=1, le=10_000)


class MultipartPartEntry(BaseModel):
    part_number: int = Field(ge=1, le=10_000)
    etag: str = Field(min_length=1, max_length=255)


class MultipartCompleteRequest(BaseModel):
    session_id: UUID
    parts: list[MultipartPartEntry] = Field(min_length=1, max_length=10_000)
    sha256_hex: str | None = Field(default=None, max_length=64)


class MultipartAbortRequest(BaseModel):
    session_id: UUID


@router.post("/multipart/init", status_code=status.HTTP_201_CREATED)
def init_multipart_upload(
    payload: MultipartInitRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    response.headers["X-AI-Credits-Consumed"] = "0"
    try:
        return DocumentVaultService(db).init_multipart_upload(
            company_id=identity.user.company_id,
            filename=payload.filename,
            mime_type=payload.mime_type,
            expected_bytes=payload.expected_bytes,
            title=payload.title,
            category=payload.category,
            source_module=payload.source_module,
            sha256_hex=payload.sha256_hex,
            uploaded_by_user_id=identity.user.id,
        )
    except StorageLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/multipart/{session_id}")
def get_multipart_session_status(
    session_id: UUID,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return uploaded parts so interrupted multipart transfers can resume safely."""
    apply_tenant_rls(db, identity.user.company_id)
    response.headers["X-AI-Credits-Consumed"] = "0"
    try:
        return DocumentVaultService(db).list_multipart_parts(
            company_id=identity.user.company_id,
            session_id=session_id,
            actor_user_id=identity.user.id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/multipart/part-url")
def get_multipart_part_url(
    payload: MultipartPartUrlRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    response.headers["X-AI-Credits-Consumed"] = "0"
    try:
        return DocumentVaultService(db).presign_multipart_part(
            company_id=identity.user.company_id,
            session_id=payload.session_id,
            actor_user_id=identity.user.id,
            part_number=payload.part_number,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/multipart/complete")
def complete_multipart_upload(
    payload: MultipartCompleteRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    response.headers["X-AI-Credits-Consumed"] = "0"
    try:
        return DocumentVaultService(db).complete_multipart_upload(
            company_id=identity.user.company_id,
            session_id=payload.session_id,
            actor_user_id=identity.user.id,
            parts=[{"part_number": p.part_number, "etag": p.etag} for p in payload.parts],
            sha256_hex=payload.sha256_hex,
        )
    except StorageLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/multipart/abort")
def abort_multipart_upload(
    payload: MultipartAbortRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    response.headers["X-AI-Credits-Consumed"] = "0"
    try:
        return DocumentVaultService(db).abort_multipart_upload(
            company_id=identity.user.company_id,
            session_id=payload.session_id,
            actor_user_id=identity.user.id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("")
def list_vault_documents(
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    source_module: str | None = Query(default=None),
    include_datasets: bool = Query(default=True),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return DocumentVaultService(db).list_documents(
        user=identity.user,
        search=search,
        category=category,
        source_module=source_module,
        include_datasets=include_datasets,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.get("/quota")
def get_storage_quota(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return DocumentVaultService(db).storage_quota(identity.user.company_id)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_vault_document(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    category: str = Form(default="general"),
    source_module: str = Form(default="manual"),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    svc = DocumentVaultService(db)
    try:
        doc = await svc.store_document_stream(
            company_id=identity.user.company_id,
            source_module=source_module,
            category=category,
            title=title.strip() or (file.filename or "Document"),
            filename=file.filename or "document.pdf",
            read_chunk=file.read,
            mime_type=file.content_type or "application/octet-stream",
            document_kind="upload",
            is_original=True,
            uploaded_by_user_id=identity.user.id,
        )
    except StorageLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return svc.serialize(doc)


@router.post("/{document_id}/scan")
def retry_document_scan(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return DocumentVaultService(db).rescan_document(identity.user, document_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{document_id}/download")
def download_vault_document(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Response:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        doc, chunks = DocumentVaultService(db).get_document_stream(identity.user, document_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return StreamingResponse(
        content=chunks,
        media_type=doc.mime_type or "application/octet-stream",
        headers=_download_headers(doc.filename, int(doc.byte_size or 0)),
    )


@router.post("/{document_id}/signed-url")
def create_signed_url(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    apply_tenant_rls(db, identity.user.company_id)
    svc = DocumentVaultService(db)
    # Verify tenant access & quarantine status before signing
    try:
        token = svc.create_signed_download_token(identity.user, document_id, ttl_seconds=300)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"url": f"/api/v1/documents-vault/signed/{token}", "expires_in_seconds": "300"}


@router.get("/signed/{token}")
def fetch_signed_document(
    token: str,
    db: Session = Depends(get_db),
) -> Response:
    try:
        doc, chunks = DocumentVaultService(db).resolve_signed_stream(token)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    media_type = doc.mime_type or "application/octet-stream"
    # Preview passive formats only; never render active legacy content on our origin.
    previewable = media_type.lower() in {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/tiff"}
    return StreamingResponse(
        content=chunks,
        media_type=media_type if previewable else "application/octet-stream",
        headers=_download_headers(doc.filename, int(doc.byte_size or 0), inline=previewable),
    )


@router.post("/bulk-zip")
def bulk_zip_download(
    payload: BulkZipRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Response:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        zip_bytes = DocumentVaultService(db).build_zip(identity.user, payload.document_ids)
    except StorageLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="documents-export.zip"',
            "X-AI-Credits-Consumed": "0",
        },
    )


@router.patch("/{document_id}")
def update_vault_document(
    document_id: UUID,
    payload: DocumentUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    svc = DocumentVaultService(db)
    try:
        doc = svc.update_document_metadata(
            user=identity.user,
            document_id=document_id,
            title=payload.title,
            category=payload.category,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return svc.serialize(doc)


@router.post("/{document_id}/archive")
def archive_vault_document(
    document_id: UUID,
    payload: DocumentArchiveRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    svc = DocumentVaultService(db)
    try:
        doc = svc.set_document_archived(
            user=identity.user,
            document_id=document_id,
            archived=payload.archived,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return svc.serialize(doc)


@router.post("/bulk-trash")
def bulk_trash_documents(
    payload: BulkZipRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    apply_tenant_rls(db, identity.user.company_id)
    count = DocumentVaultService(db).bulk_trash(user=identity.user, document_ids=payload.document_ids, restore=False)
    return {"moved_to_trash": count}


@router.post("/bulk-untrash")
def bulk_untrash_documents(
    payload: BulkZipRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    apply_tenant_rls(db, identity.user.company_id)
    count = DocumentVaultService(db).bulk_trash(user=identity.user, document_ids=payload.document_ids, restore=True)
    return {"restored": count}


@router.post("/{document_id}/untrash")
def untrash_vault_document(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    count = DocumentVaultService(db).bulk_trash(user=identity.user, document_ids=[document_id], restore=True)
    if count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable.")
    return {"restored": True, "id": str(document_id)}


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vault_document(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Response:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        DocumentVaultService(db).delete_document_safely(
            user=identity.user,
            document_id=document_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)

