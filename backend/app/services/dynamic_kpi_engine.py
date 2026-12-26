"""AVENQO Dynamic KPI Visibility Engine & Universal Financial Column Analyzer.

Implements the strict zero-fabrication / dynamic visibility rules across
Dashboard and Accounting:
1. Never render KPI cards with "À calculer", "Non disponible", "N/A",
   "Données insuffisantes", fake values, or artificial zeros replacing missing data.
2. Verify server-side whether selected & authorized data genuinely allows
   calculating each KPI (`calculable=True`). A genuine mathematical zero (`0` or `0.00`)
   remains valid and visible.
3. Non-calculable KPIs are hidden from main KPI grids (`visible=False`) and
   documented inside `kpi_library` with explicit French/English explanations.
4. Persist user & organization KPI customization (enterprise presets, ON/OFF
   toggles, custom card ordering) in PostgreSQL via `AccountingTenantPolicy.extra_config`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any, Iterable, Mapping, Sequence
import unicodedata
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.app.ai.tools.business.analytics import parse_business_datetime
from backend.app.models.accounting import AccountingTenantPolicy

TWOPLACES = Decimal("0.01")
ONEPLACE = Decimal("0.1")

_ISO_CURRENCIES = frozenset({
    "CAD", "USD", "EUR", "GBP", "CHF", "RON", "AUD", "NZD", "JPY", "CNY",
    "MXN", "BRL", "INR", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "AED",
    "SAR", "MAD", "XOF", "XAF", "SGD", "HKD", "ZAR", "TRY", "KRW",
})

_SYMBOL_TO_ISO: tuple[tuple[str, str], ...] = (
    ("CA$", "CAD"),
    ("C$", "CAD"),
    ("US$", "USD"),
    ("€", "EUR"),
    ("£", "GBP"),
    ("¥", "JPY"),
    ("CHF", "CHF"),
    ("RON", "RON"),
    ("LEI", "RON"),
)

# Normalized token sets for universal multi-language semantic column detection
_IDENTIFIER_GUARD_TOKENS = frozenset({
    "id", "uuid", "guid", "code", "postal", "zip", "zipcode", "phone", "tel",
    "telephone", "fax", "row", "rowid", "index", "rank", "year", "annee",
    "month", "mois", "week", "semaine", "day", "jour", "lat", "latitude",
    "lon", "lng", "longitude", "age", "rating", "stars", "score",
})

_SEMANTIC_HEADER_PATTERNS: dict[str, tuple[str, ...]] = {
    "sales_amount": (
        "sales", "sale", "revenue", "revenues", "chiffre_d_affaires", "chiffre_affaires",
        "montant_ventes", "ventes", "total_sales", "gross_sales", "net_sales",
        "order_total", "total_amount", "montant_ttc", "montant_ht", "montant", "amount",
        "total_facture", "montant_facture", "sous_total", "subtotal", "tarif_total",
        "revenu_transport", "montant_voyage", "ingresos", "ventas", "umsatz",
        "venituri", "fatturato", "turnover",
    ),
    "profit_amount": (
        "profit", "profits", "benefice", "benefices", "net_profit", "gross_profit",
        "profit_net", "profit_brut", "marge_brute_montant", "gain", "utilidad",
        "ganancia", "gewinn", "operating_profit", "resultat_net",
    ),
    "cost_amount": (
        "cogs", "cost", "costs", "cost_of_goods_sold", "cost_of_sales", "cout",
        "cout_des_marchandises", "cout_marchandises_vendues", "cout_achat",
        "cout_revient", "purchase_cost", "total_cost", "costo", "costos",
        "herstellungskosten", "cheltuieli_marfa",
    ),
    "unit_cost": (
        "unit_cost", "cout_unitaire", "prix_achat_unitaire", "cost_per_unit",
        "wholesale_cost",
    ),
    "expense_amount": (
        "expense_amount", "expense", "expenses", "depense", "depenses", "montant_depense",
        "montant_depenses", "charge", "charges", "operating_expense", "operating_expenses",
        "opex", "frais", "gastos", "cheltuieli", "ausgaben",
    ),
    "tax_amount": (
        "tax", "taxes", "tax_amount", "total_tax", "montant_taxe", "montant_taxes",
        "tva", "tps", "tvq", "hst", "gst", "qst", "vat", "sales_tax", "impuesto",
    ),
    "discount_amount": (
        "discount_amount", "montant_rabais", "montant_remise", "total_discount",
        "remise_montant", "rabais_montant",
    ),
    "discount_rate": (
        "discount", "discount_rate", "discount_pct", "taux_remise", "taux_rabais",
        "rabais", "remise",
    ),
    "shipping_amount": (
        "shipping", "shipping_cost", "shipping_amount", "freight", "freight_amount",
        "frais_livraison", "frais_port", "livraison", "delivery_fee",
    ),
    "refund_amount": (
        "refund", "refund_amount", "remboursement", "montant_rembourse",
        "return_amount", "montant_retour", "credit_note_amount", "avoir",
    ),
    "bank_debit": (
        "debit", "montant_debit", "withdrawal", "retrait", "sortie", "outflow",
        "debit_amount",
    ),
    "bank_credit": (
        "credit", "montant_credit", "deposit", "depot", "entree", "inflow",
        "credit_amount",
    ),
    "bank_balance": (
        "balance", "running_balance", "solde", "solde_bancaire", "account_balance",
        "closing_balance", "ending_balance",
    ),
    "budget_amount": (
        "budget", "budget_amount", "budgeted", "montant_budget", "prevu",
        "objectif_montant", "target_revenue", "planned_amount",
    ),
    "ar_amount": (
        "accounts_receivable", "receivable", "creance", "creances", "montant_a_recevoir",
        "balance_due", "solde_du", "amount_due",
    ),
    "ap_amount": (
        "accounts_payable", "payable", "dette_fournisseur", "dettes_fournisseurs",
        "montant_a_payer",
    ),
    "paid_amount": (
        "paid_amount", "amount_paid", "montant_paye", "montant_regle",
    ),
    "quantity": (
        "quantity", "qty", "units", "quantite", "qte", "units_sold",
        "quantity_ordered", "nombre_articles",
    ),
    "unit_price": (
        "unit_price", "price", "selling_price", "prix_unitaire", "prix_vente",
        "sale_price", "item_price",
    ),
    "inventory_qty": (
        "stock", "inventory", "inventory_level", "stock_level", "qty_on_hand",
        "quantity_on_hand", "en_stock", "stock_disponible", "stock_quantity",
    ),
    "sessions_count": (
        "sessions", "visits", "visites", "web_sessions", "store_sessions",
        "unique_visitors", "visiteurs",
    ),
    "converted_sessions": (
        "converted_sessions", "conversions_web", "sessions_converties",
        "checkout_conversions",
    ),
    "return_flag": (
        "returned", "is_returned", "return_status", "retourne", "statut_retour",
    ),
    "order_id": (
        "order_id", "order_number", "num_commande", "numero_commande", "commande_id",
        "sale_id", "transaction_id", "facture_id", "voyage_id", "num_voyage",
        "numero_voyage", "voyage", "trip_id", "load_id", "bon_livraison", "bol",
    ),
    "invoice_number": (
        "invoice_number", "invoice_no", "invoice_id", "num_facture", "numero_facture",
        "facture", "bill_number", "no_facture",
    ),
    "customer_id": (
        "customer_id", "client_id", "customer_name", "nom_client", "client",
        "customer", "buyer", "acheteur", "customer_email", "destinataire", "donneur_ordre",
    ),
    "supplier_name": (
        "supplier", "supplier_name", "vendor", "vendor_name", "fournisseur",
        "nom_fournisseur", "payee", "transporteur", "carrier",
    ),
    "product_name": (
        "product_name", "product", "item_name", "produit", "nom_produit",
        "article", "designation", "sku", "product_id", "description", "service",
        "trajet", "itineraire", "route",
    ),
    "category": (
        "category", "product_category", "categorie", "famille", "item_category",
    ),
    "sub_category": (
        "sub_category", "subcategory", "sous_categorie",
    ),
    "department": (
        "department", "departement", "division", "business_unit",
        "cost_center", "centre_de_cout", "service",
    ),
    "segment": (
        "segment", "customer_segment", "market_segment", "client_segment",
    ),
    "entity_name": (
        "entity", "legal_entity", "subsidiary", "filiale", "entite",
        "company_code", "societe", "store_name", "branch", "succursale",
    ),
    "account_code": (
        "account_code", "gl_account", "compte_comptable", "numero_compte",
        "chart_of_account", "account_number",
    ),
    "date": (
        "order_date", "date", "transaction_date", "sale_date", "invoice_date",
        "issue_date", "posting_date", "date_commande", "date_facture",
        "date_operation", "date_transaction", "created_at",
        "order_timestamp", "timestamp", "ship_date", "event_date",
        "payment_date", "billing_date", "entry_date", "period_date",
        "fecha", "datum",
    ),
    "due_date": (
        "due_date", "echeance", "date_echeance", "payment_due_date", "maturity_date",
    ),
    "currency": (
        "currency", "currency_code", "devise", "monnaie", "order_currency",
    ),
    "region": (
        "region", "state", "province", "country", "pays", "ville", "city", "territory",
    ),
    "status": (
        "status", "order_status", "payment_status", "invoice_status", "statut",
    ),
}


def normalize_col_token(name: str) -> str:
    folded = unicodedata.normalize("NFKD", (name or "").strip().casefold())
    ascii_only = "".join(ch for ch in folded if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")
    return cleaned


def parse_decimal_amount(raw: Any) -> Decimal | None:
    """Parse international formatted financial strings safely into Decimal."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    if isinstance(raw, int):
        return Decimal(raw)
    if isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            return None
        return Decimal(str(raw))
    text = str(raw).strip()
    if not text or text in {"-", "—", "N/A", "n/a", "null", "None", "nan", "NaN"}:
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    if text.startswith("-"):
        negative = True
        text = text[1:].strip()
    elif text.endswith("-"):
        negative = True
        text = text[:-1].strip()

    # Strip currency codes and symbols while preserving digits, '.', ',', spaces
    cleaned = re.sub(r"[A-Za-z$€£¥₹₽₩₪₫₴₦₱₲₵₡₸₺₼₾₿%]", "", text)
    cleaned = cleaned.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace("'", "")
    if not cleaned:
        return None

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            # European / French: 1.234,56 -> 1234.56
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # Anglo: 1,234.56 -> 1234.56
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts) == 2 and len(parts[1]) in {1, 2, 3, 4}:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")

    try:
        val = Decimal(cleaned)
        if not val.is_finite():
            return None
        return -val if negative else val
    except InvalidOperation:
        return None


