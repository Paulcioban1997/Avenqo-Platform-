"""AVENQO Universal Data Intelligence Engine (Sections 4, 5, 7, 9, 10).

Provides a single deterministic, multi-tenant, multi-currency data intelligence layer
shared across Accounting, Dashboard, and Voice Master.

Supported source adapters:
1. Commerce Connectors (`Shopify`, `WooCommerce`): reads `NormalizedCommerceRecord`
   (`orders`, `refunds`, `products`, `customers`, `inventory`) directly without
   line-item double-counting or flat-CSV field loss.
2. Structured & Non-Tabular Workbooks / Invoices / Documents (`XLSX`, `XLS`, `XLSM`,
   `ODS`, `PDF`, `DOCX`, OCR images): combines `InvoiceExtractionService` cell-provenance
   reports (`FACTURE`, transport sheets, multi-sheet invoices) with shifted-header
   table detection so title banners (`Unnamed: 0`, `FACTURE`) and footer summary rows
   (`Sous-total`, `TPS`, `TVQ`, `Total`) never break column mapping or double-count totals.
3. Tabular Datasets (`CSV`, `TSV`, `Parquet`, `JSON`, standard spreadsheets):
   multilingual semantic column detection + multi-currency `Decimal` normalization.
"""

from __future__ import annotations

from collections import OrderedDict, defaultdict
import copy
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
from pathlib import Path
import re
import threading
import time
from types import SimpleNamespace
from typing import Any, Iterable, Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.ai.tools.business.analytics import parse_business_datetime
from backend.app.models import (
    CommerceConnection,
    CommerceConnectionStatus,
    Dataset,
    NormalizedCommerceRecord,
)
from backend.app.services.accounting_source_scope import (
    AccountingConnectorScope,
    AccountingSourceFilter,
)
from backend.app.services.currency_service import CurrencyService
from backend.app.services.document_extraction import extract_document_bundle
from backend.app.services.dynamic_kpi_engine import (
    TWOPLACES,
    DetectedFinancialDatasetAnalysis,
    SemanticDatasetFinancialAnalyzer,
    normalize_col_token,
    parse_decimal_amount,
    quantize_money,
    quantize_pct,
)
from backend.app.services.invoice_extraction_service import (
    InvoiceExtractionService,
    parse_textual_or_iso_date,
)
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.tenant_rls import release_tenant_connection, supports_rls
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.cleaning import CleaningReport
from shared.ai_engine.dataset_ingestion.prepared_dataset import PreparedCompanyDataset
from shared.ai_engine.dataset_ingestion.profiling import CompanyDatasetProfile
from shared.ai_engine.dataset_ingestion.quality import assess_quality
from shared.ai_engine.dataset_ingestion.readiness import assess_capability_readiness

logger = logging.getLogger(__name__)

# Short-lived, tenant- & version-isolated analysis cache (+ single-flight coalescing) so
# repeated / concurrent dashboard / overview / export calls on a 10k+ row file never trigger
# redundant full-file reparsing or Render 30s HTTP proxy timeouts.
_DATASET_ANALYSIS_CACHE_LOCK = threading.Lock()
_DATASET_ANALYSIS_CACHE: OrderedDict[tuple[Any, ...], tuple[float, DetectedFinancialDatasetAnalysis | None]] = OrderedDict()
_DATASET_ANALYSIS_INFLIGHT: dict[tuple[Any, ...], threading.Event] = {}
_DATASET_ANALYSIS_CACHE_MAXSIZE = 64
_DATASET_ANALYSIS_CACHE_TTL_SECONDS = 300.0


def _cache_get_dataset_analysis_locked(
    key: tuple[Any, ...],
) -> tuple[bool, DetectedFinancialDatasetAnalysis | None]:
    now = time.monotonic()
    entry = _DATASET_ANALYSIS_CACHE.get(key)
    if entry is None:
        return False, None
    ts, val = entry
    if (now - ts) > _DATASET_ANALYSIS_CACHE_TTL_SECONDS:
        _DATASET_ANALYSIS_CACHE.pop(key, None)
        return False, None
    _DATASET_ANALYSIS_CACHE.move_to_end(key)
    return True, copy.deepcopy(val)


def _cache_get_dataset_analysis(
    key: tuple[Any, ...],
) -> tuple[bool, DetectedFinancialDatasetAnalysis | None]:
    with _DATASET_ANALYSIS_CACHE_LOCK:
        return _cache_get_dataset_analysis_locked(key)


def _cache_acquire_or_wait(
    key: tuple[Any, ...],
) -> tuple[bool, DetectedFinancialDatasetAnalysis | None, threading.Event | None]:
    while True:
        with _DATASET_ANALYSIS_CACHE_LOCK:
            hit, val = _cache_get_dataset_analysis_locked(key)
            if hit:
                return True, val, None
            wait_ev = _DATASET_ANALYSIS_INFLIGHT.get(key)
            if wait_ev is None:
                ev = threading.Event()
                _DATASET_ANALYSIS_INFLIGHT[key] = ev
                return False, None, ev
        if not wait_ev.wait(timeout=30.0):
            return False, None, None


def _cache_release_inflight(
    key: tuple[Any, ...] | None,
    ev: threading.Event | None,
) -> None:
    if key is None or ev is None:
        return
    with _DATASET_ANALYSIS_CACHE_LOCK:
        if _DATASET_ANALYSIS_INFLIGHT.get(key) is ev:
            _DATASET_ANALYSIS_INFLIGHT.pop(key, None)
        ev.set()


def _cache_put_dataset_analysis(
    key: tuple[Any, ...],
    val: DetectedFinancialDatasetAnalysis | None,
) -> None:
    with _DATASET_ANALYSIS_CACHE_LOCK:
        _DATASET_ANALYSIS_CACHE[key] = (time.monotonic(), copy.deepcopy(val))
        _DATASET_ANALYSIS_CACHE.move_to_end(key)
        while len(_DATASET_ANALYSIS_CACHE) > _DATASET_ANALYSIS_CACHE_MAXSIZE:
            _DATASET_ANALYSIS_CACHE.popitem(last=False)

_SUMMARY_FOOTER_TOKENS = frozenset({
    "total",
    "grand_total",
    "total_ttc",
    "total_ht",
    "total_general",
    "total_facture",
    "total_a_payer",
    "net_a_payer",
    "montant_du",
    "solde_du",
    "solde_a_payer",
    "balance_due",
    "amount_due",
    "sous_total",
    "subtotal",
    "sub_total",
    "tps",
    "tvq",
    "tva",
    "hst",
    "gst",
    "qst",
    "taxes",
    "total_taxes",
    "remise_totale",
})

_FAST_FOOTER_HINT_RE = re.compile(
    r"(?:^|\b)(?:total|grand|sous|sub|tps|tvq|tva|hst|gst|qst|tax|solde|balance|amount|montant|net|remise)",
    re.IGNORECASE,
)

_SUMMARY_FOOTER_PREFIXES = (
    "total_",
    "sous_total",
    "subtotal",
    "montant_total",
    "solde_a_payer",
    "net_a_payer",
)

_HEADER_CANDIDATE_TOKENS = frozenset({
    "date", "jour", "periode", "client", "customer", "destinataire", "fournisseur",
    "vendor", "supplier", "description", "designation", "service", "produit", "product",
    "article", "item", "voyage", "trajet", "transport", "itineraire", "camion",
    "chauffeur", "facture", "invoice", "commande", "order", "no", "num", "numero",
    "reference", "bon", "bol", "po", "qte", "qty", "quantite", "quantity", "heures",
    "hours", "km", "poids", "prix", "price", "tarif", "taux", "rate", "montant",
    "amount", "sous_total", "subtotal", "total", "tps", "tvq", "tva", "tax", "taxe",
    "devise", "currency", "statut", "status", "debit", "credit", "solde", "balance",
    "compte", "account", "categorie", "category", "departement", "department", "cout", "cost",
})

_VOIDED_ORDER_STATUSES = frozenset({
    "voided", "cancelled", "canceled", "failed", "trash", "rejected",
})


def _strip_gid(raw: Any) -> str:
    text = str(raw or "").strip()
    if "/" in text and text.startswith("gid://"):
        return text.rsplit("/", 1)[-1]
    return text


def _in_period(dt: datetime | None, start: datetime | None, end: datetime | None) -> bool:
    if start is None and end is None:
        return True
    if dt is None:
        return False
    dt_utc = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    if start is not None and dt_utc < start:
        return False
    if end is not None and dt_utc > end:
        return False
    return True


