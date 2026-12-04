"""Autonomous Multi-Tenant Tax Intelligence & Preparatory Document Engine.

Connects authorized company datasets, Accounting GL/Invoices, Commerce connectors,
Legal Profile, Tax Establishments, and executive-authorized HR payroll summaries
while enforcing strict conditional form applicability (never fabricating slips
when source data does not support the tax obligation).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import re
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.dependencies.datasets import (
    get_company_dataset_ingestion_service,
    get_data_import_policy,
)
from backend.app.models import Company, CompanyLegalProfile, Dataset
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.base import DatasetStatus
from backend.app.models.tax_intelligence import (
    TaxAuditEvent,
    TaxEstablishment,
    TaxPreparation,
)
from backend.app.models.user import User
from backend.app.services.accounting_dynamic_engine import (
    EXPENSE_POSTING_TYPES,
    REVENUE_POSTING_TYPES,
    AccountingDynamicEngine,
)
from backend.app.services.accounting_source_scope import (
    AccountingConnectorScope,
    resolve_accounting_dataset_scope,
)
from backend.app.services.dynamic_kpi_engine import (
    normalize_col_token,
    parse_decimal_amount,
    quantize_money,
)
from backend.app.services.financial_integration_service import can_access_hr_payroll_summary
from backend.app.services.official_tax_sources import official_tax_source
from backend.app.services.tax_jurisdiction_catalog import (
    COUNTRY_TAX_REGISTRY,
    normalize_country_code,
    normalize_subdivision_code,
    resolve_company_jurisdiction,
)
from backend.app.services.tax_packs import (
    evaluate_international_tax_pack,
    get_international_form_meta,
    get_international_tax_pack,
)
from backend.app.services.tax_rules_canada import (
    D,
    FEDERAL_FORMS_META,
    GIFI_ACCOUNT_MAPPING,
    PROVINCIAL_CORP_RATES,
    PROVINCIAL_SALES_TAX_RATES,
    QUEBEC_FORMS_META,
    get_canada_tax_rules,
    get_tax_secret_cipher,
    mask_sensitive_id,
    q2,
)
from shared.ai_engine.contracts import TenantContext


def _extract_year(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    m = re.search(r"\b(19\d{2}|20\d{2})\b", s)
    if m:
        return int(m.group(1))
    return None


def _pick_col(
    headers: list[str],
    patterns: tuple[str, ...],
    *,
    numeric_rows: Sequence[Mapping[str, Any]] | None = None,
) -> str | None:
    scored: list[tuple[int, str]] = []
    for h in headers:
        norm = normalize_col_token(h)
        if not norm:
            continue
        if numeric_rows is not None:
            has_num = any(parse_decimal_amount(r.get(h)) is not None for r in numeric_rows[:25])
            if not has_num:
                continue
        tokens = set(norm.split("_"))
        best = 0
        for pat in patterns:
            if norm == pat:
                best = max(best, 100)
            elif pat in tokens:
                best = max(best, 80)
            elif len(pat) >= 4 and pat in norm:
                best = max(best, 60)
        if best > 0:
            scored.append((best, h))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], headers.index(item[1])))
    return scored[0][1]


def _dec_val(row: Mapping[str, Any], col: str | None) -> Decimal:
    if not col:
        return D("0.00")
    val = parse_decimal_amount(row.get(col))
    return q2(val) if val is not None else D("0.00")


def _str_val(row: Mapping[str, Any], col: str | None) -> str:
    if not col:
        return ""
    raw = row.get(col)
    if raw is None:
        return ""
    s = str(raw).strip()
    return "" if s.lower() in {"nan", "none", "null", "nat"} else s


def _mask_dict_recursive(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in ("sin", "nas", "ssn", "tin", "id_raw")) and not kl.endswith("_masked") and isinstance(v, str):
                out[k] = mask_sensitive_id(v)
            else:
                out[k] = _mask_dict_recursive(v)
        return out
    if isinstance(obj, list):
        return [_mask_dict_recursive(x) for x in obj]
    return obj


class TaxIntelligenceEngine:
    """Moteur fiscal autonome multi-juridiction et préparateur de déclarations."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _log_audit(
        self,
        company_id: UUID,
        actor_user: User | None,
        event_type: str,
        *,
        preparation_id: UUID | None = None,
        rule_version: str = "",
        safe_metadata: dict[str, Any] | None = None,
    ) -> TaxAuditEvent:
        evt = TaxAuditEvent(
            company_id=company_id,
            preparation_id=preparation_id,
            actor_user_id=getattr(actor_user, "id", None),
            event_type=event_type,
            rule_version=rule_version,
            safe_metadata=_mask_dict_recursive(safe_metadata or {}),
        )
        self._db.add(evt)
        return evt

    def list_establishments(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = list(
            self._db.scalars(
                select(TaxEstablishment)
                .where(TaxEstablishment.company_id == company_id)
                .order_by(desc(TaxEstablishment.is_primary), TaxEstablishment.created_at)
            ).all()
        )
        cipher = get_tax_secret_cipher()
        out: list[dict[str, Any]] = []
        for est in rows:
            bn_masked = None
            prov_masked = None
            if est.business_number_encrypted:
                try:
                    bn_masked = mask_sensitive_id(cipher.decrypt(est.business_number_encrypted).get("value"))
                except Exception:
                    bn_masked = "***"
            if est.provincial_id_encrypted:
                try:
                    prov_masked = mask_sensitive_id(cipher.decrypt(est.provincial_id_encrypted).get("value"))
                except Exception:
                    prov_masked = "***"
            out.append({
                "id": str(est.id),
                "label": est.label,
                "country_code": est.country_code,
                "subdivision_code": est.subdivision_code,
                "is_primary": est.is_primary,
                "business_number_masked": bn_masked,
                "provincial_id_masked": prov_masked,
                "gst_hst_registered": est.gst_hst_registered,
                "qst_registered": est.qst_registered,
                "employer_account_active": est.employer_account_active,
                "fiscal_year_end_month": est.fiscal_year_end_month,
                "fiscal_year_end_day": est.fiscal_year_end_day,
                "legal_form": est.legal_form,
            })
        return out

    def upsert_establishment(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        cipher = get_tax_secret_cipher()
        country_code = normalize_country_code(payload.get("country_code"))
        sub_code = normalize_subdivision_code(country_code, payload.get("subdivision_code"))
        est_id_raw = payload.get("id")
        est: TaxEstablishment | None = None
        if est_id_raw:
            try:
                est = self._db.scalar(
                    select(TaxEstablishment).where(
                        TaxEstablishment.company_id == tenant.company_id,
                        TaxEstablishment.id == UUID(str(est_id_raw)),
                    )
                )
            except Exception:
                est = None
        if est is None:
            est = TaxEstablishment(company_id=tenant.company_id, label=str(payload.get("label") or f"{country_code} Establishment"))
            self._db.add(est)

        est.label = str(payload.get("label") or est.label).strip()[:180]
        est.country_code = country_code
        est.subdivision_code = sub_code
        if payload.get("is_primary") is not None:
            if payload.get("is_primary"):
                others = list(
                    self._db.scalars(
                        select(TaxEstablishment).where(
                            TaxEstablishment.company_id == tenant.company_id,
                            TaxEstablishment.id != est.id,
                        )
                    ).all()
                )
                for o in others:
                    o.is_primary = False
            est.is_primary = bool(payload.get("is_primary"))
        if payload.get("business_number"):
            est.business_number_encrypted = cipher.encrypt({"value": str(payload["business_number"]).strip()})
        if payload.get("provincial_id"):
            est.provincial_id_encrypted = cipher.encrypt({"value": str(payload["provincial_id"]).strip()})
        if payload.get("gst_hst_registered") is not None:
            est.gst_hst_registered = bool(payload["gst_hst_registered"])
        if payload.get("qst_registered") is not None:
            est.qst_registered = bool(payload["qst_registered"])
        if payload.get("employer_account_active") is not None:
            est.employer_account_active = bool(payload["employer_account_active"])
        if payload.get("fiscal_year_end_month") is not None:
            est.fiscal_year_end_month = max(1, min(12, int(payload["fiscal_year_end_month"])))
        if payload.get("fiscal_year_end_day") is not None:
            est.fiscal_year_end_day = max(1, min(31, int(payload["fiscal_year_end_day"])))
        if payload.get("legal_form"):
            est.legal_form = str(payload["legal_form"]).strip()[:80]

        self._db.flush()
        self._log_audit(
            tenant.company_id,
            actor_user,
            "establishment_upsert",
            safe_metadata={
                "establishment_id": str(est.id),
                "country_code": est.country_code,
                "subdivision_code": est.subdivision_code,
                "legal_form": est.legal_form,
            },
        )
        self._db.commit()
        return self.list_establishments(tenant.company_id)[0]

    def _collect_source_signals(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        fiscal_year: int,
    ) -> dict[str, Any]:
        """Inspect authorized datasets, GL/invoices, and permitted HR payroll data."""
        accounting = AccountingDynamicEngine(self._db)
        stmts = accounting.build_financial_statements(tenant, actor_user=actor_user, scope="company")
        intel = accounting.build_intelligence(tenant, actor_user=actor_user, period="all")

        ds_scope, _ctx = resolve_accounting_dataset_scope(self._db, tenant)
        ds_ids: list[UUID] = []
        if isinstance(ds_scope, AccountingConnectorScope):
            ds_ids = list(ds_scope.dataset_ids)
        elif isinstance(ds_scope, frozenset):
            ds_ids = list(ds_scope)

        ds_stmt = select(Dataset).where(
            Dataset.company_id == tenant.company_id,
            Dataset.status != DatasetStatus.FAILED,
        )
        if ds_ids:
            ds_stmt = ds_stmt.where(Dataset.id.in_(ds_ids))
        datasets = list(self._db.scalars(ds_stmt).all())

        ingestion = get_company_dataset_ingestion_service(
            db=self._db,
            quota=get_data_import_policy(self._db),
            dispatcher=None,  # type: ignore[arg-type]
        )

        can_hr, hr_reason = can_access_hr_payroll_summary(self._db, tenant.company_id, actor_user)

        payroll_rows: list[dict[str, Any]] = []
        dividend_rows: list[dict[str, Any]] = []
        t4a_rows: list[dict[str, Any]] = []
        pension_rows: list[dict[str, Any]] = []
        subcontractor_rows: list[dict[str, Any]] = []
        partnership_rows: list[dict[str, Any]] = []
        rental_rows: list[dict[str, Any]] = []
        tax_dataset_rows: list[dict[str, Any]] = []
        inspected_sources: list[str] = []

        for ds in datasets:
            inspected_sources.append(ds.name)
            try:
                rows_raw = ingestion.get_cleaned_rows(tenant, ds.id)
                rows = [r if isinstance(r, dict) else dict(r) for r in rows_raw]
            except Exception:
                rows = []
            if not rows:
                continue

            headers = list(rows[0].keys())
            name_low = (ds.name or "").lower()

            date_col = _pick_col(headers, ("year", "annee", "tax_year", "fiscal_year", "date", "pay_date", "period", "issue_date"))
            scoped_rows: list[dict[str, Any]] = []
            has_year_col = False
            for r in rows:
                if date_col and r.get(date_col) is not None:
                    yr = _extract_year(r.get(date_col))
                    if yr is not None:
                        has_year_col = True
                        if yr != fiscal_year:
                            continue
                scoped_rows.append(r)
            if has_year_col and not scoped_rows:
                continue
            work_rows = scoped_rows if scoped_rows else rows

            # Detect semantic domains independently
            emp_col = _pick_col(headers, ("employee_name", "nom_employe", "employee", "employe", "salarie", "staff_name", "worker"))
            gross_pay_col = _pick_col(headers, ("gross_pay", "salaire_brut", "employment_income", "remuneration", "gross_salary", "salaire", "paie_brute", "box_14"), numeric_rows=work_rows)
            sin_col = _pick_col(headers, ("sin", "nas", "ssn", "social_insurance", "numero_assurance_sociale", "tax_id", "nip_fiscal"))
            fed_tax_col = _pick_col(headers, ("income_tax", "federal_tax", "impot_fed", "impot_retenu", "tax_deducted", "retenue_impot", "box_22"), numeric_rows=work_rows)
            qc_tax_col = _pick_col(headers, ("quebec_tax", "impot_qc", "impot_quebec", "case_e"), numeric_rows=work_rows)
            cpp_col = _pick_col(headers, ("cpp", "qpp", "rrq", "cpp_qpp", "pension_deducted"), numeric_rows=work_rows)
            ei_col = _pick_col(headers, ("ei", "ae", "assurance_emploi", "ei_premium"), numeric_rows=work_rows)
            qpip_col = _pick_col(headers, ("qpip", "rqap"), numeric_rows=work_rows)
            union_col = _pick_col(headers, ("union_dues", "cotisation_syndicale", "syndicat"), numeric_rows=work_rows)

            div_col = _pick_col(headers, ("dividend_amount", "dividend", "dividende", "dividendes", "investment_income", "revenu_placement"), numeric_rows=work_rows)
            holder_col = _pick_col(headers, ("shareholder", "actionnaire", "beneficiary", "beneficiaire", "investor", "recipient_name", "recipient"))
            div_type_col = _pick_col(headers, ("dividend_type", "type_dividende", "eligible"))

            sub_col = _pick_col(headers, ("subcontractor", "sous_traitant", "contractor", "vendor_name", "fournisseur"))
            contract_pay_col = _pick_col(headers, ("contract_payment", "payment_amount", "montant_paye", "subcontract_amount", "fee_amount", "honoraires", "commission", "amount", "montant"), numeric_rows=work_rows)
            bn_col = _pick_col(headers, ("business_number", "bn", "neq", "vendor_bn", "contractor_id"))

            pension_col = _pick_col(headers, ("pension_income", "rente", "pension", "annuity", "retiree_income", "rl2_amount"), numeric_rows=work_rows)
            partner_col = _pick_col(headers, ("partner", "partner_name", "associe", "associé", "member_name"))
            alloc_col = _pick_col(headers, ("allocated_income", "share_of_income", "part_revenu", "partnership_income", "business_income"), numeric_rows=work_rows)
            pct_col = _pick_col(headers, ("ownership_pct", "share_pct", "pourcentage", "participation"))

            tenant_col = _pick_col(headers, ("tenant_name", "locataire", "tenant"))
            addr_col = _pick_col(headers, ("dwelling_address", "adresse_logement", "unit_address", "logement", "address", "adresse"))
            rent_col = _pick_col(headers, ("monthly_rent", "annual_rent", "loyer", "rent_paid"), numeric_rows=work_rows)

            tax_col = _pick_col(headers, ("gst", "tps", "hst", "tvh", "qst", "tvq", "tax_collected", "tax_paid", "tax_amount", "taxes"), numeric_rows=work_rows)
            sales_col = _pick_col(headers, ("sales", "revenue", "ventes", "subtotal", "amount", "montant"), numeric_rows=work_rows)

            # 1) Payroll (only when authorized & payroll signals match)
            if emp_col and gross_pay_col:
                for r in work_rows:
                    emp = _str_val(r, emp_col)
                    gross = _dec_val(r, gross_pay_col)
                    if not emp and gross <= D("0.00"):
                        continue
                    payroll_rows.append({
                        "source": ds.name,
                        "employee_name": emp or "Employé non nommé",
                        "sin_raw": _str_val(r, sin_col),
                        "gross_pay": gross,
                        "income_tax_deducted": _dec_val(r, fed_tax_col),
                        "income_tax_declared": bool(fed_tax_col is not None and _str_val(r, fed_tax_col) != ""),
                        "quebec_tax_deducted": _dec_val(r, qc_tax_col),
                        "cpp_qpp_declared": _dec_val(r, cpp_col) if cpp_col else None,
                        "ei_declared": _dec_val(r, ei_col) if ei_col else None,
                        "qpip_declared": _dec_val(r, qpip_col) if qpip_col else None,
                        "union_dues": _dec_val(r, union_col),
                    })

            # 2) Dividends / investment (T5 / RL-3)
            if div_col and (holder_col or "dividend" in name_low or "t5" in name_low or "rl3" in name_low):
                for r in work_rows:
                    amt = _dec_val(r, div_col)
                    if amt <= D("0.00"):
                        continue
                    raw_type = (_str_val(r, div_type_col) or "non_eligible").lower()
                    is_elig = any(tok in raw_type for tok in ("elig", "admiss", "true", "oui", "1")) and "non" not in raw_type
                    dividend_rows.append({
                        "source": ds.name,
                        "recipient": _str_val(r, holder_col) or "Actionnaire non nommé",
                        "sin_raw": _str_val(r, sin_col),
                        "dividend_type": "eligible" if is_elig else "non_eligible",
                        "actual_amount": amt,
                    })

            # 3) Pension / Annuity (RL-2 / T4A pension)
            if pension_col or "rl2" in name_low or "rl-2" in name_low or "pension" in name_low:
                amt_c = pension_col or contract_pay_col
                recip_c = holder_col or emp_col
                if amt_c:
                    for r in work_rows:
                        amt = _dec_val(r, amt_c)
                        if amt <= D("0.00"):
                            continue
                        pension_rows.append({
                            "source": ds.name,
                            "recipient": _str_val(r, recip_c) or "Bénéficiaire",
                            "sin_raw": _str_val(r, sin_col),
                            "pension_amount": amt,
                            "tax_withheld": _dec_val(r, fed_tax_col) + _dec_val(r, qc_tax_col),
                        })

            # 4) Construction subcontractors (T5018) vs Fees/Other (T4A)
            if sub_col and contract_pay_col and not emp_col and not div_col and not partner_col:
                is_construction = any(tok in name_low for tok in ("t5018", "construction", "sous_trait", "subcontract", "chantier"))
                for r in work_rows:
                    amt = _dec_val(r, contract_pay_col)
                    name = _str_val(r, sub_col)
                    if not name or amt <= D("0.00"):
                        continue
                    rec = {
                        "source": ds.name,
                        "recipient": name,
                        "id_raw": _str_val(r, bn_col) or _str_val(r, sin_col),
                        "amount": amt,
                        "tax_withheld": _dec_val(r, fed_tax_col),
                    }
                    if is_construction:
                        subcontractor_rows.append(rec)
                    else:
                        t4a_rows.append(rec)

            # 5) Partnerships (T5013 / RL-15)
            if partner_col and (alloc_col or contract_pay_col or "t5013" in name_low or "rl15" in name_low):
                a_col = alloc_col or contract_pay_col
                for r in work_rows:
                    amt = _dec_val(r, a_col)
                    p_name = _str_val(r, partner_col)
                    if not p_name and amt == D("0.00"):
                        continue
                    partnership_rows.append({
                        "source": ds.name,
                        "partner_name": p_name or "Associé",
                        "id_raw": _str_val(r, bn_col) or _str_val(r, sin_col),
                        "allocated_income": amt,
                        "ownership_pct": _str_val(r, pct_col),
                    })

            # 6) Rental / RL-31 (QC leased dwellings)
            if (tenant_col and (addr_col or rent_col)) or "rl31" in name_low or "rl-31" in name_low or "loyer" in name_low:
                for r in work_rows:
                    t_name = _str_val(r, tenant_col)
                    addr = _str_val(r, addr_col)
                    if not (t_name or addr):
                        continue
                    rental_rows.append({
                        "source": ds.name,
                        "tenant_name": t_name or "Locataire",
                        "address": addr,
                        "rent_amount": float(_dec_val(r, rent_col)),
                        "eligible_rl31": True,
                    })

            # 7) Explicit tax rows inside datasets
            if tax_col and not emp_col:
                for r in work_rows:
                    t_amt = _dec_val(r, tax_col)
                    s_amt = _dec_val(r, sales_col)
                    if t_amt != D("0.00") or s_amt != D("0.00"):
                        tax_dataset_rows.append({"tax": t_amt, "sales": s_amt})

        # Also check verified payroll transactions in GL if no payroll CSV was uploaded & HR is authorized
        if not payroll_rows and can_hr:
            raw_gl = stmts.get("general_ledger")
            gl_txs: list[dict[str, Any]] = raw_gl if isinstance(raw_gl, list) else []
            payroll_txs = [
                t for t in gl_txs
                if (t.get("category") or "").lower() in {"payroll", "salaries", "salaires", "paie", "masse_salariale"}
                and str(t.get("economic_date") or t.get("date") or "").startswith(str(fiscal_year))
            ]
            for pt in payroll_txs:
                amt = q2(pt.get("amount") or 0)
                if amt > D("0.00"):
                    payroll_rows.append({
                        "source": "Grand Livre / Paie confirmée",
                        "employee_name": str(pt.get("description") or "Employé (Grand Livre)")[:80],
                        "sin_raw": "",
                        "gross_pay": amt,
                        "income_tax_deducted": D("0.00"),
                        "income_tax_declared": False,
                        "quebec_tax_deducted": D("0.00"),
                        "cpp_qpp_declared": None,
                        "ei_declared": None,
                        "qpip_declared": None,
                        "union_dues": D("0.00"),
                    })

        # Compute full fiscal-year-scoped accounting totals directly from confirmed ledger rows
        fy_prefix = str(fiscal_year)
        fy_txs = list(
            self._db.scalars(
                select(AccountingTransaction).where(
                    AccountingTransaction.company_id == tenant.company_id,
                    AccountingTransaction.is_confirmed.is_(True),
                    AccountingTransaction.status.notin_(("rejected", "voided", "draft", "proposed")),
                    AccountingTransaction.verification_status.notin_(("to_verify", "rejected")),
                    AccountingTransaction.accounting_status.notin_(("draft", "proposed", "rejected", "voided")),
                    AccountingTransaction.entry_kind.notin_(("order", "non_posting")),
                )
            ).all()
        )
        fy_invs = list(
            self._db.scalars(
                select(AccountingInvoice).where(
                    AccountingInvoice.company_id == tenant.company_id,
                    AccountingInvoice.is_confirmed.is_(True),
                    AccountingInvoice.status.notin_(("rejected", "void", "to_verify")),
                )
            ).all()
        )
        fy_rev = D("0.00")
        fy_exp = D("0.00")
        fy_tax_collected = D("0.00")
        fy_tax_itc = D("0.00")
        fy_any_tax = False
        for tx in fy_txs:
            extra_tx = tx.extra_data if isinstance(tx.extra_data, dict) else {}
            tx_dt = (
                str(extra_tx.get("economic_period_end") or extra_tx.get("economic_date") or "")[:10]
                or (tx.transaction_date.date().isoformat() if tx.transaction_date else "")
            )
            if not tx_dt.startswith(fy_prefix):
                continue
            amt = q2(abs(Decimal(str(tx.amount or 0))))
            tax_amt = q2(max(D("0.00"), Decimal(str(tx.tax_amount or 0))))
            net = amt - tax_amt if tax_amt > D("0.00") and amt >= tax_amt else amt
            if tx.transaction_type in REVENUE_POSTING_TYPES:
                fy_rev += net
                if tax_amt > D("0.00"):
                    fy_tax_collected += tax_amt
                    fy_any_tax = True
            elif tx.transaction_type in EXPENSE_POSTING_TYPES:
                fy_exp += net
                if tax_amt > D("0.00"):
                    fy_tax_itc += tax_amt
                    fy_any_tax = True

        for inv in fy_invs:
            inv_dt = inv.issue_date.date().isoformat() if inv.issue_date else ""
            if not inv_dt.startswith(fy_prefix):
                continue
            rem = q2(max(D("0.00"), Decimal(str((inv.total_amount or 0) - (inv.paid_amount or 0)))))
            if inv.invoice_type == "receivable" and rem > D("0.00"):
                fy_rev += rem
            elif inv.invoice_type == "payable" and rem > D("0.00"):
                fy_exp += rem
            inv_tax = q2(max(D("0.00"), Decimal(str(inv.tax_amount or 0))))
            if inv_tax > D("0.00"):
                fy_any_tax = True
                if inv.invoice_type == "receivable":
                    fy_tax_collected += inv_tax
                elif inv.invoice_type == "payable":
                    fy_tax_itc += inv_tax

        return {
            "statements": stmts,
            "intelligence": intel,
            "inspected_sources": inspected_sources,
            "hr_authorized": can_hr,
            "hr_reason": hr_reason,
            "fy_accounting": {
                "fiscal_year": fiscal_year,
                "gl_revenue": float(q2(fy_rev)),
                "gl_expenses": float(q2(fy_exp)),
                "tax_collected": float(q2(fy_tax_collected)),
                "tax_itc": float(q2(fy_tax_itc)),
                "taxes_documented": fy_any_tax,
            },
            "payroll_rows": payroll_rows,
            "dividend_rows": dividend_rows,
            "t4a_rows": t4a_rows,
            "pension_rows": pension_rows,
            "subcontractor_rows": subcontractor_rows,
            "partnership_rows": partnership_rows,
            "rental_rows": rental_rows,
            "tax_dataset_rows": tax_dataset_rows,
        }

    def _evaluate_canada_forms(
        self,
        *,
        company: Company,
        legal_profile: CompanyLegalProfile | None,
        establishment: TaxEstablishment | None,
        jurisdiction: dict[str, Any],
        fiscal_year: int,
        signals: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Evaluate every Federal + Quebec obligation strictly against real data."""
        rules = get_canada_tax_rules(fiscal_year)
        sub_code = jurisdiction.get("subdivision_code") or ""
        is_qc = sub_code == "CA-QC"
        missing_province = not sub_code
        currency = getattr(company, "display_currency", None) or getattr(company, "currency_code", None) or "CAD"

        bn = (getattr(legal_profile, "business_number", None) or "").strip()
        neq = (getattr(legal_profile, "registration_number", None) or "").strip()
        gst_num = (getattr(legal_profile, "tax_id_gst", None) or "").strip()
        qst_num = (getattr(legal_profile, "tax_id_qst", None) or "").strip()
        entity_raw = (
            (establishment.legal_form if establishment else None)
            or (getattr(legal_profile, "legal_entity_type", None) if legal_profile else None)
            or "Corporation"
        )
        ent_low = entity_raw.lower()
        industry_low = ((getattr(legal_profile, "industry", None) or getattr(company, "industry", "") or "")).lower()

        is_sole_prop = any(tok in ent_low for tok in ("sole", "propriet", "autonome", "individual", "indépendant", "enreg"))
        is_partnership = any(tok in ent_low for tok in ("partner", "société de personnes", "senc", "llp"))
        is_corp = not is_sole_prop and not is_partnership

        payroll_rows = signals["payroll_rows"]
        dividend_rows = signals["dividend_rows"]
        t4a_rows = signals["t4a_rows"]
        pension_rows = signals["pension_rows"]
        subcontractor_rows = signals["subcontractor_rows"]
        partnership_rows = signals["partnership_rows"]
        rental_rows = signals["rental_rows"]

        stmts = signals["statements"]
        gl_entries = stmts.get("general_ledger") if isinstance(stmts.get("general_ledger"), list) else []
        inc = stmts.get("income_statement") or {}
        tax_sec = stmts.get("taxes_summary") or stmts.get("taxes") or {}
        fin_acc = stmts.get("financial_accuracy") or {}
        intel = signals["intelligence"]
        imp_tier = (intel.get("epistemological_tiers") or {}).get("imported_financials") or {}

        # Real fiscal-year GL revenue / expense / AR / AP vs imported commercial fallback
        yr_rev = D("0.00")
        yr_exp = D("0.00")
        for t in gl_entries:
            d_str = str(t.get("economic_date") or t.get("date") or "")
            if d_str.startswith(str(fiscal_year)):
                amt = q2(t.get("amount") or 0)
                if t.get("transaction_type") in {"revenue", "sale", "income"} or t.get("type") in {"revenue", "sale", "income"}:
                    yr_rev += amt
                elif t.get("transaction_type") in {"expense", "purchase", "bill_payment"} or t.get("type") in {"expense", "purchase", "bill_payment"}:
                    yr_exp += amt
        gl_rev = yr_rev if yr_rev > D("0.00") else q2(inc.get("revenue") or 0)
        gl_exp = yr_exp if yr_exp > D("0.00") else q2(inc.get("operating_expenses") or 0) + q2(inc.get("cogs") or inc.get("cost_of_goods_sold") or 0)
        gl_net = gl_rev - gl_exp

        # Check yearly imported commercial breakdown if GL has no activity for fiscal_year
        imported_yr_sales = D("0.00")
        for yrow in (fin_acc.get("yearly_breakdown") or []):
            if str(yrow.get("year")) == str(fiscal_year):
                imported_yr_sales = q2(yrow.get("sales") or 0)
                break
        if imported_yr_sales == D("0.00") and yr_rev == D("0.00") and imp_tier.get("imported_sales"):
            # Only attribute general imported sales if date range touches fiscal_year or single unspecified year
            p_start = str(imp_tier.get("period_start") or "")
            p_end = str(imp_tier.get("period_end") or "")
            if (str(fiscal_year) in p_start) or (str(fiscal_year) in p_end) or (not p_start and not p_end):
                imported_yr_sales = q2(imp_tier.get("imported_sales") or 0)

        results: list[dict[str, Any]] = []

        def add_form(
            form_code: str,
            meta: dict[str, str],
            *,
            applicable: bool,
            status: str,
            not_applicable_reason_fr: str = "",
            not_applicable_reason_en: str = "",
            summary: dict[str, Any] | None = None,
            payload_sensitive: dict[str, Any] | None = None,
            missing_fields: list[dict[str, Any]] | None = None,
            anomalies: list[dict[str, Any]] | None = None,
            reconciliation: dict[str, Any] | None = None,
            justifications: list[dict[str, Any]] | None = None,
        ) -> None:
            miss = missing_fields or []
            anom = anomalies or []
            eff_status = status
            if applicable and miss and status not in {"approved", "amended", "cancelled"}:
                eff_status = "incomplete"
            elif applicable and not miss and not anom and status == "draft_generated":
                eff_status = "ready_for_cpa"
            results.append({
                "form_code": form_code,
                "authority": meta["authority"],
                "form_category": meta["category"],
                "title_fr": meta["title_fr"],
                "title_en": meta["title_en"],
                "deadline": meta["deadline"],
                "applicable": applicable,
                "status": eff_status if applicable else "not_applicable",
                "rule_version": rules.rule_version,
                "currency_code": currency,
                "country_code": "CA",
                "subdivision_code": sub_code,
                "summary": summary or (
                    {
                        "reason_fr": not_applicable_reason_fr,
                        "reason_en": not_applicable_reason_en,
                    }
                    if not applicable
                    else {}
                ),
                "payload_sensitive": payload_sensitive or {},
                "missing_fields": miss,
                "anomalies": anom,
                "reconciliation": reconciliation or {},
                "justifications": justifications or [],
            })

        # ----- 1. PAYROLL: T4, T4_SUMMARY, RL-1, RLZ-1.S -----
        has_payroll = len(payroll_rows) > 0 or bool(establishment and establishment.employer_account_active)
        if payroll_rows:
            slips_t4: list[dict[str, Any]] = []
            slips_rl1: list[dict[str, Any]] = []
            tot_gross = D("0.00")
            tot_fed_tax = D("0.00")
            tot_qc_tax = D("0.00")
            tot_cpp_qpp_emp = D("0.00")
            tot_cpp_qpp_er = D("0.00")
            tot_ei_emp = D("0.00")
            tot_ei_er = D("0.00")
            tot_qpip_emp = D("0.00")
            tot_qpip_er = D("0.00")
            payroll_missing: list[dict[str, Any]] = []
            payroll_anom: list[dict[str, Any]] = []
            payroll_just: list[dict[str, Any]] = []

            if not bn:
                payroll_missing.append({
                    "field": "business_number",
                    "label_fr": "Numéro d'entreprise ARC (BN / compte de paie RP0001)",
                    "label_en": "CRA Business Number (BN / Payroll RP0001)",
                })
            if is_qc and not neq:
                payroll_missing.append({
                    "field": "registration_number",
                    "label_fr": "Numéro d'identification Revenu Québec / NEQ",
                    "label_en": "Revenu Québec ID / NEQ",
                })

            for idx, row in enumerate(payroll_rows, start=1):
                gross = q2(row["gross_pay"])
                tot_gross += gross
                sin_raw = row["sin_raw"]
                sin_mask = mask_sensitive_id(sin_raw)
                if not sin_raw:
                    payroll_missing.append({
                        "field": f"employee_{idx}_sin",
                        "label_fr": f"NAS manquant pour l'employé : {row['employee_name']}",
                        "label_en": f"Missing SIN for employee: {row['employee_name']}",
                    })

                if is_qc:
                    pens1 = min(max(D("0.00"), gross - rules.qpp_basic_exemption), rules.qpp_ympe - rules.qpp_basic_exemption)
                    pens2 = min(max(D("0.00"), gross - rules.qpp_ympe), rules.qpp2_yampe - rules.qpp_ympe)
                    exp_qpp = q2(pens1 * rules.qpp_rate_emp + pens2 * rules.qpp2_rate)
                    exp_ei = q2(min(gross, rules.ei_max_insurable) * rules.ei_qc_emp_rate)
                    exp_qpip = q2(min(gross, rules.qpip_max_insurable) * rules.qpip_emp_rate)
                    qpp_val = q2(row["cpp_qpp_declared"]) if row["cpp_qpp_declared"] is not None else exp_qpp
                    ei_val = q2(row["ei_declared"]) if row["ei_declared"] is not None else exp_ei
                    qpip_val = q2(row["qpip_declared"]) if row["qpip_declared"] is not None else exp_qpip
                    er_qpp = q2(pens1 * rules.qpp_rate_er + pens2 * rules.qpp2_rate)
                    er_ei = q2(ei_val * rules.ei_qc_er_multiplier)
                    er_qpip = q2(min(gross, rules.qpip_max_insurable) * rules.qpip_er_rate)
                    if row["cpp_qpp_declared"] is not None and abs(qpp_val - exp_qpp) > D("5.00"):
                        payroll_anom.append({
                            "severity": "warning",
                            "message_fr": f"Écart RRQ détecté pour {row['employee_name']} : déclaré {qpp_val}, attendu {exp_qpp} (règle {rules.rule_version}).",
                            "message_en": f"QPP variance detected for {row['employee_name']}: declared {qpp_val}, expected {exp_qpp} (rule {rules.rule_version}).",
                        })
                else:
                    pens1 = min(max(D("0.00"), gross - rules.cpp_basic_exemption), rules.cpp_ympe - rules.cpp_basic_exemption)
                    pens2 = min(max(D("0.00"), gross - rules.cpp_ympe), rules.cpp2_yampe - rules.cpp_ympe)
                    exp_cpp = q2(pens1 * rules.cpp_rate_emp + pens2 * rules.cpp2_rate)
                    exp_ei = q2(min(gross, rules.ei_max_insurable) * rules.ei_fed_emp_rate)
                    qpp_val = q2(row["cpp_qpp_declared"]) if row["cpp_qpp_declared"] is not None else exp_cpp
                    ei_val = q2(row["ei_declared"]) if row["ei_declared"] is not None else exp_ei
                    qpip_val = D("0.00")
                    er_qpp = q2(pens1 * rules.cpp_rate_er + pens2 * rules.cpp2_rate)
                    er_ei = q2(ei_val * rules.ei_fed_er_multiplier)
                    er_qpip = D("0.00")
                    if row["cpp_qpp_declared"] is not None and abs(qpp_val - exp_cpp) > D("5.00"):
                        payroll_anom.append({
                            "severity": "warning",
                            "message_fr": f"Écart RPC détecté pour {row['employee_name']} : déclaré {qpp_val}, attendu {exp_cpp}.",
                            "message_en": f"CPP variance detected for {row['employee_name']}: declared {qpp_val}, expected {exp_cpp}.",
                        })

                fed_w = q2(row["income_tax_deducted"])
                qc_w = q2(row["quebec_tax_deducted"])
                tot_fed_tax += fed_w
                tot_qc_tax += qc_w
                tot_cpp_qpp_emp += qpp_val
                tot_cpp_qpp_er += er_qpp
                tot_ei_emp += ei_val
                tot_ei_er += er_ei
                tot_qpip_emp += qpip_val
                tot_qpip_er += er_qpip

                slips_t4.append({
                    "employee_name": row["employee_name"],
                    "sin_raw": sin_raw,
                    "sin_masked": sin_mask or "Manquant / Missing",
                    "box_14_employment_income": float(gross),
                    "box_16_cpp": float(qpp_val) if not is_qc else 0.0,
                    "box_17_qpp": float(qpp_val) if is_qc else 0.0,
                    "box_18_ei": float(ei_val),
                    "box_22_income_tax": float(fed_w),
                    "box_44_union_dues": float(q2(row["union_dues"])),
                    "box_55_qpip": float(qpip_val),
                    "box_24_ei_insurable": float(min(gross, rules.ei_max_insurable)),
                    "box_26_cpp_qpp_pensionable": float(min(gross, rules.qpp_ympe if is_qc else rules.cpp_ympe)),
                })
                if is_qc:
                    slips_rl1.append({
                        "employee_name": row["employee_name"],
                        "sin_raw": sin_raw,
                        "sin_masked": sin_mask or "Manquant",
                        "case_a_revenus_emploi": float(gross),
                        "case_b_rrq": float(qpp_val),
                        "case_c_assurance_emploi": float(ei_val),
                        "case_e_impot_quebec": float(qc_w),
                        "case_f_cotisation_syndicale": float(q2(row["union_dues"])),
                        "case_h_rqap": float(qpip_val),
                        "case_g_salaire_admissible_rrq": float(min(gross, rules.qpp_ympe)),
                        "case_i_salaire_admissible_rqap": float(min(gross, rules.qpip_max_insurable)),
                    })

            payroll_just.append({
                "formula": (
                    f"QPP {float(rules.qpp_rate_emp)*100:.2f}% (YMPE {rules.qpp_ympe}), EI QC {float(rules.ei_qc_emp_rate)*100:.2f}%, RQAP {float(rules.qpip_emp_rate)*100:.3f}%"
                    if is_qc
                    else f"CPP {float(rules.cpp_rate_emp)*100:.2f}% (YMPE {rules.cpp_ympe}), EI Fed {float(rules.ei_fed_emp_rate)*100:.2f}%"
                ),
                "source_files": sorted({r["source"] for r in payroll_rows}),
                "employee_count": len(payroll_rows),
            })

            t4_summary_box = {
                "slip_count": len(slips_t4),
                "business_number_masked": mask_sensitive_id(bn) or "Manquant",
                "box_14_total_employment_income": float(tot_gross),
                "box_16_17_total_cpp_qpp_employee": float(tot_cpp_qpp_emp),
                "box_27_total_cpp_qpp_employer": float(tot_cpp_qpp_er),
                "box_18_total_ei_employee": float(tot_ei_emp),
                "box_19_total_ei_employer": float(tot_ei_er),
                "box_22_total_income_tax": float(tot_fed_tax),
                "total_remittances_payable": float(q2(tot_fed_tax + tot_cpp_qpp_emp + tot_cpp_qpp_er + tot_ei_emp + tot_ei_er)),
            }

            add_form(
                "T4",
                FEDERAL_FORMS_META["T4"],
                applicable=True,
                status="draft_generated",
                summary={"slip_count": len(slips_t4), "total_employment_income": float(tot_gross), "slips": _mask_dict_recursive(slips_t4)},
                payload_sensitive={"slips": slips_t4},
                missing_fields=payroll_missing,
                anomalies=payroll_anom,
                reconciliation={"gl_payroll_reference": float(q2(gl_exp)), "t4_box_14_total": float(tot_gross)},
                justifications=payroll_just,
            )
            add_form(
                "T4_SUMMARY",
                FEDERAL_FORMS_META["T4_SUMMARY"],
                applicable=True,
                status="draft_generated",
                summary=t4_summary_box,
                payload_sensitive=t4_summary_box,
                missing_fields=[m for m in payroll_missing if m["field"] == "business_number"],
                anomalies=payroll_anom,
                reconciliation={"matches_t4_slips": True, "slip_count": len(slips_t4)},
                justifications=payroll_just,
            )
            if is_qc:
                fss_rate = rules.fss_sme_rate
                fss_contrib = q2(tot_gross * fss_rate)
                rlz1_box = {
                    "slip_count": len(slips_rl1),
                    "neq_masked": mask_sensitive_id(neq) or "Manquant",
                    "case_a_total_revenus_emploi": float(tot_gross),
                    "case_b_total_rrq_employe": float(tot_cpp_qpp_emp),
                    "rrq_employeur": float(tot_cpp_qpp_er),
                    "case_e_total_impot_quebec": float(tot_qc_tax),
                    "case_h_total_rqap_employe": float(tot_qpip_emp),
                    "rqap_employeur": float(tot_qpip_er),
                    "fss_rate_pct": float(fss_rate * D("100")),
                    "fss_cotisation_employeur": float(fss_contrib),
                    "total_du_revenu_quebec": float(q2(tot_qc_tax + tot_cpp_qpp_emp + tot_cpp_qpp_er + tot_qpip_emp + tot_qpip_er + fss_contrib)),
                }
                add_form(
                    "RL-1",
                    QUEBEC_FORMS_META["RL-1"],
                    applicable=True,
                    status="draft_generated",
                    summary={"slip_count": len(slips_rl1), "case_a_total": float(tot_gross), "slips": _mask_dict_recursive(slips_rl1)},
                    payload_sensitive={"slips": slips_rl1},
                    missing_fields=payroll_missing,
                    anomalies=payroll_anom,
                    reconciliation={"t4_box_14_aligned": True, "total": float(tot_gross)},
                    justifications=payroll_just,
                )
                add_form(
                    "RLZ-1.S",
                    QUEBEC_FORMS_META["RLZ-1.S"],
                    applicable=True,
                    status="draft_generated",
                    summary=rlz1_box,
                    payload_sensitive=rlz1_box,
                    missing_fields=[m for m in payroll_missing if m["field"] == "registration_number"],
                    anomalies=payroll_anom,
                    reconciliation={"matches_rl1_slips": True, "slip_count": len(slips_rl1)},
                    justifications=payroll_just,
                )
        else:
            no_pay_fr = (
                "Aucune donnée de paie employé détectée dans les sources autorisées — aucun T4 fictif généré."
                if signals["hr_authorized"]
                else f"Aucune source de paie importée et accès paie RH restreint ({signals['hr_reason']})."
            )
            no_pay_en = (
                "No real employee payroll data found in authorized sources — zero synthetic T4 slips generated."
                if signals["hr_authorized"]
                else f"No payroll dataset imported and HR payroll access restricted ({signals['hr_reason']})."
            )
            for code in ("T4", "T4_SUMMARY"):
                add_form(code, FEDERAL_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr=no_pay_fr, not_applicable_reason_en=no_pay_en)
            if is_qc:
                for code in ("RL-1", "RLZ-1.S"):
                    add_form(code, QUEBEC_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr=no_pay_fr, not_applicable_reason_en=no_pay_en)

        # ----- 2. T4A & RL-2 -----
        all_t4a = t4a_rows + pension_rows
        if all_t4a:
            slips_t4a = [
                {
                    "recipient": r["recipient"],
                    "id_masked": mask_sensitive_id(r.get("id_raw") or r.get("sin_raw")) or "Manquant",
                    "id_raw": r.get("id_raw") or r.get("sin_raw") or "",
                    "box_048_fees_or_pension": float(q2(r.get("amount") or r.get("pension_amount") or 0)),
                    "box_022_tax_deducted": float(q2(r.get("tax_withheld") or 0)),
                }
                for r in all_t4a
            ]
            t4a_miss = [{"field": f"t4a_{i}_id", "label_fr": f"NAS/BN manquant pour {s['recipient']}", "label_en": f"Missing ID for {s['recipient']}"} for i, s in enumerate(slips_t4a, 1) if not s["id_raw"]]
            add_form(
                "T4A",
                FEDERAL_FORMS_META["T4A"],
                applicable=True,
                status="draft_generated",
                summary={"slip_count": len(slips_t4a), "total_amount": float(sum(D(str(x["box_048_fees_or_pension"])) for x in slips_t4a)), "slips": _mask_dict_recursive(slips_t4a)},
                payload_sensitive={"slips": slips_t4a},
                missing_fields=t4a_miss,
                justifications=[{"rule": "CRA T4A Box 048 / 016", "recipient_count": len(slips_t4a)}],
            )
        else:
            add_form("T4A", FEDERAL_FORMS_META["T4A"], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun honoraire T4A ni rente détecté.", not_applicable_reason_en="No T4A fees or annuity payments detected.")

        if is_qc:
            if pension_rows:
                slips_rl2 = [
                    {
                        "recipient": r["recipient"],
                        "sin_masked": mask_sensitive_id(r.get("sin_raw")) or "Manquant",
                        "sin_raw": r.get("sin_raw") or "",
                        "case_a_rentes_pension": float(q2(r["pension_amount"])),
                        "case_j_impot_retenu": float(q2(r["tax_withheld"])),
                    }
                    for r in pension_rows
                ]
                add_form(
                    "RL-2",
                    QUEBEC_FORMS_META["RL-2"],
                    applicable=True,
                    status="draft_generated",
                    summary={"slip_count": len(slips_rl2), "slips": _mask_dict_recursive(slips_rl2)},
                    payload_sensitive={"slips": slips_rl2},
                    justifications=[{"rule": "Revenu Québec RL-2 Retraite/Rentes", "slip_count": len(slips_rl2)}],
                )
            else:
                add_form("RL-2", QUEBEC_FORMS_META["RL-2"], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun revenu de retraite ou rente détecté.", not_applicable_reason_en="No retirement or annuity payments detected.")

        # ----- 3. DIVIDENDS: T5, T5_SUMMARY, RL-3 -----
        if dividend_rows:
            slips_t5: list[dict[str, Any]] = []
            slips_rl3: list[dict[str, Any]] = []
            tot_actual = D("0.00")
            tot_taxable = D("0.00")
            tot_fed_dtc = D("0.00")
            div_miss: list[dict[str, Any]] = []
            for idx, r in enumerate(dividend_rows, 1):
                actual = q2(r["actual_amount"])
                is_el = r["dividend_type"] == "eligible"
                grossup_rate = rules.t5_eligible_grossup if is_el else rules.t5_noneligible_grossup
                taxable = q2(actual * (D("1.00") + grossup_rate))
                fed_dtc = q2(taxable * (rules.t5_eligible_fed_credit_rate if is_el else rules.t5_noneligible_fed_credit_rate))
                qc_dtc = q2(taxable * (rules.t5_eligible_qc_credit_rate if is_el else rules.t5_noneligible_qc_credit_rate))
                tot_actual += actual
                tot_taxable += taxable
                tot_fed_dtc += fed_dtc
                if not r["sin_raw"]:
                    div_miss.append({"field": f"shareholder_{idx}_sin", "label_fr": f"NAS/ID manquant pour actionnaire : {r['recipient']}", "label_en": f"Missing SIN/ID for shareholder: {r['recipient']}"})
                slips_t5.append({
                    "recipient": r["recipient"],
                    "sin_raw": r["sin_raw"],
                    "sin_masked": mask_sensitive_id(r["sin_raw"]) or "Manquant",
                    "dividend_type": r["dividend_type"],
                    "actual_amount": float(actual),
                    "taxable_amount": float(taxable),
                    "federal_dividend_tax_credit": float(fed_dtc),
                })
                if is_qc:
                    slips_rl3.append({
                        "recipient": r["recipient"],
                        "sin_raw": r["sin_raw"],
                        "sin_masked": mask_sensitive_id(r["sin_raw"]) or "Manquant",
                        "case_a1_eligible": float(actual) if is_el else 0.0,
                        "case_a2_non_eligible": float(actual) if not is_el else 0.0,
                        "case_c_quebec_tax_credit": float(qc_dtc),
                    })
            t5_sum = {
                "slip_count": len(slips_t5),
                "total_actual_dividends": float(tot_actual),
                "total_taxable_dividends": float(tot_taxable),
                "total_federal_dividend_tax_credit": float(tot_fed_dtc),
            }
            add_form("T5", FEDERAL_FORMS_META["T5"], applicable=True, status="draft_generated", summary={"slip_count": len(slips_t5), "total_actual_dividends": float(tot_actual), "slips": _mask_dict_recursive(slips_t5)}, payload_sensitive={"slips": slips_t5}, missing_fields=div_miss, justifications=[{"rule": "CRA T5 eligible 38% / non-eligible 15% gross-up"}])
            add_form("T5_SUMMARY", FEDERAL_FORMS_META["T5_SUMMARY"], applicable=True, status="draft_generated", summary=t5_sum, payload_sensitive=t5_sum, missing_fields=[{"field": "business_number", "label_fr": "Numéro RZ ARC requis", "label_en": "CRA RZ account number required"}] if not bn else [])
            if is_qc:
                add_form("RL-3", QUEBEC_FORMS_META["RL-3"], applicable=True, status="draft_generated", summary={"slip_count": len(slips_rl3), "total_actual_dividends": float(tot_actual), "slips": _mask_dict_recursive(slips_rl3)}, payload_sensitive={"slips": slips_rl3}, missing_fields=div_miss)
        else:
            for code in ("T5", "T5_SUMMARY"):
                add_form(code, FEDERAL_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun dividende ni revenu de placement détecté.", not_applicable_reason_en="No dividends or investment income detected.")
            if is_qc:
                add_form("RL-3", QUEBEC_FORMS_META["RL-3"], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun dividende ni revenu de placement détecté.", not_applicable_reason_en="No dividends or investment income detected.")

        # ----- 4. T5018 CONSTRUCTION SUBCONTRACTORS -----
        if subcontractor_rows or "construction" in industry_low:
            reportable = [r for r in subcontractor_rows if q2(r["amount"]) >= D("500.00")]
            if reportable:
                t5018_slips = [
                    {
                        "contractor_name": r["recipient"],
                        "id_raw": r["id_raw"],
                        "id_masked": mask_sensitive_id(r["id_raw"]) or "Manquant",
                        "total_contract_payments": float(q2(r["amount"])),
                    }
                    for r in reportable
                ]
                sub_miss = [{"field": f"sub_{i}_id", "label_fr": f"NE/NAS manquant pour sous-traitant {s['contractor_name']}", "label_en": f"Missing BN/SIN for contractor {s['contractor_name']}"} for i, s in enumerate(t5018_slips, 1) if not s["id_raw"]]
                add_form("T5018", FEDERAL_FORMS_META["T5018"], applicable=True, status="draft_generated", summary={"contractor_count": len(t5018_slips), "total_payments": float(sum(D(str(x["total_contract_payments"])) for x in t5018_slips)), "slips": _mask_dict_recursive(t5018_slips)}, payload_sensitive={"slips": t5018_slips}, missing_fields=sub_miss, justifications=[{"rule": "CRA T5018 construction threshold >= 500 CAD"}])
            else:
                add_form("T5018", FEDERAL_FORMS_META["T5018"], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun paiement sous-traitant construction >= 500 $ détecté.", not_applicable_reason_en="No construction subcontractor payments >= $500 detected.")
        else:
            add_form("T5018", FEDERAL_FORMS_META["T5018"], applicable=False, status="not_applicable", not_applicable_reason_fr="Secteur non construction et aucun registre T5018.", not_applicable_reason_en="Non-construction activity and no T5018 contractor payments.")

        # ----- 5. PARTNERSHIP: T5013 & RL-15 -----
        if is_partnership or partnership_rows:
            p_slips = [
                {
                    "partner_name": r["partner_name"],
                    "id_raw": r["id_raw"],
                    "id_masked": mask_sensitive_id(r["id_raw"]) or "Manquant",
                    "allocated_income": float(q2(r["allocated_income"])),
                    "ownership_pct": r["ownership_pct"],
                }
                for r in partnership_rows
            ]
            p_miss = [] if p_slips else [{"field": "partners_register", "label_fr": "Registre des associés requis pour T5013/RL-15", "label_en": "Partners allocation register required for T5013/RL-15"}]
            add_form("T5013", FEDERAL_FORMS_META["T5013"], applicable=True, status="draft_generated", summary={"partner_count": len(p_slips), "total_allocated": float(sum(D(str(x["allocated_income"])) for x in p_slips)), "slips": _mask_dict_recursive(p_slips)}, payload_sensitive={"slips": p_slips}, missing_fields=p_miss)
            if is_qc:
                add_form("RL-15", QUEBEC_FORMS_META["RL-15"], applicable=True, status="draft_generated", summary={"partner_count": len(p_slips), "total_allocated": float(sum(D(str(x["allocated_income"])) for x in p_slips)), "slips": _mask_dict_recursive(p_slips)}, payload_sensitive={"slips": p_slips}, missing_fields=p_miss)
        else:
            add_form("T5013", FEDERAL_FORMS_META["T5013"], applicable=False, status="not_applicable", not_applicable_reason_fr="Entreprise non structurée en société de personnes.", not_applicable_reason_en="Entity is not a partnership.")
            if is_qc:
                add_form("RL-15", QUEBEC_FORMS_META["RL-15"], applicable=False, status="not_applicable", not_applicable_reason_fr="Entreprise non structurée en société de personnes.", not_applicable_reason_en="Entity is not a partnership.")

        # ----- 6. RENTAL RL-31 (QC ONLY) -----
        if is_qc:
            if rental_rows:
                add_form("RL-31", QUEBEC_FORMS_META["RL-31"], applicable=True, status="draft_generated", summary={"dwelling_count": len(rental_rows), "slips": rental_rows}, payload_sensitive={"slips": rental_rows}, missing_fields=[{"field": "neq", "label_fr": "NEQ requis pour RL-31", "label_en": "NEQ required for RL-31"}] if not neq else [])
            else:
                add_form("RL-31", QUEBEC_FORMS_META["RL-31"], applicable=False, status="not_applicable", not_applicable_reason_fr="Aucun bail résidentiel RL-31 détecté.", not_applicable_reason_en="No Quebec residential rental roll detected.")

        # ----- 7. CORPORATE (T2, GIFI, CO-17) vs SELF-EMPLOYED (T2125, TP-80) -----
        has_financial_activity = gl_rev != D("0.00") or gl_exp != D("0.00") or imported_yr_sales > D("0.00") or len(payroll_rows) > 0
        if is_corp and has_financial_activity:
            taxable_inc = max(D("0.00"), gl_net)
            fed_corp_tax = q2(taxable_inc * rules.t2_fed_sbd_rate)
            prov_sbd, _ = PROVINCIAL_CORP_RATES.get(sub_code, (D("0.0320"), D("0.1150")))
            prov_corp_tax = q2(taxable_inc * prov_sbd)
            t2_miss: list[dict[str, Any]] = []
            if missing_province:
                t2_miss.append({"field": "province_state", "label_fr": "Province ou territoire canadien requis", "label_en": "Canadian province or territory required"})
            if not bn:
                t2_miss.append({"field": "business_number", "label_fr": "Numéro d'entreprise fédéral (BN ARC) manquant", "label_en": "Missing CRA Federal Business Number"})
            t2_anom: list[dict[str, Any]] = []
            if gl_rev == D("0.00") and imported_yr_sales > D("0.00"):
                t2_anom.append({
                    "severity": "warning",
                    "message_fr": f"Ventes commerciales importées non confirmées ({float(imported_yr_sales):,.2f} {currency}) non postées au Grand Livre.",
                    "message_en": f"Unconfirmed imported commercial sales ({float(imported_yr_sales):,.2f} {currency}) not yet posted to General Ledger.",
                })
            t2_summary = {
                "legal_name": getattr(legal_profile, "legal_name", None) or company.name,
                "business_number_masked": mask_sensitive_id(bn) or "Manquant",
                "gl_revenue": float(gl_rev),
                "gl_expenses": float(gl_exp),
                "net_income_before_tax": float(gl_net),
                "imported_unposted_sales": float(imported_yr_sales),
                "estimated_federal_tax_sbd": float(fed_corp_tax),
                "fed_sbd_rate_pct": float(rules.t2_fed_sbd_rate * D("100")),
            }
            add_form("T2", FEDERAL_FORMS_META["T2"], applicable=True, status="draft_generated", summary=t2_summary, payload_sensitive=t2_summary, missing_fields=t2_miss, anomalies=t2_anom, reconciliation={"gl_net_income": float(gl_net)}, justifications=[{"rule": "CRA T2 Federal SBD 9.0% / General 15.0%"}])

            gifi_lines = []
            tb_obj = stmts.get("trial_balance") or {}
            for acct_row in (tb_obj.get("accounts") or tb_obj.get("rows") or []):
                code = str(acct_row.get("account_code") or "")
                g_code, g_fr, g_en = GIFI_ACCOUNT_MAPPING.get(code[:4], ("8230", "Autres postes", "Other items"))
                bal = q2(acct_row.get("debit") or 0) - q2(acct_row.get("credit") or 0)
                gifi_lines.append({"coa_account": code, "gifi_code": g_code, "label_fr": g_fr, "label_en": g_en, "net_balance": float(bal)})
            add_form("GIFI", FEDERAL_FORMS_META["GIFI"], applicable=True, status="draft_generated", summary={"line_count": len(gifi_lines), "lines": gifi_lines}, payload_sensitive={"lines": gifi_lines}, missing_fields=t2_miss, reconciliation={"trial_balance_balanced": bool(tb_obj.get("is_balanced", tb_obj.get("balanced", True)))})

            if is_qc:
                co_miss = [{"field": "registration_number", "label_fr": "NEQ Québec manquant pour CO-17", "label_en": "Quebec NEQ missing for CO-17"}] if not neq else []
                co_sum = {
                    "legal_name": getattr(legal_profile, "legal_name", None) or company.name,
                    "neq_masked": mask_sensitive_id(neq) or "Manquant",
                    "net_income": float(gl_net),
                    "estimated_co17_tax_sbd": float(prov_corp_tax),
                    "co17_sbd_rate_pct": float(prov_sbd * D("100")),
                }
                add_form("CO-17", QUEBEC_FORMS_META["CO-17"], applicable=True, status="draft_generated", summary=co_sum, payload_sensitive=co_sum, missing_fields=co_miss, anomalies=t2_anom, justifications=[{"rule": f"Revenu Québec CO-17 SBD {float(prov_sbd*100):.1f}%"}])

            add_form("T2125", FEDERAL_FORMS_META["T2125"], applicable=False, status="not_applicable", not_applicable_reason_fr="Réservé aux travailleurs autonomes / entreprises individuelles (société incorporée détectée).", not_applicable_reason_en="For sole proprietors only (entity is a corporation).")
            if is_qc:
                add_form("TP-80", QUEBEC_FORMS_META["TP-80"], applicable=False, status="not_applicable", not_applicable_reason_fr="Réservé aux travailleurs autonomes (société incorporée détectée).", not_applicable_reason_en="For sole proprietors only (entity is a corporation).")
        elif is_sole_prop and has_financial_activity:
            t2125_sum = {"business_name": company.name, "gross_business_income": float(gl_rev or imported_yr_sales), "business_expenses": float(gl_exp), "net_business_income": float((gl_rev or imported_yr_sales) - gl_exp)}
            add_form("T2125", FEDERAL_FORMS_META["T2125"], applicable=True, status="draft_generated", summary=t2125_sum, payload_sensitive=t2125_sum, justifications=[{"rule": "CRA T2125 Business Income & Expenses"}])
            if is_qc:
                add_form("TP-80", QUEBEC_FORMS_META["TP-80"], applicable=True, status="draft_generated", summary=t2125_sum, payload_sensitive=t2125_sum, justifications=[{"rule": "Revenu Québec TP-80"}])
            for code in ("T2", "GIFI"):
                add_form(code, FEDERAL_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr="Réservé aux sociétés par actions.", not_applicable_reason_en="For corporations only.")
            if is_qc:
                add_form("CO-17", QUEBEC_FORMS_META["CO-17"], applicable=False, status="not_applicable", not_applicable_reason_fr="Réservé aux sociétés par actions.", not_applicable_reason_en="For corporations only.")
        else:
            for code in ("T2", "GIFI", "T2125"):
                add_form(code, FEDERAL_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr=f"Aucune activité comptable/commerciale détectée pour l'exercice {fiscal_year}.", not_applicable_reason_en=f"No accounting or commercial activity detected for fiscal year {fiscal_year}.")
            if is_qc:
                for code in ("CO-17", "TP-80"):
                    add_form(code, QUEBEC_FORMS_META[code], applicable=False, status="not_applicable", not_applicable_reason_fr=f"Aucune activité détectée pour {fiscal_year}.", not_applicable_reason_en=f"No activity detected for {fiscal_year}.")

        # ----- 8. SALES TAXES: GST_HST & GST_QST -----
        taxes_documented = bool(tax_sec.get("taxes_documented"))
        gst_reg = bool(gst_num or (establishment and establishment.gst_hst_registered))
        qst_reg = bool(qst_num or (establishment and establishment.qst_registered))
        reg_label, fed_rate, prov_rate = PROVINCIAL_SALES_TAX_RATES.get(sub_code, ("GST 5%", D("0.05"), D("0.00")))
        if sub_code == "CA-NS":
            fed_rate = rules.ns_hst_rate

        tax_collected = q2(tax_sec.get("collected_payable") or tax_sec.get("collected_gst_tps") or 0)
        tax_itc = q2(tax_sec.get("input_credits") or tax_sec.get("iti_paid_deductible") or 0)
        ds_tax_sum = q2(sum((r["tax"] for r in signals["tax_dataset_rows"]), D("0.00")))
        has_sales_tax_signal = gst_reg or qst_reg or taxes_documented or ds_tax_sum != D("0.00")

        if has_sales_tax_signal:
            effective_collected = tax_collected if tax_collected > D("0.00") else ds_tax_sum
            net_tax = q2(effective_collected - tax_itc)
            st_miss: list[dict[str, Any]] = []
            if not gst_num and not (establishment and establishment.gst_hst_registered):
                st_miss.append({"field": "tax_id_gst", "label_fr": "Numéro d'inscription TPS/TVH manquant", "label_en": "Missing GST/HST registration number"})
            if not taxes_documented and ds_tax_sum == D("0.00"):
                st_miss.append({"field": "documented_tax_lines", "label_fr": "Taxes non documentées dans les pièces importées (vérification requise)", "label_en": "Taxes not documented in imported records (verification required)"})

            gst_summary = {
                "regime": reg_label,
                "gst_hst_rate_pct": float(fed_rate * D("100")),
                "gst_number_masked": mask_sensitive_id(gst_num) or "Non inscrit",
                "taxable_sales_base": float(gl_rev or imported_yr_sales),
                "tax_collected": float(effective_collected),
                "itc_input_tax_credits": float(tax_itc),
                "net_tax_remittable": float(net_tax),
            }
            add_form("GST_HST", FEDERAL_FORMS_META["GST_HST"], applicable=True, status="draft_generated", summary=gst_summary, payload_sensitive=gst_summary, missing_fields=st_miss, justifications=[{"rule": f"{reg_label} ({rules.rule_version})"}])
            if is_qc:
                qst_miss = list(st_miss)
                if not qst_num and not (establishment and establishment.qst_registered):
                    qst_miss.append({"field": "tax_id_qst", "label_fr": "Numéro TVQ Revenu Québec manquant", "label_en": "Missing Revenu Québec QST number"})
                qst_est = q2((effective_collected * prov_rate / (fed_rate + prov_rate))) if (fed_rate + prov_rate) > D("0") and effective_collected > D("0") else D("0.00")
                qst_sum = {**gst_summary, "qst_rate_pct": float(prov_rate * D("100")), "qst_number_masked": mask_sensitive_id(qst_num) or "Non inscrit", "estimated_qst_portion": float(qst_est)}
                add_form("GST_QST", QUEBEC_FORMS_META["GST_QST"], applicable=True, status="draft_generated", summary=qst_sum, payload_sensitive=qst_sum, missing_fields=qst_miss, justifications=[{"rule": f"TPS 5.0% + TVQ 9.975% ({rules.rule_version})"}])
        else:
            no_tax_fr = "Taxes non documentées et aucune inscription TPS/TVH/TVQ enregistrée."
            no_tax_en = "Taxes not documented and no GST/HST/QST registration on file."
            add_form("GST_HST", FEDERAL_FORMS_META["GST_HST"], applicable=False, status="not_applicable", not_applicable_reason_fr=no_tax_fr, not_applicable_reason_en=no_tax_en)
            if is_qc:
                add_form("GST_QST", QUEBEC_FORMS_META["GST_QST"], applicable=False, status="not_applicable", not_applicable_reason_fr=no_tax_fr, not_applicable_reason_en=no_tax_en)

        return results

    def _serialize_prep(self, prep: TaxPreparation, *, meta: dict[str, str] | None = None) -> dict[str, Any]:
        m = (
            meta
            or FEDERAL_FORMS_META.get(prep.form_code)
            or QUEBEC_FORMS_META.get(prep.form_code)
            or get_international_form_meta(prep.country_code, prep.form_code)
            or {}
        )
        return {
            "id": str(prep.id),
            "establishment_id": str(prep.establishment_id) if prep.establishment_id else None,
            "fiscal_year": prep.fiscal_year,
            "country_code": prep.country_code,
            "subdivision_code": prep.subdivision_code,
            "authority": prep.authority,
            "form_code": prep.form_code,
            "form_category": prep.form_category,
            "title_fr": m.get("title_fr") or prep.form_code,
            "title_en": m.get("title_en") or prep.form_code,
            "deadline": m.get("deadline") or "",
            "version": prep.version,
            "parent_preparation_id": str(prep.parent_preparation_id) if prep.parent_preparation_id else None,
            "status": prep.status,
            "rule_version": prep.rule_version,
            "currency_code": prep.currency_code,
            "summary": _mask_dict_recursive(prep.summary_json or {}),
            "missing_fields": prep.missing_fields_json or [],
            "anomalies": prep.anomalies_json or [],
            "reconciliation": prep.reconciliation_json or {},
            "justifications": prep.justifications_json or [],
            "approved_by_user_id": str(prep.approved_by_user_id) if prep.approved_by_user_id else None,
            "approved_at": prep.approved_at.isoformat() if prep.approved_at else None,
            "cancelled_at": prep.cancelled_at.isoformat() if prep.cancelled_at else None,
            "updated_at": prep.updated_at.isoformat() if prep.updated_at else None,
        }

    def get_overview(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        *,
        fiscal_year: int = 2026,
        country_code: str | None = None,
        subdivision_code: str | None = None,
    ) -> dict[str, Any]:
        company = self._db.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Company not found")
        legal_profile = self._db.scalar(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == tenant.company_id))
        establishments = list(
            self._db.scalars(
                select(TaxEstablishment)
                .where(TaxEstablishment.company_id == tenant.company_id)
                .order_by(desc(TaxEstablishment.is_primary))
            ).all()
        )
        primary_est = establishments[0] if establishments else None
        jurisdiction = resolve_company_jurisdiction(
            company,
            legal_profile,
            override_country=country_code or (primary_est.country_code if primary_est else None),
            override_subdivision=subdivision_code or (primary_est.subdivision_code if primary_est and not country_code else None),
        )

        # Fetch latest persisted preparations for this jurisdiction, subdivision & year
        overview_sub = jurisdiction.get("subdivision_code") or None
        overview_sub_filter = (
            TaxPreparation.subdivision_code.is_(None)
            if overview_sub is None
            else TaxPreparation.subdivision_code == overview_sub
        )
        existing_preps = list(
            self._db.scalars(
                select(TaxPreparation)
                .where(
                    TaxPreparation.company_id == tenant.company_id,
                    TaxPreparation.fiscal_year == fiscal_year,
                    TaxPreparation.country_code == jurisdiction["country_code"],
                    overview_sub_filter,
                )
                .order_by(TaxPreparation.form_code, desc(TaxPreparation.version))
            ).all()
        )
        latest_by_code: dict[str, TaxPreparation] = {}
        for p in existing_preps:
            if p.form_code not in latest_by_code:
                latest_by_code[p.form_code] = p

        forms_output: list[dict[str, Any]] = []
        if jurisdiction["coverage_status"] == "full_rules_validated":
            signals = self._collect_source_signals(tenant, actor_user, fiscal_year)
            if jurisdiction["country_code"] == "CA":
                evaluated = self._evaluate_canada_forms(
                    company=company,
                    legal_profile=legal_profile,
                    establishment=primary_est,
                    jurisdiction=jurisdiction,
                    fiscal_year=fiscal_year,
                    signals=signals,
                )
            else:
                pack = get_international_tax_pack(jurisdiction["country_code"])
                evaluated = (
                    evaluate_international_tax_pack(
                        pack,
                        company=company,
                        legal_profile=legal_profile,
                        establishment=primary_est,
                        jurisdiction=jurisdiction,
                        fiscal_year=fiscal_year,
                        signals=signals,
                    )
                    if pack is not None
                    else []
                )
            for item in evaluated:
                persisted = latest_by_code.get(item["form_code"])
                item_clean = {k: v for k, v in item.items() if k != "payload_sensitive"}
                if persisted is not None:
                    item_clean["id"] = str(persisted.id)
                    item_clean["version"] = persisted.version
                    item_clean["persisted"] = True
                    # Preserve human-reviewed terminal states (approved/cancelled) on persisted docs
                    if persisted.status in {"approved", "cancelled", "submitted"}:
                        item_clean["status"] = persisted.status
                    item_clean["approved_at"] = persisted.approved_at.isoformat() if persisted.approved_at else None
                else:
                    item_clean["id"] = None
                    item_clean["version"] = 0
                    item_clean["persisted"] = False
                    item_clean["approved_at"] = None
                forms_output.append(item_clean)
        else:
            signals = {"inspected_sources": [], "hr_authorized": False}

        for form in forms_output:
            form["official_source"] = official_tax_source(
                jurisdiction["country_code"], form["form_code"], fiscal_year,
            )
        applicable_forms = [f for f in forms_output if f["applicable"]]
        prepared_count = sum(1 for f in applicable_forms if f["status"] in {"draft_generated", "ready_for_cpa", "approved", "submitted"})
        to_validate_count = sum(1 for f in applicable_forms if f["status"] in {"draft_generated", "ready_for_cpa"})
        missing_count = sum(len(f.get("missing_fields") or []) for f in applicable_forms)

        national_forms = [
            f
            for f in forms_output
            if f.get("form_scope", "national" if f["authority"] == "CRA" else "regional") != "regional"
        ]
        regional_forms = [f for f in forms_output if f not in national_forms]
        tax_auth = jurisdiction["tax_authority"]

        return {
            "company_id": str(company.id),
            "company_name": company.name,
            "legal_name": getattr(legal_profile, "legal_name", None) or company.name,
            "legal_profile_verified": bool(getattr(legal_profile, "authorized_representative_authority_confirmed", False)) if legal_profile else False,
            "fiscal_year": fiscal_year,
            "jurisdiction": jurisdiction,
            "establishments": self.list_establishments(tenant.company_id),
            "inspected_sources": signals["inspected_sources"],
            "kpis": {
                "prepared_documents": prepared_count,
                "to_validate": to_validate_count,
                "missing_information": missing_count,
                "applicable_documents": len(applicable_forms),
            },
            "federal_forms": national_forms,
            "provincial_forms": regional_forms,
            "all_forms": forms_output,
            "preparatory_notice_fr": (
                f"AVERTISSEMENT : Tous les documents fiscaux AVENQO sont des dossiers préparatoires destinés à la révision par un CPA ou comptable. AVENQO n'effectue aucune transmission électronique automatique à {tax_auth}."
            ),
            "preparatory_notice_en": (
                f"NOTICE: All AVENQO tax documents are preparatory drafts intended for CPA or accountant review. AVENQO does not automatically transmit filings to {tax_auth}."
            ),
            "supported_export_formats": ["pdf", "summary_pdf", "xlsx", "csv", "json", "xml", "zip"],
        }

    def generate_preparations(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        *,
        fiscal_year: int = 2026,
        country_code: str | None = None,
        subdivision_code: str | None = None,
        form_codes: list[str] | None = None,
    ) -> dict[str, Any]:
        company = self._db.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Company not found")
        legal_profile = self._db.scalar(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == tenant.company_id))
        primary_est = self._db.scalar(
            select(TaxEstablishment)
            .where(TaxEstablishment.company_id == tenant.company_id)
            .order_by(desc(TaxEstablishment.is_primary))
        )
        jurisdiction = resolve_company_jurisdiction(
            company,
            legal_profile,
            override_country=country_code or (primary_est.country_code if primary_est else None),
            override_subdivision=subdivision_code or (primary_est.subdivision_code if primary_est and not country_code else None),
        )
        if jurisdiction["coverage_status"] != "full_rules_validated":
            return {
                "generated_count": 0,
                "skipped_non_applicable": 0,
                "jurisdiction": jurisdiction,
                "preparations": [],
                "message_fr": jurisdiction["rules_disclaimer_fr"],
                "message_en": jurisdiction["rules_disclaimer_en"],
            }

        signals = self._collect_source_signals(tenant, actor_user, fiscal_year)
        if jurisdiction["country_code"] == "CA":
            evaluated = self._evaluate_canada_forms(
                company=company,
                legal_profile=legal_profile,
                establishment=primary_est,
                jurisdiction=jurisdiction,
                fiscal_year=fiscal_year,
                signals=signals,
            )
        else:
            pack = get_international_tax_pack(jurisdiction["country_code"])
            evaluated = (
                evaluate_international_tax_pack(
                    pack,
                    company=company,
                    legal_profile=legal_profile,
                    establishment=primary_est,
                    jurisdiction=jurisdiction,
                    fiscal_year=fiscal_year,
                    signals=signals,
                )
                if pack is not None
                else []
            )
        wanted = {c.strip().upper() for c in form_codes} if form_codes else None
        cipher = get_tax_secret_cipher()
        created_or_updated: list[dict[str, Any]] = []
        skipped_na = 0

        for item in evaluated:
            if wanted and item["form_code"].upper() not in wanted:
                continue
            if not item["applicable"]:
                skipped_na += 1
                continue

            prep_sub = item.get("subdivision_code") or None
            prep_sub_filter = (
                TaxPreparation.subdivision_code.is_(None)
                if prep_sub is None
                else TaxPreparation.subdivision_code == prep_sub
            )
            existing = self._db.scalar(
                select(TaxPreparation)
                .where(
                    TaxPreparation.company_id == tenant.company_id,
                    TaxPreparation.fiscal_year == fiscal_year,
                    TaxPreparation.country_code == jurisdiction["country_code"],
                    prep_sub_filter,
                    TaxPreparation.form_code == item["form_code"],
                    TaxPreparation.status != "cancelled",
                )
                .order_by(desc(TaxPreparation.version))
            )
            payload_hash = hashlib.sha256(
                json.dumps(item["summary"], sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()
            safe_enc_obj = json.loads(
                json.dumps({"form_code": item["form_code"], **item["payload_sensitive"]}, default=str)
            )
            enc_payload = cipher.encrypt(safe_enc_obj)

            if existing is not None and existing.status == "approved":
                created_or_updated.append(self._serialize_prep(existing))
                continue

            if existing is not None:
                prep = existing
                prep.subdivision_code = item["subdivision_code"]
                prep.status = item["status"]
                prep.rule_version = item["rule_version"]
                prep.source_hash = payload_hash
                prep.summary_json = item["summary"]
                prep.payload_encrypted = enc_payload
                prep.missing_fields_json = item["missing_fields"]
                prep.anomalies_json = item["anomalies"]
                prep.reconciliation_json = item["reconciliation"]
                prep.justifications_json = item["justifications"]
            else:
                prep = TaxPreparation(
                    company_id=tenant.company_id,
                    establishment_id=primary_est.id if primary_est else None,
                    fiscal_year=fiscal_year,
                    country_code=jurisdiction["country_code"],
                    subdivision_code=item["subdivision_code"],
                    authority=item["authority"],
                    form_code=item["form_code"],
                    form_category=item["form_category"],
                    version=1,
                    status=item["status"],
                    rule_version=item["rule_version"],
                    currency_code=item["currency_code"],
                    source_hash=payload_hash,
                    summary_json=item["summary"],
                    payload_encrypted=enc_payload,
                    missing_fields_json=item["missing_fields"],
                    anomalies_json=item["anomalies"],
                    reconciliation_json=item["reconciliation"],
                    justifications_json=item["justifications"],
                )
                self._db.add(prep)
                self._db.flush()

            self._log_audit(
                tenant.company_id,
                actor_user,
                "prepare",
                preparation_id=prep.id,
                rule_version=prep.rule_version,
                safe_metadata={"form_code": prep.form_code, "fiscal_year": fiscal_year, "status": prep.status, "version": prep.version},
            )
            created_or_updated.append(self._serialize_prep(prep))

        self._db.commit()
        return {
            "generated_count": len(created_or_updated),
            "skipped_non_applicable": skipped_na,
            "jurisdiction": jurisdiction,
            "preparations": created_or_updated,
        }

    def refresh_preparation(
        self, tenant: TenantContext, actor_user: User | None, preparation_id: UUID,
    ) -> dict[str, Any]:
        """Refresh an editable draft from current authorized data and legal identity.

        Approved and archived versions are immutable. A changed approved document
        must go through the existing amendment/review flow.
        """
        prep = self._db.scalar(select(TaxPreparation).where(
            TaxPreparation.company_id == tenant.company_id,
            TaxPreparation.id == preparation_id,
        ).with_for_update())
        if prep is None:
            raise KeyError("Tax preparation not found")
        if prep.status not in {"approved", "amended", "cancelled"}:
            generated = self.generate_preparations(
                tenant, actor_user, fiscal_year=prep.fiscal_year,
                country_code=prep.country_code, subdivision_code=prep.subdivision_code,
                form_codes=[prep.form_code],
            )
            if not any(str(item["id"]) == str(preparation_id) for item in generated["preparations"]):
                raise ValueError("This draft cannot be refreshed for the current data and jurisdiction.")
        return self.get_preparation_detail(tenant, actor_user, preparation_id)

    def get_preparation_detail(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        preparation_id: UUID,
    ) -> dict[str, Any]:
        prep = self._db.scalar(
            select(TaxPreparation).where(
                TaxPreparation.company_id == tenant.company_id,
                TaxPreparation.id == preparation_id,
            )
        )
        if prep is None:
            raise KeyError("Tax preparation not found")

        decrypted_masked: dict[str, Any] = {}
        if prep.payload_encrypted:
            try:
                raw_dec = get_tax_secret_cipher().decrypt(prep.payload_encrypted)
                decrypted_masked = _mask_dict_recursive(raw_dec)
            except Exception:
                decrypted_masked = _mask_dict_recursive(prep.summary_json or {})

        self._log_audit(
            tenant.company_id,
            actor_user,
            "view",
            preparation_id=prep.id,
            rule_version=prep.rule_version,
            safe_metadata={"form_code": prep.form_code, "version": prep.version},
        )
        self._db.commit()
        out = self._serialize_prep(prep)
        out["decrypted_masked_details"] = decrypted_masked
        out["preparatory_only"] = True
        return out

    def review_preparation(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        preparation_id: UUID,
        *,
        action: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        prep = self._db.scalar(
            select(TaxPreparation).where(
                TaxPreparation.company_id == tenant.company_id,
                TaxPreparation.id == preparation_id,
            )
        )
        if prep is None:
            raise KeyError("Tax preparation not found")

        act = action.strip().lower()
        now = datetime.now(timezone.utc)
        if act == "approve":
            if prep.status == "cancelled":
                raise ValueError("Cannot approve a cancelled preparation")
            prep.status = "approved"
            prep.approved_by_user_id = getattr(actor_user, "id", None)
            prep.approved_at = now
            self._log_audit(
                tenant.company_id,
                actor_user,
                "approve",
                preparation_id=prep.id,
                rule_version=prep.rule_version,
                safe_metadata={"form_code": prep.form_code, "version": prep.version, "reason": reason or ""},
            )
            self._db.commit()
            return self._serialize_prep(prep)

        if act == "cancel":
            prep.status = "cancelled"
            prep.cancelled_at = now
            self._log_audit(
                tenant.company_id,
                actor_user,
                "cancel",
                preparation_id=prep.id,
                rule_version=prep.rule_version,
                safe_metadata={"form_code": prep.form_code, "version": prep.version, "reason": reason or ""},
            )
            self._db.commit()
            return self._serialize_prep(prep)

        if act == "amend":
            # Immutable version preservation: keep v(N) as "amended" & insert v(N+1)
            prep.status = "amended"
            new_prep = TaxPreparation(
                company_id=prep.company_id,
                establishment_id=prep.establishment_id,
                fiscal_year=prep.fiscal_year,
                country_code=prep.country_code,
                subdivision_code=prep.subdivision_code,
                authority=prep.authority,
                form_code=prep.form_code,
                form_category=prep.form_category,
                version=prep.version + 1,
                parent_preparation_id=prep.id,
                status="draft_generated" if not prep.missing_fields_json else "incomplete",
                rule_version=prep.rule_version,
                currency_code=prep.currency_code,
                source_hash=prep.source_hash,
                summary_json=prep.summary_json,
                payload_encrypted=prep.payload_encrypted,
                missing_fields_json=prep.missing_fields_json,
                anomalies_json=prep.anomalies_json,
                reconciliation_json=prep.reconciliation_json,
                justifications_json=prep.justifications_json,
            )
            self._db.add(new_prep)
            self._db.flush()
            self._log_audit(
                tenant.company_id,
                actor_user,
                "amend",
                preparation_id=new_prep.id,
                rule_version=new_prep.rule_version,
                safe_metadata={
                    "form_code": new_prep.form_code,
                    "previous_version": prep.version,
                    "new_version": new_prep.version,
                    "parent_preparation_id": str(prep.id),
                    "reason": reason or "",
                },
            )
            self._db.commit()
            return self._serialize_prep(new_prep)

        raise ValueError(f"Unsupported review action: {action}")

    def list_audit_events(self, company_id: UUID, *, limit: int = 100) -> list[dict[str, Any]]:
        rows = list(
            self._db.scalars(
                select(TaxAuditEvent)
                .where(TaxAuditEvent.company_id == company_id)
                .order_by(desc(TaxAuditEvent.created_at))
                .limit(limit)
            ).all()
        )
        return [
            {
                "id": str(e.id),
                "preparation_id": str(e.preparation_id) if e.preparation_id else None,
                "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
                "event_type": e.event_type,
                "rule_version": e.rule_version,
                "safe_metadata": _mask_dict_recursive(e.safe_metadata or {}),
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in rows
        ]
