"""Versioned CRA & Revenu Québec statutory tax rules (2024–2026) and Fernet secret cipher.

Official regulatory references:
- Canada Revenue Agency (CRA): T4127 Payroll Deductions Formulas, T4001 Employers' Guide,
  T4012 T2 Corporation Income Tax Guide, RC4022 GST/HST, T4065 T2125, T4068 T5013, RC4445 T5018.
- Revenu Québec (RQ): TP-1015.F / Guide de l'employeur, IN-203 TPS/TVH et TVQ, CO-17, TP-80,
  RL-1, RL-2, RL-3, RL-15, RL-31, RLZ-1.S.

All outputs are deterministic preparatory calculations. AVENQO does NOT certify
external electronic filing or act as EFILE/ImpôtNet transmitter.
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from backend.app.config.settings import get_settings
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher

D = Decimal
TWOPLACES = D("0.01")


def q2(value: Decimal | float | int | str) -> Decimal:
    return D(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CanadaYearTaxRules:
    fiscal_year: int
    rule_version: str
    cpp_ympe: Decimal
    cpp2_yampe: Decimal
    cpp_basic_exemption: Decimal
    cpp_rate_emp: Decimal
    cpp_rate_er: Decimal
    cpp2_rate: Decimal
    qpp_ympe: Decimal
    qpp2_yampe: Decimal
    qpp_basic_exemption: Decimal
    qpp_rate_emp: Decimal
    qpp_rate_er: Decimal
    qpp2_rate: Decimal
    ei_max_insurable: Decimal
    ei_fed_emp_rate: Decimal
    ei_fed_er_multiplier: Decimal
    ei_qc_emp_rate: Decimal
    ei_qc_er_multiplier: Decimal
    qpip_max_insurable: Decimal
    qpip_emp_rate: Decimal
    qpip_er_rate: Decimal
    fss_sme_rate: Decimal
    fss_standard_rate: Decimal
    gst_rate: Decimal
    qst_rate: Decimal
    ns_hst_rate: Decimal
    t5_eligible_grossup: Decimal
    t5_eligible_fed_credit_rate: Decimal
    t5_eligible_qc_credit_rate: Decimal
    t5_noneligible_grossup: Decimal
    t5_noneligible_fed_credit_rate: Decimal
    t5_noneligible_qc_credit_rate: Decimal
    t2_fed_sbd_rate: Decimal
    t2_fed_general_rate: Decimal
    co17_sbd_rate: Decimal
    co17_general_rate: Decimal
    official_sources: tuple[dict[str, str], ...]


RULES_BY_YEAR: dict[int, CanadaYearTaxRules] = {
    2024: CanadaYearTaxRules(
        fiscal_year=2024,
        rule_version="CA-QC-2024.1",
        cpp_ympe=D("68500.00"),
        cpp2_yampe=D("73200.00"),
        cpp_basic_exemption=D("3500.00"),
        cpp_rate_emp=D("0.0595"),
        cpp_rate_er=D("0.0595"),
        cpp2_rate=D("0.0400"),
        qpp_ympe=D("68500.00"),
        qpp2_yampe=D("73200.00"),
        qpp_basic_exemption=D("3500.00"),
        qpp_rate_emp=D("0.0640"),
        qpp_rate_er=D("0.0640"),
        qpp2_rate=D("0.0400"),
        ei_max_insurable=D("63200.00"),
        ei_fed_emp_rate=D("0.0166"),
        ei_fed_er_multiplier=D("1.40"),
        ei_qc_emp_rate=D("0.0132"),
        ei_qc_er_multiplier=D("1.40"),
        qpip_max_insurable=D("94000.00"),
        qpip_emp_rate=D("0.00494"),
        qpip_er_rate=D("0.00692"),
        fss_sme_rate=D("0.0165"),
        fss_standard_rate=D("0.0426"),
        gst_rate=D("0.0500"),
        qst_rate=D("0.09975"),
        ns_hst_rate=D("0.1500"),
        t5_eligible_grossup=D("0.38"),
        t5_eligible_fed_credit_rate=D("0.150198"),
        t5_eligible_qc_credit_rate=D("0.1170"),
        t5_noneligible_grossup=D("0.15"),
        t5_noneligible_fed_credit_rate=D("0.090301"),
        t5_noneligible_qc_credit_rate=D("0.0342"),
        t2_fed_sbd_rate=D("0.0900"),
        t2_fed_general_rate=D("0.1500"),
        co17_sbd_rate=D("0.0320"),
        co17_general_rate=D("0.1150"),
        official_sources=(
            {"authority": "CRA", "code": "T4127-2024", "url": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/payroll/payroll-deductions-contributions.html"},
            {"authority": "RQ", "code": "TP-1015-2024", "url": "https://www.revenuquebec.ca/fr/entreprises/retenues-et-cotisations/"},
        ),
    ),
    2025: CanadaYearTaxRules(
        fiscal_year=2025,
        rule_version="CA-QC-2025.1",
        cpp_ympe=D("71300.00"),
        cpp2_yampe=D("81200.00"),
        cpp_basic_exemption=D("3500.00"),
        cpp_rate_emp=D("0.0595"),
        cpp_rate_er=D("0.0595"),
        cpp2_rate=D("0.0400"),
        qpp_ympe=D("71300.00"),
        qpp2_yampe=D("81200.00"),
        qpp_basic_exemption=D("3500.00"),
        qpp_rate_emp=D("0.0640"),
        qpp_rate_er=D("0.0640"),
        qpp2_rate=D("0.0400"),
        ei_max_insurable=D("65700.00"),
        ei_fed_emp_rate=D("0.0164"),
        ei_fed_er_multiplier=D("1.40"),
        ei_qc_emp_rate=D("0.0131"),
        ei_qc_er_multiplier=D("1.40"),
        qpip_max_insurable=D("98000.00"),
        qpip_emp_rate=D("0.00494"),
        qpip_er_rate=D("0.00692"),
        fss_sme_rate=D("0.0165"),
        fss_standard_rate=D("0.0426"),
        gst_rate=D("0.0500"),
        qst_rate=D("0.09975"),
        ns_hst_rate=D("0.1400"),  # Nova Scotia reduced HST 15% -> 14% effective 2025-04-01
        t5_eligible_grossup=D("0.38"),
        t5_eligible_fed_credit_rate=D("0.150198"),
        t5_eligible_qc_credit_rate=D("0.1170"),
        t5_noneligible_grossup=D("0.15"),
        t5_noneligible_fed_credit_rate=D("0.090301"),
        t5_noneligible_qc_credit_rate=D("0.0342"),
        t2_fed_sbd_rate=D("0.0900"),
        t2_fed_general_rate=D("0.1500"),
        co17_sbd_rate=D("0.0320"),
        co17_general_rate=D("0.1150"),
        official_sources=(
            {"authority": "CRA", "code": "T4127-2025", "url": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/payroll/payroll-deductions-contributions.html"},
            {"authority": "RQ", "code": "TP-1015-2025", "url": "https://www.revenuquebec.ca/fr/entreprises/retenues-et-cotisations/"},
        ),
    ),
    2026: CanadaYearTaxRules(
        fiscal_year=2026,
        rule_version="CA-QC-2026.1",
        cpp_ympe=D("74600.00"),
        cpp2_yampe=D("85000.00"),
        cpp_basic_exemption=D("3500.00"),
        cpp_rate_emp=D("0.0595"),
        cpp_rate_er=D("0.0595"),
        cpp2_rate=D("0.0400"),
        qpp_ympe=D("74600.00"),
        qpp2_yampe=D("85000.00"),
        qpp_basic_exemption=D("3500.00"),
        qpp_rate_emp=D("0.0630"),
        qpp_rate_er=D("0.0630"),
        qpp2_rate=D("0.0400"),
        ei_max_insurable=D("68900.00"),
        ei_fed_emp_rate=D("0.0163"),
        ei_fed_er_multiplier=D("1.40"),
        ei_qc_emp_rate=D("0.0130"),
        ei_qc_er_multiplier=D("1.40"),
        qpip_max_insurable=D("103000.00"),
        qpip_emp_rate=D("0.00430"),
        qpip_er_rate=D("0.00602"),
        fss_sme_rate=D("0.0165"),
        fss_standard_rate=D("0.0426"),
        gst_rate=D("0.0500"),
        qst_rate=D("0.09975"),
        ns_hst_rate=D("0.1400"),
        t5_eligible_grossup=D("0.38"),
        t5_eligible_fed_credit_rate=D("0.150198"),
        t5_eligible_qc_credit_rate=D("0.1170"),
        t5_noneligible_grossup=D("0.15"),
        t5_noneligible_fed_credit_rate=D("0.090301"),
        t5_noneligible_qc_credit_rate=D("0.0342"),
        t2_fed_sbd_rate=D("0.0900"),
        t2_fed_general_rate=D("0.1500"),
        co17_sbd_rate=D("0.0320"),
        co17_general_rate=D("0.1150"),
        official_sources=(
            {"authority": "CRA", "code": "T4127-2026", "url": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/payroll/payroll-deductions-contributions.html"},
            {"authority": "RQ", "code": "TP-1015-2026", "url": "https://www.revenuquebec.ca/fr/entreprises/retenues-et-cotisations/"},
        ),
    ),
}


def get_canada_tax_rules(fiscal_year: int) -> CanadaYearTaxRules:
    if fiscal_year in RULES_BY_YEAR:
        return RULES_BY_YEAR[fiscal_year]
    supported = ", ".join(str(y) for y in sorted(RULES_BY_YEAR))
    raise ValueError(f"Unsupported tax rules year {fiscal_year}; validated years: {supported}")


PROVINCIAL_SALES_TAX_RATES: dict[str, tuple[str, Decimal, Decimal]] = {
    # subdivision_code -> (regime_label, federal_gst_or_hst_rate, provincial_qst_pst_rate)
    "CA-QC": ("TPS + TVQ", D("0.0500"), D("0.09975")),
    "CA-ON": ("HST Ontario (TVH)", D("0.1300"), D("0.00")),
    "CA-NB": ("HST NB (TVH)", D("0.1500"), D("0.00")),
    "CA-NL": ("HST NL (TVH)", D("0.1500"), D("0.00")),
    "CA-PE": ("HST PE (TVH)", D("0.1500"), D("0.00")),
    "CA-NS": ("HST NS (TVH)", D("0.1400"), D("0.00")),  # adjusted per rules.ns_hst_rate
    "CA-BC": ("GST + PST BC", D("0.0500"), D("0.0700")),
    "CA-SK": ("GST + PST SK", D("0.0500"), D("0.0600")),
    "CA-MB": ("GST + RST MB", D("0.0500"), D("0.0700")),
    "CA-AB": ("GST only (5%)", D("0.0500"), D("0.00")),
    "CA-NT": ("GST only (5%)", D("0.0500"), D("0.00")),
    "CA-NU": ("GST only (5%)", D("0.0500"), D("0.00")),
    "CA-YT": ("GST only (5%)", D("0.0500"), D("0.00")),
}

PROVINCIAL_CORP_RATES: dict[str, tuple[Decimal, Decimal]] = {
    # subdivision_code -> (small_business_rate, general_rate)
    "CA-QC": (D("0.0320"), D("0.1150")),
    "CA-ON": (D("0.0320"), D("0.1150")),
    "CA-BC": (D("0.0200"), D("0.1200")),
    "CA-AB": (D("0.0200"), D("0.0800")),
    "CA-MB": (D("0.0000"), D("0.1200")),
    "CA-SK": (D("0.0100"), D("0.1200")),
    "CA-NS": (D("0.0250"), D("0.1400")),
    "CA-NB": (D("0.0250"), D("0.1400")),
    "CA-NL": (D("0.0250"), D("0.1500")),
    "CA-PE": (D("0.0100"), D("0.1600")),
    "CA-NT": (D("0.0200"), D("0.1150")),
    "CA-NU": (D("0.0300"), D("0.1200")),
    "CA-YT": (D("0.0000"), D("0.1200")),
}

GIFI_ACCOUNT_MAPPING: dict[str, tuple[str, str, str]] = {
    # AVENQO COA prefix -> (GIFI code, label_fr, label_en)
    "1000": ("1000", "Encaisse et dépôts", "Cash and deposits"),
    "1100": ("1060", "Comptes clients", "Accounts receivable"),
    "1300": ("1400", "Crédits de taxes à recevoir (CTI/RTI)", "Input tax credits receivable"),
    "2000": ("2620", "Comptes fournisseurs et charges à payer", "Accounts payable and accrued liabilities"),
    "2100": ("2680", "Taxes à payer (TPS/TVH/TVQ)", "Taxes payable (GST/HST/QST)"),
    "3000": ("3500", "Capital-actions", "Share capital"),
    "3100": ("3600", "Bénéfices non répartis", "Retained earnings"),
    "4000": ("8000", "Ventes commerciales de biens et services", "Trade sales of goods and services"),
    "5000": ("8518", "Coût des ventes / Achats", "Cost of sales / Purchases"),
    "6100": ("9060", "Salaires, traitements et avantages sociaux", "Salaries, wages and benefits"),
    "6200": ("8911", "Loyer et occupation", "Rental / Occupancy"),
    "6300": ("8860", "Honoraires professionnels et sous-traitance", "Professional fees and subcontractors"),
    "6400": ("9270", "Autres charges d'exploitation", "Other operating expenses"),
    "6900": ("9999", "Résultat net comptable", "Net income / loss"),
}

FEDERAL_FORMS_META: dict[str, dict[str, str]] = {
    "T4": {"authority": "CRA", "category": "payroll", "title_fr": "T4 — État de la rémunération payée", "title_en": "T4 — Statement of Remuneration Paid", "deadline": "Feb 28 (next year)"},
    "T4_SUMMARY": {"authority": "CRA", "category": "payroll", "title_fr": "T4 Sommaire — Sommaire de la rémunération payée", "title_en": "T4 Summary — Summary of Remuneration Paid", "deadline": "Feb 28 (next year)"},
    "T4A": {"authority": "CRA", "category": "recipients", "title_fr": "T4A — État du revenu de pension, de retraite, de rente ou d'autres sources", "title_en": "T4A — Statement of Pension, Retirement, Annuity, and Other Income", "deadline": "Feb 28 (next year)"},
    "T5": {"authority": "CRA", "category": "investment", "title_fr": "T5 — État des revenus de placements (dividendes et intérêts)", "title_en": "T5 — Statement of Investment Income", "deadline": "Feb 28 (next year)"},
    "T5_SUMMARY": {"authority": "CRA", "category": "investment", "title_fr": "T5 Sommaire — Déclaration des revenus de placements", "title_en": "T5 Summary — Return of Investment Income", "deadline": "Feb 28 (next year)"},
    "T5018": {"authority": "CRA", "category": "construction", "title_fr": "T5018 — État des paiements contractuels (construction)", "title_en": "T5018 — Statement of Contract Payments (Construction)", "deadline": "6 months after reporting period"},
    "T5013": {"authority": "CRA", "category": "partnership", "title_fr": "T5013 — Déclaration de renseignements des sociétés de personnes", "title_en": "T5013 — Statement of Partnership Income", "deadline": "Mar 31 (next year)"},
    "T2": {"authority": "CRA", "category": "corporate", "title_fr": "T2 — Déclaration de revenus des sociétés (et annexes)", "title_en": "T2 — Corporation Income Tax Return", "deadline": "6 months after fiscal year-end"},
    "GIFI": {"authority": "CRA", "category": "corporate", "title_fr": "GIFI / IGRF — Index général des renseignements financiers (S100/S125)", "title_en": "GIFI — General Index of Financial Information (S100/S125)", "deadline": "Filed with T2"},
    "GST_HST": {"authority": "CRA", "category": "indirect_tax", "title_fr": "TPS/TVH — Dossier préparatoire de taxe sur les produits et services", "title_en": "GST/HST — Goods and Services Tax Return Preparation", "deadline": "Monthly / Quarterly / Annual"},
    "T2125": {"authority": "CRA", "category": "self_employed", "title_fr": "T2125 — État des résultats des activités d'une entreprise ou d'une profession libérale", "title_en": "T2125 — Statement of Business or Professional Activities", "deadline": "Jun 15 (payment Apr 30)"},
}

QUEBEC_FORMS_META: dict[str, dict[str, str]] = {
    "RL-1": {"authority": "RQ", "category": "payroll", "title_fr": "Relevé 1 (RL-1) — Revenus d'emploi et revenus divers", "title_en": "RL-1 Slip — Employment and Other Income", "deadline": "Feb 28 (next year)"},
    "RL-2": {"authority": "RQ", "category": "recipients", "title_fr": "Relevé 2 (RL-2) — Revenus de retraite et rentes", "title_en": "RL-2 Slip — Retirement and Annuity Income", "deadline": "Feb 28 (next year)"},
    "RL-3": {"authority": "RQ", "category": "investment", "title_fr": "Relevé 3 (RL-3) — Revenus de placements", "title_en": "RL-3 Slip — Investment Income", "deadline": "Feb 28 (next year)"},
    "RL-15": {"authority": "RQ", "category": "partnership", "title_fr": "Relevé 15 (RL-15) — Montants attribués aux membres d'une société de personnes", "title_en": "RL-15 Slip — Amounts Allocated to Members of a Partnership", "deadline": "Mar 31 (next year)"},
    "RL-31": {"authority": "RQ", "category": "rental", "title_fr": "Relevé 31 (RL-31) — Renseignements sur l'occupation d'un logement", "title_en": "RL-31 Slip — Information About a Leased Dwelling", "deadline": "Feb 28 (next year)"},
    "RLZ-1.S": {"authority": "RQ", "category": "payroll", "title_fr": "RLZ-1.S — Sommaire des retenues et des cotisations de l'employeur", "title_en": "RLZ-1.S — Summary of Source Deductions and Employer Contributions", "deadline": "Feb 28 (next year)"},
    "CO-17": {"authority": "RQ", "category": "corporate", "title_fr": "CO-17 — Déclaration de revenus des sociétés (Québec)", "title_en": "CO-17 — Quebec Corporation Income Tax Return", "deadline": "6 months after fiscal year-end"},
    "GST_QST": {"authority": "RQ", "category": "indirect_tax", "title_fr": "TPS/TVH et TVQ (FPZ-500) — Dossier préparatoire de déclaration", "title_en": "GST/HST & QST (FPZ-500) — Preparatory Return", "deadline": "Monthly / Quarterly / Annual"},
    "TP-80": {"authority": "RQ", "category": "self_employed", "title_fr": "TP-80 — Revenus et dépenses d'entreprise ou de profession", "title_en": "TP-80 — Business or Professional Income and Expenses", "deadline": "Jun 15 (payment Apr 30)"},
}


def get_tax_secret_cipher() -> ConnectorSecretCipher:
    settings = get_settings()
    keys = [k for k in (settings.connector_encryption_keys or []) if isinstance(k, str) and k.strip()]
    if not keys:
        digest = hashlib.sha256(f"avenqo-tax-secret:{settings.auth_jwt_secret}".encode("utf-8")).digest()
        keys = [base64.urlsafe_b64encode(digest).decode("ascii")]
    return ConnectorSecretCipher(keys)


def mask_sensitive_id(raw: str | None) -> str | None:
    """Mask NAS/SIN/BN/NEQ identifiers cleanly while keeping non-PII readability."""
    val = (raw or "").strip()
    if not val:
        return None
    digits = re.sub(r"\D", "", val)
    if len(digits) >= 9:
        tail = digits[-3:]
        return f"***-***-{tail}"
    if len(val) <= 4:
        return "*" * len(val)
    return ("*" * (len(val) - 3)) + val[-3:]