def _parse_any_datetime(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if raw is None:
        return None
    parsed = parse_business_datetime(raw)
    if parsed is not None:
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    iso = parse_textual_or_iso_date(str(raw))
    if iso:
        parsed2 = parse_business_datetime(iso)
        if parsed2 is not None:
            return parsed2 if parsed2.tzinfo is not None else parsed2.replace(tzinfo=timezone.utc)
    return None


def is_summary_footer_row(row: Mapping[str, Any], primary_id_cols: tuple[str, ...] = ()) -> bool:
    """Detect subtotal / tax / grand-total footer rows so line-item sums never double-count."""
    has_footer_candidate = False
    for k, v in row.items():
        if k.startswith("_") or v is None or isinstance(v, (int, float, Decimal)):
            continue
        s = v.strip() if isinstance(v, str) else str(v).strip()
        if not s or len(s) > 80 or not _FAST_FOOTER_HINT_RE.search(s):
            continue
        tok = normalize_col_token(s)
        if tok in _SUMMARY_FOOTER_TOKENS or tok.startswith(_SUMMARY_FOOTER_PREFIXES):
            has_footer_candidate = True
            break

    if not has_footer_candidate:
        return False

    # Preserve data rows carrying an explicit non-summary date identifier (e.g. a product named "Total").
    for id_col in primary_id_cols:
        id_val = row.get(id_col)
        if id_val is not None and str(id_val).strip():
            tok = normalize_col_token(str(id_val))
            if (
                tok
                and tok not in _SUMMARY_FOOTER_TOKENS
                and not any(tok.startswith(st + "_") for st in _SUMMARY_FOOTER_TOKENS)
                and _parse_any_datetime(id_val) is not None
            ):
                return False

    return True


def extract_shifted_header_table_from_sheets(
    sheets: Iterable[Any],
    *,
    coerce_fn: Any | None = None,
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]] | None:
    """Scan worksheet cells to locate shifted table headers (below company/FACTURE banners)
    and return clean tabular rows excluding summary/footer rows (`Sous-total`, `TPS`, `TVQ`, `Total`).
    """
    all_rows: list[dict[str, Any]] = []
    ordered_cols: list[str] = []
    detected_sheets_meta: list[dict[str, Any]] = []
    sheet_list = [s for s in sheets if getattr(s, "cells", None)]
    include_sheet = len(sheet_list) > 1

    for sheet in sheet_list:
        rows_by_idx: dict[int, list[Any]] = defaultdict(list)
        for cell in sheet.cells:
            rows_by_idx[cell.row].append(cell)
        sorted_r = sorted(rows_by_idx.keys())
        if len(sorted_r) < 2:
            continue

        best_header_row: int | None = None
        best_score = 0
        for r_idx in sorted_r[: min(len(sorted_r), 30)]:
            rcells = sorted(rows_by_idx[r_idx], key=lambda c: c.column)
            if len(rcells) < 2:
                continue
            texts: list[str] = []
            sem_hits = 0
            numeric_or_date = 0
            for c in rcells:
                if getattr(c, "uncached_formula", False):
                    continue
                raw = c.cached_value if getattr(c, "cached_value", None) is not None else c.raw_value
                s = str(raw if raw is not None else "").strip()
                if not s:
                    continue
                if isinstance(raw, (int, float, Decimal)) or (
                    parse_decimal_amount(s) is not None and not re.search(r"[A-Za-zÀ-ÿ]", s)
                ):
                    numeric_or_date += 1
                    continue
                if _parse_any_datetime(s) is not None and re.search(r"\d{2,4}", s):
                    numeric_or_date += 1
                    continue
                tok = normalize_col_token(s)
                if not tok:
                    continue
                texts.append(s)
                parts = set(tok.split("_")) | {tok}
                if parts & _HEADER_CANDIDATE_TOKENS:
                    sem_hits += 2
                elif len(tok) <= 32:
                    sem_hits += 1

            if len(texts) >= 2 and numeric_or_date == 0 and len(set(texts)) == len(texts):
                score = sem_hits * 10 + len(texts)
                if score > best_score and sem_hits >= 3:
                    best_score = score
                    best_header_row = r_idx

        if best_header_row is None:
            continue

        header_cells = sorted(rows_by_idx[best_header_row], key=lambda c: c.column)
        headers: dict[int, str] = {}
        used_names: set[str] = set()
        for c in header_cells:
            raw_h = str(c.normalized_value or c.raw_value or f"col_{c.column}").strip()
            if not raw_h:
                raw_h = f"col_{c.column}"
            candidate = raw_h
            suffix_i = 2
            while candidate in used_names:
                candidate = f"{raw_h}_{suffix_i}"
                suffix_i += 1
            used_names.add(candidate)
            headers[c.column] = candidate
            if candidate not in ordered_cols:
                ordered_cols.append(candidate)

        if include_sheet and "_sheet_name" not in ordered_cols:
            ordered_cols.insert(0, "_sheet_name")

        id_cols = tuple(
            h for h in headers.values()
            if normalize_col_token(h) in {"date", "jour", "facture", "no_facture", "invoice", "commande", "voyage"}
        )

        extracted_sheet_rows = 0
        skipped_footer_rows = 0
        for r_idx in sorted_r:
            if r_idx <= best_header_row:
                continue
            row_dict: dict[str, Any] = {}
            if include_sheet:
                row_dict["_sheet_name"] = sheet.sheet_name
            for c in rows_by_idx[r_idx]:
                if c.column not in headers:
                    continue
                col_name = headers[c.column]
                val = None if getattr(c, "uncached_formula", False) else (
                    c.cached_value if getattr(c, "cached_value", None) is not None else c.raw_value
                )
                row_dict[col_name] = coerce_fn(val) if callable(coerce_fn) else val
            if not any(v is not None and str(v).strip() != "" for k, v in row_dict.items() if not k.startswith("_")):
                continue
            if is_summary_footer_row(row_dict, primary_id_cols=id_cols):
                skipped_footer_rows += 1
                continue
            all_rows.append(row_dict)
            extracted_sheet_rows += 1

        if extracted_sheet_rows > 0:
            detected_sheets_meta.append({
                "sheet_name": sheet.sheet_name,
                "header_row": best_header_row,
                "columns": list(headers.values()),
                "data_rows": extracted_sheet_rows,
                "skipped_footer_rows": skipped_footer_rows,
            })

    if not all_rows:
        return None
    return ordered_cols, all_rows, {"shifted_tables": detected_sheets_meta}


