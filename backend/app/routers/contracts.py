"""Routes API pour l'espace 'Mes contrats', le parcours d'onboarding juridique 4 étapes et la signature."""

from __future__ import annotations

import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import (
    CurrentIdentity,
    get_account_notifier,
    get_current_identity,
    get_tenant_context,
    require_platform_role,
)
from backend.app.models.company import Company
from backend.app.models.company_contract import (
    ContractExecutionPartyState,
    ContractLifecycleStatus,
)
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.config.settings import get_settings
from backend.app.core.rate_limit import rate_limit
from backend.app.services.account_notifications import (
    AccountNotifier,
    deliver_signature_otp,
    mask_email,
)
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.commercial_reconciler import CommercialReconciler
from backend.app.services.company_legal_profile_service import (
    CompanyLegalProfileService,
    LegalProfileValidationError,
)
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService
from backend.app.services.signing_challenge_service import SigningChallengeService
from backend.app.services.tenant_rls import apply_tenant_rls
from ..services.contract_signature_service import (
    CommercialConfigMismatchError,
    ContractAlreadySignedError,
    ContractAuthorityError,
    ContractNotFoundError,
    ContractSignatureService,
)
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/contracts", tags=["contracts"])
logger = logging.getLogger(__name__)


class LegalProfilePayload(BaseModel):
    legal_name: str = Field(..., min_length=2, max_length=255)
    trade_name: str | None = None
    country: str = Field(..., min_length=2, max_length=100)
    province_state: str = Field(..., min_length=2, max_length=100)
    registration_number: str | None = None
    business_number: str | None = None
    tax_id_gst: str | None = None
    tax_id_qst: str | None = None
    tax_id_other: str | None = None
    registered_address_street: str = Field(..., min_length=2, max_length=255)
    registered_address_city: str = Field(..., min_length=2, max_length=100)
    registered_address_state_province: str = Field(..., min_length=2, max_length=100)
    registered_address_postal_code: str = Field(..., min_length=2, max_length=32)
    registered_address_country: str = Field(..., min_length=2, max_length=100)
    mailing_address_same: bool = True
    mailing_address_street: str | None = None
    mailing_address_city: str | None = None
    mailing_address_state_province: str | None = None
    mailing_address_postal_code: str | None = None
    mailing_address_country: str | None = None
    website: str | None = None
    phone: str = Field(..., min_length=7, max_length=32)
    general_email: str = Field(..., min_length=5, max_length=255)
    billing_email: str = Field(..., min_length=5, max_length=255)
    industry: str = Field("Technologies", max_length=120)
    legal_entity_type: str = Field("Corporation", max_length=100)
    preferred_language: str = Field("fr", max_length=10)
    authorized_representative_first_name: str = Field(..., min_length=1, max_length=100)
    authorized_representative_last_name: str = Field(..., min_length=1, max_length=100)
    authorized_representative_email: str = Field(..., min_length=5, max_length=255)
    authorized_representative_title: str = Field(..., min_length=2, max_length=120)
    authorized_representative_capacity: str = Field("Owner", max_length=100)
    authorized_representative_authority_confirmed: bool = Field(...)


class VerifyChallengeRequest(BaseModel):
    challenge_id: str = Field(..., min_length=36, max_length=36)
    challenge_code: str = Field(..., pattern=r"^\d{8}$")


class ContractSignRequest(BaseModel):
    signatory_title: str = Field(..., min_length=2, max_length=120, description="Titre ou fonction légale du signataire (ex: Président, CEO)")
    declared_authority: bool = Field(..., description="Déclaration expresse d'autorité pour engager l'entreprise")
    consent_checkbox: bool = Field(..., description="Consentement exprès et explicite aux termes du contrat")
    challenge_id: str = Field(..., min_length=36, max_length=36)
    challenge_code: str = Field(..., pattern=r"^\d{8}$")
    signature_method: str = Field(default="TYPED", pattern="^(DRAWN|TYPED)$")
    signature_image_data_url: str | None = Field(default=None, max_length=280_000)
    typed_signature_name: str | None = Field(default=None, max_length=160)
    electronic_signature_consent: bool = Field(default=True)
    signer_timezone: str | None = Field(default=None, max_length=64)


