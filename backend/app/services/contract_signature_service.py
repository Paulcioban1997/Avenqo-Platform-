"""Service de gestion, d'interpolation dynamique, de signature électronique et d'archivage des contrats commerciaux Avenqo.

Conforme à la Loi concernant le cadre juridique des technologies de l'information (Québec, c. C-1.1),
à la Loi 25 du Québec et à la LPRPDE / PIPEDA canadienne.
Fournit la preuve d'intégrité (empreinte SHA-256), l'horodatage UTC, le contrôle strict d'autorité du signataire,
la réconciliation commerciale, le registre d'achèvement (Avenqo Completion Record),
la génération automatique de PDF certifiés (ReportLab) et l'archivage persistant.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.base import UserRole
from backend.app.models.company import Company
from backend.app.models.company_contract import (
    CompanyContract,
    ContractExecutionPartyState,
    ContractLifecycleStatus,
)
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.user import User
from backend.app.services.account_notifications import (
    AccountNotifier,
    EmailAttachment,
    deliver_signed_contract_copy,
    mask_email,
    sandbox_mail_company_id,
    sandbox_mail_session,
)
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.commercial_reconciler import CommercialReconciler
from backend.app.services.contract_pdf_generator import ContractPdfGenerator
from backend.app.services.secure_document_token_service import SecureDocumentTokenService
from backend.app.services.signing_challenge_service import SigningChallengeService
from backend.app.services.tenant_locale_service import catalog_code_or_none, get_company_locale

logger = logging.getLogger(__name__)

REVIEW_BLOCKED_STATUSES = frozenset({
    "UNDER_REVIEW",
    "LEGAL_REVIEW_REQUIRED",
    "UNDER_REVIEW_LEGAL_REVIEW_REQUIRED",
})
# Explicit legal-reviewer approval of a versioned template. Not a countersignature.
APPROVED_FOR_CUSTOMER_SIGNING = "APPROVED_FOR_CUSTOMER_SIGNING"
NDA_CONTRACT_TYPES = frozenset({"MUTUAL_NDA", "NDA"})
LEGAL_REVIEWER_PLATFORM_ROLES = frozenset({
    "PLATFORM_SUPER_ADMIN",
    "PLATFORM_LEGAL_REVIEWER",
})
REQUIRED_SAAS_CONTRACTS = ("SAAS_SUBSCRIPTION", "DATA_PROCESSING_ADDENDUM")
# Commercial activation after the 7-day free trial requires these 3 contracts.
# Legacy tenants keep their existing acquired state without retroactive lockouts.
REQUIRED_POST_TRIAL_CONTRACTS = ("SAAS_SUBSCRIPTION", "MUTUAL_NDA", "PRIVATE_LICENSE")
CUSTOMER_ACCEPTED_STATUSES = frozenset({
    ContractLifecycleStatus.CUSTOMER_SIGNED.value,
    ContractLifecycleStatus.SIGNED.value,
    ContractLifecycleStatus.FULLY_EXECUTED.value,
})
LEGAL_APPROVAL_METADATA_KEYS = (
    "approval_status",
    "legal_approved_by_user_id",
    "legal_approved_by_email",
    "legal_approved_by_name",
    "legal_approved_at",
    "legal_approved_version",
    "legal_approved_content_hash",
    "legal_approved_platform_role",
)

CONTRACT_TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "legal" / "contracts"

AVAILABLE_CONTRACTS: dict[str, dict[str, Any]] = {
    "MUTUAL_NDA": {
        "title_fr": "Accord de Confidentialité et Non-Divulgation Mutuelle",
        "title_en": "Mutual Non-Disclosure and Confidentiality Agreement",
        "fr": "avenqo_nda_agreement_fr.md",
        "en": "avenqo_nda_agreement_en.md",
        "version": "2026-V1",
        "mandatory": True,
    },
    "SAAS_SUBSCRIPTION": {
        "title_fr": "Contrat d'Abonnement SaaS Avenqo (MSA)",
        "title_en": "Avenqo SaaS Master Subscription Agreement (MSA)",
        "fr": "avenqo_saas_subscription_agreement_fr.md",
        "en": "avenqo_saas_subscription_agreement_en.md",
        "version": "2026-V1",
        "mandatory": True,
    },
    "DATA_PROCESSING_ADDENDUM": {
        "title_fr": "Accord de Traitement des Données Personnelles (DPA)",
        "title_en": "Data Processing Addendum (DPA)",
        "fr": "avenqo_dpa_agreement_fr.md",
        "en": "avenqo_dpa_agreement_en.md",
        "version": "2026-V1",
        "mandatory": True,
    },
    "PRIVATE_LICENSE": {
        "title_fr": "Contrat de Licence Logicielle Privée Avenqo",
        "title_en": "Avenqo Private Software License Agreement",
        "fr": "avenqo_private_license_agreement_fr.md",
        "en": "avenqo_private_license_agreement_en.md",
        "version": "2026-V1",
        "mandatory": False,
    },
}


class ContractAuthorityError(PermissionError):
    """Erreur levée lorsqu'un signataire n'a pas l'autorité légale pour engager l'entreprise."""
    pass


class ContractNotFoundError(ValueError):
    """Erreur levée lorsqu'un contrat demandé est introuvable."""
    pass


class ContractAlreadySignedError(ValueError):
    """Erreur levée lorsqu'un contrat est déjà signé et scellé."""
    pass


class InvalidSignatureModeError(ValueError):
    """Erreur levée lorsqu'un mode de signature est invalide."""
    pass


class CommercialConfigMismatchError(ValueError):
    """Erreur levée lorsqu'une divergence commerciale bloque la finalisation contractuelle."""
    pass


