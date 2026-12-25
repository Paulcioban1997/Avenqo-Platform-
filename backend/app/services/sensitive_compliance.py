"""Phase 8.2: Compliance guardrails for sensitive high-impact domains.

Clearly distinguishes informational AI-assisted analysis from qualified professional
advice and blocks autonomous high-impact actions across legal, medical, financial/tax,
trading, and HR modules.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SensitiveDomainPolicy:
    module_key: str
    advisory_classification: str
    ai_assisted_notice_required: bool
    requires_qualified_human_review: bool
    blocked_autonomous_actions: tuple[str, ...]
    disclaimer_fr: str
    disclaimer_en: str


SENSITIVE_DOMAIN_POLICIES: dict[str, SensitiveDomainPolicy] = {
    "legal": SensitiveDomainPolicy(
        module_key="legal",
        advisory_classification="informational_only",
        ai_assisted_notice_required=True,
        requires_qualified_human_review=True,
        blocked_autonomous_actions=(
            "sign_legal_contract_autonomously",
            "issue_binding_legal_opinion",
            "file_court_or_regulatory_notice",
        ),
        disclaimer_fr="Analyse informative assistée par IA — ne constitue pas un avis juridique. Validation par un juriste ou avocat requise.",
        disclaimer_en="AI-assisted informational analysis — not legal advice. Qualified legal counsel review required.",
    ),
    "medical": SensitiveDomainPolicy(
        module_key="medical",
        advisory_classification="informational_only",
        ai_assisted_notice_required=True,
        requires_qualified_human_review=True,
        blocked_autonomous_actions=(
            "clinical_diagnosis",
            "prescribe_medication",
            "calculate_dosage",
            "dispense_authorization",
        ),
        disclaimer_fr="Soutien administratif et documentaire uniquement — aucun diagnostic, choix de médicament ni posologie.",
        disclaimer_en="Administrative and documentation support only — no diagnosis, medication selection, or dosage.",
    ),
    "accounting": SensitiveDomainPolicy(
        module_key="accounting",
        advisory_classification="informational_only",
        ai_assisted_notice_required=True,
        requires_qualified_human_review=True,
        blocked_autonomous_actions=(
            "file_tax_return_autonomously",
            "auto_post_dataset_as_official_ledger",
            "issue_certified_audit_opinion",
        ),
        disclaimer_fr="Préparation comptable assistée par IA — validation d'un professionnel comptable requise avant déclaration fiscale officielle.",
        disclaimer_en="AI-assisted accounting preparation — qualified accountant review required before official tax filing.",
    ),
    "trading": SensitiveDomainPolicy(
        module_key="trading",
        advisory_classification="informational_only",
        ai_assisted_notice_required=True,
        requires_qualified_human_review=True,
        blocked_autonomous_actions=(
            "execute_live_trade_order",
            "personalized_buy_sell_recommendation",
            "brokerage_custody",
        ),
        disclaimer_fr="Données publiques et analyses informatives uniquement — aucun courtage ni conseil d'achat ou de vente.",
        disclaimer_en="Public data and informational analysis only — no brokerage or buy/sell investment advice.",
    ),
    "hr": SensitiveDomainPolicy(
        module_key="hr",
        advisory_classification="informational_only",
        ai_assisted_notice_required=True,
        requires_qualified_human_review=True,
        blocked_autonomous_actions=(
            "autonomous_hiring_decision",
            "autonomous_termination_decision",
            "autonomous_compensation_change",
        ),
        disclaimer_fr="Aide à l'organisation RH uniquement — aucune décision autonome d'embauche, de sanction ou de licenciement.",
        disclaimer_en="HR organizational assistance only — no autonomous hiring, disciplinary, or termination decisions.",
    ),
}


def get_domain_policy(module_key: str) -> dict[str, Any] | None:
    policy = SENSITIVE_DOMAIN_POLICIES.get((module_key or "").strip().lower())
    return asdict(policy) if policy else None


def is_autonomous_action_blocked(module_key: str, action: str) -> bool:
    policy = SENSITIVE_DOMAIN_POLICIES.get((module_key or "").strip().lower())
    if policy is None:
        return False
    return action in policy.blocked_autonomous_actions


def list_all_policies() -> list[dict[str, Any]]:
    return [asdict(p) for p in SENSITIVE_DOMAIN_POLICIES.values()]
