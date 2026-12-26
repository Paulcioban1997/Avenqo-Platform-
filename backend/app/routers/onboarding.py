"""Routes du parcours d'onboarding premium multi-pages, personnalisation de thème et activation."""

from __future__ import annotations

import base64
import io
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_tenant_context, require_permission
from backend.app.schemas.onboarding import (
    FinalizeOnboardingResponse,
    MultiStepOnboardingStateResponse,
    OnboardingDraftRequest,
    OnboardingStatusResponse,
    OnboardingSubmitRequest,
    StepUpdatePayload,
)
from backend.app.services.onboarding_service import OnboardingService
from shared.ai_engine.contracts import TenantContext
from shared.themes.theme_catalog import THEMES_BY_ID

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

_HEX_COLOR = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")
_BRANDING_COLOR_FIELDS = ("primary_color", "secondary_color", "accent_color")


async def read_branding_payload(request: Request) -> dict[str, Any]:
    """Lit le JSON de marque même si le navigateur l'envoie en text/plain.

    FastAPI n'analyse un dict que pour ``application/json``. Un corps JSON
    valide sans ce type devient une chaîne et répond ``dict_type``, affiché
    « Cette valeur est invalide ».
    """
    raw = await request.body()
    if len(raw) > 16_384:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Corps de requête trop volumineux")
    text = raw.decode("utf-8-sig").strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Corps de requête vide")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, str):
            parsed = json.loads(parsed)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="JSON invalide") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Le corps doit être un objet JSON")
    if parsed.get("reset") is True:
        return parsed
    theme_id = parsed.get("theme_id")
    if theme_id not in (None, "") and theme_id not in THEMES_BY_ID:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Thème inconnu")
    for field in _BRANDING_COLOR_FIELDS:
        value = parsed.get(field)
        if value not in (None, "") and not _HEX_COLOR.fullmatch(str(value)):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{field} invalide")
    mode = parsed.get("mode")
    if mode not in (None, "", "dark", "light"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Mode de thème invalide")
    return parsed


def get_onboarding_service(db: Session = Depends(get_db)) -> OnboardingService:
    return OnboardingService(db)


# --- Endpoints historiques (rétrocompatibilité 100%) ---


@router.get("", response_model=OnboardingStatusResponse)
def get_onboarding(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> OnboardingStatusResponse:
    return service.get_status(tenant)


@router.post("/complete", response_model=OnboardingStatusResponse)
def complete_onboarding(
    request: OnboardingSubmitRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> OnboardingStatusResponse:
    try:
        return service.submit(tenant, request)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post("/draft", response_model=OnboardingStatusResponse)
def save_onboarding_draft(
    request: OnboardingDraftRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> OnboardingStatusResponse:
    return service.save_draft(tenant, request)


@router.post("/skip", response_model=OnboardingStatusResponse)
def skip_onboarding(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> OnboardingStatusResponse:
    return service.skip(tenant)


# --- Nouveaux endpoints pour le parcours multi-pages (8 étapes) ---


@router.get("/workspace-access")
def get_workspace_access(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> dict[str, Any]:
    """Says whether the module workspace may open, without hiding the contract or checkout steps."""

    try:
        return service.workspace_access(tenant)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/state", response_model=MultiStepOnboardingStateResponse)
def get_multistep_state(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> MultiStepOnboardingStateResponse:
    """Retourne l'état complet du parcours d'onboarding, les thèmes et les données enregistrées."""
    return service.get_multistep_state(tenant)


@router.put("/step/{step_id}", response_model=MultiStepOnboardingStateResponse)
def update_step(
    step_id: str,
    payload: dict[str, Any],
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> MultiStepOnboardingStateResponse:
    """Sauvegarde les choix de l'étape courante dans la base de données de manière isolée."""
    valid_steps = {"company", "modules", "design", "preview", "contracts", "subscription", "checkout", "complete"}
    if step_id not in valid_steps:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Étape d'onboarding invalide: {step_id}. Étapes valides: {sorted(valid_steps)}",
        )
    try:
        return service.update_step(tenant, step_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post("/finalize", response_model=FinalizeOnboardingResponse)
def finalize_onboarding(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> FinalizeOnboardingResponse:
    """Active l'espace après validation des informations, modules, design, contrats et abonnement."""
    try:
        return service.finalize_onboarding(tenant)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/branding")
def get_branding(
    tenant: TenantContext = Depends(get_tenant_context),
    service: OnboardingService = Depends(get_onboarding_service),
) -> dict[str, Any]:
    """Retourne le thème et la personnalisation de marque de l'entreprise."""
    return service.get_tenant_branding(tenant)


@router.put("/branding")
async def update_branding(
    request: Request,
    tenant: TenantContext = Depends(get_tenant_context),
    _: object = Depends(require_permission("company:manage")),
    service: OnboardingService = Depends(get_onboarding_service),
) -> dict[str, Any]:
    """Met à jour le thème ou réinitialise le style pour l'entreprise connectée."""
    payload = await read_branding_payload(request)
    return service.update_tenant_branding(tenant, payload)


@router.post("/upload-asset")
async def upload_asset(
    file: UploadFile = File(...),
    kind: str = "logo",
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("company:manage")),
) -> dict[str, Any]:
    """Téléversement sécurisé de logo/emblème entreprise (PNG, JPEG, WebP) stocké durablement et isolé par tenant."""
    import hashlib
    import os
    from uuid import uuid4
    from sqlalchemy import select
    from backend.app.config.settings import get_settings
    from backend.app.models.company import Company
    from backend.app.models.workspace import CompanyBrandingAsset
    from backend.app.services.document_vault_service import DocumentVaultService
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, tenant.company_id)
    asset_kind = "emblem" if str(kind or "").strip().lower() == "emblem" else "logo"

    allowed_content_types = {
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/webp": "webp",
    }
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if content_type not in allowed_content_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format non autorisé. Formats acceptés : PNG, JPEG, WebP (SVG refusé pour sécurité).",
        )

    max_upload_bytes = 5 * 1024 * 1024
    max_encoded_bytes = 512 * 1024
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Fichier image vide.")
    if len(content) > max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="L'image ne doit pas dépasser 5 Mo.",
        )

    try:
        with Image.open(io.BytesIO(content)) as raw_img:
            normalized = ImageOps.exif_transpose(raw_img)
            if content_type in {"image/jpeg", "image/jpg"}:
                processed = normalized.convert("RGB")
                out_format = "JPEG"
                out_mime = "image/jpeg"
                save_kwargs: dict[str, Any] = {"quality": 88, "optimize": True}
            else:
                processed = normalized.convert("RGBA")
                out_format = "PNG"
                out_mime = "image/png"
                save_kwargs = {"optimize": True}
            processed.thumbnail((512, 512), Image.Resampling.LANCZOS)
            out_buf = io.BytesIO()
            processed.save(out_buf, format=out_format, **save_kwargs)
            encoded_bytes = out_buf.getvalue()
            if len(encoded_bytes) > max_encoded_bytes and out_format == "PNG":
                processed.thumbnail((320, 320), Image.Resampling.LANCZOS)
                out_buf = io.BytesIO()
                processed.save(out_buf, format="PNG", optimize=True)
                encoded_bytes = out_buf.getvalue()
            if len(encoded_bytes) > max_encoded_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Le logo compressé dépasse 512 Ko.",
                )
            width, height = processed.size
    except HTTPException:
        raise
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image invalide ou corrompue.",
        ) from exc

    sha_hex = hashlib.sha256(encoded_bytes).hexdigest()
    short_hash = sha_hex[:12]
    safe_ext = "jpg" if out_mime == "image/jpeg" else "png"
    safe_name = (file.filename or f"{asset_kind}.{safe_ext}").strip()[:180]

    # Try private DOCUMENT_S3_* storage first; never touch BACKUP_S3_BUCKET.
    storage_backend = "db"
    storage_key: str | None = None
    data_b64: str | None = None
    vault: DocumentVaultService | None = None
    try:
        vault = DocumentVaultService(db)
        s3_cfg = vault._s3_config()
    except Exception:
        s3_cfg = None
    if s3_cfg and vault is not None:
        try:
            env_prefix = (os.getenv("ENVIRONMENT") or get_settings().environment or "sandbox").strip().lower()
            env_prefix = "production" if env_prefix == "production" else "sandbox"
            storage_key = f"{env_prefix}/{tenant.company_id}/branding/{asset_kind}_{short_hash}.{safe_ext}"
            vault._s3_client(s3_cfg).put_object(
                Bucket=s3_cfg["bucket"],
                Key=storage_key,
                Body=encoded_bytes,
                ContentType=out_mime,
            )
            storage_backend = "s3"
        except Exception:
            storage_backend = "db"
            storage_key = None

    # Always keep compact b64 fallback when S3 isn't active (and small enough) for instant reliability.
    if storage_backend == "db":
        data_b64 = base64.b64encode(encoded_bytes).decode("ascii")

    existing = db.scalar(
        select(CompanyBrandingAsset).where(
            CompanyBrandingAsset.company_id == tenant.company_id,
            CompanyBrandingAsset.asset_kind == asset_kind,
        )
    )
    if existing is None:
        existing = CompanyBrandingAsset(
            id=uuid4(),
            company_id=tenant.company_id,
            asset_kind=asset_kind,
            filename=safe_name,
            content_type=out_mime,
            byte_size=len(encoded_bytes),
            sha256_hex=sha_hex,
            storage_backend=storage_backend,
            storage_key=storage_key,
            data_b64=data_b64,
        )
        db.add(existing)
    else:
        existing.filename = safe_name
        existing.content_type = out_mime
        existing.byte_size = len(encoded_bytes)
        existing.sha256_hex = sha_hex
        existing.storage_backend = storage_backend
        existing.storage_key = storage_key
        existing.data_b64 = data_b64

    asset_url = (
        f"/api/v1/onboarding/company-logo?v={short_hash}"
        if asset_kind == "logo"
        else f"/api/v1/onboarding/company-logo?kind=emblem&v={short_hash}"
    )

    if asset_kind == "logo":
        company = db.get(Company, tenant.company_id)
        if company is not None:
            company.logo_url = asset_url
    db.commit()

    return {
        "asset_url": asset_url,
        "filename": safe_name,
        "content_type": out_mime,
        "width": width,
        "height": height,
        "byte_size": len(encoded_bytes),
        "storage_backend": storage_backend,
        "sha256_8": sha_hex[:8],
    }


@router.get("/company-logo")
def get_company_logo(
    kind: str = "logo",
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Retourne le logo privé de l'entreprise authentifiée (isolation stricte multi-tenant)."""
    from fastapi.responses import Response
    from sqlalchemy import select
    from backend.app.models.workspace import CompanyBrandingAsset
    from backend.app.services.document_vault_service import DocumentVaultService
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, tenant.company_id)
    asset_kind = "emblem" if str(kind or "").strip().lower() == "emblem" else "logo"
    asset = db.scalar(
        select(CompanyBrandingAsset).where(
            CompanyBrandingAsset.company_id == tenant.company_id,
            CompanyBrandingAsset.asset_kind == asset_kind,
        )
    )
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucun logo configuré.")

    raw: bytes | None = None
    if asset.storage_backend == "s3" and asset.storage_key:
        try:
            vault = DocumentVaultService(db)
            s3_cfg = vault._s3_config()
            if s3_cfg:
                obj = vault._s3_client(s3_cfg).get_object(Bucket=s3_cfg["bucket"], Key=asset.storage_key)
                raw = obj["Body"].read()
        except Exception:
            raw = None
    if raw is None and asset.data_b64:
        raw = base64.b64decode(asset.data_b64)
    if not raw:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fichier logo introuvable.")

    return Response(
        content=raw,
        media_type=asset.content_type or "image/png",
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/company-logo")
def delete_company_logo(
    kind: str = "logo",
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: OnboardingService = Depends(get_onboarding_service),
    _: object = Depends(require_permission("company:manage")),
) -> dict[str, Any]:
    """Supprime durablement le logo/emblème de l'entreprise connectée."""
    from sqlalchemy import select
    from backend.app.models.company import Company
    from backend.app.models.workspace import CompanyBrandingAsset
    from backend.app.services.document_vault_service import DocumentVaultService
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, tenant.company_id)
    asset_kind = "emblem" if str(kind or "").strip().lower() == "emblem" else "logo"
    asset = db.scalar(
        select(CompanyBrandingAsset).where(
            CompanyBrandingAsset.company_id == tenant.company_id,
            CompanyBrandingAsset.asset_kind == asset_kind,
        )
    )
    if asset is not None:
        if asset.storage_backend == "s3" and asset.storage_key:
            try:
                vault = DocumentVaultService(db)
                s3_cfg = vault._s3_config()
                if s3_cfg:
                    vault._s3_client(s3_cfg).delete_object(Bucket=s3_cfg["bucket"], Key=asset.storage_key)
            except Exception:
                pass
        db.delete(asset)
    if asset_kind == "logo":
        company = db.get(Company, tenant.company_id)
        if company is not None:
            company.logo_url = None
    db.commit()
    field = "company_logo_url" if asset_kind == "logo" else "company_emblem_url"
    service.update_tenant_branding(tenant, {field: ""})
    return {"deleted": True, "kind": asset_kind}