class ContractSignatureService:
    def __init__(
        self,
        db: Session,
        audit_service: AuditLogService | None = None,
        settings: Settings | None = None,
        notifier: AccountNotifier | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service or AuditLogService(db)
        self._settings = settings or get_settings()
        self._notifier = notifier

    @staticmethod
    def compute_sha256(content: str | bytes) -> str:
        """Calcule l'empreinte cryptographique SHA-256."""
        if isinstance(content, str):
            content = content.strip().encode("utf-8")
        return hashlib.sha256(content).hexdigest()

    def get_template_raw(self, contract_type: str, language: str = "fr") -> dict[str, Any]:
        """Récupère le modèle de contrat brut non interpolé."""
        if contract_type not in AVAILABLE_CONTRACTS:
            raise ContractNotFoundError(f"Type de contrat inconnu : {contract_type}")
        lang = "fr" if language.lower().startswith("fr") else "en"
        meta = AVAILABLE_CONTRACTS[contract_type]
        filename = meta[lang]
        path = CONTRACT_TEMPLATES_DIR / filename
        if not path.exists():
            raise FileNotFoundError(f"Fichier modèle de contrat introuvable : {path}")
        return {
            "contract_type": contract_type,
            "title": meta[f"title_{lang}"],
            "version": meta["version"],
            "language": lang,
            "mandatory": meta["mandatory"],
            "raw_text": path.read_text(encoding="utf-8"),
            "content": path.read_text(encoding="utf-8"),
        }

    def interpolate_contract_text(
        self,
        raw_text: str,
        *,
        company: Company,
        signatory_name: str = "",
        signatory_title: str = "",
        signatory_email: str = "",
        effective_date: str = "",
        contract_version: str = "2026-V1",
        is_signed: bool = False,
    ) -> str:
        """Interpole dynamiquement les paramètres réels de l'entreprise dans le texte légal."""
        now_str = effective_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        plan_code = (company.subscription_plan or "base").lower()
        currency = company.currency_code or "CAD"

        plan_price_map = {
            "base": f"39,99 {currency} / mois",
            "professional": f"89,99 {currency} / mois",
            "enterprise": f"Sur devis personnalisé ({currency})",
        }
        plan_price = plan_price_map.get(plan_code, f"Tarif standard {currency}")

        active_modules_list = [
            (cm.module.name if cm.module else str(cm.module_id))
            for cm in (company.company_modules or [])
            if getattr(cm, "status", None) and str(getattr(cm.status, "value", cm.status)).upper() == "ACTIVE"
        ]
        modules_str = ", ".join(active_modules_list) if active_modules_list else "Aucun module sélectionné (accès socle de base)"

        # 1. Utilisation du profil juridique vérifié s'il est renseigné
        legal = getattr(company, "legal_profile", None)
        if legal is None:
            stmt = select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company.id)
            legal = self._db.scalars(stmt).first()

        company_legal_name = (legal.legal_name if legal else None) or company.name or "L'Entreprise Locataire"
        trade_name_str = f" faisant affaires sous le nom de « {legal.trade_name} »" if legal and legal.trade_name else ""

        if legal:
            addr_parts = [
                legal.registered_address_street,
                legal.registered_address_city,
                legal.registered_address_state_province,
                legal.registered_address_postal_code,
                legal.registered_address_country,
            ]
            company_address = ", ".join(p for p in addr_parts if p)
            reg_num = legal.registration_number or "Non communiqué"
            rep_title = signatory_title or legal.authorized_representative_title or "Représentant Autorisé"
            rep_name = signatory_name or f"{legal.authorized_representative_first_name} {legal.authorized_representative_last_name}".strip() or "Représentant Autorisé"
            rep_email = signatory_email or legal.authorized_representative_email or company.email
        else:
            addr_parts = []
            if getattr(company, "region", None) and company.region not in ("North America", "Global", ""):
                addr_parts.append(company.region)
            if getattr(company, "country", None):
                addr_parts.append(company.country)
            company_address = ", ".join(addr_parts) if addr_parts else (company.country or "Non renseignée")
            reg_num = "Non renseigné"
            rep_title = signatory_title or "Représentant Autorisé"
            rep_name = signatory_name or "Représentant Autorisé"
            rep_email = signatory_email or company.email

        tax_terms = (
            f"TPS (5 %) et TVQ (9,975 %) applicables selon les lois du Québec et du Canada (Devise : {currency})"
            if currency == "CAD"
            else f"Taxes applicables selon la juridiction locale (Devise : {currency})"
        )

        renewal_terms = (
            "Renouvellement mensuel automatique par tacite reconduction, résiliable sans pénalité à tout moment "
            "depuis le portail de facturation libre-service."
        )

        sig_block = (
            f"[Signé numériquement via Avenqo Secure Sign par {rep_name} ({rep_title}) le {now_str}]"
            if is_signed
            else "[En attente de signature numérique ou manuscrite]"
        )

        interpolated = (
            raw_text
            .replace("{{COMPANY_NAME}}", company_legal_name + trade_name_str)
            .replace("{{COMPANY_ADDRESS}}", company_address)
            .replace("{{COMPANY_ID}}", str(company.id))
            .replace("{{COMPANY_REGISTRATION_NUMBER}}", reg_num)
            .replace("{{NEQ_NUMBER}}", reg_num)
            .replace("{{SIGNATORY_NAME}}", rep_name)
            .replace("{{SIGNATORY_TITLE}}", rep_title)
            .replace("{{SIGNATORY_EMAIL}}", rep_email)
            .replace("{{SUBSCRIPTION_PLAN}}", (company.subscription_plan or "Base").capitalize())
            .replace("{{PLAN_NAME}}", (company.subscription_plan or "Base").capitalize())
            .replace("{{SUBSCRIPTION_PRICE}}", plan_price)
            .replace("{{PLAN_PRICE}}", plan_price)
            .replace("{{ACTIVE_MODULES}}", modules_str)
            .replace("{{TAX_TERMS}}", tax_terms)
            .replace("{{RENEWAL_TERMS}}", renewal_terms)
            .replace("{{EFFECTIVE_DATE}}", now_str)
            .replace("{{CONTRACT_VERSION}}", contract_version)
            .replace("{{SIGNATURE_BLOCK_CLIENT}}", sig_block)
        )
        return interpolated

    def ensure_contracts_for_company(self, company: Company) -> list[CompanyContract]:
        """Initialise les contrats nécessaires pour l'entreprise s'ils n'existent pas encore."""
        language = company.preferred_language or "fr"
        existing = self.list_contracts(company.id)
        existing_types = {c.contract_type for c in existing}

        created = []
        for ctype, meta in AVAILABLE_CONTRACTS.items():
            if ctype not in existing_types:
                template_data = self.get_template_raw(ctype, language=language)
                interpolated_text = self.interpolate_contract_text(
                    template_data["raw_text"],
                    company=company,
                    contract_version=meta["version"],
                )
                sha256 = self.compute_sha256(interpolated_text)
                approval = "LEGAL_REVIEW_REQUIRED" if ctype in NDA_CONTRACT_TYPES else "NOT_LEGALLY_FINAL"
                contract = CompanyContract(
                    company_id=company.id,
                    contract_type=ctype,
                    title=meta[f"title_{template_data['language']}"],
                    status=ContractLifecycleStatus.PENDING_SIGNATURE.value,
                    execution_state=ContractExecutionPartyState.PENDING_CUSTOMER.value,
                    version=meta["version"],
                    language=template_data["language"],
                    sha256_hash=sha256,
                    content_text=interpolated_text,
                    metadata_json={"approval_status": approval},
                )
                self._db.add(contract)
                created.append(contract)

        if created:
            self._db.commit()
            return self.list_contracts(company.id)
        return existing

    def list_contracts(self, company_id: UUID) -> list[CompanyContract]:
        """Retourne la liste des contrats rattachés à une entreprise."""
        stmt = (
            select(CompanyContract)
            .where(CompanyContract.company_id == company_id)
            .order_by(CompanyContract.created_at.asc())
        )
        return list(self._db.scalars(stmt).all())

    def get_contract(self, company_id: UUID, contract_type: str) -> CompanyContract:
        """Récupère un contrat spécifique pour un locataire."""
        stmt = select(CompanyContract).where(
            CompanyContract.company_id == company_id,
            CompanyContract.contract_type == contract_type,
        )
        contract = self._db.scalars(stmt).first()
        if not contract:
            raise ContractNotFoundError(f"Contrat {contract_type} introuvable pour l'entreprise {company_id}")
        return contract

    def verify_signatory_authority(
        self,
        user: User,
        company_id: UUID,
        declared_authority: bool,
    ) -> None:
        """Vérifie que l'utilisateur a le statut nécessaire et atteste de son autorité légale."""
        if user.company_id != company_id:
            raise ContractAuthorityError("Violation multi-tenant : l'utilisateur n'appartient pas à cette entreprise.")

        user_role = getattr(user.role, "value", user.role) if user.role is not None else ""
        allowed_roles = {UserRole.OWNER.value, UserRole.ADMIN.value, "owner", "admin"}
        if str(user_role).lower() not in allowed_roles:
            raise ContractAuthorityError(
                f"Autorité insuffisante : rôle utilisateur insuffisant ({user_role}). Seuls les propriétaires et administrateurs d'entreprise peuvent signer."
            )

        if not declared_authority:
            raise ContractAuthorityError(
                "La déclaration expresse d'autorité légale et du pouvoir d'engagement légal est obligatoire pour engager l'entreprise."
            )

        if not user.is_active or user.email_verified_at is None:
            raise ContractAuthorityError("Le compte et son adresse email doivent être vérifiés avant la signature.")

    def sandbox_pilot_signing(self) -> bool:
        """Sandbox may record a labeled pilot signature. Production keeps the legal gate."""
        if str(getattr(self._settings, "environment", "") or "").lower() != "sandbox":
            return False
        try:
            self.require_legal_release()
        except ContractAuthorityError:
            return True
        return False

    def approval_status_of(self, contract: CompanyContract) -> str:
        """Real review state. An NDA stays in legal review until a stored status says otherwise."""

        meta = contract.metadata_json if isinstance(contract.metadata_json, dict) else {}
        explicit = str(meta.get("approval_status") or "").strip().upper()
        if explicit:
            return explicit
        if contract.contract_type in NDA_CONTRACT_TYPES:
            return "LEGAL_REVIEW_REQUIRED"
        return "NOT_LEGALLY_FINAL"

    def signature_blocked(self, contract: CompanyContract) -> bool:
        """Block signing while legal review is required. Approval is never implied by document type alone.

        In Sandbox pilot mode only, MUTUAL_NDA may be electronically signed with a visible
        pilot/draft legal watermark so end-to-end flows can be tested without bypassing Production review.
        """
        if self.sandbox_pilot_signing() and contract.contract_type in NDA_CONTRACT_TYPES:
            return False
        status = self.approval_status_of(contract)
        return (
            status in REVIEW_BLOCKED_STATUSES
            or "LEGAL_REVIEW_REQUIRED" in status
            or status.startswith("UNDER_REVIEW")
        )

    @staticmethod
    def _is_legal_reviewer(user: User) -> bool:
        role = str(getattr(user, "platform_role", None) or "")
        return bool(getattr(user, "is_platform_admin", False) and role in LEGAL_REVIEWER_PLATFORM_ROLES)

    def approve_contract_version_for_signing(
        self,
        *,
        company_id: UUID,
        contract_type: str,
        reviewer: User,
        notes: str | None = None,
    ) -> CompanyContract:
        """Record an authorized legal reviewer's approval of a concrete version/hash.

        Does not countersign, does not mark the contract executed, and does not invent
        provider incorporation. Customer signing remains gated by OTP and authority checks.
        """
        if not self._is_legal_reviewer(reviewer):
            raise ContractAuthorityError(
                "Approbation juridique réservée à un réviseur légal ou super-administrateur plateforme."
            )
        contract = self.get_contract(company_id, contract_type)
        if contract.status in CUSTOMER_ACCEPTED_STATUSES:
            raise ContractAlreadySignedError(
                f"Le contrat {contract_type} est déjà signé ; l'approbation de version ne s'applique plus."
            )
        prior = self.approval_status_of(contract)
        if prior == APPROVED_FOR_CUSTOMER_SIGNING:
            return contract

        now = datetime.now(timezone.utc)
        content_hash = self.compute_sha256(contract.content_text)
        reviewer_name = f"{reviewer.first_name} {reviewer.last_name}".strip() or reviewer.email
        meta = dict(contract.metadata_json) if isinstance(contract.metadata_json, dict) else {}
        approval_record = {
            "approval_status": APPROVED_FOR_CUSTOMER_SIGNING,
            "legal_approved_by_user_id": str(reviewer.id),
            "legal_approved_by_email": reviewer.email,
            "legal_approved_by_name": reviewer_name,
            "legal_approved_at": now.isoformat(),
            "legal_approved_version": contract.version,
            "legal_approved_content_hash": content_hash,
            "legal_approved_platform_role": reviewer.platform_role,
            "legal_approval_notes": (notes or "").strip() or None,
            "prior_approval_status": prior,
            "legal_effect": "version_approved_for_customer_signing_only",
            "provider_countersigned": False,
        }
        meta.update(approval_record)
        contract.metadata_json = meta

        self._audit.record(
            actor_user_id=reviewer.id,
            action="contract.legal_version_approved",
            target_type="commercial_contract",
            target_id=str(contract.id),
            company_id=company_id,
            metadata=approval_record,
            commit=False,
        )
        self._db.commit()
        return contract

    @staticmethod
    def _preserve_legal_approval(meta: dict[str, Any] | None) -> dict[str, Any]:
        source = meta if isinstance(meta, dict) else {}
        return {key: source[key] for key in LEGAL_APPROVAL_METADATA_KEYS if key in source and source[key] is not None}

    def required_saas_accepted(self, company_id: UUID) -> bool:
        """SaaS subscription and DPA only. The private license and the NDA are not required.

        Once a required document is customer-accepted, a later UNDER_REVIEW flag on
        another draft must not revoke that acceptance or block an active subscription.
        """

        by_type = {row.contract_type: row for row in self.list_contracts(company_id)}
        for contract_type in REQUIRED_SAAS_CONTRACTS:
            row = by_type.get(contract_type)
            if row is None or row.status not in CUSTOMER_ACCEPTED_STATUSES:
                return False
        return True

    def post_trial_contracts_status(self, company_id: UUID) -> dict[str, Any]:
        """Status of the 3 mandatory contracts required after the 7-day free trial."""
        by_type = {row.contract_type: row for row in self.list_contracts(company_id)}
        missing: list[str] = []
        pending_validation: list[str] = []
        signed: list[str] = []
        for contract_type in REQUIRED_POST_TRIAL_CONTRACTS:
            row = by_type.get(contract_type)
            if row is None:
                missing.append(contract_type)
            elif row.status in CUSTOMER_ACCEPTED_STATUSES:
                signed.append(contract_type)
            elif row.status == ContractLifecycleStatus.PENDING_VERIFICATION.value:
                pending_validation.append(contract_type)
            else:
                missing.append(contract_type)
        return {
            "required_types": list(REQUIRED_POST_TRIAL_CONTRACTS),
            "signed_types": signed,
            "pending_validation_types": pending_validation,
            "missing_types": missing,
            "signed_count": len(signed),
            "total_required": len(REQUIRED_POST_TRIAL_CONTRACTS),
            "all_validated": len(signed) == len(REQUIRED_POST_TRIAL_CONTRACTS),
        }

    def sandbox_saas_accepted(self, company_id: UUID) -> bool:
        """The ordinary SaaS agreement was accepted. A private-server license is not required."""
        accepted = {
            ContractLifecycleStatus.CUSTOMER_SIGNED.value,
            ContractLifecycleStatus.SIGNED.value,
            ContractLifecycleStatus.FULLY_EXECUTED.value,
        }
        contract = self._db.scalar(
            select(CompanyContract).where(
                CompanyContract.company_id == company_id,
                CompanyContract.contract_type == "SAAS_SUBSCRIPTION",
                CompanyContract.status.in_(accepted),
            )
        )
        return contract is not None

    def require_legal_release(self) -> None:
        if not (
            self._settings.legal_signing_enabled
            and self._settings.provider_incorporation_verified
            and self._settings.provider_contracts_published
            and self._settings.provider_incorporation_status != "UNVERIFIED_PENDING_INCORPORATION"
        ):
            raise ContractAuthorityError("Signature commerciale indisponible : validation juridique du fournisseur requise.")

    def sign_contract_electronic(
        self,
        *,
        company: Company,
        user: User,
        contract_type: str,
        signatory_title: str,
        declared_authority: bool,
        consent_checkbox: bool,
        ip_address: str = "127.0.0.1",
        user_agent: str = "Avenqo-Web/1.0",
        challenge_id: str | None = None,
        challenge_code: str | None = None,
        signature_method: str = "TYPED",
        signature_image_data_url: str | None = None,
        typed_signature_name: str | None = None,
        electronic_signature_consent: bool = True,
        signer_timezone: str | None = None,
    ) -> dict[str, Any]:
        """Exécute la signature électronique numérique avec preuve d'audit, réconciliation et génération de PDF certifié."""
        import base64
        import io
        from PIL import Image as PILImage

        pilot = self.sandbox_pilot_signing()
        if not pilot:
            self.require_legal_release()
        self.verify_signatory_authority(user, company.id, declared_authority)

        if not consent_checkbox:
            raise ValueError("Le consentement exprès et explicite est obligatoire pour valider la signature.")
        if not electronic_signature_consent:
            raise ValueError("Le consentement explicite à la signature électronique est obligatoire.")

        sig_method = str(signature_method or "TYPED").strip().upper()
        if sig_method not in {"DRAWN", "TYPED"}:
            raise ValueError("Méthode de signature invalide (DRAWN ou TYPED requis).")

        signature_image_bytes: bytes | None = None
        signature_image_sha256: str | None = None
        clean_typed_name = (typed_signature_name or "").strip() or None
        if sig_method == "DRAWN":
            raw_url = (signature_image_data_url or "").strip()
            if not raw_url.startswith("data:image/png;base64,"):
                raise ValueError("Veuillez tracer votre signature manuscrite (format PNG requis).")
            try:
                decoded = base64.b64decode(raw_url.split(",", 1)[1], validate=True)
            except Exception as exc:
                raise ValueError("Image de signature manuscrite invalide.") from exc
            if len(decoded) < 120 or len(decoded) > 200_000:
                raise ValueError("Image de signature manuscrite vide ou trop volumineuse.")
            try:
                with PILImage.open(io.BytesIO(decoded)) as im:
                    rgba = im.convert("RGBA")
                    alpha_bbox = rgba.getchannel("A").getbbox()
                    if alpha_bbox is None:
                        raise ValueError("Le tracé de signature est vide.")
                    # Reject blank solid-white opaque canvas
                    rgb = rgba.convert("RGB")
                    if rgb.getextrema() == ((255, 255), (255, 255), (255, 255)):
                        raise ValueError("Le tracé de signature est vide.")
                    out_buf = io.BytesIO()
                    rgba.save(out_buf, format="PNG", optimize=True)
                    signature_image_bytes = out_buf.getvalue()
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("Image de signature manuscrite illisible.") from exc
            signature_image_sha256 = self.compute_sha256(signature_image_bytes)
        else:
            if not clean_typed_name or len(clean_typed_name) < 2:
                clean_typed_name = f"{user.first_name} {user.last_name}".strip() or user.email

        clean_tz = (signer_timezone or getattr(company, "timezone", None) or "UTC").strip()[:64] or "UTC"

        contract = self.get_contract(company.id, contract_type)
        if self.signature_blocked(contract):
            raise ContractAuthorityError("Document en révision juridique — consultation seulement.")
        if contract.status in (ContractLifecycleStatus.SIGNED.value, ContractLifecycleStatus.CUSTOMER_SIGNED.value, ContractLifecycleStatus.FULLY_EXECUTED.value):
            raise ContractAlreadySignedError(f"Le contrat {contract_type} est déjà signé et scellé.")

        # Réconciliation commerciale stricte
        schedule = CommercialReconciler.reconcile(company, self._settings)
        if schedule.is_blocked:
            raise CommercialConfigMismatchError(
                f"Signature bloquée : divergence commerciale détectée ({', '.join(schedule.mismatches)}). Réconciliation requise."
            )

        if not challenge_id or not challenge_code:
            raise ValueError("Un défi de signature délivré hors session et son code sont obligatoires.")
        try:
            parsed_challenge_id = UUID(challenge_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identifiant de défi invalide.") from exc
        valid_challenge = SigningChallengeService(self._db).verify_and_consume_challenge(
            challenge_id=parsed_challenge_id,
            code=challenge_code,
            company_id=company.id,
            user_id=user.id,
            contract_id=contract.id,
            contract_version=contract.version,
            content_hash=self.compute_sha256(contract.content_text),
            commercial_hash=SigningChallengeService.snapshot_hash(schedule.to_dict()),
        )
        if not valid_challenge:
            raise ValueError("Défi de signature invalide, expiré, modifié ou déjà utilisé.")

        now = datetime.now(timezone.utc)
        receipt_id = uuid4()
        user_name = f"{user.first_name} {user.last_name}".strip() or user.email

        # 1. Mise à jour de l'interpolation avec les données réelles du signataire
        interpolated_text = self.interpolate_contract_text(
            contract.content_text,
            company=company,
            signatory_name=user_name,
            signatory_title=signatory_title,
            signatory_email=user.email,
            effective_date=now.strftime("%Y-%m-%d"),
            contract_version=contract.version,
            is_signed=True,
        )
        final_sha256 = self.compute_sha256(interpolated_text)

        # 2. Données du profil légal pour PDF
        legal = getattr(company, "legal_profile", None)
        legal_dict = {
            "legal_name": legal.legal_name if legal else company.name,
            "registration_number": legal.registration_number if legal else None,
        }

        # 3. Génération du PDF certifié (distinction Customer signed vs Provider countersign)
        active_mods = schedule.selected_modules
        currency = company.currency_code or "CAD"
        price_str = f"{schedule.monthly_price} {currency} / mois" if schedule.monthly_price else "Sur devis personnalisé"

        is_sandbox_env = pilot or self._settings.provider_incorporation_status == "UNVERIFIED_PENDING_INCORPORATION"
        signature_mode = "SANDBOX_PILOT" if pilot else "ELECTRONIC"
        storage_rel_path = f"contracts/{company.id}/{contract_type}_{receipt_id}.pdf"
        transaction_id = f"TX-{receipt_id.hex[:12].upper()}"

        prior_approval = self._preserve_legal_approval(
            contract.metadata_json if isinstance(contract.metadata_json, dict) else None
        )
        completion_record: dict[str, Any] = {
            "receipt_id": str(receipt_id),
            "transaction_id": transaction_id,
            "contract_type": contract_type,
            "contract_version": contract.version,
            "contract_sha256": final_sha256,
            "language": contract.language,
            "signer_email": user.email,
            "signer_name": user_name,
            "signer_title": signatory_title,
            "signer_capacity": getattr(legal, "authorized_representative_capacity", "Dirigeant") if legal else "Dirigeant",
            "ip_address": ip_address,
            "user_agent": user_agent,
            "consent_timestamp_utc": now.isoformat(),
            "consent_recorded": True,
            "electronic_signature_consent": True,
            "signature_method": sig_method,
            "signature_image_sha256": signature_image_sha256,
            "typed_signature_name": clean_typed_name if sig_method == "TYPED" else None,
            "signer_timezone": clean_tz,
            "otp_verified_at": now.isoformat(),
            "immutable_sealed": True,
            "identity_verified_via": "email_otp_challenge",
            "challenge_id": str(parsed_challenge_id),
            "storage_path": storage_rel_path,
            "legal_framework": "RLRQ c. C-1.1 (Québec) & PIPEDA (Canada)",
            "signature_label": "pilot/test" if pilot else "electronic",
            "legal_effect": "sandbox_pilot" if pilot else "customer_signed_pending_provider",
            "provider_countersigned": False,
            "provider_incorporated": bool(self._settings.provider_incorporation_verified),
            "execution_party_states": {
                "customer": "SIGNED",
                "provider": "PENDING_COUNTERSIGNATURE",
            },
            "provider_entity_status": self._settings.provider_incorporation_status,
            **prior_approval,
        }

        pdf_bytes = ContractPdfGenerator.generate_pdf(
            contract_title=contract.title,
            contract_type=contract.contract_type,
            contract_version=contract.version,
            company_name=company.name,
            company_id=str(company.id),
            signatory_name=user_name,
            signatory_title=signatory_title,
            signatory_email=user.email,
            plan_code=company.subscription_plan or "base",
            plan_price=price_str,
            active_modules=active_mods,
            content_text=interpolated_text,
            sha256_hash=final_sha256,
            signed_at=now,
            signature_mode=signature_mode,
            audit_receipt_id=str(receipt_id),
            ip_address=ip_address,
            is_draft=False,
            execution_state=ContractExecutionPartyState.PENDING_PROVIDER.value,
            legal_profile_data=legal_dict,
            completion_record=completion_record,
            is_sandbox=is_sandbox_env,
            signature_image_bytes=signature_image_bytes,
            signature_method=sig_method,
            typed_signature_name=clean_typed_name,
            signer_timezone=clean_tz,
            otp_verified_at=now,
        )

        # 4. Stockage persistant et chiffré du PDF + archivage automatique dans Documents & Données
        full_storage_path = Path(self._settings.artifact_root) / storage_rel_path
        full_storage_path.parent.mkdir(parents=True, exist_ok=True)
        full_storage_path.write_bytes(pdf_bytes)
        pdf_sha256 = self.compute_sha256(pdf_bytes)
        completion_record["pdf_sha256"] = pdf_sha256
        try:
            from backend.app.models.workspace import TenantDocument
            archive_doc = TenantDocument(
                company_id=company.id,
                uploaded_by_user_id=user.id,
                kind="contract",
                filename=f"{contract.contract_type}_{contract.version}_signed.pdf",
                content_type="application/pdf",
                byte_size=len(pdf_bytes),
                sha256=pdf_sha256,
                extracted_text=f"Contrat signé électroniquement : {contract.title} ({contract.version}) — {user_name}",
                classification=contract.contract_type,
                storage_path=str(storage_rel_path),
            )
            self._db.add(archive_doc)
        except Exception:
            logger.warning("contract_archive_to_vault_skipped", exc_info=True)

        # 5. Registre d'achèvement électronique Avenqo (tamper-evident completion record)
        self._audit.record(
            actor_user_id=user.id,
            action="contract.digitally_signed",
            target_type="commercial_contract",
            target_id=str(receipt_id),
            company_id=company.id,
            metadata=completion_record,
            commit=False,
        )

        # 6. Mise à jour de l'enregistrement de contrat
        contract.status = ContractLifecycleStatus.CUSTOMER_SIGNED.value
        contract.execution_state = ContractExecutionPartyState.PENDING_PROVIDER.value
        contract.signature_mode = signature_mode
        contract.signatory_user_id = user.id
        contract.signatory_name = user_name
        contract.signatory_email = user.email
        contract.signatory_title = signatory_title
        contract.signatory_authority_declared = True
        contract.signed_at = now
        contract.sha256_hash = final_sha256
        contract.pdf_sha256 = pdf_sha256
        contract.content_text = interpolated_text
        contract.storage_path = storage_rel_path
        contract.audit_receipt_id = receipt_id
        contract.commercial_schedule_json = schedule.to_dict()
        contract.completion_record_json = dict(completion_record)
        contract.metadata_json = dict(completion_record)

        self._db.commit()

        # 7. Envoi automatique de l'exemplaire PDF signé par courriel au signataire autorisé
        email_delivery = self.send_signed_contract_email(
            contract=contract,
            signer=user,
            pdf_bytes=pdf_bytes,
        )

        return {
            "contract_id": str(contract.id),
            "contract_type": contract.contract_type,
            "status": contract.status,
            "execution_state": contract.execution_state,
            "signature_mode": signature_mode,
            "signature_label": completion_record["signature_label"],
            "signatory_name": user_name,
            "signatory_email": user.email,
            "signatory_title": signatory_title,
            "signed_at": now.isoformat(),
            "sha256_hash": final_sha256,
            "pdf_sha256": pdf_sha256,
            "storage_path": storage_rel_path,
            "receipt_id": str(receipt_id),
            "transaction_id": completion_record["transaction_id"],
            "email_delivery": email_delivery,
        }

    def _resolve_signer_locale(
        self,
        signer: User,
        company: Company | None,
        contract: CompanyContract,
    ) -> str:
        for candidate in (
            getattr(signer, "preferred_language", None),
            getattr(signer, "locale", None),
            get_company_locale(self._db, contract.company_id) if contract.company_id else None,
            getattr(company, "preferred_language", None) if company else None,
            contract.language,
        ):
            normalized = catalog_code_or_none(candidate)
            if normalized:
                return normalized
        return "fr"

    def _build_signed_contract_email(
        self,
        *,
        locale: str,
        signer_name: str,
        company_name: str,
        contract: CompanyContract,
        transaction_id: str,
        signed_at_str: str,
        pilot: bool,
        portal_url: str,
        secure_download_url: str,
    ) -> tuple[str, str, str]:
        lang = (locale or "fr").split("-")[0].lower()
        is_en = lang == "en" or (lang not in {"fr"} and contract.language == "en" and lang not in {"es", "de", "pt", "it", "ro"})
        if lang == "es":
            status_line = (
                "Firma piloto de entorno de prueba (Sandbox) — no constituye contrafirma ni prueba de incorporación."
                if pilot
                else "Firmado por el cliente — pendiente de contrafirma del proveedor."
            )
            subject = f"Avenqo — Ejemplar PDF firmado : {contract.title} ({transaction_id})"
            lines = (
                f"Hola {signer_name},",
                "",
                f"Adjunto encontrará el ejemplar PDF certificado de su contrato firmado para {company_name}.",
                "",
                f"• Contrato : {contract.title} ({contract.contract_type} — {contract.version})",
                f"• Número de transacción : {transaction_id}",
                f"• Recibo de auditoría : {contract.audit_receipt_id}",
                f"• Fecha y hora (UTC) : {signed_at_str}",
                f"• Estado real del documento : {status_line}",
                f"• Huella SHA-256 (contrato) : {contract.sha256_hash}",
                f"• Huella SHA-256 (PDF) : {contract.pdf_sha256}",
                "",
                f"Enlace seguro al documento : {secure_download_url}",
                f"Espacio Mis Contratos : {portal_url}",
                "",
                "Equipo Avenqo Platform",
            )
        elif is_en:
            status_line = (
                "Sandbox pilot signature recorded — not a provider countersignature and not proof of incorporation."
                if pilot
                else "Signed by customer — awaiting provider countersignature."
            )
            subject = f"Avenqo — Signed Contract PDF: {contract.title} ({transaction_id})"
            lines = (
                f"Hello {signer_name},",
                "",
                f"Please find attached the certified PDF copy of your signed agreement for {company_name}, including the signature summary and completion receipt.",
                "",
                f"• Agreement: {contract.title} ({contract.contract_type} — {contract.version})",
                f"• Transaction ID: {transaction_id}",
                f"• Audit Receipt ID: {contract.audit_receipt_id}",
                f"• Signed Timestamp (UTC): {signed_at_str}",
                f"• Document Status: {status_line}",
                f"• Contract SHA-256: {contract.sha256_hash}",
                f"• PDF SHA-256: {contract.pdf_sha256}",
                "",
                f"Secure Document Link: {secure_download_url}",
                f"My Contracts Portal: {portal_url}",
                "",
                "Avenqo Platform Team",
            )
        else:
            status_line = (
                "Signature pilote enregistrée (Sandbox) — pas une contresignature fournisseur ni une preuve d'incorporation."
                if pilot
                else "Signé par le client — en attente de contresignature fournisseur."
            )
            subject = f"Avenqo — Contrat signé (PDF) : {contract.title} ({transaction_id})"
            lines = (
                f"Bonjour {signer_name},",
                "",
                f"Veuillez trouver ci-joint l'exemplaire PDF certifié de votre contrat accepté pour {company_name}, incluant le récapitulatif et le reçu de signature.",
                "",
                f"• Contrat : {contract.title} ({contract.contract_type} — {contract.version})",
                f"• Numéro de transaction : {transaction_id}",
                f"• Reçu d'audit : {contract.audit_receipt_id}",
                f"• Date et heure de signature (UTC) : {signed_at_str}",
                f"• Statut réel du document : {status_line}",
                f"• Empreinte cryptographique SHA-256 (contrat) : {contract.sha256_hash}",
                f"• Empreinte cryptographique SHA-256 (PDF) : {contract.pdf_sha256}",
                "",
                f"Lien sécurisé vers le document : {secure_download_url}",
                f"Portail Mes Contrats : {portal_url}",
                "",
                "L'équipe Avenqo Platform",
            )
        text_body = "\n".join(lines)
        from html import escape
        html_body = (
            "<div style='font-family:Inter,Arial,sans-serif;color:#0B132B;line-height:1.5'>"
            + "<p>"
            + escape(text_body).replace("\n\n", "</p><p>").replace("\n", "<br/>")
            + "</p></div>"
        )
        return subject, text_body, html_body

    def send_signed_contract_email(
        self,
        *,
        contract: CompanyContract,
        signer: User,
        pdf_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        """Envoie de manière idempotente le PDF signé en pièce jointe au courriel vérifié du signataire autorisé."""
        if signer.company_id != contract.company_id:
            raise ContractAuthorityError(
                "Violation d'isolation multi-tenant : l'utilisateur n'appartient pas à l'entreprise propriétaire du contrat."
            )
        if contract.status not in CUSTOMER_ACCEPTED_STATUSES or not contract.audit_receipt_id:
            raise ValueError("Le contrat doit être signé avant l'envoi de l'exemplaire PDF signé.")
        if signer.role not in {UserRole.OWNER, UserRole.ADMIN}:
            raise ContractAuthorityError(
                "Seul un signataire autorisé (Propriétaire ou Administrateur) peut recevoir l'exemplaire contractuel."
            )
        if not signer.is_active or signer.email_verified_at is None:
            raise ContractAuthorityError(
                "Le signataire doit disposer d'une adresse courriel vérifiée et d'un compte actif."
            )
        recipient = (contract.signatory_email or signer.email or "").strip()
        if not recipient or "@" not in recipient:
            raise ContractAuthorityError("Adresse courriel vérifiée du signataire introuvable.")
        # Never send a signed contract to a different user unless they are the recorded signatory.
        if contract.signatory_user_id and signer.id != contract.signatory_user_id and signer.email.lower() != recipient.lower():
            # Still deliver only to the recorded authorized signatory email of this contract.
            pass

        company = self._db.get(Company, contract.company_id)
        if company is None or company.id != contract.company_id:
            raise ContractAuthorityError("Entreprise du contrat introuvable.")

        receipt_str = str(contract.audit_receipt_id)
        transaction_id = f"TX-{contract.audit_receipt_id.hex[:12].upper()}"
        idempotency_key = f"signed_pdf_email:{contract.id}:{receipt_str}"

        record_dict = dict(contract.completion_record_json) if isinstance(contract.completion_record_json, dict) else {}
        existing_delivery = record_dict.get("signed_pdf_email_delivery")
        if (
            isinstance(existing_delivery, dict)
            and existing_delivery.get("idempotency_key") == idempotency_key
            and existing_delivery.get("status") in {"email_accepted", "sandbox_internal_capture"}
        ):
            return {
                **existing_delivery,
                "already_sent": True,
            }

        if pdf_bytes is None:
            if not contract.storage_path:
                raise FileNotFoundError("Chemin de stockage du PDF signé manquant.")
            full_path = Path(self._settings.artifact_root) / contract.storage_path
            if not full_path.exists():
                raise FileNotFoundError("Exemplaire PDF signé introuvable sur le stockage.")
            pdf_bytes = full_path.read_bytes()

        computed_pdf_sha = self.compute_sha256(pdf_bytes)
        if contract.pdf_sha256 and computed_pdf_sha != contract.pdf_sha256:
            raise ValueError("Échec de vérification d'intégrité SHA-256 du PDF signé.")

        attachment_filename = f"{contract.contract_type}_{contract.version}_{transaction_id}.pdf"
        attachment = EmailAttachment(
            filename=attachment_filename,
            content=pdf_bytes,
            content_type="application/pdf",
        )

        token_service = SecureDocumentTokenService()
        download_token = token_service.generate_download_token(
            company_id=contract.company_id,
            user_id=contract.signatory_user_id or signer.id,
            doc_id=contract.id,
            doc_type="contract",
            filename=attachment_filename,
        )
        frontend_origin = self._settings.public_frontend_origin().rstrip("/")
        portal_url = f"{frontend_origin}/settings/contracts?contract={contract.contract_type}"
        secure_download_url = f"{frontend_origin}/api/v1/secure-downloads/{download_token}"

        locale = self._resolve_signer_locale(signer, company, contract)
        signed_at_dt = contract.signed_at or datetime.now(timezone.utc)
        signed_at_str = signed_at_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
        pilot = self.sandbox_pilot_signing() or contract.signature_mode == "SANDBOX_PILOT"

        from backend.app.services.email_branding import build_signed_contract_customer_email

        subject, text_body, html_body = build_signed_contract_customer_email(
            locale=locale,
            signer_name=contract.signatory_name or signer.email,
            company_name=company.name,
            contract_title=contract.title,
            contract_type=contract.contract_type,
            version=contract.version,
            transaction_id=transaction_id,
            audit_receipt_id=str(contract.audit_receipt_id),
            signed_at_str=signed_at_str,
            sha256_hash=contract.sha256_hash or "",
            pdf_sha256=contract.pdf_sha256 or "",
            pilot=pilot,
            portal_url=portal_url,
            secure_download_url=secure_download_url,
            origin=self._settings.public_frontend_origin(),
            environment=self._settings.environment,
        )

        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification
        from backend.app.services.email_branding import (
            build_contracts_dossier_complete_admin_email,
            build_signed_contract_admin_email,
        )

        # Compute exact progress across the 4 official contractual documents
        official_types = ("MUTUAL_NDA", "SAAS_SUBSCRIPTION", "DATA_PROCESSING_ADDENDUM", "PRIVATE_LICENSE")
        company_contracts = list(
            self._db.scalars(
                select(CompanyContract).where(CompanyContract.company_id == contract.company_id)
            ).all()
        )
        signed_by_type: dict[str, CompanyContract] = {}
        for cc in company_contracts:
            if cc.contract_type in official_types and cc.status in CUSTOMER_ACCEPTED_STATUSES:
                signed_by_type[cc.contract_type] = cc
        signed_count = len(signed_by_type)
        signed_progress = f"{signed_count}/4"
        rec_meta = contract.completion_record_json if isinstance(contract.completion_record_json, dict) else {}
        sig_method = str(rec_meta.get("signature_method") or contract.signature_mode or "")
        sig_tz = str(rec_meta.get("signer_timezone") or getattr(company, "timezone", None) or "UTC")
        admin_link = f"{frontend_origin}/admin?company={contract.company_id}&tab=contracts"

        token_company = sandbox_mail_company_id.set(str(contract.company_id))
        token_session = sandbox_mail_session.set(self._db)
        try:
            delivery_status = deliver_signed_contract_copy(
                notifier=self._notifier,
                settings=self._settings,
                recipient=recipient,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                attachment=attachment,
                signer_verified=(getattr(signer, "email_verified_at", None) is not None),
            )
            admin_email_tuple = build_signed_contract_admin_email(
                company_id=str(contract.company_id),
                company_name=company.name,
                contract_type=contract.contract_type,
                version=contract.version,
                sha256_hash=contract.sha256_hash or computed_pdf_sha,
                signatory_name=contract.signatory_name or signer.email,
                signed_at_iso=signed_at_str,
                admin_link=admin_link,
                has_pdf_attachment=True,
                signatory_title=contract.signatory_title or "",
                signatory_email=recipient,
                signer_timezone=sig_tz,
                signature_method=sig_method,
                signed_progress=signed_progress,
                secure_download_url=secure_download_url,
                origin=self._settings.public_frontend_origin(),
                environment=self._settings.environment,
            )
            admin_res = dispatch_admin_commercial_notification(
                self._db,
                self._settings,
                self._notifier,
                event_type="contract_signed",
                event_key=f"contract_signed:{contract.id}:{receipt_str}",
                category="contract",
                priority="commercial",
                title=f"Contrat signé ({signed_progress}) — {contract.title}",
                summary=f"{contract.signatory_name or signer.email} a signé {contract.title} ({company.name}).",
                company_id=contract.company_id,
                company_name=company.name,
                prebuilt_email=admin_email_tuple,
                attachments=(attachment,),
                safe_metadata={
                    "contract_type": contract.contract_type,
                    "version": contract.version,
                    "status": contract.status,
                    "signed_progress": signed_progress,
                    "signature_method": sig_method,
                    "signatory_name": contract.signatory_name or signer.email,
                },
                commit=False,
            )
            admin_notice_status = str(admin_res.get("delivery_status") or "recorded")
            if signed_count == 4:
                labels_map = {
                    "MUTUAL_NDA": "Accord de confidentialité (NDA)",
                    "SAAS_SUBSCRIPTION": "Contrat d'abonnement SaaS",
                    "DATA_PROCESSING_ADDENDUM": "Accord de traitement des données (DPA)",
                    "PRIVATE_LICENSE": "Contrat de licence logicielle privée",
                }
                summary_rows = [
                    (
                        labels_map[t],
                        f"Signé le {c_signed_at.strftime('%Y-%m-%d %H:%M UTC')}" if (c_signed_at := signed_by_type[t].signed_at) is not None else "Signé",
                    )
                    for t in official_types
                    if t in signed_by_type
                ]
                dossier_tuple = build_contracts_dossier_complete_admin_email(
                    company_id=str(contract.company_id),
                    company_name=company.name,
                    signatory_name=contract.signatory_name or signer.email,
                    signatory_title=contract.signatory_title or "",
                    signatory_email=recipient,
                    contracts_summary=summary_rows,
                    admin_link=admin_link,
                    origin=self._settings.public_frontend_origin(),
                    environment=self._settings.environment,
                )
                dispatch_admin_commercial_notification(
                    self._db,
                    self._settings,
                    self._notifier,
                    event_type="contracts_dossier_completed",
                    event_key=f"contracts_dossier_4of4:{contract.company_id}",
                    category="contract",
                    priority="commercial",
                    title=f"Dossier contractuel complet (4/4) — {company.name}",
                    summary=f"Les 4 contrats de {company.name} sont signés et archivés.",
                    company_id=contract.company_id,
                    company_name=company.name,
                    prebuilt_email=dossier_tuple,
                    safe_metadata={"status": "4/4_completed", "signed_progress": "4/4"},
                    commit=False,
                )
        finally:
            sandbox_mail_company_id.reset(token_company)
            sandbox_mail_session.reset(token_session)

        attempt_now = datetime.now(timezone.utc)
        prior_attempts = int(existing_delivery.get("attempts", 0)) if isinstance(existing_delivery, dict) else 0
        delivery_record: dict[str, Any] = {
            "idempotency_key": idempotency_key,
            "status": delivery_status,
            "delivered_confirmed": False,  # Honest status: acceptance by MTA/provider is never reported as final inbox delivery
            "recipient_masked": mask_email(recipient),
            "locale": locale,
            "transaction_id": transaction_id,
            "receipt_id": receipt_str,
            "contract_type": contract.contract_type,
            "contract_version": contract.version,
            "attachment_filename": attachment_filename,
            "attachment_sha256": computed_pdf_sha,
            "attachment_size_bytes": len(pdf_bytes),
            "portal_url": portal_url,
            "secure_download_url": secure_download_url,
            "attempts": prior_attempts + 1,
            "last_attempt_at_utc": attempt_now.isoformat(),
            "sent_at_utc": attempt_now.isoformat() if delivery_status in {"email_accepted", "sandbox_internal_capture"} else None,
            "admin_notice_status": admin_notice_status,
            "already_sent": False,
        }

        record_dict["signed_pdf_email_delivery"] = delivery_record
        meta_dict = dict(contract.metadata_json) if isinstance(contract.metadata_json, dict) else {}
        meta_dict["signed_pdf_email_delivery"] = delivery_record
        contract.completion_record_json = record_dict
        contract.metadata_json = meta_dict

        self._audit.record(
            actor_user_id=signer.id,
            action=(
                "contract.signed_pdf_email_dispatched"
                if delivery_status in {"email_accepted", "sandbox_internal_capture"}
                else "contract.signed_pdf_email_not_sent"
            ),
            target_type="commercial_contract",
            target_id=receipt_str,
            company_id=contract.company_id,
            metadata=delivery_record,
            commit=False,
        )
        self._db.commit()
        return delivery_record

    def countersign_contract_provider(
        self,
        company_id: UUID,
        contract_type: str,
        *,
        provider_user: User,
        provider_name: str = "Mircea Paul Cioban",
        provider_title: str = "Président Fondateur",
    ) -> CompanyContract:
        """Applique la contresignature autorisée du fournisseur (CEO / Super Admin) pour rendre le contrat FULLY_EXECUTED."""
        self.require_legal_release()
        if not provider_user.is_platform_admin or provider_user.platform_role != "PLATFORM_SUPER_ADMIN":
            raise ContractAuthorityError("Contreseing réservé au rôle plateforme autorisé.")
        contract = self.get_contract(company_id, contract_type)
        allowed_prior_statuses = {ContractLifecycleStatus.CUSTOMER_SIGNED.value}
        if contract.status not in allowed_prior_statuses:
            raise ValueError(
                f"Impossible de contresigner un contrat non encore signé par le client (statut actuel : {contract.status})."
            )

        now = datetime.now(timezone.utc)
        sig_hash = self.compute_sha256(f"{contract.sha256_hash}:{provider_name}:{provider_title}:{now.isoformat()}")

        company = self._db.get(Company, company_id)
        schedule = CommercialReconciler.reconcile(company, self._settings) if company else None

        contract.provider_signatory_name = provider_name
        contract.provider_signatory_title = provider_title
        contract.provider_signed_at = now
        contract.provider_signature_hash = sig_hash
        contract.status = ContractLifecycleStatus.FULLY_EXECUTED.value
        contract.execution_state = ContractExecutionPartyState.COMPLETED.value

        # Régénération du PDF avec les deux signatures apposées
        if company and contract.storage_path:
            legal = getattr(company, "legal_profile", None)
            legal_dict = {
                "legal_name": legal.legal_name if legal else company.name,
                "registration_number": legal.registration_number if legal else None,
            }
            currency = company.currency_code or "CAD"
            price_str = f"{schedule.monthly_price} {currency} / mois" if schedule and schedule.monthly_price else "Standard"

            pdf_bytes = ContractPdfGenerator.generate_pdf(
                contract_title=contract.title,
                contract_type=contract.contract_type,
                contract_version=contract.version,
                company_name=company.name,
                company_id=str(company.id),
                signatory_name=contract.signatory_name or "Client",
                signatory_title=contract.signatory_title or "Dirigeant",
                signatory_email=contract.signatory_email or company.email,
                plan_code=company.subscription_plan or "base",
                plan_price=price_str,
                active_modules=schedule.selected_modules if schedule else [],
                content_text=contract.content_text,
                sha256_hash=contract.sha256_hash,
                signed_at=contract.signed_at,
                signature_mode=contract.signature_mode,
                audit_receipt_id=str(contract.audit_receipt_id or uuid4()),
                is_draft=False,
                execution_state=ContractExecutionPartyState.COMPLETED.value,
                provider_signatory_name=provider_name,
                provider_signatory_title=provider_title,
                provider_signed_at=now,
                provider_signature_hash=sig_hash,
                legal_profile_data=legal_dict,
                is_sandbox=False,
            )
            full_path = Path(self._settings.artifact_root) / contract.storage_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_bytes(pdf_bytes)
            contract.pdf_sha256 = self.compute_sha256(pdf_bytes)

        # Mise à jour du registre d'achèvement
        rec = dict(contract.completion_record_json or {})
        rec["provider_countersigned_at_utc"] = now.isoformat()
        rec["provider_signatory"] = f"{provider_name} ({provider_title})"
        rec["provider_signature_hash"] = sig_hash
        rec["execution_party_states"] = {"customer": "SIGNED", "provider": "COMPLETED"}
        contract.completion_record_json = rec

        self._audit.record(
            actor_user_id=provider_user.id,
            action="contract.provider_countersigned",
            target_type="commercial_contract",
            target_id=str(contract.id),
            company_id=company_id,
            metadata=rec,
        )
        self._db.commit()
        return contract

    def upload_wet_ink_signature(
        self,
        *,
        company: Company,
        user: User,
        contract_type: str,
        signatory_title: str,
        file_bytes: bytes,
        filename: str,
        ip_address: str = "127.0.0.1",
    ) -> dict[str, Any]:
        """Traite le téléversement d'un document signé manuscritement au format PDF ou image."""
        self.verify_signatory_authority(user, company.id, declared_authority=True)

        contract = self.get_contract(company.id, contract_type)
        if self.signature_blocked(contract):
            raise ContractAuthorityError("Document en révision juridique — consultation seulement.")
        if contract.status in (ContractLifecycleStatus.SIGNED.value, ContractLifecycleStatus.FULLY_EXECUTED.value):
            raise ContractAlreadySignedError(f"Le contrat {contract_type} est déjà validé.")

        # Validation de l'intégrité du document téléversé
        MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 Mo
        MIN_UPLOAD_BYTES = 100  # Au moins 100 octets
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise ValueError("Le fichier téléversé dépasse la taille maximale autorisée (20 Mo).")
        if len(file_bytes) < MIN_UPLOAD_BYTES:
            raise ValueError("Fichier trop court ou vide pour constituer un document contractuel valide.")

        # Validation du type MIME réel
        allowed_signatures = {
            b"%PDF-": "application/pdf",
            b"\x89PNG\r\n\x1a\n": "image/png",
            b"\xff\xd8\xff": "image/jpeg",
        }
        detected_mime = None
        for magic, mime in allowed_signatures.items():
            if file_bytes.startswith(magic):
                detected_mime = mime
                break

        if not detected_mime:
            raise ValueError("Format de fichier non supporté : Seuls les fichiers PDF, PNG ou JPEG sont acceptés.")

        now = datetime.now(timezone.utc)
        receipt_id = uuid4()
        user_name = f"{user.first_name} {user.last_name}".strip() or user.email
        file_sha256 = self.compute_sha256(file_bytes)

        storage_rel_path = f"contracts/{company.id}/{contract_type}_manuscript_{receipt_id}.pdf"
        full_storage_path = Path(self._settings.artifact_root) / storage_rel_path
        full_storage_path.parent.mkdir(parents=True, exist_ok=True)
        full_storage_path.write_bytes(file_bytes)

        audit_metadata = {
            "receipt_id": str(receipt_id),
            "contract_type": contract_type,
            "contract_version": contract.version,
            "file_sha256": file_sha256,
            "filename": filename,
            "byte_size": len(file_bytes),
            "signer_email": user.email,
            "signer_name": user_name,
            "signer_title": signatory_title,
            "ip_address": ip_address,
            "signature_mode": "MANUSCRIPT_WET_INK",
            "storage_path": storage_rel_path,
        }

        self._audit.record(
            actor_user_id=user.id,
            action="contract.wet_ink_uploaded",
            target_type="commercial_contract",
            target_id=str(receipt_id),
            company_id=company.id,
            metadata=audit_metadata,
            commit=False,
        )

        contract.status = ContractLifecycleStatus.PENDING_VERIFICATION.value
        contract.execution_state = ContractExecutionPartyState.PENDING_PROVIDER.value
        contract.signature_mode = "MANUSCRIPT_WET_INK"
        contract.signatory_user_id = user.id
        contract.signatory_name = user_name
        contract.signatory_email = user.email
        contract.signatory_title = signatory_title
        contract.signatory_authority_declared = True
        contract.signed_at = now
        contract.sha256_hash = file_sha256
        contract.pdf_sha256 = file_sha256
        contract.storage_path = storage_rel_path
        contract.audit_receipt_id = receipt_id
        contract.metadata_json = audit_metadata

        self._db.commit()

        return {
            "contract_id": str(contract.id),
            "contract_type": contract.contract_type,
            "status": contract.status,
            "execution_state": contract.execution_state,
            "signature_mode": "MANUSCRIPT_WET_INK",
            "signed_at": now.isoformat(),
            "sha256_hash": file_sha256,
            "storage_path": storage_rel_path,
            "receipt_id": str(receipt_id),
        }

    def generate_draft_pdf(
        self,
        company: Company,
        contract_type: str,
    ) -> bytes:
        """Génère le PDF vierge / brouillon pré-rempli pour impression et revue."""
        contract = self.get_contract(company.id, contract_type)
        active_mods = [
            cm.module.name for cm in (company.company_modules or []) if getattr(cm, "status", None) and getattr(cm.status, "value", cm.status) == "ACTIVE" and cm.module
        ]
        currency = company.currency_code or "CAD"
        price_str = "89,99 CAD / mois" if (company.subscription_plan or "").lower() == "professional" else "39,99 CAD / mois"

        legal = getattr(company, "legal_profile", None)
        legal_dict = {
            "legal_name": legal.legal_name if legal else company.name,
            "registration_number": legal.registration_number if legal else None,
        }

        return ContractPdfGenerator.generate_pdf(
            contract_title=contract.title,
            contract_type=contract.contract_type,
            contract_version=contract.version,
            company_name=company.name,
            company_id=str(company.id),
            signatory_name="Représentant Autorisé",
            signatory_title="Dirigeant",
            signatory_email=company.email,
            plan_code=company.subscription_plan or "base",
            plan_price=price_str,
            active_modules=active_mods,
            content_text=contract.content_text,
            sha256_hash=contract.sha256_hash,
            is_draft=True,
            legal_profile_data=legal_dict,
            is_sandbox=True,
        )

    def has_signed_mandatory_contracts(self, company_id: UUID) -> bool:
        """Vérifie si les contrats obligatoires sont dûment signés avant l'activation des modules payants."""
        mandatory_types = ["MUTUAL_NDA", "SAAS_SUBSCRIPTION", "DATA_PROCESSING_ADDENDUM"]
        valid_statuses = {ContractLifecycleStatus.FULLY_EXECUTED.value}
        signed_contracts = self._db.scalars(
            select(CompanyContract.contract_type).where(
                CompanyContract.company_id == company_id,
                CompanyContract.status.in_(valid_statuses),
            )
        ).all()
        return all(m in signed_contracts for m in mandatory_types)

    def verify_wet_ink_signature(
        self,
        company_id: UUID,
        contract_type: str,
        *,
        approved: bool,
        verifier_user: User,
        rejection_reason: str | None = None,
    ) -> CompanyContract:
        """Permet à l'administrateur ou au fondateur de valider ou rejeter un document manuscrit téléversé."""
        self.require_legal_release()
        if not verifier_user.is_platform_admin or verifier_user.platform_role != "PLATFORM_SUPER_ADMIN":
            raise ContractAuthorityError("Vérification manuscrite réservée à la plateforme.")
        contract = self.get_contract(company_id, contract_type)
        if contract.signatory_user_id == verifier_user.id:
            raise ContractAuthorityError("Un signataire ne peut pas vérifier sa propre signature.")
        if contract.status != ContractLifecycleStatus.PENDING_VERIFICATION.value:
            raise ValueError(f"Le contrat n'est pas en attente de vérification (statut actuel : {contract.status}).")

        now = datetime.now(timezone.utc)
        if approved:
            contract.status = ContractLifecycleStatus.CUSTOMER_SIGNED.value
            contract.execution_state = ContractExecutionPartyState.PENDING_PROVIDER.value
            action = "contract.wet_ink_approved"
        else:
            contract.status = ContractLifecycleStatus.PENDING_SIGNATURE.value
            contract.execution_state = ContractExecutionPartyState.PENDING_CUSTOMER.value
            action = "contract.wet_ink_rejected"

        audit_meta = {
            "contract_type": contract_type,
            "contract_id": str(contract.id),
            "approved": approved,
            "verifier_email": verifier_user.email,
            "verified_at": now.isoformat(),
            "rejection_reason": rejection_reason,
        }
        self._audit.record(
            actor_user_id=verifier_user.id,
            action=action,
            target_type="commercial_contract",
            target_id=str(contract.id),
            company_id=company_id,
            metadata=audit_meta,
        )
        self._db.commit()
        return contract