def quantize_money(val: Decimal | float | int) -> float:
    dec = val if isinstance(val, Decimal) else Decimal(str(val))
    return float(dec.quantize(TWOPLACES, rounding=ROUND_HALF_UP))


def quantize_pct(val: Decimal | float | int) -> float:
    dec = val if isinstance(val, Decimal) else Decimal(str(val))
    return float(dec.quantize(ONEPLACE, rounding=ROUND_HALF_UP))


@dataclass(slots=True)
class DynamicKPICard:
    key: str
    category: str
    epistemological_tier: str
    label_fr: str
    label_en: str
    unit: str  # currency | percent | count | days | ratio | score
    calculable: bool
    visible: bool
    enabled_by_user: bool = True
    value: float | int | None = None
    previous_value: float | None = None
    change_percent: float | None = None
    currency: str | None = None
    currency_confirmed: bool = True
    currency_provenance: str = "company_default"
    formula_fr: str = ""
    formula_en: str = ""
    provenance_fr: str = ""
    provenance_en: str = ""
    unavailable_reason_fr: str | None = None
    unavailable_reason_en: str | None = None
    enterprise_tiers: list[str] = field(default_factory=lambda: ["small", "medium", "large"])
    order: int = 0
    is_estimate: bool = False
    badge_fr: str | None = None
    badge_en: str | None = None
    sub_value_fr: str | None = None
    sub_value_en: str | None = None
    priority_rank: int = 50
    action_target: dict[str, Any] | None = None
    provenance_details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "category": self.category,
            "epistemological_tier": self.epistemological_tier,
            "label_fr": self.label_fr,
            "label_en": self.label_en,
            "unit": self.unit,
            "calculable": self.calculable,
            "visible": self.visible,
            "enabled_by_user": self.enabled_by_user,
            "value": self.value if self.calculable else None,
            "previous_value": self.previous_value if self.calculable else None,
            "change_percent": self.change_percent if self.calculable else None,
            "currency": self.currency,
            "currency_confirmed": self.currency_confirmed,
            "currency_provenance": self.currency_provenance,
            "formula_fr": self.formula_fr,
            "formula_en": self.formula_en,
            "provenance_fr": self.provenance_fr,
            "provenance_en": self.provenance_en,
            "unavailable_reason_fr": None if self.calculable else self.unavailable_reason_fr,
            "unavailable_reason_en": None if self.calculable else self.unavailable_reason_en,
            "enterprise_tiers": list(self.enterprise_tiers),
            "order": self.order,
            "is_estimate": self.is_estimate,
            "badge_fr": self.badge_fr,
            "badge_en": self.badge_en,
            "sub_value_fr": self.sub_value_fr,
            "sub_value_en": self.sub_value_en,
            "priority_rank": self.priority_rank,
            "action_target": dict(self.action_target) if self.action_target else None,
            "provenance_details": dict(self.provenance_details) if self.provenance_details else None,
        }


@dataclass(slots=True)
class DetectedFinancialDatasetAnalysis:
    dataset_id: str
    dataset_name: str
    source_format: str
    source_natures: list[str]
    row_count: int
    detected_columns: dict[str, str]  # semantic_role -> original_column_name
    currency: str
    currency_confirmed: bool
    currency_provenance: str
    currencies_found: list[str]
    min_date: datetime | None
    max_date: datetime | None
    distinct_orders: int | None
    distinct_customers: int | None
    distinct_products: int | None
    distinct_entities: list[str]
    duplicate_rows_count: int
    missing_cells_ratio: float
    # Exact Decimal aggregations (None when the required semantic column does not exist!)
    sales_total: Decimal | None = None
    gross_sales_total: Decimal | None = None
    profit_total: Decimal | None = None
    cost_total: Decimal | None = None
    expense_total: Decimal | None = None
    tax_total: Decimal | None = None
    discount_total: Decimal | None = None
    avg_discount_rate_pct: Decimal | None = None
    shipping_total: Decimal | None = None
    refund_total: Decimal | None = None
    bank_inflows: Decimal | None = None
    bank_outflows: Decimal | None = None
    bank_latest_balance: Decimal | None = None
    budget_total: Decimal | None = None
    ar_imported_total: Decimal | None = None
    ap_imported_total: Decimal | None = None
    inventory_units_total: Decimal | None = None
    inventory_value_total: Decimal | None = None
    sessions_total: int | None = None
    converted_sessions_total: int | None = None
    returned_orders_count: int | None = None
    repeat_customers_count: int | None = None
    new_customers_count: int | None = None
    top_5_customer_share_pct: Decimal | None = None
    top_product_share_pct: Decimal | None = None
    profitable_products: list[dict[str, Any]] = field(default_factory=list)
    loss_making_products: list[dict[str, Any]] = field(default_factory=list)
    department_profitability: list[dict[str, Any]] = field(default_factory=list)
    segment_profitability: list[dict[str, Any]] = field(default_factory=list)
    yearly_breakdown: list[dict[str, Any]] = field(default_factory=list)
    monthly_series: list[dict[str, Any]] = field(default_factory=list)
    provenance_details: dict[str, Any] = field(default_factory=dict)


class SemanticDatasetFinancialAnalyzer:
    """Inspects arbitrary company tabular/workbook datasets dynamically with zero hardcoded dataset assumptions."""

    NUMERIC_ROLES = frozenset({
        "sales_amount", "profit_amount", "cost_amount", "unit_cost", "expense_amount",
        "tax_amount", "discount_amount", "discount_rate", "shipping_amount", "refund_amount",
        "bank_debit", "bank_credit", "bank_balance", "budget_amount", "ar_amount",
        "ap_amount", "paid_amount", "quantity", "unit_price", "inventory_qty",
        "sessions_count", "converted_sessions",
    })

    @classmethod
    def detect_columns(
        cls,
        columns: Iterable[str],
        rows: Sequence[Mapping[str, Any]],
        existing_canonical: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        sample_rows = list(rows[:300]) if rows else []
        col_list = list(columns)
        detected: dict[str, tuple[str, float]] = {}

        # Seed from existing SemanticColumnMapper canonical mapping when validated
        canon_map_bridge = {
            "total_amount": "sales_amount",
            "tax_amount": "tax_amount",
            "freight_amount": "shipping_amount",
            "quantity": "quantity",
            "unit_price": "unit_price",
            "inventory_level": "inventory_qty",
            "order_id": "order_id",
            "customer_id": "customer_id",
            "product_name": "product_name",
            "product_category": "category",
            "order_timestamp": "date",
            "currency": "currency",
            "customer_region": "region",
            "order_status": "status",
        }
        specific_non_sales_roles = (
            "expense_amount", "cost_amount", "bank_debit", "bank_credit",
            "bank_balance", "ap_amount", "tax_amount", "refund_amount",
        )
        suppressed_canon_aliases: set[str] = set()
        if existing_canonical:
            non_specific_mapped_to_total = False
            specific_mapped_to_total = False
            for orig_col, canon_field in existing_canonical.items():
                col_match = orig_col if orig_col in col_list else (canon_field if canon_field in col_list else None)
                if not col_match:
                    continue
                bridged = canon_map_bridge.get(canon_field)
                if bridged:
                    if canon_field == "total_amount":
                        norm_orig = normalize_col_token(orig_col)
                        orig_tokens = set(norm_orig.split("_")) if norm_orig else set()
                        is_specific_non_sales = any(
                            cls._match_header_score(norm_orig, orig_tokens, _SEMANTIC_HEADER_PATTERNS[r]) >= 0.80
                            for r in specific_non_sales_roles
                        )
                        if is_specific_non_sales:
                            specific_mapped_to_total = True
                            continue
                        non_specific_mapped_to_total = True
                    if bridged in cls.NUMERIC_ROLES and not cls._is_valid_numeric_column(col_match, sample_rows):
                        continue
                    if bridged in {"date", "due_date"} and not cls._is_valid_date_column(col_match, sample_rows):
                        continue
                    detected[bridged] = (col_match, 0.85)
                elif canon_field == "discount_amount" and cls._is_valid_numeric_column(col_match, sample_rows):
                    if cls._looks_like_fractional_rate(col_match, sample_rows):
                        detected["discount_rate"] = (col_match, 0.90)
                    else:
                        detected["discount_amount"] = (col_match, 0.85)
            if specific_mapped_to_total and not non_specific_mapped_to_total:
                suppressed_canon_aliases.add("total_amount")

        used_cols: set[str] = set()
        for col in col_list:
            norm = normalize_col_token(col)
            if not norm:
                continue
            tokens = set(norm.split("_"))

            for role, patterns in _SEMANTIC_HEADER_PATTERNS.items():
                if role == "sales_amount" and norm in suppressed_canon_aliases:
                    continue
                score = cls._match_header_score(norm, tokens, patterns)
                if score <= 0:
                    continue
                if role in cls.NUMERIC_ROLES:
                    if tokens & _IDENTIFIER_GUARD_TOKENS and role not in {"quantity", "inventory_qty", "sessions_count"}:
                        continue
                    if not cls._is_valid_numeric_column(col, sample_rows):
                        continue
                    if role in {"discount_amount", "discount_rate"}:
                        is_rate = cls._looks_like_fractional_rate(col, sample_rows)
                        role = "discount_rate" if is_rate else "discount_amount"
                elif role in {"date", "due_date"}:
                    if not cls._is_valid_date_column(col, sample_rows):
                        continue

                prev = detected.get(role)
                if prev is None or score > prev[1]:
                    detected[role] = (col, score)

        # Ensure a single original column is not assigned to conflicting primary financial amounts.
        # Resolve numeric roles by highest confidence score first so exact matches (e.g. expense_amount = 1.0)
        # are never stolen by lower-score canonical fallbacks (e.g. total_amount -> sales_amount = 0.85).
        final_map: dict[str, str] = {}
        priority_roles = [
            "sales_amount", "profit_amount", "cost_amount", "expense_amount",
            "bank_debit", "bank_credit", "bank_balance", "tax_amount",
            "discount_amount", "discount_rate", "shipping_amount", "refund_amount",
            "budget_amount", "ar_amount", "ap_amount", "paid_amount",
            "unit_price", "unit_cost", "quantity", "inventory_qty",
            "sessions_count", "converted_sessions", "return_flag",
            "invoice_number", "order_id", "customer_id", "supplier_name",
            "product_name", "department", "segment", "entity_name", "account_code",
            "category", "sub_category", "date", "due_date", "currency",
            "region", "status",
        ]
        role_rank = {r: idx for idx, r in enumerate(priority_roles)}
        numeric_candidates = [
            (r, detected[r])
            for r in priority_roles
            if r in detected and r in cls.NUMERIC_ROLES
        ]
        numeric_candidates.sort(key=lambda item: (-item[1][1], role_rank[item[0]]))
        for role, (col_name, _score) in numeric_candidates:
            if col_name in used_cols:
                continue
            final_map[role] = col_name
            used_cols.add(col_name)
        for role in priority_roles:
            if role in cls.NUMERIC_ROLES:
                continue
            cand = detected.get(role)
            if cand is None:
                continue
            final_map[role] = cand[0]
        return final_map

    @staticmethod
    def _match_header_score(norm: str, tokens: set[str], patterns: tuple[str, ...]) -> float:
        best = 0.0
        for pat in patterns:
            if norm == pat:
                return 1.0
            pat_tokens = set(pat.split("_"))
            if pat_tokens and pat_tokens <= tokens:
                score = 0.92 if len(pat_tokens) > 1 else 0.82
                if score > best:
                    best = score
            elif len(pat) >= 5 and (norm.startswith(f"{pat}_") or norm.endswith(f"_{pat}")):
                if 0.80 > best:
                    best = 0.80
        return best

    @staticmethod
    def _is_valid_numeric_column(col: str, sample_rows: list[Mapping[str, Any]]) -> bool:
        if not sample_rows:
            return False
        non_empty = 0
        valid_num = 0
        for r in sample_rows:
            val = r.get(col)
            if val is None or str(val).strip() == "":
                continue
            non_empty += 1
            if parse_decimal_amount(val) is not None:
                valid_num += 1
        return non_empty > 0 and (valid_num / non_empty) >= 0.65

    @staticmethod
    def _looks_like_fractional_rate(col: str, sample_rows: list[Mapping[str, Any]]) -> bool:
        norm = normalize_col_token(col)
        if any(tok in norm for tok in ("amount", "montant", "total", "value")):
            return False
        vals: list[Decimal] = []
        has_decimal_fraction = False
        for r in sample_rows:
            dec = parse_decimal_amount(r.get(col))
            if dec is None:
                continue
            vals.append(dec)
            if Decimal("0") < abs(dec) < Decimal("1"):
                has_decimal_fraction = True
        if not vals:
            return False
        return has_decimal_fraction and all(Decimal("-1") <= v <= Decimal("1") for v in vals)

    @staticmethod
    def _is_valid_date_column(col: str, sample_rows: list[Mapping[str, Any]]) -> bool:
        if not sample_rows:
            return False
        non_empty = 0
        valid_dt = 0
        for r in sample_rows[:120]:
            val = r.get(col)
            if val is None or str(val).strip() == "":
                continue
            non_empty += 1
            if parse_business_datetime(val) is not None:
                valid_dt += 1
        return non_empty > 0 and (valid_dt / non_empty) >= 0.60

    @classmethod
    def detect_currency(
        cls,
        detected_cols: Mapping[str, str],
        rows: Sequence[Mapping[str, Any]],
        company_default_currency: str | None,
    ) -> tuple[str, bool, str, list[str]]:
        fallback = (company_default_currency or "CAD").strip().upper()
        curr_col = detected_cols.get("currency")
        if curr_col:
            counts: Counter[str] = Counter()
            for r in rows[:2000]:
                raw = str(r.get(curr_col) or "").strip().upper()
                if raw in _ISO_CURRENCIES:
                    counts[raw] += 1
            if counts:
                found = [c for c, _ in counts.most_common()]
                return found[0], len(found) == 1, "detected_column", found

        # Inspect currency symbols in amount columns if present
        symbol_counts: Counter[str] = Counter()
        amt_cols = [
            detected_cols[k]
            for k in ("sales_amount", "profit_amount", "expense_amount", "bank_balance", "cost_amount")
            if k in detected_cols
        ]
        for r in rows[:500]:
            for col in amt_cols:
                raw_val = r.get(col)
                if not isinstance(raw_val, str):
                    continue
                upper = raw_val.upper()
                for sym, iso in _SYMBOL_TO_ISO:
                    if sym in upper:
                        symbol_counts[iso] += 1
                        break
        if symbol_counts:
            found = [c for c, _ in symbol_counts.most_common()]
            return found[0], len(found) == 1, "detected_symbol", found

        # Infer USD/CAD/EUR/GBP when a dataset carries unambiguous geographic country evidence
        # (e.g. Superstore-utf8-cleaned.csv where all rows have Country == "United States").
        if rows:
            sample = rows[:500]
            country_col = next(
                (
                    k
                    for k in sample[0].keys()
                    if normalize_col_token(str(k)) in {"country", "country_region", "pays", "region_country"}
                ),
                None,
            )
            if country_col:
                country_counts: Counter[str] = Counter()
                for r in sample:
                    raw_c = str(r.get(country_col) or "").strip().lower()
                    if raw_c:
                        country_counts[raw_c] += 1
                if len(country_counts) == 1:
                    only_country = next(iter(country_counts.keys()))
                    _COUNTRY_CURRENCY = {
                        "united states": "USD",
                        "united states of america": "USD",
                        "usa": "USD",
                        "us": "USD",
                        "etats-unis": "USD",
                        "états-unis": "USD",
                        "canada": "CAD",
                        "ca": "CAD",
                        "united kingdom": "GBP",
                        "uk": "GBP",
                        "france": "EUR",
                        "germany": "EUR",
                        "spain": "EUR",
                        "italy": "EUR",
                        "romania": "RON",
                    }
                    inferred = _COUNTRY_CURRENCY.get(only_country)
                    if inferred:
                        return inferred, False, "inferred_from_country_unconfirmed", [inferred]

        return fallback, False, "company_default_unconfirmed", []

    @classmethod
    def classify_source_natures(cls, detected_cols: Mapping[str, str], filename: str = "") -> list[str]:
        natures: list[str] = []
        fname = normalize_col_token(filename)
        roles = set(detected_cols.keys())

        if {"bank_debit", "bank_credit"} <= roles or "bank_balance" in roles or "releve" in fname or "bank" in fname:
            natures.append("bank_statement")
        if "account_code" in roles and ({"bank_debit", "bank_credit"} <= roles or "sales_amount" in roles or "expense_amount" in roles):
            natures.append("general_ledger")
        if "invoice_number" in roles and ("supplier_name" in roles or "ap_amount" in roles or "fournisseur" in fname):
            natures.append("supplier_invoices")
        elif "invoice_number" in roles and ("customer_id" in roles or "ar_amount" in roles or "sales_amount" in roles):
            natures.append("customer_invoices")
        if "sales_amount" in roles and ("order_id" in roles or "product_name" in roles or "customer_id" in roles):
            natures.append("commercial_sales")
        if any(k in fname for k in ("payroll", "salaires", "salaire", "paie", "wages", "remuneration")) and "sales_amount" not in roles:
            natures.append("payroll")
        if "expense_amount" in roles and "sales_amount" not in roles:
            natures.append("expenses")
        if "inventory_qty" in roles and ("product_name" in roles or "unit_cost" in roles or "unit_price" in roles):
            natures.append("inventory")
        if not natures:
            if "sales_amount" in roles or "profit_amount" in roles:
                natures.append("financial_report")
            else:
                natures.append("generic_tabular")
        return natures

    @classmethod
    def analyze_rows(
        cls,
        *,
        dataset_id: str,
        dataset_name: str,
        source_format: str,
        columns: Iterable[str],
        rows: Sequence[Mapping[str, Any]],
        company_default_currency: str | None = "CAD",
        existing_canonical: Mapping[str, str] | None = None,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
    ) -> DetectedFinancialDatasetAnalysis:
        col_list = list(columns) if columns else (list(rows[0].keys()) if rows else [])
        detected = cls.detect_columns(col_list, rows, existing_canonical=existing_canonical)
        currency, currency_confirmed, currency_prov, currencies_found = cls.detect_currency(
            detected, rows, company_default_currency
        )
        natures = cls.classify_source_natures(detected, dataset_name)

        # Deterministic multi-currency normalization when multiple ISO currencies coexist
        monetary_roles = (
            "sales_amount", "profit_amount", "cost_amount", "unit_cost", "expense_amount",
            "tax_amount", "discount_amount", "shipping_amount", "refund_amount",
            "bank_debit", "bank_credit", "bank_balance", "budget_amount",
            "ar_amount", "ap_amount", "paid_amount", "unit_price",
        )
        conversion_rates_used: dict[str, float] = {}
        if len(currencies_found) > 1 and "currency" in detected:
            from backend.app.services.currency_service import CurrencyService

            curr_svc = CurrencyService()
            base_curr = (company_default_currency or "CAD").strip().upper()
            curr_col_name = detected["currency"]
            monetary_cols = [detected[rk] for rk in monetary_roles if rk in detected]
            normalized_multi_rows: list[Mapping[str, Any]] = []
            for orig_r in rows:
                row_curr = str(orig_r.get(curr_col_name) or base_curr).strip().upper()
                if row_curr in _ISO_CURRENCIES and row_curr != base_curr:
                    rate_dec = Decimal(str(curr_svc.get_rate(row_curr, base_curr)))
                    conversion_rates_used[f"{row_curr}->{base_curr}"] = float(rate_dec)
                    conv_r = dict(orig_r)
                    for mcol in monetary_cols:
                        mval = parse_decimal_amount(orig_r.get(mcol))
                        if mval is not None:
                            conv_r[mcol] = (mval * rate_dec).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
                    conv_r[curr_col_name] = base_curr
                    normalized_multi_rows.append(conv_r)
                else:
                    normalized_multi_rows.append(orig_r)
            rows = normalized_multi_rows
            currency = base_curr
            currency_confirmed = True
            currency_prov = f"multi_currency_converted({','.join(currencies_found)}->{base_curr})"

        date_col = detected.get("date")
        filtered_rows: list[tuple[Mapping[str, Any], datetime | None]] = []
        all_dates: list[datetime] = []
        for r in rows:
            dt: datetime | None = None
            if date_col:
                parsed = parse_business_datetime(r.get(date_col))
                if parsed is not None:
                    dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                    all_dates.append(dt)
            if period_start is not None or period_end is not None:
                if dt is None:
                    continue
                if period_start is not None and dt < period_start:
                    continue
                if period_end is not None and dt > period_end:
                    continue
            filtered_rows.append((r, dt))

        # Missing cells & exact row duplicate check (bounded for large files)
        total_cells = max(len(rows[:5000]) * max(len(col_list), 1), 1)
        missing_cells = 0
        seen_fingerprints: set[tuple[str, ...]] = set()
        dup_rows = 0
        for r in rows[:5000]:
            fp = tuple(str(r.get(c) or "").strip() for c in col_list)
            if any(fp):
                if fp in seen_fingerprints:
                    dup_rows += 1
                else:
                    seen_fingerprints.add(fp)
            for c in col_list:
                v = r.get(c)
                if v is None or str(v).strip() == "":
                    missing_cells += 1
        missing_ratio = round(missing_cells / total_cells, 4)

        def sum_role(role_name: str) -> Decimal | None:
            col = detected.get(role_name)
            if not col:
                return None
            acc = Decimal("0")
            count = 0
            for r, _ in filtered_rows:
                val = parse_decimal_amount(r.get(col))
                if val is not None:
                    acc += val
                    count += 1
            if count == 0 and len(filtered_rows) == 0:
                return Decimal("0") if len(rows) > 0 else None
            return acc if count > 0 else None

        sales_total = sum_role("sales_amount")
        profit_total = sum_role("profit_amount")
        cost_total = sum_role("cost_amount")
        if cost_total is None and "unit_cost" in detected and "quantity" in detected:
            uc_col = detected["unit_cost"]
            qty_col = detected["quantity"]
            derived_cost = Decimal("0")
            derived_cnt = 0
            for r, _ in filtered_rows:
                uc = parse_decimal_amount(r.get(uc_col))
                qv = parse_decimal_amount(r.get(qty_col))
                if uc is not None and qv is not None:
                    derived_cost += uc * qv
                    derived_cnt += 1
            if derived_cnt > 0:
                cost_total = derived_cost

        # Note: Do NOT fabricate COGS from `Sales - Profit` because Profit in commercial CSVs
        # may already net out discounts, shipping, or overhead unless cost is explicit.
        expense_total = sum_role("expense_amount")
        tax_total = sum_role("tax_amount")
        discount_total = sum_role("discount_amount")
        shipping_total = sum_role("shipping_amount")
        refund_total = sum_role("refund_amount")
        bank_debit = sum_role("bank_debit")
        bank_credit = sum_role("bank_credit")
        budget_total = sum_role("budget_amount")
        ar_imported = sum_role("ar_amount")
        ap_imported = sum_role("ap_amount")
        inventory_units = sum_role("inventory_qty")

        avg_disc_rate: Decimal | None = None
        if "discount_rate" in detected:
            dr_col = detected["discount_rate"]
            rates = [
                parse_decimal_amount(r.get(dr_col))
                for r, _ in filtered_rows
            ]
            valid_rates = [rt for rt in rates if rt is not None]
            if valid_rates:
                avg_disc_rate = (sum(valid_rates, Decimal("0")) / Decimal(len(valid_rates))) * Decimal("100")

        bank_latest_balance: Decimal | None = None
        if "bank_balance" in detected:
            bal_col = detected["bank_balance"]
            dated_balances: list[tuple[datetime, Decimal]] = []
            undated_balances: list[Decimal] = []
            for r, dt in filtered_rows:
                b = parse_decimal_amount(r.get(bal_col))
                if b is not None:
                    if dt is not None:
                        dated_balances.append((dt, b))
                    else:
                        undated_balances.append(b)
            if dated_balances:
                dated_balances.sort(key=lambda item: item[0])
                bank_latest_balance = dated_balances[-1][1]
            elif undated_balances:
                bank_latest_balance = undated_balances[-1]

        inventory_value: Decimal | None = None
        if "inventory_qty" in detected and ("unit_cost" in detected or "unit_price" in detected):
            iq_col = detected["inventory_qty"]
            val_col = detected.get("unit_cost") or detected["unit_price"]
            inv_acc = Decimal("0")
            inv_cnt = 0
            for r, _ in filtered_rows:
                iq = parse_decimal_amount(r.get(iq_col))
                up = parse_decimal_amount(r.get(val_col))
                if iq is not None and up is not None:
                    inv_acc += iq * up
                    inv_cnt += 1
            if inv_cnt > 0:
                inventory_value = inv_acc

        sessions_total: int | None = None
        if "sessions_count" in detected:
            s_val = sum_role("sessions_count")
            if s_val is not None:
                sessions_total = int(s_val)
        converted_sessions: int | None = None
        if "converted_sessions" in detected:
            cs_val = sum_role("converted_sessions")
            if cs_val is not None:
                converted_sessions = int(cs_val)

        # Distinct orders, customers, products, entities, repeat vs new customers, return flag
        order_col = detected.get("order_id") or detected.get("invoice_number")
        cust_col = detected.get("customer_id")
        prod_col = detected.get("product_name")
        dept_col = detected.get("category") or detected.get("department") or detected.get("segment")
        seg_col: str | None = None
        if detected.get("segment") and detected.get("segment") != dept_col:
            seg_col = detected.get("segment")
        elif detected.get("department") and detected.get("department") != dept_col:
            seg_col = detected.get("department")
        entity_col = detected.get("entity_name")
        ret_col = detected.get("return_flag")
        sales_col = detected.get("sales_amount")
        prof_col = detected.get("profit_amount")

        order_set: set[str] = set()
        customer_orders: dict[str, set[str]] = defaultdict(set)
        customer_row_counts: Counter[str] = Counter()
        customer_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        product_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        product_profit: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        product_orders: defaultdict[str, int] = defaultdict(int)
        dept_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        dept_profit: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        dept_expense: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        seg_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        seg_profit: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        seg_expense: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        entities_set: set[str] = set()
        returned_orders: set[str] = set()
        returned_rows = 0
        monthly_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_profit: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_expense: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_inflows: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_outflows: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_orders: defaultdict[str, set[str]] = defaultdict(set)
        yearly_sales: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        yearly_profit: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        yearly_expense: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        yearly_orders: defaultdict[str, set[str]] = defaultdict(set)

        # Determine earliest order date per customer across ALL rows to distinguish new vs returning in period
        customer_first_date: dict[str, datetime] = {}
        if cust_col and date_col and period_start is not None:
            for r in rows:
                cid = str(r.get(cust_col) or "").strip()
                if not cid:
                    continue
                parsed = parse_business_datetime(r.get(date_col))
                if parsed is not None:
                    dt_utc = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                    prev_dt = customer_first_date.get(cid)
                    if prev_dt is None or dt_utc < prev_dt:
                        customer_first_date[cid] = dt_utc

        exp_col = detected.get("expense_amount")
        bc_col = detected.get("bank_credit")
        bd_col = detected.get("bank_debit")
        for idx, (r, dt) in enumerate(filtered_rows):
            oid = str(r.get(order_col) or "").strip() if order_col else ""
            if oid:
                order_set.add(oid)
            cid = str(r.get(cust_col) or "").strip() if cust_col else ""
            if cid:
                customer_row_counts[cid] += 1
                customer_orders[cid].add(oid or f"row-{idx}")
            pname = str(r.get(prod_col) or "").strip() if prod_col else ""
            dname = str(r.get(dept_col) or "").strip() if dept_col else ""
            sname = str(r.get(seg_col) or "").strip() if seg_col else ""
            ename = str(r.get(entity_col) or "").strip() if entity_col else ""
            if ename:
                entities_set.add(ename)

            s_amt = parse_decimal_amount(r.get(sales_col)) if sales_col else None
            p_amt = parse_decimal_amount(r.get(prof_col)) if prof_col else None
            e_amt = parse_decimal_amount(r.get(exp_col)) if exp_col else None
            bc_amt = parse_decimal_amount(r.get(bc_col)) if bc_col else None
            bd_amt = parse_decimal_amount(r.get(bd_col)) if bd_col else None

            if cid and s_amt is not None:
                customer_sales[cid] += s_amt
            if pname:
                product_orders[pname] += 1
                if s_amt is not None:
                    product_sales[pname] += s_amt
                if p_amt is not None:
                    product_profit[pname] += p_amt
            if dname:
                if s_amt is not None:
                    dept_sales[dname] += s_amt
                if p_amt is not None:
                    dept_profit[dname] += p_amt
                if e_amt is not None:
                    dept_expense[dname] += e_amt
            if sname:
                if s_amt is not None:
                    seg_sales[sname] += s_amt
                if p_amt is not None:
                    seg_profit[sname] += p_amt
                if e_amt is not None:
                    seg_expense[sname] += e_amt

            if ret_col:
                rv = str(r.get(ret_col) or "").strip().lower()
                if rv in {"yes", "true", "1", "oui", "returned", "retourne", "refunded"}:
                    returned_rows += 1
                    if oid:
                        returned_orders.add(oid)

            if dt is not None:
                ym = f"{dt.year:04d}-{dt.month:02d}"
                yr_key = f"{dt.year:04d}"
                if s_amt is not None:
                    monthly_sales[ym] += s_amt
                    yearly_sales[yr_key] += s_amt
                if p_amt is not None:
                    monthly_profit[ym] += p_amt
                    yearly_profit[yr_key] += p_amt
                if e_amt is not None:
                    monthly_expense[ym] += e_amt
                    yearly_expense[yr_key] += e_amt
                if bc_amt is not None:
                    monthly_inflows[ym] += bc_amt
                if bd_amt is not None:
                    monthly_outflows[ym] += bd_amt
                if oid:
                    monthly_orders[ym].add(oid)
                    yearly_orders[yr_key].add(oid)

        distinct_orders = len(order_set) if order_col else None
        distinct_customers = len(customer_orders) if cust_col else None
        distinct_products = len(product_orders) if prod_col else None

        repeat_customers: int | None = None
        new_customers: int | None = None
        if cust_col:
            repeat_customers = sum(1 for orders_for_c in customer_orders.values() if len(orders_for_c) >= 2)
            if period_start is not None and customer_first_date:
                new_customers = sum(
                    1
                    for cid in customer_orders
                    if customer_first_date.get(cid) is not None and customer_first_date[cid] >= period_start
                )
            else:
                new_customers = sum(1 for orders_for_c in customer_orders.values() if len(orders_for_c) == 1)

        returned_count: int | None = None
        if ret_col:
            returned_count = len(returned_orders) if order_col else returned_rows

        top_5_customer_share: Decimal | None = None
        if customer_sales and sales_total and sales_total > Decimal("0") and len(customer_sales) >= 2:
            top5_sum = sum(sorted(customer_sales.values(), reverse=True)[:5], Decimal("0"))
            top_5_customer_share = (top5_sum / sales_total) * Decimal("100")

        top_prod_share: Decimal | None = None
        if product_sales and sales_total and sales_total > Decimal("0") and len(product_sales) >= 2:
            top1_sum = max(product_sales.values())
            top_prod_share = (top1_sum / sales_total) * Decimal("100")

        profitable_products: list[dict[str, Any]] = []
        loss_making_products: list[dict[str, Any]] = []
        if prod_col and prof_col and product_profit:
            sorted_prof = sorted(product_profit.items(), key=lambda kv: kv[1], reverse=True)
            for pname, pval in sorted_prof[:10]:
                if pval > Decimal("0"):
                    sval = product_sales.get(pname, Decimal("0"))
                    margin = quantize_pct((pval / sval) * Decimal("100")) if sval > Decimal("0") else None
                    profitable_products.append({
                        "product": pname,
                        "profit": quantize_money(pval),
                        "sales": quantize_money(sval),
                        "margin_pct": margin,
                        "rows": product_orders[pname],
                    })
            for pname, pval in sorted(product_profit.items(), key=lambda kv: kv[1])[:10]:
                if pval < Decimal("0"):
                    sval = product_sales.get(pname, Decimal("0"))
                    margin = quantize_pct((pval / sval) * Decimal("100")) if sval > Decimal("0") else None
                    loss_making_products.append({
                        "product": pname,
                        "profit": quantize_money(pval),
                        "sales": quantize_money(sval),
                        "margin_pct": margin,
                        "rows": product_orders[pname],
                    })

        dept_list: list[dict[str, Any]] = []
        if dept_col and (dept_sales or dept_profit or dept_expense):
            keys = set(dept_sales) | set(dept_profit) | set(dept_expense)
            for dkey in sorted(keys, key=lambda k: dept_sales.get(k, Decimal("0")), reverse=True)[:15]:
                ds = dept_sales.get(dkey, Decimal("0"))
                dp = dept_profit.get(dkey) if prof_col else None
                de = dept_expense.get(dkey) if exp_col else None
                margin = quantize_pct((dp / ds) * Decimal("100")) if (dp is not None and ds > Decimal("0")) else None
                dept_list.append({
                    "department": dkey,
                    "sales": quantize_money(ds) if sales_col else None,
                    "profit": quantize_money(dp) if dp is not None else None,
                    "expenses": quantize_money(de) if de is not None else None,
                    "margin_pct": margin,
                })

        seg_list: list[dict[str, Any]] = []
        if seg_col and (seg_sales or seg_profit or seg_expense):
            skeys = set(seg_sales) | set(seg_profit) | set(seg_expense)
            for skey in sorted(skeys, key=lambda k: seg_sales.get(k, Decimal("0")), reverse=True)[:15]:
                ss = seg_sales.get(skey, Decimal("0"))
                sp = seg_profit.get(skey) if prof_col else None
                se = seg_expense.get(skey) if exp_col else None
                margin = quantize_pct((sp / ss) * Decimal("100")) if (sp is not None and ss > Decimal("0")) else None
                seg_list.append({
                    "segment": skey,
                    "sales": quantize_money(ss) if sales_col else None,
                    "profit": quantize_money(sp) if sp is not None else None,
                    "expenses": quantize_money(se) if se is not None else None,
                    "margin_pct": margin,
                })

        all_years = sorted(set(yearly_sales) | set(yearly_profit) | set(yearly_expense))
        yearly_list = [
            {
                "year": yr_k,
                "sales": quantize_money(yearly_sales[yr_k]) if sales_col else None,
                "profit": quantize_money(yearly_profit[yr_k]) if prof_col else None,
                "expenses": quantize_money(yearly_expense[yr_k]) if exp_col else None,
                "orders": len(yearly_orders[yr_k]) if order_col else None,
            }
            for yr_k in all_years
        ]

        all_months = sorted(
            set(monthly_sales)
            | set(monthly_profit)
            | set(monthly_expense)
            | set(monthly_inflows)
            | set(monthly_outflows)
        )
        monthly_series = [
            {
                "period": ym,
                "sales": quantize_money(monthly_sales[ym]) if sales_col else None,
                "profit": quantize_money(monthly_profit[ym]) if prof_col else None,
                "expenses": quantize_money(monthly_expense[ym]) if exp_col else None,
                "inflows": quantize_money(monthly_inflows[ym]) if bc_col else None,
                "outflows": quantize_money(monthly_outflows[ym]) if bd_col else None,
                "orders": len(monthly_orders[ym]) if order_col else None,
            }
            for ym in all_months
        ]

        return DetectedFinancialDatasetAnalysis(
            dataset_id=dataset_id,
            dataset_name=dataset_name,
            source_format=source_format,
            source_natures=natures,
            row_count=len(filtered_rows),
            detected_columns=detected,
            currency=currency,
            currency_confirmed=currency_confirmed,
            currency_provenance=currency_prov,
            currencies_found=currencies_found,
            min_date=min(all_dates) if all_dates else None,
            max_date=max(all_dates) if all_dates else None,
            distinct_orders=distinct_orders,
            distinct_customers=distinct_customers,
            distinct_products=distinct_products,
            distinct_entities=sorted(entities_set),
            duplicate_rows_count=dup_rows,
            missing_cells_ratio=missing_ratio,
            sales_total=sales_total,
            profit_total=profit_total,
            cost_total=cost_total,
            expense_total=expense_total,
            tax_total=tax_total,
            discount_total=discount_total,
            avg_discount_rate_pct=avg_disc_rate,
            shipping_total=shipping_total,
            refund_total=refund_total,
            bank_inflows=bank_credit,
            bank_outflows=bank_debit,
            bank_latest_balance=bank_latest_balance,
            budget_total=budget_total,
            ar_imported_total=ar_imported,
            ap_imported_total=ap_imported,
            inventory_units_total=inventory_units,
            inventory_value_total=inventory_value,
            sessions_total=sessions_total,
            converted_sessions_total=converted_sessions,
            returned_orders_count=returned_count,
            repeat_customers_count=repeat_customers,
            new_customers_count=new_customers,
            top_5_customer_share_pct=top_5_customer_share,
            top_product_share_pct=top_prod_share,
            profitable_products=profitable_products,
            loss_making_products=loss_making_products,
            department_profitability=dept_list,
            segment_profitability=seg_list,
            yearly_breakdown=yearly_list,
            monthly_series=monthly_series,
            provenance_details={
                "adapter": "semantic_tabular",
                "source_name": dataset_name,
                "source_format": source_format,
                "rows_analyzed": len(filtered_rows),
                "total_rows": len(rows),
                "detected_columns": dict(detected),
                "currencies_found": list(currencies_found),
                "exchange_rates_applied": conversion_rates_used,
            },
        )


Sequence_or_List = Any


KPI_LAYOUT_VERSION = 2

ACCOUNTING_PRESET_KEYS: dict[str, tuple[str, ...]] = {
    "small": (
        "imported_sales",
        "imported_profit",
        "imported_margin_pct",
        "posted_revenue",
        "total_expenses",
        "operating_expenses",
        "net_profit",
        "cash_balance",
        "unpaid_invoices",
        "overdue_invoices",
        "taxes_known",
        "pending_validation",
    ),
    "medium": (
        "imported_sales",
        "imported_cogs",
        "imported_profit",
        "imported_margin_pct",
        "posted_revenue",
        "total_expenses",
        "posted_cogs",
        "operating_expenses",
        "gross_profit",
        "net_profit",
        "gross_margin_pct",
        "net_margin_pct",
        "revenue_growth_pct",
        "cash_balance",
        "net_cash_flow",
        "working_capital",
        "cash_forecast_30d",
        "ar_total",
        "ap_total",
        "unpaid_invoices",
        "overdue_invoices",
        "dso_days",
        "dpo_days",
        "budget_variance",
        "taxes_known",
        "pending_validation",
    ),
    "large": (
        "imported_sales",
        "imported_cogs",
        "imported_profit",
        "imported_margin_pct",
        "posted_revenue",
        "total_expenses",
        "posted_cogs",
        "operating_expenses",
        "gross_profit",
        "net_profit",
        "gross_margin_pct",
        "net_margin_pct",
        "ebitda",
        "revenue_growth_pct",
        "cash_balance",
        "cash_inflows",
        "cash_outflows",
        "net_cash_flow",
        "working_capital",
        "current_ratio",
        "quick_ratio",
        "cash_forecast_30d",
        "cash_forecast_60d",
        "cash_forecast_90d",
        "ar_total",
        "ap_total",
        "paid_invoices",
        "unpaid_invoices",
        "overdue_invoices",
        "dso_days",
        "dpo_days",
        "budget_variance",
        "taxes_known",
        "duplicates_detected",
        "anomalies_detected",
        "uncategorized_transactions",
        "pending_validation",
        "pending_reconciliation",
        "multi_entity_consolidation",
    ),
}

DASHBOARD_DEFAULT_ENABLED_KEYS: tuple[str, ...] = (
    "revenue",
    "revenue_growth",
    "orders",
    "active_customers",
    "average_order_value",
    "profit_total",
    "profit_margin",
    "repeat_purchase_rate",
    "lead_conversion_rate",
    "ecommerce_conversion_rate",
    "new_customers",
    "returning_customers",
    "clv_historical",
    "revenue_concentration",
    "return_rate",
    "inventory_turnover",
    "goals_vs_actuals",
    "sales_forecast",
    "data_quality_score",
    "ai_opportunities",
)


class KPIPreferencesService:
    """Persists KPI visibility, ordering, and enterprise presets per user & organization."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _get_or_create_policy(self, company_id: UUID) -> AccountingTenantPolicy:
        policy = self._db.scalar(
            select(AccountingTenantPolicy).where(AccountingTenantPolicy.company_id == company_id)
        )
        if policy is None:
            policy = AccountingTenantPolicy(company_id=company_id, extra_config={})
            self._db.add(policy)
            self._db.flush()
        return policy

    def get_preferences(
        self,
        company_id: UUID,
        user_id: UUID | None,
        module_name: str,
    ) -> dict[str, Any]:
        mod = module_name.strip().lower()
        policy = self._db.scalar(
            select(AccountingTenantPolicy).where(AccountingTenantPolicy.company_id == company_id)
        )
        extra = dict(policy.extra_config or {}) if policy is not None else {}
        root = dict(extra.get("kpi_preferences") or {})
        org_prefs = dict((root.get("org") or {}).get(mod) or {})
        user_prefs = (
            dict(((root.get("users") or {}).get(str(user_id)) or {}).get(mod) or {})
            if user_id is not None
            else {}
        )
        merged = {**org_prefs, **user_prefs}
        default_preset = "medium" if mod == "accounting" else "default"
        preset = str(merged.get("preset") or default_preset)
        stale_pre_v2 = mod == "accounting" and int(merged.get("layout_version") or 1) < KPI_LAYOUT_VERSION
        if stale_pre_v2:
            if preset == "custom":
                preset = "medium"
            merged.pop("enabled_keys", None)
        if mod == "accounting" and preset in ACCOUNTING_PRESET_KEYS and "enabled_keys" not in merged:
            enabled_keys = list(ACCOUNTING_PRESET_KEYS[preset])
        elif mod == "dashboard" and "enabled_keys" not in merged:
            enabled_keys = list(DASHBOARD_DEFAULT_ENABLED_KEYS)
        else:
            enabled_keys = list(merged.get("enabled_keys") or [])
        return {
            "module": mod,
            "preset": preset,
            "enabled_keys": enabled_keys,
            "disabled_keys": [] if stale_pre_v2 else list(merged.get("disabled_keys") or []),
            "order": list(merged.get("order") or []),
            "has_explicit_enabled_keys": bool("enabled_keys" in merged),
            "layout_version": KPI_LAYOUT_VERSION if mod == "accounting" else int(merged.get("layout_version") or 1),
            "scope": "user" if user_prefs else ("organization" if org_prefs else "default"),
        }

    def save_preferences(
        self,
        company_id: UUID,
        user_id: UUID | None,
        module_name: str,
        *,
        preset: str | None = None,
        enabled_keys: list[str] | None = None,
        disabled_keys: list[str] | None = None,
        order: list[str] | None = None,
        apply_to_organization: bool = False,
    ) -> dict[str, Any]:
        mod = module_name.strip().lower()
        policy = self._get_or_create_policy(company_id)
        extra = dict(policy.extra_config or {})
        root = dict(extra.get("kpi_preferences") or {})
        org_bucket = dict(root.get("org") or {})
        users_bucket = dict(root.get("users") or {})

        current = self.get_preferences(company_id, user_id, mod)
        next_preset = preset or current["preset"]

        if mod == "accounting" and preset in ACCOUNTING_PRESET_KEYS and enabled_keys is None:
            explicit_enabled: list[str] | None = None
            next_disabled: list[str] = []
        else:
            explicit_enabled = (
                list(enabled_keys)
                if enabled_keys is not None
                else (current["enabled_keys"] if current.get("has_explicit_enabled_keys") else None)
            )
            next_disabled = list(disabled_keys) if disabled_keys is not None else current["disabled_keys"]

        payload: dict[str, Any] = {
            "preset": next_preset,
            "disabled_keys": next_disabled,
            "order": list(order) if order is not None else current["order"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "layout_version": KPI_LAYOUT_VERSION if mod == "accounting" else 1,
        }
        if explicit_enabled is not None:
            payload["enabled_keys"] = explicit_enabled
        if apply_to_organization or user_id is None:
            org_bucket[mod] = payload
        if user_id is not None:
            u_entry = dict(users_bucket.get(str(user_id)) or {})
            u_entry[mod] = payload
            users_bucket[str(user_id)] = u_entry

        root["org"] = org_bucket
        root["users"] = users_bucket
        extra["kpi_preferences"] = root
        policy.extra_config = extra
        flag_modified(policy, "extra_config")
        self._db.commit()
        return self.get_preferences(company_id, user_id, mod)


# Audit-hygiene counters that only belong on the main executive grid in default mode
# when there are actual findings (> 0); otherwise they stay in kpi_library & Audit tab.
AUDIT_HYGIENE_ZERO_SUPPRESSED_KEYS: frozenset[str] = frozenset({
    "duplicates_detected",
    "anomalies_detected",
    "uncategorized_transactions",
    "pending_reconciliation",
})


def apply_kpi_preferences(
    cards: list[DynamicKPICard],
    prefs: Mapping[str, Any],
    *,
    max_default_visible: int = 6,
) -> tuple[list[DynamicKPICard], list[DynamicKPICard]]:
    """Apply user/org preferences and Dynamic KPI Visibility Engine filtering.

    Returns `(visible_cards, full_library_cards)`:
    - `visible_cards`: ONLY cards with `calculable=True` AND `enabled_by_user=True`, sorted by user `order`.
      When `has_explicit_enabled_keys` is False (default/preset mode without manual toggle overrides),
      automatically selects up to `max_default_visible` (default 6) primary relevant calculable KPIs
      ranked by `priority_rank` so the UI displays 4 to 6 high-signal KPIs without visual clutter.
    - `full_library_cards`: ALL cards (including secondary calculable KPIs and unavailable ones with
      `unavailable_reason_fr/en`) for the customization drawer.
    """
    enabled_set = set(prefs.get("enabled_keys") or [])
    disabled_set = set(prefs.get("disabled_keys") or [])
    custom_order = list(prefs.get("order") or [])
    preset_name = str(prefs.get("preset") or "").strip().lower()
    has_explicit_enabled = bool(prefs.get("has_explicit_enabled_keys", False))
    is_custom_layout = has_explicit_enabled and preset_name in {"custom", ""}
    order_index = {k: idx for idx, k in enumerate(custom_order)}

    enriched: list[DynamicKPICard] = []
    for idx, card in enumerate(cards):
        if card.key in disabled_set:
            user_on = False
        elif enabled_set and is_custom_layout:
            user_on = card.key in enabled_set
        elif enabled_set and not is_custom_layout:
            user_on = card.key in enabled_set
        else:
            user_on = True
        if (
            not is_custom_layout
            and user_on
            and card.key in AUDIT_HYGIENE_ZERO_SUPPRESSED_KEYS
            and card.value is not None
            and float(card.value) == 0.0
        ):
            user_on = False
        card.enabled_by_user = user_on
        # Core Dynamic KPI Visibility Engine invariant:
        # NEVER show a non-calculable KPI card on the main grid, even if toggled ON!
        card.visible = bool(card.calculable and user_on)
        card.order = order_index.get(card.key, 1000 + idx)
        enriched.append(card)

    if not is_custom_layout and max_default_visible > 0:
        calculable_candidates = [c for c in enriched if c.visible]
        if len(calculable_candidates) > max_default_visible:
            ranked_primary = sorted(
                calculable_candidates,
                key=lambda c: (c.priority_rank, c.order),
            )
            primary_keys = {c.key for c in ranked_primary[:max_default_visible]}
            for card in enriched:
                if card.visible and card.key not in primary_keys:
                    card.visible = False
                    card.enabled_by_user = False

    enriched.sort(key=lambda c: c.order)
    visible = [c for c in enriched if c.visible]
    return visible, enriched