class CountersignRequest(BaseModel):
    provider_name: str = Field("Mircea Paul Cioban", max_length=255)
    provider_title: str = Field("Président Fondateur", max_length=255)


class ContractItemResponse(BaseModel):
    id: str
    company_id: str
    contract_type: str
    title: str
    status: str
    execution_state: str
    version: str
    language: str
    signature_mode: str | None
    signatory_name: str | None
    signatory_title: str | None
    signatory_email: str | None
    signed_at: str | None
    provider_signed_at: str | None
    sha256_hash: str
    has_pdf: bool
    approval_status: str = "NOT_LEGALLY_FINAL"
    signable: bool = False


def _get_service(
    db: Session = Depends(get_db),
    notifier: AccountNotifier = Depends(get_account_notifier),
) -> ContractSignatureService:
    return ContractSignatureService(db, audit_service=AuditLogService(db), notifier=notifier)


# --------------------------------------------------------------------------
# PARCOURS 4 ÉTAPES (WIZARD D'ONBOARDING JURIDIQUE ET COMMERCIAL)
# --------------------------------------------------------------------------

@router.get("/wizard/status")
def get_wizard_status(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Retourne l'avancement du parcours d'onboarding contractuel en 4 étapes."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    legal_svc = CompanyLegalProfileService(db)
    profile = legal_svc.get_profile(company.id)
    step1_complete = profile is not None and profile.authorized_representative_authority_confirmed

    schedule = CommercialReconciler.reconcile(company, service._settings)
    step2_complete = not schedule.is_blocked

    contracts = service.ensure_contracts_for_company(company)
    sandbox = str(service._settings.environment).lower() == "sandbox"
    mandatory_signed = service.sandbox_saas_accepted(company.id) if sandbox else service.has_signed_mandatory_contracts(company.id)
    applicable = [c for c in contracts if not (sandbox and c.contract_type == "PRIVATE_LICENSE")]
    signed_states = (ContractLifecycleStatus.SIGNED.value, ContractLifecycleStatus.CUSTOMER_SIGNED.value, ContractLifecycleStatus.FULLY_EXECUTED.value)
    all_signed = all(c.status in signed_states for c in applicable)

    current_step = 1
    if step1_complete:
        current_step = 2
    if step1_complete and step2_complete:
        current_step = 3
    if step1_complete and step2_complete and mandatory_signed:
        current_step = 4

    return {
        "current_step": current_step,
        "step_1_legal_profile": {
            "is_complete": step1_complete,
            "profile": {
                "legal_name": profile.legal_name if profile else company.name,
                "country": profile.country if profile else company.country,
                "province_state": profile.province_state if profile else "",
                "registration_number": profile.registration_number if profile else None,
                "authorized_representative": (
                    f"{profile.authorized_representative_first_name} {profile.authorized_representative_last_name}"
                    if profile else ""
                ),
                "authorized_representative_capacity": profile.authorized_representative_capacity if profile else "Owner",
            } if profile else None,
        },
        "step_2_commercial_order": {
            "is_complete": step2_complete,
            "reconciliation_status": schedule.reconciliation_status,
            "is_blocked": schedule.is_blocked,
            "mismatches": schedule.mismatches,
            "schedule": schedule.to_dict(),
        },
        "step_3_review_agreements": {
            "contracts_count": len(contracts),
            "contracts": [
                {
                    "contract_type": c.contract_type,
                    "title": c.title,
                    "version": c.version,
                    "status": c.status,
                    "execution_state": c.execution_state,
                    "optional": False,
                    "draft_pdf_available": True,
                }
                for c in contracts
            ],
        },
        "step_4_verify_and_sign": {
            "mandatory_signed": mandatory_signed,
            "all_signed": all_signed,
            "provider_incorporation_status": service._settings.provider_incorporation_status,
            "is_sandbox_ready": True,
        },
    }


@router.get("/legal-profile")
def get_company_legal_profile(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any] | None:
    """Récupère le profil juridique de l'entreprise cliente."""
    role = str(getattr(identity.user.role, "value", identity.user.role) or "").lower()
    if role not in {"owner", "admin"} or identity.user.company_id != tenant.company_id:
        raise HTTPException(status_code=403, detail="Legal identity access requires a company administrator.")
    legal_svc = CompanyLegalProfileService(db)
    profile = legal_svc.get_profile(tenant.company_id)
    if not profile:
        company = db.get(Company, tenant.company_id)
        return {
            "legal_name": company.name if company else "",
            "country": company.country if company else "Canada",
            "province_state": "",
            "phone": (company.phone or "") if company else "",
            "general_email": company.email if company else "",
            "billing_email": company.billing_email if company else "",
            "preferred_language": company.preferred_language if company else "fr",
            "is_persisted": False,
        }
    return {
        "id": str(profile.id),
        "legal_name": profile.legal_name,
        "trade_name": profile.trade_name,
        "country": profile.country,
        "province_state": profile.province_state,
        "registration_number": profile.registration_number,
        "business_number": profile.business_number,
        "tax_id_gst": profile.tax_id_gst,
        "tax_id_qst": profile.tax_id_qst,
        "tax_id_other": profile.tax_id_other,
        "registered_address_street": profile.registered_address_street,
        "registered_address_city": profile.registered_address_city,
        "registered_address_state_province": profile.registered_address_state_province,
        "registered_address_postal_code": profile.registered_address_postal_code,
        "registered_address_country": profile.registered_address_country,
        "mailing_address_same": profile.mailing_address_same,
        "mailing_address_street": profile.mailing_address_street,
        "mailing_address_city": profile.mailing_address_city,
        "mailing_address_state_province": profile.mailing_address_state_province,
        "mailing_address_postal_code": profile.mailing_address_postal_code,
        "mailing_address_country": profile.mailing_address_country,
        "website": profile.website,
        "phone": profile.phone,
        "general_email": profile.general_email,
        "billing_email": profile.billing_email,
        "industry": profile.industry,
        "legal_entity_type": profile.legal_entity_type,
        "preferred_language": profile.preferred_language,
        "authorized_representative_first_name": profile.authorized_representative_first_name,
        "authorized_representative_last_name": profile.authorized_representative_last_name,
        "authorized_representative_email": profile.authorized_representative_email,
        "authorized_representative_title": profile.authorized_representative_title,
        "authorized_representative_capacity": profile.authorized_representative_capacity,
        "authorized_representative_authority_confirmed": profile.authorized_representative_authority_confirmed,
        "is_persisted": True,
    }


@router.post("/legal-profile")
def save_company_legal_profile(
    payload: LegalProfilePayload,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Enregistre ou met à jour le profil juridique vérifié de l'entreprise cliente."""
    user_role = getattr(identity.user.role, "value", identity.user.role) if identity.user.role is not None else ""
    role_str = str(user_role or "").lower()
    if role_str not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seuls les administrateurs ou propriétaires peuvent modifier le profil juridique de l'entreprise.",
        )

    legal_svc = CompanyLegalProfileService(db)
    coordinates = None
    location_error = None
    settings = get_settings()
    if settings.city_geocoding_enabled:
        try:
            coordinates = CityGeocodingService(settings).geocode(
                payload.registered_address_city,
                payload.registered_address_country,
                region=payload.registered_address_state_province,
                street=payload.registered_address_street,
                postal_code=payload.registered_address_postal_code,
            )
        except CityGeocodingError as exc:
            location_error = str(exc)
            logger.warning(
                "Company city-center geocoding failed",
                extra={"company_id": str(tenant.company_id), "reason": location_error},
            )
    try:
        profile = legal_svc.upsert_profile(
            tenant.company_id,
            payload.model_dump(),
            city_coordinates=coordinates,
        )
        return {
            "success": True,
            "message": "Profil juridique corporatif validé et enregistré avec succès.",
            "profile_id": str(profile.id),
            "location_status": "geocoded" if coordinates else ("failed" if location_error else "pending_geocoding"),
            "location_error": location_error,
            "latitude": coordinates.latitude if coordinates else None,
            "longitude": coordinates.longitude if coordinates else None,
            "timezone": coordinates.timezone if coordinates else None,
        }
    except LegalProfileValidationError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=e.errors)


