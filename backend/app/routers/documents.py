"""OCR AI et Legal AI — téléversement réel, extraction réelle."""

from datetime import datetime, timezone
from io import BytesIO
import json
from typing import Any
from uuid import UUID
from pathlib import Path
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field
from backend.app.config.settings import get_settings

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.subscription import require_active_subscription
from backend.app.services.document_ai_service import DocumentAIService, UnsupportedDocumentError
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.tesseract_ocr import build_default_image_ocr
from shared.ai_engine.contracts import TenantContext

ocr_router = APIRouter(prefix="/ocr", tags=["ocr"])
legal_router = APIRouter(prefix="/legal", tags=["legal"])


def _service(db: Session = Depends(get_db)) -> DocumentAIService:
    return DocumentAIService(db, image_ocr=build_default_image_ocr())


def _require_module(db: Session, tenant: TenantContext, key: str) -> None:
    if not ModuleEntitlementService(db).can_use_module(tenant, key):
        raise HTTPException(403, {"code": "module_inactive", "module": key})


def _payload(row) -> dict:
    import json

    try:
        analysis = json.loads(row.analysis_json) if row.analysis_json else None
    except json.JSONDecodeError:
        analysis = row.analysis_json
    return {
        "id": str(row.id),
        "filename": row.filename,
        "classification": row.classification,
        "byte_size": row.byte_size,
        "extracted_text": row.extracted_text,
        "analysis": analysis,
        "disclaimer": row.analysis_disclaimer,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@ocr_router.get("/documents")
def list_ocr(
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> list[dict]:
    _require_module(db, tenant, "ocr")
    return [_payload(row) for row in service.list_documents(identity.user, "ocr")]


@ocr_router.post("/documents", status_code=201)
async def upload_ocr(
    file: UploadFile = File(...),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module(db, tenant, "ocr")
    content = await file.read()
    try:
        row = service.ingest(
            identity.user,
            kind="ocr",
            filename=file.filename or "document.txt",
            content=content,
            content_type=file.content_type or "text/plain",
        )
    except UnsupportedDocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _payload(row)


@ocr_router.get("/documents/{document_id}")
def get_ocr(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module(db, tenant, "ocr")
    try:
        return _payload(service.get_document(identity.user, document_id))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@ocr_router.get("/documents/{document_id}/original")
def download_ocr_original(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> FileResponse:
    _require_module(db, tenant, "ocr")
    try:
        document = service.get_document(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, "Document introuvable") from exc
    if document.kind != "ocr" or not document.storage_path:
        raise HTTPException(404, "Original indisponible")
    root = Path(get_settings().artifact_root).resolve()
    path = (root / document.storage_path).resolve()
    if not path.is_relative_to(root / "tenant_documents" / str(identity.user.company_id) / "ocr") or not path.is_file():
        raise HTTPException(404, "Original indisponible")
    return FileResponse(path, filename=Path(document.filename).name, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@ocr_router.get("/documents/{document_id}/preview")
def preview_ocr_original(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> HTMLResponse:
    from backend.app.services.document_original_preview import render_office_original
    # Reuse the original's tenant, module, storage-root and existence checks.
    original = download_ocr_original(document_id, identity, tenant, db, service, _)
    try:
        html = render_office_original(Path(original.path))
    except Exception as exc:
        raise HTTPException(422, "original_preview_unavailable") from exc
    return HTMLResponse(html, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'",
    })


class OcrFieldCorrectionRequest(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)


@ocr_router.patch("/documents/{document_id}/fields")
def update_ocr_fields(
    document_id: UUID,
    body: OcrFieldCorrectionRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    """Save manual OCR field corrections without altering the original uploaded file."""
    _require_module(db, tenant, "ocr")
    try:
        document = service.get_document(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, "Document introuvable") from exc
    if document.kind != "ocr":
        raise HTTPException(404, "Document introuvable")
    try:
        analysis = json.loads(document.analysis_json) if document.analysis_json else {}
    except json.JSONDecodeError:
        analysis = {}
    if not isinstance(analysis, dict):
        analysis = {}
    raw_fields = analysis.get("fields")
    existing_fields = raw_fields if isinstance(raw_fields, dict) else {}
    clean_updates = {
        str(k)[:80]: (None if v is None else str(v)[:1000])
        for k, v in list(body.fields.items())[:50]
    }
    analysis["fields"] = {**existing_fields, **clean_updates}
    analysis["manual_corrections"] = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by_user_id": str(identity.user.id),
        "updated_keys": sorted(clean_updates.keys()),
    }
    document.analysis_json = json.dumps(analysis, ensure_ascii=False)
    db.add(document)
    from backend.app.models.audit_log import AuditLogEntry
    db.add(AuditLogEntry(
        actor_user_id=identity.user.id,
        company_id=identity.user.company_id,
        action="ocr.fields_corrected",
        target_type="tenant_document",
        target_id=str(document.id),
        safe_metadata={"updated_keys": sorted(clean_updates.keys())},
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    db.refresh(document)
    return _payload(document)


@ocr_router.get("/documents/{document_id}/export")
def export_ocr_document(
    document_id: UUID,
    format: str = Query(default="txt", pattern="^(txt|docx|pdf)$"),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> Response:
    """Export extracted OCR text and detected fields as editable DOCX, PDF or TXT."""
    _require_module(db, tenant, "ocr")
    try:
        document = service.get_document(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, "Document introuvable") from exc
    if document.kind != "ocr":
        raise HTTPException(404, "Document introuvable")

    stem = Path(document.filename).stem or "document"
    safe_stem = "".join(c if c.isalnum() or c in "-_." else "_" for c in stem)[:80]
    try:
        analysis = json.loads(document.analysis_json) if document.analysis_json else {}
    except json.JSONDecodeError:
        analysis = {}
    fields = analysis.get("fields") if isinstance(analysis, dict) and isinstance(analysis.get("fields"), dict) else {}
    extracted_text = document.extracted_text or ""

    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="{safe_stem}_ocr.{format}"',
    }

    if format == "txt":
        lines = [f"AVENQO OCR Export — {document.filename}"]
        if fields:
            lines.append("\n--- Champs détectés ---")
            for k, v in fields.items():
                lines.append(f"{k}: {v}")
        lines.append("\n--- Texte extrait ---")
        lines.append(extracted_text)
        return Response("\n".join(lines).encode("utf-8"), media_type="text/plain; charset=utf-8", headers=headers)

    if format == "docx":
        from docx import Document as DocxDocument
        doc = DocxDocument()
        doc.add_heading(f"AVENQO OCR — {document.filename}", level=1)
        if fields:
            doc.add_heading("Champs détectés", level=2)
            table = doc.add_table(rows=1, cols=2)
            table.rows[0].cells[0].text = "Champ"
            table.rows[0].cells[1].text = "Valeur"
            for k, v in fields.items():
                cells = table.add_row().cells
                cells[0].text = str(k)
                cells[1].text = "" if v is None else str(v)
        doc.add_heading("Texte extrait", level=2)
        for paragraph_text in extracted_text.splitlines() or [""]:
            doc.add_paragraph(paragraph_text)
        buffer = BytesIO()
        doc.save(buffer)
        return Response(
            buffer.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers=headers,
        )

    # PDF export via reportlab
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    y = height - 48
    pdf.setTitle(f"AVENQO OCR — {document.filename}")
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(48, y, f"AVENQO OCR — {document.filename[:65]}")
    y -= 26
    pdf.setFont("Helvetica", 10)
    if fields:
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(48, y, "Champs detectes")
        y -= 16
        pdf.setFont("Helvetica", 9)
        for k, v in fields.items():
            line = f"{k}: {'' if v is None else v}"
            if y < 56:
                pdf.showPage()
                y = height - 48
                pdf.setFont("Helvetica", 9)
            pdf.drawString(54, y, line[:105])
            y -= 13
        y -= 10
    pdf.setFont("Helvetica-Bold", 11)
    if y < 70:
        pdf.showPage()
        y = height - 48
    pdf.drawString(48, y, "Texte extrait")
    y -= 16
    pdf.setFont("Helvetica", 9)
    for raw_line in extracted_text.splitlines() or [""]:
        line = raw_line if len(raw_line) <= 105 else raw_line[:105]
        chunks = [raw_line[i:i + 100] for i in range(0, max(1, len(raw_line)), 100)] if raw_line else [""]
        for chunk in chunks:
            if y < 56:
                pdf.showPage()
                y = height - 48
                pdf.setFont("Helvetica", 9)
            pdf.drawString(48, y, chunk)
            y -= 12
    pdf.save()
    return Response(buffer.getvalue(), media_type="application/pdf", headers=headers)


@ocr_router.delete("/documents/{document_id}", status_code=204)
def delete_ocr(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> None:
    _require_module(db, tenant, "ocr")
    try:
        service.delete_document(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@ocr_router.post("/documents/{document_id}/accounting-proposal", status_code=201)
def propose_accounting(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module(db, tenant, "ocr")
    from backend.app.core.permission_grants import effective_permissions
    if "accounting:write" not in set(effective_permissions(identity.user)):
        raise HTTPException(403, "Permission insuffisante")
    if not ModuleEntitlementService(db).can_use_module(tenant, "accounting"):
        raise HTTPException(403, {"code": "module_inactive", "module": "accounting"})
    try:
        invoice = service.propose_accounting_entry(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "id": str(invoice.id),
        "invoice_number": invoice.invoice_number,
        "total_amount": invoice.total_amount,
        "is_confirmed": invoice.is_confirmed,
        "status": invoice.status,
        "notes": invoice.notes,
    }


@legal_router.get("/documents")
def list_legal(
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> list[dict]:
    _require_module(db, tenant, "legal")
    return [_payload(row) for row in service.list_documents(identity.user, "legal")]


@legal_router.post("/documents", status_code=201)
async def upload_legal(
    file: UploadFile = File(...),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module(db, tenant, "legal")
    content = await file.read()
    try:
        row = service.ingest(
            identity.user,
            kind="legal",
            filename=file.filename or "contract.txt",
            content=content,
            content_type=file.content_type or "text/plain",
        )
    except UnsupportedDocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _payload(row)


@legal_router.post("/compare")
def compare_legal(
    left_id: UUID = Form(...),
    right_id: UUID = Form(...),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module(db, tenant, "legal")
    try:
        return service.compare(identity.user, left_id, right_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@legal_router.delete("/documents/{document_id}", status_code=204)
def delete_legal(
    document_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DocumentAIService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> None:
    _require_module(db, tenant, "legal")
    try:
        service.delete_document(identity.user, document_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc

