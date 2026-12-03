"""Human-readable tax labels; never changes stored values or machine exports."""
from __future__ import annotations

import re
from typing import Any


LABELS = {
    "legal_name": ("Dénomination légale", "Legal name"),
    "business_number_masked": ("Numéro d’entreprise fédéral (masqué)", "Federal business number (masked)"),
    "neq_masked": ("Numéro d’entreprise du Québec (masqué)", "Québec enterprise number (masked)"),
    "tax_id_gst_masked": ("Inscription TPS/TVH (masquée)", "GST/HST registration (masked)"),
    "tax_id_qst_masked": ("Inscription TVQ (masquée)", "QST registration (masked)"),
    "gl_revenue": ("Revenus du Grand Livre", "General Ledger revenue"),
    "gl_expenses": ("Dépenses du Grand Livre", "General Ledger expenses"),
    "net_income_before_tax": ("Résultat avant impôts", "Income before tax"),
    "imported_unposted_sales": ("Ventes importées non comptabilisées", "Imported sales not posted to the ledger"),
    "estimated_federal_tax_sbd": ("Estimation de l’impôt fédéral — petite entreprise", "Estimated federal small business tax"),
    "fed_sbd_rate_pct": ("Taux fédéral utilisé (%)", "Federal rate used (%)"),
    "estimated_quebec_tax": ("Estimation de l’impôt du Québec", "Estimated Québec tax"),
    "gross_sales": ("Ventes brutes", "Gross sales"),
    "net_sales": ("Ventes nettes", "Net sales"),
    "tax_collected": ("Taxes perçues", "Tax collected"),
    "tax_paid": ("Taxes payées", "Tax paid"),
    "net_tax": ("Taxe nette", "Net tax"),
    "fiscal_year": ("Année fiscale", "Fiscal year"),
    "currency_code": ("Devise", "Currency"),
    "missing_fields": ("Informations manquantes", "Missing information"),
    "anomalies": ("Anomalies", "Anomalies"),
    "reconciliation": ("Rapprochement", "Reconciliation"),
    "justifications": ("Justifications et provenance", "Evidence and provenance"),
    "source": ("Source", "Source"),
    "amount": ("Montant", "Amount"),
    "total": ("Total", "Total"),
    "slips": ("Feuillets", "Slips"),
    "name": ("Nom", "Name"),
    "field": ("Champ", "Field"),
    "basis": ("Base de calcul", "Calculation basis"),
    "evidence": ("Pièce justificative", "Evidence"),
}


def tax_field_label(path: str, locale: str) -> str:
    index = 0 if locale.lower().startswith("fr") else 1
    def label(part: str) -> str:
        match = re.fullmatch(r"([^\[]+)(.*)", part)
        key, suffix = (match.group(1), match.group(2)) if match else (part, "")
        fallback = re.sub(r"([a-z])([A-Z])", r"\1 \2", key).replace("_", " ")
        return LABELS.get(key, (fallback.capitalize(), fallback.capitalize()))[index] + suffix
    return " / ".join(label(part) for part in path.split("."))


def presentation_rows(detail: dict[str, Any], locale: str) -> list[tuple[str, str]]:
    """Flatten complete document data without exposing storage keys as headings.

    Only typed numbers receive locale formatting. Strings (including identifiers,
    masked values and exact decimal strings) remain unchanged.
    """
    fr = locale.lower().startswith("fr")
    rows: list[tuple[str, str]] = []
    def visit(path: str, value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if "raw" not in str(key).lower():
                    visit(f"{path}.{key}" if path else str(key), item)
        elif isinstance(value, list):
            for index, item in enumerate(value, 1):
                visit(f"{path}[{index}]", item)
        else:
            if value is None or value == "":
                text = "Non renseigné" if fr else "Not provided"
            elif isinstance(value, bool):
                text = ("Oui" if value else "Non") if fr else ("Yes" if value else "No")
            elif isinstance(value, (int, float)):
                # Keep original precision; do not guess monetary units from names.
                text = format(value, ",")
                if fr:
                    text = text.replace(",", " ").replace(".", ",")
            else:
                text = str(value)
            rows.append((tax_field_label(path, locale), text))
    visit("", detail.get("summary") or {})
    return rows