class UniversalDataIntelligenceEngine:
    """Unified source adapter & financial/operational analyzer for Connectors, Workbooks, Documents & CSVs."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def analyze_scope(
        self,
        tenant: TenantContext,
        *,
        scope: AccountingSourceFilter,
        company_currency: str = "CAD",
        period_start: datetime | None = None,
        period_end: datetime | None = None,
    ) -> list[DetectedFinancialDatasetAnalysis]:
        if scope is None:
            return []
        if isinstance(scope, frozenset) and not scope:
            return []

        results: list[DetectedFinancialDatasetAnalysis] = []
        handled_dataset_ids: set[UUID] = set()

        # 1. Analyze selected Commerce Connectors directly from NormalizedCommerceRecord
        if isinstance(scope, AccountingConnectorScope) and scope.connection_ids:
            conn_uuids: list[UUID] = []
            for raw_cid in scope.connection_ids:
                try:
                    conn_uuids.append(UUID(str(raw_cid)))
                except (TypeError, ValueError):
                    continue
            if conn_uuids:
                connections = list(
                    self._db.scalars(
                        select(CommerceConnection).where(
                            CommerceConnection.company_id == tenant.company_id,
                            CommerceConnection.id.in_(conn_uuids),
                            CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
                        )
                    ).all()
                )
                for conn in connections:
                    ds_id = RetailSourceService._connection_dataset_id(conn)
                    if ds_id is not None:
                        handled_dataset_ids.add(ds_id)
                    conn_analysis = self.analyze_commerce_connection(
                        tenant,
                        conn,
                        company_currency=company_currency,
                        period_start=period_start,
                        period_end=period_end,
                    )
                    if conn_analysis is not None:
                        results.append(conn_analysis)

        # 2. Analyze remaining standalone Datasets (CSV, XLSX, Transport/Invoice Workbooks, PDFs)
        raw_ds_ids: set[UUID] = set()
        if isinstance(scope, AccountingConnectorScope):
            raw_ds_ids = set(scope.dataset_ids) - handled_dataset_ids
        elif isinstance(scope, frozenset):
            raw_ds_ids = set(scope) - handled_dataset_ids

        if raw_ds_ids:
            ds_ids = list(
                self._db.scalars(
                    select(Dataset.id).where(
                        Dataset.company_id == tenant.company_id,
                        Dataset.id.in_(raw_ds_ids),
                    )
                ).all()
            )
            for ds_id in ds_ids:
                ds = self._db.get(Dataset, ds_id)
                if ds is None:
                    continue
                ds_analysis = self.analyze_dataset(
                    tenant,
                    ds,
                    company_currency=company_currency,
                    period_start=period_start,
                    period_end=period_end,
                    release_db_before_io=True,
                )
                if ds_analysis is not None:
                    results.append(ds_analysis)

        return results

    def analyze_commerce_connection(
        self,
        tenant: TenantContext,
        connection: CommerceConnection,
        *,
        company_currency: str = "CAD",
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        include_demo: bool = False,
    ) -> DetectedFinancialDatasetAnalysis | None:
        stmt = select(NormalizedCommerceRecord).where(
            NormalizedCommerceRecord.company_id == tenant.company_id,
            NormalizedCommerceRecord.connection_id == connection.id,
            NormalizedCommerceRecord.deleted.is_(False),
        )
        if not include_demo:
            stmt = stmt.where(NormalizedCommerceRecord.is_demo.is_(False))

        records = list(self._db.scalars(stmt).all())
        orders_recs = [r for r in records if r.entity_type == "orders"]
        refund_recs = [r for r in records if r.entity_type == "refunds"]
        product_recs = [r for r in records if r.entity_type == "products"]
        customer_recs = [r for r in records if r.entity_type == "customers"]
        inventory_recs = [r for r in records if r.entity_type == "inventory"]

        provider = (connection.provider or "shopify").lower().strip()
        display_name = connection.display_name or connection.external_account_id or provider.title()
        ds_id = RetailSourceService._connection_dataset_id(connection) or connection.id

        # Build verified product cost & retail price lookups + inventory metrics
        unit_costs: dict[str, Decimal] = {}
        retail_prices: dict[str, Decimal] = {}
        product_names_by_key: dict[str, str] = {}
        product_cats_by_key: dict[str, str] = {}
        inventory_by_item_or_sku: dict[str, Decimal] = {}

        for inv in inventory_recs:
            idata = inv.normalized_data or {}
            lvl = parse_decimal_amount(idata.get("inventory_level"))
            if lvl is not None:
                if idata.get("inventory_item_id"):
                    inventory_by_item_or_sku[str(idata["inventory_item_id"])] = lvl
                if idata.get("sku"):
                    inventory_by_item_or_sku[f"sku:{idata['sku']}"] = lvl
                if idata.get("product_id"):
                    inventory_by_item_or_sku[f"prod:{idata['product_id']}"] = lvl

        inventory_units_total = Decimal("0")
        inventory_cost_value = Decimal("0")
        inventory_retail_value = Decimal("0")
        has_any_inventory_qty = False
        has_any_inventory_cost = False
        has_any_inventory_price = False

        for prod in product_recs:
            pdata = prod.normalized_data or {}
            pid = _strip_gid(pdata.get("product_id") or prod.source_record_id)
            pname = str(pdata.get("product_name") or pid or "Produit")
            pcat = str(pdata.get("product_category") or "")
            p_cost = parse_decimal_amount(pdata.get("unit_cost") or pdata.get("cost") or pdata.get("cost_per_item"))
            p_price = parse_decimal_amount(pdata.get("unit_price") or pdata.get("price"))

            for key_cand in (pid, str(prod.source_record_id), f"sku:{pdata.get('sku')}" if pdata.get("sku") else ""):
                if not key_cand:
                    continue
                product_names_by_key[key_cand] = pname
                if pcat:
                    product_cats_by_key[key_cand] = pcat
                if p_cost is not None and p_cost >= Decimal("0"):
                    unit_costs[key_cand] = p_cost
                if p_price is not None and p_price >= Decimal("0"):
                    retail_prices[key_cand] = p_price

            variants = [v for v in (pdata.get("variants") or ()) if isinstance(v, Mapping)]
            if variants:
                for var in variants:
                    vid = _strip_gid(var.get("variant_id"))
                    vsku = str(var.get("sku") or "")
                    v_inv_id = str(var.get("inventory_item_id") or "")
                    v_cost = parse_decimal_amount(var.get("unit_cost") or var.get("cost")) or p_cost
                    v_price = parse_decimal_amount(var.get("unit_price") or var.get("price")) or p_price
                    for k_v in (vid, str(var.get("variant_id") or ""), f"sku:{vsku}" if vsku else ""):
                        if not k_v:
                            continue
                        product_names_by_key.setdefault(k_v, pname)
                        if pcat:
                            product_cats_by_key.setdefault(k_v, pcat)
                        if v_cost is not None and v_cost >= Decimal("0"):
                            unit_costs[k_v] = v_cost
                        if v_price is not None and v_price >= Decimal("0"):
                            retail_prices[k_v] = v_price

                    qty_stock = (
                        inventory_by_item_or_sku.get(v_inv_id)
                        if v_inv_id in inventory_by_item_or_sku
                        else inventory_by_item_or_sku.get(f"sku:{vsku}")
                        if f"sku:{vsku}" in inventory_by_item_or_sku
                        else parse_decimal_amount(var.get("inventory_level"))
                    )
                    if qty_stock is not None:
                        has_any_inventory_qty = True
                        pos_qty = max(Decimal("0"), qty_stock)
                        inventory_units_total += pos_qty
                        if v_cost is not None:
                            has_any_inventory_cost = True
                            inventory_cost_value += pos_qty * v_cost
                        if v_price is not None:
                            has_any_inventory_price = True
                            inventory_retail_value += pos_qty * v_price
            else:
                psku = str(pdata.get("sku") or "")
                qty_stock = (
                    inventory_by_item_or_sku.get(f"sku:{psku}")
                    if psku and f"sku:{psku}" in inventory_by_item_or_sku
                    else inventory_by_item_or_sku.get(f"prod:{pid}")
                    if f"prod:{pid}" in inventory_by_item_or_sku
                    else parse_decimal_amount(pdata.get("inventory_level") or pdata.get("stock_quantity"))
                )
                if qty_stock is not None:
                    has_any_inventory_qty = True
                    pos_qty = max(Decimal("0"), qty_stock)
                    inventory_units_total += pos_qty
                    if p_cost is not None:
                        has_any_inventory_cost = True
                        inventory_cost_value += pos_qty * p_cost
                    if p_price is not None:
                        has_any_inventory_price = True
                        inventory_retail_value += pos_qty * p_price

        if not has_any_inventory_qty and inventory_recs:
            for inv in inventory_recs:
                lvl = parse_decimal_amount((inv.normalized_data or {}).get("inventory_level"))
                if lvl is not None:
                    has_any_inventory_qty = True
                    inventory_units_total += max(Decimal("0"), lvl)

        # Inspect currencies across non-voided orders & refunds
        found_currencies: list[str] = []
        for orec in orders_recs:
            odata = orec.normalized_data or {}
            c_code = str(odata.get("currency") or "").strip().upper()
            if c_code and c_code not in found_currencies:
                found_currencies.append(c_code)
        for rrec in refund_recs:
            rdata = rrec.normalized_data or {}
            c_code = str(rdata.get("currency") or "").strip().upper()
            if c_code and c_code not in found_currencies:
                found_currencies.append(c_code)

        base_curr = (company_currency or "CAD").strip().upper()
        if len(found_currencies) == 1:
            display_currency = found_currencies[0]
            currency_confirmed = True
            currency_prov = f"connector_{provider}_explicit"
        elif len(found_currencies) > 1:
            display_currency = base_curr
            currency_confirmed = True
            currency_prov = f"multi_currency_converted({','.join(found_currencies)}->{base_curr})"
        else:
            display_currency = base_curr
            currency_confirmed = bool(orders_recs)
            currency_prov = "company_default"

        curr_svc = CurrencyService()
        rates_used: dict[str, float] = {}

        def _conv(amount: Decimal, raw_curr: str | None) -> Decimal:
            rc = (raw_curr or display_currency).strip().upper()
            if not rc or rc == display_currency:
                return amount
            rate = Decimal(str(curr_svc.get_rate(rc, display_currency)))
            rates_used[f"{rc}->{display_currency}"] = float(rate)
            return (amount * rate).quantize(TWOPLACES, rounding=ROUND_HALF_UP)

        seen_order_ids: set[str] = set()
        seen_refund_ids: set[str] = set()
        duplicate_orders = 0

        gross_orders_total = Decimal("0")
        subtotal_orders_total = Decimal("0")
        tax_orders_total = Decimal("0")
        discount_orders_total = Decimal("0")
        shipping_orders_total = Decimal("0")
        refund_gross_total = Decimal("0")
        verified_cogs_total = Decimal("0")
        processing_fees_total = Decimal("0")
        has_any_verified_cogs = False
        has_any_processing_fee = False

        all_dates: list[datetime] = []
        valid_orders_in_period = 0
        returned_order_keys: set[str] = set()
        customer_orders: dict[str, set[str]] = defaultdict(set)
        customer_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        customer_first_dt: dict[str, datetime] = {}
        product_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        product_profit: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        product_orders: dict[str, int] = defaultdict(int)
        cat_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        cat_profit: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_profit: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_orders: dict[str, set[str]] = defaultdict(set)
        order_currency_by_ext: dict[str, str] = {}
        sample_orders_provenance: list[dict[str, Any]] = []

        for orec in orders_recs:
            odata = orec.normalized_data or {}
            ext_id = _strip_gid(
                odata.get("shopify_order_gid")
                or odata.get("source_order_id")
                or orec.source_record_id
                or odata.get("order_id")
            )
            if not ext_id:
                continue
            if ext_id in seen_order_ids:
                duplicate_orders += 1
                continue
            seen_order_ids.add(ext_id)

            raw_status = str(
                odata.get("financial_status")
                or odata.get("payment_status")
                or odata.get("status")
                or ""
            ).strip().lower()
            if raw_status in _VOIDED_ORDER_STATUSES:
                continue

            odt = _parse_any_datetime(
                odata.get("order_timestamp")
                or odata.get("created_at")
                or odata.get("processed_at")
                or odata.get("date_created")
                or orec.source_updated_at
            )
            if odt is not None:
                all_dates.append(odt)

            ord_curr = str(odata.get("currency") or display_currency).strip().upper()
            order_currency_by_ext[ext_id] = ord_curr
            if odata.get("shopify_order_gid"):
                order_currency_by_ext[str(odata["shopify_order_gid"])] = ord_curr

            cust_id = str(
                odata.get("customer_id")
                or odata.get("customer_email")
                or (odata.get("customer") or {}).get("id")
                or (odata.get("customer") or {}).get("email")
                or ""
            ).strip()
            if cust_id and odt is not None:
                prev_dt = customer_first_dt.get(cust_id)
                if prev_dt is None or odt < prev_dt:
                    customer_first_dt[cust_id] = odt

            # Process embedded refunds on this order (filtered by refund date if available, else order date)
            for idx_ref, emb_ref in enumerate(odata.get("refunds") or ()):
                if not isinstance(emb_ref, Mapping):
                    continue
                ref_id = _strip_gid(emb_ref.get("id") or emb_ref.get("refund_id") or f"{ext_id}-emb-{idx_ref + 1}")
                if ref_id in seen_refund_ids:
                    continue
                seen_refund_ids.add(ref_id)
                ref_dt = _parse_any_datetime(
                    emb_ref.get("refund_timestamp")
                    or emb_ref.get("processed_at")
                    or emb_ref.get("processedAt")
                    or emb_ref.get("created_at")
                    or emb_ref.get("createdAt")
                ) or odt
                if not _in_period(ref_dt, period_start, period_end):
                    continue
                ref_amt_raw = (
                    emb_ref.get("refund_amount")
                    or emb_ref.get("amount")
                    or ((emb_ref.get("totalRefundedSet") or {}).get("shopMoney") or {}).get("amount")
                )
                ref_dec = parse_decimal_amount(ref_amt_raw) or Decimal("0")
                if ref_dec > Decimal("0"):
                    refund_gross_total += _conv(ref_dec, emb_ref.get("currency") or ord_curr)
                    returned_order_keys.add(ext_id)

            if not _in_period(odt, period_start, period_end):
                continue

            gross_raw = parse_decimal_amount(
                odata.get("total_amount")
                if odata.get("total_amount") is not None
                else (odata.get("total_price") if odata.get("total_price") is not None else odata.get("total"))
            ) or Decimal("0")
            tax_raw = parse_decimal_amount(
                odata.get("tax_amount") if odata.get("tax_amount") is not None else odata.get("total_tax")
            ) or Decimal("0")
            disc_raw = parse_decimal_amount(
                odata.get("discount_amount") if odata.get("discount_amount") is not None else odata.get("total_discounts")
            ) or Decimal("0")
            ship_raw = parse_decimal_amount(
                odata.get("shipping_amount") if odata.get("shipping_amount") is not None else odata.get("total_shipping")
            ) or Decimal("0")
            sub_raw = parse_decimal_amount(
                odata.get("subtotal_amount")
                if odata.get("subtotal_amount") is not None
                else (odata.get("subtotal_price") if odata.get("subtotal_price") is not None else odata.get("subtotal"))
            )
            if sub_raw is None:
                sub_raw = max(Decimal("0"), gross_raw - tax_raw - ship_raw)

            gross_c = _conv(gross_raw, ord_curr)
            sub_c = _conv(sub_raw, ord_curr)
            tax_c = _conv(tax_raw, ord_curr)
            disc_c = _conv(disc_raw, ord_curr)
            ship_c = _conv(ship_raw, ord_curr)

            gross_orders_total += gross_c
            subtotal_orders_total += sub_c
            tax_orders_total += tax_c
            discount_orders_total += disc_c
            shipping_orders_total += ship_c
            valid_orders_in_period += 1

            if len(sample_orders_provenance) < 10:
                sample_orders_provenance.append({
                    "order_id": str(odata.get("order_id") or odata.get("order_number") or ext_id),
                    "date": odt.isoformat() if odt else None,
                    "gross_amount": quantize_money(gross_c),
                    "subtotal_amount": quantize_money(sub_c),
                    "tax_amount": quantize_money(tax_c),
                    "currency": display_currency,
                    "source_currency": ord_curr,
                    "financial_status": raw_status or "synced",
                })

            if cust_id:
                customer_orders[cust_id].add(ext_id)
                customer_sales[cust_id] += gross_c

            fee_raw = parse_decimal_amount(odata.get("processing_fee") or odata.get("gateway_fee"))
            if fee_raw is not None and fee_raw > Decimal("0"):
                has_any_processing_fee = True
                processing_fees_total += _conv(fee_raw, ord_curr)

            lines = [li for li in (odata.get("line_items") or ()) if isinstance(li, Mapping)]
            order_cogs = Decimal("0")
            order_has_cogs = False
            explicit_order_cogs = parse_decimal_amount(odata.get("total_cogs") or odata.get("cogs"))
            if explicit_order_cogs is not None and explicit_order_cogs >= Decimal("0"):
                order_cogs = _conv(explicit_order_cogs, ord_curr)
                order_has_cogs = True

            for li in lines:
                l_qty = parse_decimal_amount(li.get("quantity")) or Decimal("1")
                l_tot_raw = parse_decimal_amount(li.get("line_total"))
                if l_tot_raw is None:
                    u_p = parse_decimal_amount(li.get("unit_price")) or Decimal("0")
                    l_tot_raw = u_p * l_qty
                l_tot = _conv(l_tot_raw, ord_curr)

                l_pid = _strip_gid(li.get("product_id"))
                l_vid = _strip_gid(li.get("variant_id"))
                l_sku = str(li.get("sku") or "")
                pname = str(
                    li.get("product_name")
                    or product_names_by_key.get(l_vid)
                    or product_names_by_key.get(l_pid)
                    or (product_names_by_key.get(f"sku:{l_sku}") if l_sku else None)
                    or l_sku
                    or l_pid
                    or "Article"
                )
                pcat = str(
                    li.get("product_category")
                    or product_cats_by_key.get(l_vid)
                    or product_cats_by_key.get(l_pid)
                    or ""
                )
                product_sales[pname] += l_tot
                product_orders[pname] += 1
                if pcat:
                    cat_sales[pcat] += l_tot

                li_unit_cost = (
                    parse_decimal_amount(li.get("unit_cost") or li.get("cost"))
                    or unit_costs.get(l_vid)
                    or unit_costs.get(l_pid)
                    or (unit_costs.get(f"sku:{l_sku}") if l_sku else None)
                )
                if li_unit_cost is not None:
                    li_cost = _conv(li_unit_cost * l_qty, ord_curr)
                    if explicit_order_cogs is None:
                        order_cogs += li_cost
                        order_has_cogs = True
                    product_profit[pname] += l_tot - li_cost
                    if pcat:
                        cat_profit[pcat] += l_tot - li_cost

            if order_has_cogs:
                has_any_verified_cogs = True
                verified_cogs_total += order_cogs

            if odt is not None:
                ym = f"{odt.year:04d}-{odt.month:02d}"
                monthly_sales[ym] += gross_c
                monthly_orders[ym].add(ext_id)
                if order_has_cogs:
                    monthly_profit[ym] += sub_c - order_cogs

        # Process standalone refunds (`entity_type == "refunds"`), deduplicating against embedded refunds
        for rrec in refund_recs:
            rdata = rrec.normalized_data or {}
            ref_id = _strip_gid(rdata.get("refund_id") or rrec.source_record_id)
            if not ref_id or ref_id in seen_refund_ids:
                continue
            seen_refund_ids.add(ref_id)
            ref_dt = _parse_any_datetime(
                rdata.get("refund_timestamp")
                or rdata.get("processed_at")
                or rdata.get("created_at")
                or rrec.source_updated_at
            )
            if ref_dt is not None:
                all_dates.append(ref_dt)
            if not _in_period(ref_dt, period_start, period_end):
                continue
            ord_link = _strip_gid(
                rdata.get("shopify_order_gid")
                or rdata.get("source_order_id")
                or rdata.get("order_id")
            )
            ref_curr = (
                str(rdata.get("currency") or "").strip().upper()
                or order_currency_by_ext.get(ord_link, "")
                or display_currency
            )
            ref_dec = parse_decimal_amount(rdata.get("refund_amount") or rdata.get("amount")) or Decimal("0")
            if ref_dec > Decimal("0"):
                ref_c = _conv(ref_dec, ref_curr)
                refund_gross_total += ref_c
                if ord_link:
                    returned_order_keys.add(ord_link)
                if ref_dt is not None:
                    ym = f"{ref_dt.year:04d}-{ref_dt.month:02d}"
                    monthly_sales[ym] = max(Decimal("0"), monthly_sales[ym] - ref_c)

        # Net commercial sales: align with Dashboard (`gross_orders_total - refund_gross_total`)
        # when orders exist; if connected store has 0 orders in DB, sales_total is None unless
        # orders existed historically outside the selected period (in which case 0.00 is genuine!).
        has_any_orders_ever = len(orders_recs) > 0
        net_sales: Decimal | None
        gross_sales_out: Decimal | None
        if has_any_orders_ever:
            gross_sales_out = gross_orders_total
            net_sales = max(Decimal("0"), gross_orders_total - refund_gross_total)
        else:
            gross_sales_out = None
            net_sales = None

        profit_out: Decimal | None = None
        if has_any_verified_cogs and net_sales is not None:
            profit_out = subtotal_orders_total - refund_gross_total - verified_cogs_total - processing_fees_total

        distinct_orders_out: int | None = valid_orders_in_period if has_any_orders_ever else (0 if customer_recs or product_recs else None)
        distinct_customers_out: int | None = (
            len(customer_orders)
            if has_any_orders_ever
            else (len(customer_recs) if customer_recs else None)
        )
        distinct_products_out: int | None = len(product_recs) if product_recs else (len(product_orders) or None)

        repeat_customers = sum(1 for ords in customer_orders.values() if len(ords) >= 2) if customer_orders else (0 if has_any_orders_ever else None)
        new_customers: int | None = None
        if customer_orders:
            if period_start is not None:
                new_customers = sum(
                    1 for cid in customer_orders
                    if customer_first_dt.get(cid) is not None and customer_first_dt[cid] >= period_start
                )
            else:
                new_customers = sum(1 for ords in customer_orders.values() if len(ords) == 1)

        top_5_cust_share: Decimal | None = None
        if customer_sales and gross_orders_total > Decimal("0") and len(customer_sales) >= 2:
            top5 = sum(sorted(customer_sales.values(), reverse=True)[:5], Decimal("0"))
            top_5_cust_share = (top5 / gross_orders_total) * Decimal("100")

        top_prod_share: Decimal | None = None
        if product_sales and gross_orders_total > Decimal("0") and len(product_sales) >= 2:
            top_prod_share = (max(product_sales.values()) / sum(product_sales.values(), Decimal("0"))) * Decimal("100")

        profitable_products: list[dict[str, Any]] = []
        loss_making_products: list[dict[str, Any]] = []
        if has_any_verified_cogs and product_profit:
            for pname, pval in sorted(product_profit.items(), key=lambda kv: kv[1], reverse=True)[:10]:
                sval = product_sales.get(pname, Decimal("0"))
                margin = quantize_pct((pval / sval) * Decimal("100")) if sval > Decimal("0") else None
                entry = {
                    "product": pname,
                    "profit": quantize_money(pval),
                    "sales": quantize_money(sval),
                    "margin_pct": margin,
                    "rows": product_orders[pname],
                }
                if pval > Decimal("0"):
                    profitable_products.append(entry)
                elif pval < Decimal("0"):
                    loss_making_products.append(entry)

        dept_list: list[dict[str, Any]] = []
        for cname, c_sales in sorted(cat_sales.items(), key=lambda kv: kv[1], reverse=True)[:12]:
            c_prof = cat_profit.get(cname) if has_any_verified_cogs else None
            dept_list.append({
                "department": cname,
                "sales": quantize_money(c_sales),
                "profit": quantize_money(c_prof) if c_prof is not None else None,
                "expenses": None,
                "margin_pct": quantize_pct((c_prof / c_sales) * Decimal("100")) if (c_prof is not None and c_sales > Decimal("0")) else None,
            })

        monthly_series: list[dict[str, Any]] = []
        for ym in sorted(set(monthly_sales) | set(monthly_orders)):
            monthly_series.append({
                "period": ym,
                "sales": quantize_money(monthly_sales[ym]),
                "profit": quantize_money(monthly_profit[ym]) if has_any_verified_cogs else None,
                "expenses": quantize_money(verified_cogs_total) if (has_any_verified_cogs and len(monthly_sales) == 1) else None,
                "orders": len(monthly_orders[ym]),
            })

        inv_val_out: Decimal | None = None
        inv_val_basis = "none"
        if has_any_inventory_cost:
            inv_val_out = _conv(inventory_cost_value, found_currencies[0] if len(found_currencies) == 1 else base_curr)
            inv_val_basis = "verified_unit_cost"
        elif has_any_inventory_price and inventory_retail_value > Decimal("0"):
            inv_val_out = _conv(inventory_retail_value, found_currencies[0] if len(found_currencies) == 1 else base_curr)
            inv_val_basis = "catalog_retail_price"

        detected_cols: dict[str, str] = {"source_provider": provider}
        if has_any_orders_ever:
            detected_cols.update({
                "order_id": "NormalizedCommerceRecord.orders.order_id",
                "sales_amount": "NormalizedCommerceRecord.orders.total_amount",
                "tax_amount": "NormalizedCommerceRecord.orders.tax_amount",
                "discount_amount": "NormalizedCommerceRecord.orders.discount_amount",
                "date": "NormalizedCommerceRecord.orders.order_timestamp",
                "currency": "NormalizedCommerceRecord.orders.currency",
            })
        if customer_orders or customer_recs:
            detected_cols["customer_id"] = "NormalizedCommerceRecord.customers.customer_id"
        if product_recs:
            detected_cols["product_name"] = "NormalizedCommerceRecord.products.product_name"
        if has_any_inventory_qty:
            detected_cols["inventory_qty"] = "NormalizedCommerceRecord.inventory.inventory_level"

        natures = ["ecommerce_connector"]
        if has_any_orders_ever:
            natures.append("commercial_sales")
        if has_any_inventory_qty:
            natures.append("inventory")

        return DetectedFinancialDatasetAnalysis(
            dataset_id=str(ds_id),
            dataset_name=display_name,
            source_format=f"connector:{provider}",
            source_natures=natures,
            row_count=valid_orders_in_period if has_any_orders_ever else len(product_recs),
            detected_columns=detected_cols,
            currency=display_currency,
            currency_confirmed=currency_confirmed,
            currency_provenance=currency_prov,
            currencies_found=found_currencies,
            min_date=min(all_dates) if all_dates else None,
            max_date=max(all_dates) if all_dates else None,
            distinct_orders=distinct_orders_out,
            distinct_customers=distinct_customers_out,
            distinct_products=distinct_products_out,
            distinct_entities=[display_name],
            duplicate_rows_count=duplicate_orders,
            missing_cells_ratio=0.0,
            sales_total=net_sales,
            gross_sales_total=gross_sales_out,
            profit_total=profit_out,
            cost_total=verified_cogs_total if has_any_verified_cogs else None,
            expense_total=processing_fees_total if has_any_processing_fee else None,
            tax_total=tax_orders_total if has_any_orders_ever else None,
            discount_total=discount_orders_total if (has_any_orders_ever and discount_orders_total > Decimal("0")) else None,
            shipping_total=shipping_orders_total if (has_any_orders_ever and shipping_orders_total > Decimal("0")) else None,
            refund_total=refund_gross_total if (has_any_orders_ever or refund_recs) else None,
            inventory_units_total=inventory_units_total if has_any_inventory_qty else None,
            inventory_value_total=inv_val_out,
            returned_orders_count=len(returned_order_keys) if has_any_orders_ever else None,
            repeat_customers_count=repeat_customers,
            new_customers_count=new_customers,
            top_5_customer_share_pct=top_5_cust_share,
            top_product_share_pct=top_prod_share,
            profitable_products=profitable_products,
            loss_making_products=loss_making_products,
            department_profitability=dept_list,
            monthly_series=monthly_series,
            provenance_details={
                "adapter": "commerce_connector_normalized",
                "provider": provider,
                "connection_id": str(connection.id),
                "source_name": display_name,
                "last_synchronized_at": connection.last_successful_sync.isoformat() if connection.last_successful_sync else None,
                "entity_counts": {
                    "orders_total": len(orders_recs),
                    "orders_in_period": valid_orders_in_period,
                    "refunds": len(seen_refund_ids),
                    "products": len(product_recs),
                    "customers": len(customer_recs),
                    "inventory_items": len(inventory_recs),
                },
                "gross_orders_total": quantize_money(gross_orders_total) if has_any_orders_ever else None,
                "subtotal_orders_total": quantize_money(subtotal_orders_total) if has_any_orders_ever else None,
                "refund_gross_total": quantize_money(refund_gross_total) if (has_any_orders_ever or refund_recs) else None,
                "net_sales_formula": "gross_orders_total - refund_gross_total",
                "inventory_valuation_basis": inv_val_basis,
                "cogs_verified": has_any_verified_cogs,
                "exchange_rates_applied": rates_used,
                "sample_orders": sample_orders_provenance,
            },
        )

    def analyze_dataset(
        self,
        tenant: TenantContext,
        dataset: Dataset,
        *,
        company_currency: str = "CAD",
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        release_db_before_io: bool = False,
    ) -> DetectedFinancialDatasetAnalysis | None:
        from backend.app.dependencies.datasets import (
            get_company_dataset_ingestion_service,
            get_data_import_policy,
        )

        # Snapshot ORM fields before releasing Postgres transactions ahead of disk I/O
        ds_id = dataset.id
        ds_name = str(dataset.name or "")
        ds_type = str(dataset.type or "")
        ds_uploaded_at = dataset.uploaded_at
        ds_stub = SimpleNamespace(
            id=ds_id,
            name=ds_name,
            type=ds_type,
            uploaded_at=ds_uploaded_at,
        )

        ingestion = get_company_dataset_ingestion_service(
            db=self._db,
            quota=get_data_import_policy(self._db),
            dispatcher=None,
        )
        base_ingestion = getattr(ingestion, "_ingestion", ingestion)

        schema_json = (
            dataset.profile.schema_json
            if (dataset.profile is not None and isinstance(dataset.profile.schema_json, dict))
            else {}
        )
        workbook_meta = schema_json.get("workbook_extraction") if isinstance(schema_json, dict) else None
        inv_meta = (
            workbook_meta.get("invoice_extraction")
            if isinstance(workbook_meta, dict) and isinstance(workbook_meta.get("invoice_extraction"), dict)
            else None
        )

        rows: list[dict[str, Any]] = []
        cols: list[str] = []
        existing_canon: dict[str, str] = {}
        if dataset.mapping and isinstance(dataset.mapping.mapping_json, dict):
            existing_canon = dict(dataset.mapping.mapping_json.get("accepted") or {})

        versions_list = getattr(dataset, "versions", None)
        current_ver_num: int | None = None
        if isinstance(versions_list, list):
            curr_ver = next((v for v in versions_list if getattr(v, "is_current", False)), None)
            if curr_ver is not None:
                current_ver_num = int(getattr(curr_ver, "version_number", 0) or 0)
        cache_key: tuple[Any, ...] | None = None
        inflight_ev: threading.Event | None = None
        if current_ver_num is not None:
            cache_key = (
                str(tenant.company_id),
                str(ds_id),
                current_ver_num,
                str(getattr(dataset, "updated_at", None) or ""),
                str(getattr(dataset, "rows_count", None) or ""),
                json.dumps(existing_canon, sort_keys=True),
                str(company_currency or "").upper(),
                period_start.isoformat() if period_start else "",
                period_end.isoformat() if period_end else "",
            )
            hit, cached_analysis, inflight_ev = _cache_acquire_or_wait(cache_key)
            if hit:
                if release_db_before_io and supports_rls(self._db):
                    release_tenant_connection(self._db)
                return cached_analysis

        try:
            return self._analyze_dataset_uncached(
                tenant=tenant,
                dataset=dataset,
                ds_id=ds_id,
                ds_name=ds_name,
                ds_type=ds_type,
                ds_stub=ds_stub,
                ingestion=ingestion,
                base_ingestion=base_ingestion,
                schema_json=schema_json,
                inv_meta=inv_meta,
                existing_canon=existing_canon,
                cache_key=cache_key,
                company_currency=company_currency,
                period_start=period_start,
                period_end=period_end,
                release_db_before_io=release_db_before_io,
            )
        finally:
            _cache_release_inflight(cache_key, inflight_ev)

    def _analyze_dataset_uncached(
        self,
        *,
        tenant: TenantContext,
        dataset: Dataset,
        ds_id: UUID,
        ds_name: str,
        ds_type: str,
        ds_stub: Any,
        ingestion: Any,
        base_ingestion: Any,
        schema_json: dict[str, Any],
        inv_meta: dict[str, Any] | None,
        existing_canon: dict[str, str],
        cache_key: tuple[Any, ...] | None,
        company_currency: str,
        period_start: datetime | None,
        period_end: datetime | None,
        release_db_before_io: bool,
    ) -> DetectedFinancialDatasetAnalysis | None:
        rows: list[dict[str, Any]] = []
        cols: list[str] = []
        raw_suffix = Path(ds_name).suffix.lower() or (
            f".{ds_type.strip().lower().lstrip('.')}" if ds_type else ""
        )
        is_doc_or_workbook = raw_suffix in {
            ".xlsx", ".xlsm", ".xls", ".ods", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp",
        }
        resolve_raw_fn = getattr(base_ingestion, "_resolve_raw_artifact_path", None) or getattr(
            base_ingestion, "_resolve_raw_source_path", None
        )
        resolved_raw_path: Path | None = None
        if is_doc_or_workbook and callable(resolve_raw_fn):
            try:
                cand_path = resolve_raw_fn(dataset)
                if isinstance(cand_path, Path):
                    resolved_raw_path = cand_path
            except Exception:
                resolved_raw_path = None

        try:
            raw_rows = ingestion.get_cleaned_rows(
                tenant,
                ds_id,
                release_connection_before_read=release_db_before_io,
            )
            rows = [r if isinstance(r, dict) else dict(r) for r in raw_rows]
        except TypeError:
            # Test doubles stubbing get_cleaned_rows(tenant, dataset_id) with 2 args
            try:
                rows = [r if isinstance(r, dict) else dict(r) for r in ingestion.get_cleaned_rows(tenant, ds_id)]
            except Exception:
                rows = []
        except Exception:
            try:
                ds_for_reload: Dataset | None = dataset
                if release_db_before_io:
                    ds_for_reload = self._db.get(Dataset, ds_id)
                if ds_for_reload is not None:
                    rows = [r if isinstance(r, dict) else dict(r) for r in ingestion._reload_current_version_rows(ds_for_reload)]
                if release_db_before_io and supports_rls(self._db):
                    release_tenant_connection(self._db)
            except Exception as exc:
                logger.warning("Could not load rows for dataset %s: %s", ds_id, type(exc).__name__)
                rows = []

        if rows:
            cols = list(rows[0].keys())
        elif isinstance(schema_json, dict):
            cols = [
                str(c.get("name"))
                for c in (schema_json.get("columns") or [])
                if isinstance(c, dict) and c.get("name")
            ]

        # Check if standard rows have broken/unmapped headers (e.g. `Unnamed: 0`, `col_A`, `FACTURE`)
        unnamed_like = sum(
            1
            for c in cols
            if c.lower().startswith("unnamed:") or re.fullmatch(r"col_[a-z0-9]+", c.lower())
        )
        headers_look_non_tabular = bool(
            not cols
            or (len(cols) > 0 and unnamed_like >= max(1, len(cols) // 2))
            or any(normalize_col_token(c) == "facture" and unnamed_like >= 1 for c in cols)
        )

        bundle: Any = None
        if (headers_look_non_tabular or inv_meta is None) and is_doc_or_workbook:
            inspect_fn = getattr(ingestion, "inspect_workbook_or_document", None) or getattr(
                base_ingestion, "inspect_workbook_or_document", None
            )
            if callable(inspect_fn):
                try:
                    inspected = inspect_fn(tenant, ds_id)
                    if isinstance(inspected, tuple) and len(inspected) == 2:
                        bundle, report = inspected
                        to_dict_fn = getattr(report, "to_dict", None)
                        if inv_meta is None and callable(to_dict_fn):
                            raw_meta = to_dict_fn()
                            if isinstance(raw_meta, dict):
                                inv_meta = raw_meta
                except Exception as exc:
                    logger.debug("inspect_workbook_or_document skipped for %s: %s", ds_id, type(exc).__name__)
            if bundle is None and resolved_raw_path is not None and resolved_raw_path.is_file():
                suffix = resolved_raw_path.suffix.lower()
                if suffix in {".xlsx", ".xlsm", ".xls", ".ods", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}:
                    try:
                        bundle = extract_document_bundle(ds_name or resolved_raw_path.name, resolved_raw_path.read_bytes())
                        if inv_meta is None:
                            inv_meta = InvoiceExtractionService().extract_from_bundle(bundle).to_dict()
                    except Exception as exc:
                        logger.debug("Bundle inspection skipped for %s: %s", ds_id, type(exc).__name__)

        if release_db_before_io and supports_rls(self._db):
            release_tenant_connection(self._db)

        has_tabular_date_or_id = any(
            normalize_col_token(c) in {
                "date", "order_date", "transaction_date", "invoice_date", "issue_date",
                "order_id", "order_number", "no_facture", "numero_facture", "invoice_number",
            }
            for c in cols
        )
        # Priority 1: Prefer verified invoice cell extraction on non-tabular layouts OR single-invoice
        # sheets (e.g. `Facture simple` where shifted-header row 6 lacks invoice-date/order columns
        # and Subtotal/Total footer rows live outside the line-item columns).
        if inv_meta and int(inv_meta.get("invoice_count") or 0) > 0 and (
            headers_look_non_tabular
            or (bool(inv_meta.get("certified_grounding")) and not has_tabular_date_or_id)
        ):
            inv_analysis = self._analysis_from_invoice_report(
                dataset=ds_stub,
                inv_meta=inv_meta,
                company_currency=company_currency,
                period_start=period_start,
                period_end=period_end,
            )
            if inv_analysis is not None:
                if cache_key is not None:
                    _cache_put_dataset_analysis(cache_key, inv_analysis)
                return inv_analysis

        # Priority 2: If worksheet has a shifted table header (e.g. transport log / register below title banner)
        shifted_meta: dict[str, Any] = {}
        if headers_look_non_tabular and bundle is not None and getattr(bundle, "sheets", None):
            loader_obj = getattr(base_ingestion, "_loader", None)
            shifted = extract_shifted_header_table_from_sheets(
                bundle.sheets,
                coerce_fn=getattr(loader_obj, "_coerce", None),
            )
            if shifted is not None:
                cols, rows, shifted_meta = shifted
                existing_canon = {}

        # Filter out footer summary rows (`Total`, `Sous-total`) from tabular sheets so totals never double-count
        if rows and cols:
            detected_preview = SemanticDatasetFinancialAnalyzer.detect_columns(
                cols, rows, existing_canonical=existing_canon
            )
            id_cols = tuple(
                detected_preview[k]
                for k in ("date", "order_id", "invoice_number")
                if k in detected_preview
            )
            cleaned_tabular_rows = [
                r for r in rows if not is_summary_footer_row(r, primary_id_cols=id_cols)
            ]
            if cleaned_tabular_rows:
                rows = cleaned_tabular_rows

        if not rows and not cols:
            if inv_meta and int(inv_meta.get("invoice_count") or 0) > 0:
                res_inv = self._analysis_from_invoice_report(
                    dataset=ds_stub,
                    inv_meta=inv_meta,
                    company_currency=company_currency,
                    period_start=period_start,
                    period_end=period_end,
                )
                if cache_key is not None:
                    _cache_put_dataset_analysis(cache_key, res_inv)
                return res_inv
            if cache_key is not None:
                _cache_put_dataset_analysis(cache_key, None)
            return None

        analysis = SemanticDatasetFinancialAnalyzer.analyze_rows(
            dataset_id=str(ds_id),
            dataset_name=ds_name,
            source_format=ds_type or Path(ds_name).suffix.lstrip(".") or "csv",
            columns=cols,
            rows=rows[:50000],
            company_default_currency=company_currency,
            existing_canonical=existing_canon,
            period_start=period_start,
            period_end=period_end,
        )

        # Fallback: if tabular analysis found zero financial columns on an Excel/PDF invoice, use InvoiceExtractionReport
        if (
            analysis.sales_total is None
            and analysis.expense_total is None
            and analysis.bank_inflows is None
            and inv_meta
            and int(inv_meta.get("invoice_count") or 0) > 0
        ):
            inv_fallback = self._analysis_from_invoice_report(
                dataset=ds_stub,
                inv_meta=inv_meta,
                company_currency=company_currency,
                period_start=period_start,
                period_end=period_end,
            )
            if inv_fallback is not None:
                if cache_key is not None:
                    _cache_put_dataset_analysis(cache_key, inv_fallback)
                return inv_fallback

        if shifted_meta:
            analysis.provenance_details = {
                **(analysis.provenance_details or {}),
                "adapter": "shifted_header_workbook",
                **shifted_meta,
            }
        if cache_key is not None:
            _cache_put_dataset_analysis(cache_key, analysis)
        return analysis

    def _analysis_from_invoice_report(
        self,
        *,
        dataset: Any,
        inv_meta: Mapping[str, Any],
        company_currency: str,
        period_start: datetime | None,
        period_end: datetime | None,
    ) -> DetectedFinancialDatasetAnalysis | None:
        invoices = [inv for inv in (inv_meta.get("invoices") or ()) if isinstance(inv, Mapping)]
        if not invoices:
            return None

        found_currencies: list[str] = []
        for inv in invoices:
            for dc in inv.get("detected_currencies") or ():
                c_up = str(dc).strip().upper()
                if c_up and c_up not in found_currencies:
                    found_currencies.append(c_up)
            if inv.get("currency"):
                c_up = str(inv["currency"]).strip().upper()
                if c_up and c_up not in found_currencies:
                    found_currencies.append(c_up)

        base_curr = (company_currency or "CAD").strip().upper()
        if len(found_currencies) == 1:
            display_currency = found_currencies[0]
            currency_confirmed = True
            currency_prov = "document_invoice_explicit"
        elif len(found_currencies) > 1:
            display_currency = base_curr
            currency_confirmed = True
            currency_prov = f"multi_currency_converted({','.join(found_currencies)}->{base_curr})"
        else:
            display_currency = base_curr
            currency_confirmed = False
            currency_prov = "company_default_unconfirmed"

        curr_svc = CurrencyService()
        rates_used: dict[str, float] = {}

        def _conv(val: Decimal, raw_curr: str | None) -> Decimal:
            rc = (raw_curr or display_currency).strip().upper()
            if not rc or rc == display_currency:
                return val
            rate = Decimal(str(curr_svc.get_rate(rc, display_currency)))
            rates_used[f"{rc}->{display_currency}"] = float(rate)
            return (val * rate).quantize(TWOPLACES, rounding=ROUND_HALF_UP)

        sales_net_total = Decimal("0")
        gross_total_sum = Decimal("0")
        tax_sum = Decimal("0")
        discount_sum = Decimal("0")
        refund_sum = Decimal("0")
        ar_due_sum = Decimal("0")
        has_any_amount = False
        has_any_ar = False
        has_any_tax = False
        inv_natures_raw = {
            str(inv.get("invoice_type") or inv.get("document_type") or "").strip().lower()
            for inv in invoices
        }
        is_all_supplier_bills = bool(invoices) and all(
            t in {"payable", "supplier", "supplier_invoice", "vendor_bill", "bill", "fournisseur"}
            for t in inv_natures_raw
            if t
        ) and any(
            t in {"payable", "supplier", "supplier_invoice", "vendor_bill", "bill", "fournisseur"}
            for t in inv_natures_raw
        )

        all_dates: list[datetime] = []
        customers_set: set[str] = set()
        customer_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        line_sales_by_desc: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        line_counts_by_desc: dict[str, int] = defaultdict(int)
        monthly_sales: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_orders: dict[str, int] = defaultdict(int)
        provenance_cells: list[dict[str, Any]] = []
        extracted_lines_detail: list[dict[str, Any]] = []
        extracted_taxes_detail: list[dict[str, Any]] = []
        primary_issuer: str | None = None
        primary_recipient: str | None = None
        primary_invoice_no: str | None = None
        primary_po_no: str | None = None
        primary_issue_date: str | None = None
        primary_due_date: str | None = None
        primary_sheet_name: str | None = None
        valid_invoices_count = 0

        for inv in invoices:
            dt = _parse_any_datetime(inv.get("issue_date") or inv.get("due_date"))
            if dt is None and dataset.uploaded_at is not None:
                # Try parsing date range in filename (e.g. `08-21.11.2026.xlsx`)
                m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", dataset.name or "")
                if m:
                    try:
                        d_day, d_mon, d_yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
                        if 1 <= d_mon <= 12 and 1 <= d_day <= 31:
                            dt = datetime(d_yr, d_mon, d_day, tzinfo=timezone.utc)
                    except ValueError:
                        dt = None
            if dt is not None:
                all_dates.append(dt)
            if not _in_period(dt, period_start, period_end):
                continue

            inv_curr = str(inv.get("currency") or display_currency).strip().upper()
            sub_obj = inv.get("subtotal") if isinstance(inv.get("subtotal"), Mapping) else None
            tot_obj = inv.get("total_amount") if isinstance(inv.get("total_amount"), Mapping) else None
            disc_obj = inv.get("discount") if isinstance(inv.get("discount"), Mapping) else None
            bal_obj = inv.get("balance_due") if isinstance(inv.get("balance_due"), Mapping) else None
            paid_obj = inv.get("amount_paid") if isinstance(inv.get("amount_paid"), Mapping) else None

            raw_tax_dec = parse_decimal_amount(inv.get("tax_total"))
            has_inv_tax_evidence = bool(inv.get("taxes")) or (
                raw_tax_dec is not None and raw_tax_dec > Decimal("0")
            )
            tax_dec = raw_tax_dec or Decimal("0")
            tot_dec = parse_decimal_amount(tot_obj.get("amount") if tot_obj else None)
            sub_dec = parse_decimal_amount(sub_obj.get("amount") if sub_obj else None)
            disc_dec = parse_decimal_amount(disc_obj.get("amount") if disc_obj else None) or Decimal("0")

            line_items = [li for li in (inv.get("line_items") or ()) if isinstance(li, Mapping)]
            lines_sum = sum(
                (parse_decimal_amount(li.get("line_total")) or Decimal("0") for li in line_items),
                Decimal("0"),
            )

            if sub_dec is None and tot_dec is not None:
                sub_dec = max(Decimal("0"), tot_dec - tax_dec) if tax_dec > Decimal("0") else tot_dec
            elif sub_dec is None and lines_sum > Decimal("0"):
                sub_dec = lines_sum
            if tot_dec is None and sub_dec is not None:
                tot_dec = sub_dec + tax_dec - disc_dec

            if sub_dec is None and tot_dec is None:
                continue

            has_any_amount = True
            valid_invoices_count += 1
            sub_c = _conv(abs(sub_dec or Decimal("0")), inv_curr)
            tot_c = _conv(abs(tot_dec or Decimal("0")), inv_curr)
            tax_c = _conv(abs(tax_dec), inv_curr)
            disc_c = _conv(abs(disc_dec), inv_curr)

            if bool(inv.get("is_credit_note")):
                refund_sum += tot_c
            else:
                sales_net_total += sub_c
                gross_total_sum += tot_c
                if has_inv_tax_evidence:
                    has_any_tax = True
                    tax_sum += tax_c
                discount_sum += disc_c

                bal_dec = parse_decimal_amount(bal_obj.get("amount") if bal_obj else None)
                paid_dec = parse_decimal_amount(paid_obj.get("amount") if paid_obj else None)
                if bal_dec is not None:
                    has_any_ar = True
                    ar_due_sum += _conv(max(Decimal("0"), bal_dec), inv_curr)
                elif paid_dec is not None:
                    has_any_ar = True
                    ar_due_sum += max(Decimal("0"), tot_c - _conv(paid_dec, inv_curr))
                else:
                    has_any_ar = True
                    ar_due_sum += tot_c

            cust_name = str(inv.get("customer") or "").strip()
            vend_name = str(inv.get("vendor") or "").strip()
            if not primary_issuer and vend_name:
                primary_issuer = vend_name
            if not primary_recipient and cust_name:
                primary_recipient = cust_name
            if not primary_invoice_no and inv.get("invoice_number"):
                primary_invoice_no = str(inv.get("invoice_number")).strip()
            if not primary_po_no and inv.get("po_number"):
                primary_po_no = str(inv.get("po_number")).strip()
            if not primary_issue_date and inv.get("issue_date"):
                primary_issue_date = str(inv.get("issue_date"))[:10]
            if not primary_due_date and inv.get("due_date"):
                primary_due_date = str(inv.get("due_date"))[:10]
            if not primary_sheet_name and inv.get("sheet_name"):
                primary_sheet_name = str(inv.get("sheet_name"))

            if cust_name:
                customers_set.add(cust_name)
                customer_sales[cust_name] += sub_c

            for li in line_items:
                desc = str(li.get("description") or "Prestation / Ligne facturée").strip()[:120]
                lt = _conv(parse_decimal_amount(li.get("line_total")) or Decimal("0"), inv_curr)
                line_sales_by_desc[desc] += lt
                line_counts_by_desc[desc] += 1
                if len(extracted_lines_detail) < 50:
                    qty_v = parse_decimal_amount(li.get("quantity"))
                    up_v = parse_decimal_amount(li.get("unit_price"))
                    extracted_lines_detail.append({
                        "description": desc,
                        "quantity": float(qty_v) if qty_v is not None else None,
                        "unit_price": quantize_money(_conv(up_v, inv_curr)) if up_v is not None else None,
                        "line_total": quantize_money(lt),
                        "cell_ref": li.get("cell_ref"),
                    })

            for tx_item in inv.get("taxes") or ():
                if isinstance(tx_item, Mapping) and len(extracted_taxes_detail) < 12:
                    tx_amt = _conv(parse_decimal_amount(tx_item.get("amount")) or Decimal("0"), inv_curr)
                    rate_v = parse_decimal_amount(tx_item.get("rate_percent"))
                    extracted_taxes_detail.append({
                        "tax_type": tx_item.get("tax_type") or "TAX",
                        "rate_percent": float(rate_v) if rate_v is not None else None,
                        "amount": quantize_money(tx_amt),
                        "raw_label": tx_item.get("raw_label") or tx_item.get("tax_type") or "Taxe",
                    })

            ym = f"{dt.year:04d}-{dt.month:02d}" if dt is not None else (
                f"{dataset.uploaded_at.year:04d}-{dataset.uploaded_at.month:02d}"
                if dataset.uploaded_at is not None
                else None
            )
            if ym:
                monthly_sales[ym] += sub_c
                monthly_orders[ym] += 1

            provenance_cells.append({
                "sheet_name": inv.get("sheet_name"),
                "invoice_number": inv.get("invoice_number"),
                "customer": cust_name or None,
                "vendor": inv.get("vendor"),
                "subtotal_cell": sub_obj.get("cell_ref") if sub_obj else None,
                "subtotal_amount": quantize_money(sub_c),
                "tax_amount": quantize_money(tax_c),
                "total_cell": tot_obj.get("cell_ref") if tot_obj else None,
                "total_amount": quantize_money(tot_c),
                "line_items_count": len(line_items),
                "math_verified": bool(inv.get("math_verified")),
                "verification_status": inv.get("verification_status"),
            })

        if not has_any_amount and len(invoices) > 0 and (period_start is not None or period_end is not None):
            # Genuine 0 in selected period for a dated historical invoice
            return DetectedFinancialDatasetAnalysis(
                dataset_id=str(dataset.id),
                dataset_name=dataset.name,
                source_format=dataset.type or "xlsx",
                source_natures=["customer_invoices"],
                row_count=0,
                detected_columns={"invoice_number": "document.invoice_number", "sales_amount": "document.subtotal"},
                currency=display_currency,
                currency_confirmed=currency_confirmed,
                currency_provenance=currency_prov,
                currencies_found=found_currencies,
                min_date=min(all_dates) if all_dates else None,
                max_date=max(all_dates) if all_dates else None,
                distinct_orders=0,
                distinct_customers=0,
                distinct_products=0,
                distinct_entities=[],
                duplicate_rows_count=0,
                missing_cells_ratio=0.0,
                sales_total=Decimal("0"),
                gross_sales_total=Decimal("0"),
                tax_total=Decimal("0"),
                provenance_details={"adapter": "structured_invoice_extraction", "invoices": []},
            )

        if not has_any_amount:
            return None

        fname_tok = normalize_col_token(dataset.name or "")
        if is_all_supplier_bills:
            natures = ["supplier_invoices"]
            monthly_series = [
                {
                    "period": ym,
                    "sales": None,
                    "profit": None,
                    "expenses": quantize_money(monthly_sales[ym]),
                    "orders": monthly_orders[ym],
                }
                for ym in sorted(monthly_sales)
            ]
        else:
            natures = ["customer_invoices"]
            if any(k in fname_tok for k in ("transport", "voyage", "camion", "livraison")) or any(
                any(k in normalize_col_token(desc) for k in ("transport", "voyage", "trajet", "livraison", "km"))
                for desc in line_sales_by_desc
            ):
                natures.append("transport_operations")

            monthly_series = [
                {
                    "period": ym,
                    "sales": quantize_money(monthly_sales[ym]),
                    "profit": None,
                    "expenses": None,
                    "orders": monthly_orders[ym],
                }
                for ym in sorted(monthly_sales)
            ]

        dept_list = [
            {
                "department": desc,
                "sales": None if is_all_supplier_bills else quantize_money(amt),
                "profit": None,
                "expenses": quantize_money(amt) if is_all_supplier_bills else None,
                "margin_pct": None,
            }
            for desc, amt in sorted(line_sales_by_desc.items(), key=lambda kv: kv[1], reverse=True)[:10]
        ]

        det_cols: dict[str, str] = {
            "invoice_number": "cell_extraction.invoice_number",
        }
        if is_all_supplier_bills:
            det_cols["expense_amount"] = "cell_extraction.subtotal_ht"
            det_cols["ap_amount"] = "cell_extraction.total_ttc"
            det_cols["supplier_name"] = "cell_extraction.vendor"
        else:
            det_cols["sales_amount"] = "cell_extraction.subtotal_ht"
            det_cols["ar_amount"] = "cell_extraction.total_ttc"
            det_cols["customer_id"] = "cell_extraction.customer"
        if has_any_tax:
            det_cols["tax_amount"] = "cell_extraction.taxes_tps_tvq"

        return DetectedFinancialDatasetAnalysis(
            dataset_id=str(dataset.id),
            dataset_name=dataset.name,
            source_format=dataset.type or Path(dataset.name or "").suffix.lstrip(".") or "xlsx",
            source_natures=natures,
            row_count=sum(line_counts_by_desc.values()) or valid_invoices_count,
            detected_columns=det_cols,
            currency=display_currency,
            currency_confirmed=currency_confirmed,
            currency_provenance=currency_prov,
            currencies_found=found_currencies,
            min_date=min(all_dates) if all_dates else None,
            max_date=max(all_dates) if all_dates else None,
            distinct_orders=valid_invoices_count,
            distinct_customers=len(customers_set) if customers_set else None,
            distinct_products=len(line_sales_by_desc) if line_sales_by_desc else None,
            distinct_entities=sorted(customers_set)[:10],
            duplicate_rows_count=0,
            missing_cells_ratio=0.0,
            sales_total=None if is_all_supplier_bills else max(Decimal("0"), sales_net_total - refund_sum),
            gross_sales_total=None if is_all_supplier_bills else gross_total_sum,
            expense_total=sales_net_total if is_all_supplier_bills else None,
            tax_total=tax_sum if has_any_tax else None,
            discount_total=discount_sum if discount_sum > Decimal("0") else None,
            refund_total=refund_sum if refund_sum > Decimal("0") else None,
            ar_imported_total=(ar_due_sum if (has_any_ar and not is_all_supplier_bills) else None),
            ap_imported_total=(ar_due_sum if (has_any_ar and is_all_supplier_bills) else None),
            department_profitability=dept_list,
            monthly_series=monthly_series,
            provenance_details={
                "adapter": "structured_invoice_extraction",
                "source_name": dataset.name,
                "invoices_extracted": valid_invoices_count,
                "math_verified": all(p.get("math_verified") for p in provenance_cells if p.get("math_verified") is not None),
                "subtotal_ht": quantize_money(sales_net_total),
                "taxes_included_in_document": has_any_tax,
                "taxes_documented": quantize_money(tax_sum) if has_any_tax else None,
                "total_ttc": quantize_money(gross_total_sum),
                "exchange_rates_applied": rates_used,
                "document_intelligence": {
                    "issuer_name": primary_issuer,
                    "recipient_name": primary_recipient,
                    "invoice_number": primary_invoice_no,
                    "po_number": primary_po_no,
                    "issue_date": primary_issue_date,
                    "due_date": primary_due_date,
                    "sheet_name": primary_sheet_name,
                    "line_items": extracted_lines_detail,
                    "taxes": extracted_taxes_detail,
                },
                "cells": provenance_cells,
            },
        )


def prepared_dataset_from_workbook_or_invoice(
    *,
    company_id: UUID,
    dataset: Dataset,
    analysis: DetectedFinancialDatasetAnalysis,
) -> PreparedCompanyDataset | None:
    """Hydrate a `PreparedCompanyDataset` from structured invoice/shifted-header extraction
    so Dashboard (`TenantAnalyticsService` / `TenantDashboardService`) and Voice Master
    compute coherent metrics on non-tabular Excel invoices (`08-21.11.2026.xlsx`) too!
    """
    if analysis.sales_total is None:
        return None
    prov = analysis.provenance_details or {}
    cells = prov.get("cells") or []
    rows: list[dict[str, Any]] = []

    if cells:
        for idx, inv_cell in enumerate(cells):
            dt_iso = (
                analysis.max_date.isoformat()
                if analysis.max_date is not None
                else (dataset.uploaded_at.isoformat() if dataset.uploaded_at else "")
            )
            rows.append({
                "order_id": str(inv_cell.get("invoice_number") or f"DOC-{idx + 1}"),
                "order_timestamp": dt_iso,
                "customer_id": str(inv_cell.get("customer") or ""),
                "product_name": str(dataset.name or "Facture"),
                "product_category": "Facturation",
                "quantity": max(1, int(inv_cell.get("line_items_count") or 1)),
                "total_amount": float(inv_cell.get("subtotal_amount") or 0.0),
                "tax_amount": float(inv_cell.get("tax_amount") or 0.0),
                "currency": analysis.currency,
            })
    elif analysis.monthly_series:
        for idx, pt in enumerate(analysis.monthly_series):
            rows.append({
                "order_id": f"{dataset.id}-P{idx + 1}",
                "order_timestamp": f"{pt['period']}-01T00:00:00+00:00",
                "customer_id": analysis.distinct_entities[0] if analysis.distinct_entities else "",
                "product_name": dataset.name,
                "product_category": "Opérations",
                "quantity": int(pt.get("orders") or 1),
                "total_amount": float(pt.get("sales") or 0.0),
                "currency": analysis.currency,
            })
    else:
        rows.append({
            "order_id": f"DOC-{dataset.id}",
            "order_timestamp": dataset.uploaded_at.isoformat() if dataset.uploaded_at else "",
            "customer_id": analysis.distinct_entities[0] if analysis.distinct_entities else "",
            "product_name": dataset.name,
            "product_category": "Opérations",
            "quantity": max(1, int(analysis.distinct_orders or 1)),
            "total_amount": quantize_money(analysis.sales_total),
            "currency": analysis.currency,
        })

    columns = tuple(rows[0].keys())
    canonical = {col: col for col in columns}
    report = CleaningReport(
        rows_before=len(rows),
        rows_after=len(rows),
        duplicates_removed=0,
        numeric_conversions=0,
        date_conversions=0,
        null_cells_detected=0,
        invalid_rows=0,
        column_count=len(columns),
    )
    return PreparedCompanyDataset(
        company_id=company_id,
        dataset_id=dataset.id,
        version=1,
        canonical_columns=canonical,
        rows=tuple(rows),
        profile=CompanyDatasetProfile(row_count=len(rows), column_count=len(columns)),
        mapping=(),
        cleaning_report=report,
        quality=assess_quality(report),
        capability_readiness=assess_capability_readiness(set(canonical.values())),
    )