@router.get("/commercial-order")
def get_commercial_order(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Réconcilie et retourne le bordereau de commande commerciale dynamique."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    schedule = CommercialReconciler.reconcile(company, service._settings)
    return schedule.to_dict()


@router.post(
    "/signing-challenge",
    dependencies=[Depends(rate_limit("signing_challenge", "rate_limit_signing_challenge_per_minute"))],
)
def create_signing_challenge(
    contract_type: str,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    notifier: AccountNotifier = Depends(get_account_notifier),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Send an 8-digit OTP to the authorized signer's verified email only."""
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")
    # Recipient is always the authenticated signer's verified account email —
    # never company.email, never an employee address, never a frontend-supplied recipient.
    recipient = (identity.user.email or "").strip()
    if "@" not in recipient:
        raise HTTPException(
            status_code=422,
            detail="Aucune adresse email vérifiée n'est associée au compte signataire.",
        )
    masked = mask_email(recipient)
    settings = getattr(service, "_settings", None) or get_settings()
    try:
        if not service.sandbox_pilot_signing():
            service.require_legal_release()
        service.verify_signatory_authority(identity.user, company.id, declared_authority=True)
        contract = service.get_contract(company.id, contract_type)
        if service.signature_blocked(contract):
            raise ContractAuthorityError("Document en révision juridique — consultation seulement.")
        schedule = CommercialReconciler.reconcile(company, settings)
        if schedule.is_blocked:
            raise CommercialConfigMismatchError("Configuration commerciale divergente.")
        challenge, code = SigningChallengeService(db).create_challenge(
            company_id=company.id,
            user_id=identity.user.id,
            contract_id=contract.id,
            contract_version=contract.version,
            content_hash=service.compute_sha256(contract.content_text),
            commercial_hash=SigningChallengeService.snapshot_hash(schedule.to_dict()),
        )
        from backend.app.services.account_notifications import sandbox_mail_company_id, sandbox_mail_session

        company_token = sandbox_mail_company_id.set(str(company.id))
        session_token = sandbox_mail_session.set(db)
        try:
            delivery = deliver_signature_otp(
                notifier=notifier,
                settings=settings,
                recipient=recipient,
                code=code,
                signer_verified=(getattr(identity.user, "email_verified_at", None) is not None),
                locale=getattr(company, "preferred_language", None) or "fr",
                contract_label=contract.title,
                company_name=company.name,
            )
            if delivery == "failed":
                db.rollback()
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Le code n'a pas pu être livré à l'adresse du signataire. "
                        "Aucun défi actif n'a été créé. Vérifiez la configuration d'envoi "
                        "ou la liste des destinataires d'essai approuvés."
                    ),
                )
            db.commit()
        finally:
            sandbox_mail_company_id.reset(company_token)
            sandbox_mail_session.reset(session_token)
    except HTTPException:
        raise
    except (ContractAuthorityError, CommercialConfigMismatchError) as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Livraison du code impossible; aucun défi actif créé.",
        ) from None
    return {
        "challenge_id": str(challenge.id),
        "contract_type": contract_type,
        "expires_at": challenge.expires_at.isoformat(),
        "delivery": delivery,
        "recipient_masked": masked,
        "ttl_minutes": SigningChallengeService.TTL_MINUTES,
    }


# --------------------------------------------------------------------------
# CONSULTATION ET GESTION DES CONTRATS
# --------------------------------------------------------------------------

@router.get("", response_model=list[ContractItemResponse])
def list_company_contracts(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> list[ContractItemResponse]:
    """Liste tous les contrats d'un tenant. Provisionne automatiquement les contrats s'ils n'existent pas encore."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    contracts = service.ensure_contracts_for_company(company)
    return [
        ContractItemResponse(
            id=str(c.id),
            company_id=str(c.company_id),
            contract_type=c.contract_type,
            title=c.title,
            status=c.status,
            execution_state=c.execution_state,
            version=c.version,
            language=c.language,
            signature_mode=c.signature_mode,
            signatory_name=c.signatory_name,
            signatory_title=c.signatory_title,
            signatory_email=c.signatory_email,
            signed_at=c.signed_at.isoformat() if c.signed_at else None,
            provider_signed_at=c.provider_signed_at.isoformat() if c.provider_signed_at else None,
            sha256_hash=c.sha256_hash,
            has_pdf=True,
            approval_status=service.approval_status_of(c),
            signable=not service.signature_blocked(c) and c.status not in {
                ContractLifecycleStatus.SIGNED.value,
                ContractLifecycleStatus.CUSTOMER_SIGNED.value,
                ContractLifecycleStatus.FULLY_EXECUTED.value,
            },
        )
        for c in contracts
    ]


@router.get("/status/mandatory")
def check_mandatory_status(
    tenant: TenantContext = Depends(get_tenant_context),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, bool]:
    """Vérifie si tous les contrats obligatoires sont signés pour le locataire."""
    signed = service.has_signed_mandatory_contracts(tenant.company_id)
    return {"mandatory_signed": signed}


@router.get("/{contract_type}")
def get_contract_detail(
    contract_type: str,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict:
    """Récupère le texte complet interpolé et les métadonnées d'un contrat pour consultation avant signature."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    service.ensure_contracts_for_company(company)
    try:
        contract = service.get_contract(tenant.company_id, contract_type)
    except ContractNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return {
        "id": str(contract.id),
        "company_id": str(contract.company_id),
        "contract_type": contract.contract_type,
        "title": contract.title,
        "status": contract.status,
        "execution_state": contract.execution_state,
        "version": contract.version,
        "language": contract.language,
        "signature_mode": contract.signature_mode,
        "signatory_name": contract.signatory_name,
        "signatory_title": contract.signatory_title,
        "signatory_email": contract.signatory_email,
        "signed_at": contract.signed_at.isoformat() if contract.signed_at else None,
        "provider_signed_at": contract.provider_signed_at.isoformat() if contract.provider_signed_at else None,
        "sha256_hash": contract.sha256_hash,
        "content_text": contract.content_text,
        "has_pdf": True,
        "approval_status": service.approval_status_of(contract),
        "signable": not service.signature_blocked(contract),
        "language_notice": contract.language,
        "completion_record": contract.completion_record_json,
    }


@router.post("/{contract_type}/verify-challenge")
def verify_contract_challenge_only(
    contract_type: str,
    payload: VerifyChallengeRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Validate OTP code ONLY — never signs the contract automatically."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")
    service.ensure_contracts_for_company(company)
    try:
        contract = service.get_contract(tenant.company_id, contract_type)
    except ContractNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if service.signature_blocked(contract):
        raise HTTPException(status_code=403, detail="Document en révision juridique — consultation seulement.")
    schedule = CommercialReconciler.reconcile(company, service._settings)
    if schedule.is_blocked:
        raise HTTPException(status_code=400, detail="Divergence commerciale détectée.")
    try:
        parsed_id = UUID(payload.challenge_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Identifiant de défi invalide.") from exc
    verified_at = SigningChallengeService(db).verify_challenge_only(
        challenge_id=parsed_id,
        code=payload.challenge_code,
        company_id=company.id,
        user_id=identity.user.id,
        contract_id=contract.id,
        contract_version=contract.version,
        content_hash=service.compute_sha256(contract.content_text),
        commercial_hash=SigningChallengeService.snapshot_hash(schedule.to_dict()),
    )
    if verified_at is None:
        raise HTTPException(status_code=400, detail="Code OTP invalide, expiré ou déjà utilisé.")
    return {
        "verified": True,
        "challenge_id": str(parsed_id),
        "verified_at": verified_at.isoformat(),
        "contract_signed": False,
        "message": "Code OTP validé. Le contrat n'est pas encore signé : apposez votre signature et confirmez.",
    }


@router.post("/{contract_type}/sign")
def sign_contract_electronic(
    contract_type: str,
    payload: ContractSignRequest,
    request: Request,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict:
    """Exécute la signature électronique numérique avec preuve d'audit, PDF certifié et courriel."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    service.ensure_contracts_for_company(company)
    user = identity.user

    ip_address = request.client.host if request.client else "127.0.0.1"
    user_agent = request.headers.get("user-agent", "Avenqo-Web/1.0")

    try:
        receipt = service.sign_contract_electronic(
            company=company,
            user=user,
            contract_type=contract_type,
            signatory_title=payload.signatory_title.strip(),
            declared_authority=payload.declared_authority,
            consent_checkbox=payload.consent_checkbox,
            ip_address=ip_address,
            user_agent=user_agent,
            challenge_id=payload.challenge_id,
            challenge_code=payload.challenge_code,
            signature_method=payload.signature_method,
            signature_image_data_url=payload.signature_image_data_url,
            typed_signature_name=payload.typed_signature_name,
            electronic_signature_consent=payload.electronic_signature_consent,
            signer_timezone=payload.signer_timezone,
        )
        return receipt
    except ContractAuthorityError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ContractNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except (CommercialConfigMismatchError, ContractAlreadySignedError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{contract_type}/countersign")
def countersign_contract_provider(
    contract_type: str,
    company_id: UUID,
    payload: CountersignRequest,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN")),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Réservé aux administrateurs de plateforme Avenqo pour contresigner un contrat client."""
    try:
        updated = service.countersign_contract_provider(
            company_id=company_id,
            contract_type=contract_type,
            provider_user=identity.user,
            provider_name=payload.provider_name,
            provider_title=payload.provider_title,
        )
        return {
            "success": True,
            "contract_id": str(updated.id),
            "contract_type": updated.contract_type,
            "status": updated.status,
            "execution_state": updated.execution_state,
            "provider_signed_at": updated.provider_signed_at.isoformat() if updated.provider_signed_at else None,
            "provider_signatory": f"{updated.provider_signatory_name} ({updated.provider_signatory_title})",
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{contract_type}/completion-record")
def get_completion_record(
    contract_type: str,
    tenant: TenantContext = Depends(get_tenant_context),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Retourne le registre d'achèvement électronique et la preuve cryptographique."""
    contract = service.get_contract(tenant.company_id, contract_type)
    if not contract.completion_record_json:
        raise HTTPException(status_code=404, detail="Aucun registre d'achèvement généré pour ce contrat.")
    return contract.completion_record_json


@router.post("/{contract_type}/upload-manuscript")
async def upload_manuscript_signature(
    contract_type: str,
    request: Request,
    file: UploadFile = File(...),
    signatory_title: str = Form("Dirigeant"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict:
    """Téléverse un contrat scanné signé à la main au stylo."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide téléversé.")

    ip_address = request.client.host if request and request.client else "127.0.0.1"

    try:
        receipt = service.upload_wet_ink_signature(
            company=company,
            user=identity.user,
            contract_type=contract_type,
            signatory_title=signatory_title,
            file_bytes=content,
            filename=file.filename or "contract_signed.pdf",
            ip_address=ip_address,
        )
        return receipt
    except ContractAuthorityError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ContractNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


def assert_contract_reader(identity: CurrentIdentity, tenant: TenantContext) -> None:
    """The file is only returned to the tenant that owns it, and only to a permitted user."""

    if identity.user.company_id != tenant.company_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé pour cette entreprise.")
    role = str(getattr(identity.user.role, "value", identity.user.role) or "").lower()
    if role in {"owner", "admin"} or "billing:manage" in effective_permissions(identity.user):
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante pour consulter ce contrat.")


def download_contract_pdf(
    contract_type: str,
    tenant: TenantContext,
    db: Session,
    service: ContractSignatureService,
) -> Response:
    """Télécharge le PDF certifié signé ou le PDF brouillon pré-rempli pour impression."""
    company = db.get(Company, tenant.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Entreprise introuvable")

    contract = service.get_contract(tenant.company_id, contract_type)

    # Si document déjà signé ou soumis pour vérification : FAIL-CLOSED strict
    signed_statuses = {
        ContractLifecycleStatus.SIGNED.value,
        ContractLifecycleStatus.CUSTOMER_SIGNED.value,
        ContractLifecycleStatus.FULLY_EXECUTED.value,
        ContractLifecycleStatus.PENDING_VERIFICATION.value,
        ContractLifecycleStatus.UPLOADED_FOR_REVIEW.value,
    }
    if contract.status in signed_statuses:
        if not contract.storage_path:
            logger.critical(
                "Document %s absent du stockage en base pour company_id=%s, type=%s",
                contract.status,
                tenant.company_id,
                contract_type,
            )
            raise HTTPException(
                status_code=500,
                detail="Document signé introuvable dans le stockage sécurisé. Un incident d'intégrité a été consigné.",
            )
        from pathlib import Path
        full_path = Path(service._settings.artifact_root) / contract.storage_path
        if not full_path.exists():
            logger.critical(
                "Fichier introuvable sur le disque: %s pour company_id=%s",
                full_path,
                tenant.company_id,
            )
            raise HTTPException(
                status_code=500,
                detail="Fichier certifié manquant sur le disque persistant. Un incident d'intégrité a été consigné.",
            )
        pdf_bytes = full_path.read_bytes()
        if contract.pdf_sha256 and service.compute_sha256(pdf_bytes) != contract.pdf_sha256:
            logger.critical("Contract PDF digest mismatch company_id=%s type=%s", tenant.company_id, contract_type)
            raise HTTPException(status_code=500, detail="Intégrité du document PDF non vérifiée.")
        media_type = "application/pdf"
        filename = f"{contract_type}_{contract.status}_{contract.version}.pdf"
        return Response(
            content=pdf_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    pdf_bytes = service.generate_draft_pdf(company, contract_type)
    filename = f"{contract_type}_{contract.version}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Contract-Version": contract.version,
            "X-Approval-Status": service.approval_status_of(contract),
        },
    )


@router.get("/{contract_type}/download")
def download_contract_pdf_route(
    contract_type: str,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> Response:
    """Authenticated download of the same version the reader displays. No public file URL."""

    assert_contract_reader(identity, tenant)
    return download_contract_pdf(contract_type, tenant, db, service)


@router.post("/{contract_type}/resend-signed-copy")
def resend_signed_contract_pdf_email(
    contract_type: str,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Safe idempotent retry for dispatching the signed contract PDF copy to the verified signatory."""
    assert_contract_reader(identity, tenant)
    try:
        contract = service.get_contract(tenant.company_id, contract_type)
        return service.send_signed_contract_email(
            contract=contract,
            signer=identity.user,
        )
    except ContractNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ContractAuthorityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class VerifyWetInkRequest(BaseModel):
    approved: bool
    rejection_reason: str | None = None


class LegalVersionApprovalRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)


@router.post("/{contract_type}/approve-legal-version")
def approve_legal_contract_version(
    contract_type: str,
    company_id: UUID,
    payload: LegalVersionApprovalRequest | None = None,
    identity: CurrentIdentity = Depends(
        require_platform_role("PLATFORM_SUPER_ADMIN", "PLATFORM_LEGAL_REVIEWER")
    ),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict[str, Any]:
    """Authorize customer signing for a reviewed version without binding a business tenant RLS context."""
    from sqlalchemy import text as sa_text

    notes_text = payload.notes if payload else None
    dialect_name = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect_name == "postgresql":
        reviewer_name = f"{getattr(identity.user, 'first_name', '')} {getattr(identity.user, 'last_name', '')}".strip() or identity.user.email
        row = db.execute(
            sa_text(
                "SELECT public.avenqo_platform_approve_contract_version("
                ":company_id, :contract_type, :reviewer_id, :reviewer_email, :reviewer_name, :notes)"
            ),
            {
                "company_id": company_id,
                "contract_type": contract_type,
                "reviewer_id": identity.user.id,
                "reviewer_email": identity.user.email,
                "reviewer_name": reviewer_name,
                "notes": notes_text or "",
            },
        ).scalar_one()
        result = dict(row) if isinstance(row, dict) else {}
        if not result.get("found"):
            raise HTTPException(status_code=404, detail=f"Contrat {contract_type} introuvable")
        if result.get("already_signed"):
            raise HTTPException(status_code=400, detail=f"Le contrat {contract_type} est déjà signé et scellé.")
        db.commit()
        return {
            "success": True,
            "contract_id": result.get("contract_id"),
            "company_id": result.get("company_id"),
            "contract_type": result.get("contract_type"),
            "version": result.get("version"),
            "approval_status": result.get("approval_status"),
            "signable": True,
            "legal_approved_by_email": result.get("legal_approved_by_email"),
            "legal_approved_at": result.get("legal_approved_at"),
            "legal_approved_version": result.get("legal_approved_version"),
            "legal_approved_content_hash": result.get("legal_approved_content_hash"),
            "provider_countersigned": False,
            "legal_effect": "version_approved_for_customer_signing_only",
        }
    apply_tenant_rls(db, company_id, bypass=False)
    try:
        updated = service.approve_contract_version_for_signing(
            company_id=company_id,
            contract_type=contract_type,
            reviewer=identity.user,
            notes=notes_text,
        )
        meta = updated.metadata_json if isinstance(updated.metadata_json, dict) else {}
        return {
            "success": True,
            "contract_id": str(updated.id),
            "company_id": str(updated.company_id),
            "contract_type": updated.contract_type,
            "version": updated.version,
            "approval_status": service.approval_status_of(updated),
            "signable": not service.signature_blocked(updated),
            "legal_approved_by_email": meta.get("legal_approved_by_email"),
            "legal_approved_at": meta.get("legal_approved_at"),
            "legal_approved_version": meta.get("legal_approved_version"),
            "legal_approved_content_hash": meta.get("legal_approved_content_hash"),
            "provider_countersigned": False,
            "legal_effect": "version_approved_for_customer_signing_only",
        }
    except ContractNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ContractAlreadySignedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ContractAuthorityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/{contract_type}/verify-wet-ink")
def verify_wet_ink_contract(
    contract_type: str,
    company_id: UUID,
    payload: VerifyWetInkRequest,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN")),
    db: Session = Depends(get_db),
    service: ContractSignatureService = Depends(_get_service),
) -> dict:
    """Validation indépendante par un opérateur plateforme explicitement autorisé."""
    apply_tenant_rls(db, company_id, bypass=False)
    user = identity.user
    try:
        updated = service.verify_wet_ink_signature(
            company_id=company_id,
            contract_type=contract_type,
            approved=payload.approved,
            verifier_user=user,
            rejection_reason=payload.rejection_reason,
        )
        return {
            "contract_id": str(updated.id),
            "contract_type": updated.contract_type,
            "status": updated.status,
            "signature_mode": updated.signature_mode,
        }
    except (ValueError, ContractAuthorityError) as e:
        raise HTTPException(status_code=400, detail=str(e))
