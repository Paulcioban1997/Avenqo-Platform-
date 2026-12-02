"""Core deterministic evaluation engine for International Tax Packs (48 non-CA countries).

Design invariants:
- Versioned by fiscal year (`2024`, `2025`, `2026`); unsupported years raise ValueError.
- Strictly conditional on real authorized company data (payroll, dividends,
  contractors, partnerships, indirect sales tax, corporate or sole-proprietor
  income): NEVER fabricates payroll/dividend slips on sales-only imports.
- Sensitive identifiers (SSN/NIF/NIR/Steuer-ID/CNP/NINO/MyNumber/PAN/etc.) are masked in public
  summaries and encrypted in `payload_encrypted` by `TaxIntelligenceEngine`.
- Every document explicitly carries `preparatory_only=True` and official tax
  authority reference URLs; AVENQO never claims government homologation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any

from backend.app.services.tax_rules_canada import D, mask_sensitive_id, q2


def _mask_dict_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in ("sin", "nas", "ssn", "tin", "id_raw")) and isinstance(v, str):
                out[k] = mask_sensitive_id(v)
            else:
                out[k] = _mask_dict_safe(v)
        return out
    if isinstance(obj, list):
        return [_mask_dict_safe(x) for x in obj]
    return obj


@dataclass(frozen=True)
class TaxFormSpec:
    form_code: str
    domain: str  # "payroll" | "payroll_summary" | "indirect_tax" | "corporate" | "self_employed" | "dividend" | "contractor" | "partnership"
    authority: str
    title_fr: str
    title_en: str
    deadline: str
    scope: str = "national"  # "national" | "regional"


@dataclass(frozen=True)
class YearRateProfile:
    fiscal_year: int
    corp_small_rate: Decimal
    corp_general_rate: Decimal
    corp_surcharge_rate: Decimal
    self_employed_rate: Decimal
    payroll_emp_social_rate: Decimal
    payroll_er_social_rate: Decimal
    payroll_income_wht_default: Decimal
    payroll_social_cap: Decimal | None
    indirect_standard_rate: Decimal
    indirect_reduced_rate: Decimal
    dividend_wht_rate: Decimal
    official_citation: str


@dataclass(frozen=True)
class SubdivisionRateOverride:
    subdivision_code: str
    local_authority: str
    indirect_rate_override: Decimal | None = None
    corp_local_rate: Decimal = D("0.0000")
    payroll_local_rate: Decimal = D("0.0000")
    note: str = ""


@dataclass(frozen=True)
class InternationalTaxPackSpec:
    country_code: str
    country_name_en: str
    country_name_fr: str
    authority_short: str
    authority_full: str
    currency_code: str
    indirect_tax_name: str
    accounting_standard: str
    tax_id_label_fr: str
    tax_id_label_en: str
    indirect_id_label_fr: str
    indirect_id_label_en: str
    official_url: str
    forms: tuple[TaxFormSpec, ...]
    years: dict[int, YearRateProfile]
    subdivision_overrides: dict[str, SubdivisionRateOverride] = field(default_factory=dict)
    corp_sme_cap: Decimal | None = None
    dividend_exemption_threshold: Decimal = D("0.00")
    self_employed_tax_base: str = "net_profit"  # "net_profit" | "gross_turnover"
    corporate_tax_base: str = "net_income"  # "net_income" | "distributed_profit"

    @property
    def supported_years(self) -> tuple[int, ...]:
        return tuple(sorted(self.years.keys()))


def evaluate_international_tax_pack(
    pack: InternationalTaxPackSpec,
    *,
    company: Any,
    legal_profile: Any,
    establishment: Any,
    jurisdiction: dict[str, Any],
    fiscal_year: int,
    signals: dict[str, Any],
) -> list[dict[str, Any]]:
    """Deterministically evaluate every tax obligation defined in an InternationalTaxPackSpec."""
    if fiscal_year not in pack.years:
        supported = ", ".join(str(y) for y in sorted(pack.years))
        raise ValueError(
            f"Unsupported tax rules year {fiscal_year} for {pack.country_code}; validated years: {supported}"
        )

    yr = pack.years[fiscal_year]
    sub_code = str(jurisdiction.get("subdivision_code") or "")
    sub_ovr = pack.subdivision_overrides.get(sub_code)
    rule_version = f"{pack.country_code}-{fiscal_year}.1"
    currency = getattr(company, "display_currency", None) or getattr(company, "currency_code", None) or pack.currency_code

    tax_id = (
        (getattr(legal_profile, "business_number", None) or "")
        or (getattr(legal_profile, "registration_number", None) or "")
    ).strip()
    indirect_id = (
        (getattr(legal_profile, "tax_id_other", None) or "")
        or (getattr(legal_profile, "tax_id_gst", None) or "")
    ).strip()

    entity_raw = (
        (establishment.legal_form if establishment else None)
        or (getattr(legal_profile, "legal_entity_type", None) if legal_profile else None)
        or "Corporation"
    )
    ent_low = entity_raw.lower()
    ent_tokens = set(re.findall(r"[a-z0-9à-ÿ]+", ent_low))
    is_sole_prop = bool(ent_tokens & {"me", "ei", "pfa", "fop"}) or any(
        tok in ent_low
        for tok in ("sole", "propriet", "autonome", "individual", "indépendant", "freelanc", "enreg")
    )
    is_partnership = bool(ent_tokens & {"llp", "senc", "snc", "kg", "ohg"}) or any(
        tok in ent_low for tok in ("partner", "société de personnes")
    )
    is_corp = not is_sole_prop and not is_partnership

    payroll_rows = signals["payroll_rows"]
    dividend_rows = signals["dividend_rows"]
    subcontractor_rows = signals["subcontractor_rows"] + signals["t4a_rows"]
    partnership_rows = signals["partnership_rows"]

    stmts = signals["statements"]
    gl_entries = stmts.get("general_ledger") if isinstance(stmts.get("general_ledger"), list) else []
    fin_acc = stmts.get("financial_accuracy") or {}
    intel = signals["intelligence"]
    imp_tier = (intel.get("epistemological_tiers") or {}).get("imported_financials") or {}

    fy_acc = signals.get("fy_accounting")
    if isinstance(fy_acc, dict):
        gl_rev = q2(fy_acc.get("gl_revenue") or 0)
        gl_exp = q2(fy_acc.get("gl_expenses") or 0)
        taxes_documented = bool(fy_acc.get("taxes_documented"))
        tax_collected = q2(fy_acc.get("tax_collected") or 0)
        tax_itc = q2(fy_acc.get("tax_itc") or 0)
    else:
        yr_rev = D("0.00")
        yr_exp = D("0.00")
        yr_tax_col = D("0.00")
        yr_tax_itc = D("0.00")
        for t in gl_entries:
            d_str = str(t.get("economic_date") or t.get("date") or "")
            if d_str.startswith(str(fiscal_year)):
                amt = q2(t.get("amount") or 0)
                t_type = t.get("transaction_type") or t.get("type")
                if t_type in {"revenue", "sale", "income"} or str(t.get("credit_account") or "").startswith("4000"):
                    yr_rev += amt
                elif t_type in {"expense", "purchase", "bill_payment"} or str(t.get("credit_account") or "").startswith(("2000", "1000")):
                    yr_exp += amt
        gl_rev = yr_rev
        gl_exp = yr_exp
        taxes_documented = False
        tax_collected = yr_tax_col
        tax_itc = yr_tax_itc

    gl_net = gl_rev - gl_exp

    imported_yr_sales = D("0.00")
    for yrow in (fin_acc.get("yearly_breakdown") or []):
        if str(yrow.get("year")) == str(fiscal_year):
            imported_yr_sales = q2(yrow.get("sales") or 0)
            break
    if imported_yr_sales == D("0.00") and gl_rev == D("0.00") and imp_tier.get("imported_sales"):
        p_start = str(imp_tier.get("period_start") or "")
        p_end = str(imp_tier.get("period_end") or "")
        if (str(fiscal_year) in p_start) or (str(fiscal_year) in p_end) or (not p_start and not p_end):
            imported_yr_sales = q2(imp_tier.get("imported_sales") or 0)

    has_activity = gl_rev != D("0.00") or gl_exp != D("0.00") or imported_yr_sales > D("0.00") or len(payroll_rows) > 0
    ds_tax_sum = q2(sum((r["tax"] for r in signals["tax_dataset_rows"]), D("0.00")))
    indirect_reg = bool(indirect_id or (establishment and establishment.gst_hst_registered))
    has_indirect_signal = indirect_reg or taxes_documented or ds_tax_sum != D("0.00")

    results: list[dict[str, Any]] = []

    def add_result(
        form: TaxFormSpec,
        *,
        applicable: bool,
        status: str = "draft_generated",
        na_fr: str = "",
        na_en: str = "",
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
        if applicable and miss:
            eff_status = "incomplete"
        elif applicable and not miss and not anom and status == "draft_generated":
            eff_status = "ready_for_cpa"
        results.append({
            "form_code": form.form_code,
            "authority": form.authority,
            "form_category": form.domain,
            "form_scope": form.scope,
            "title_fr": form.title_fr,
            "title_en": form.title_en,
            "deadline": form.deadline,
            "applicable": applicable,
            "status": eff_status if applicable else "not_applicable",
            "rule_version": rule_version,
            "currency_code": currency,
            "country_code": pack.country_code,
            "subdivision_code": sub_code or None,
            "official_citation": yr.official_citation,
            "official_url": pack.official_url,
            "summary": summary if applicable else {"reason_fr": na_fr, "reason_en": na_en},
            "payload_sensitive": payload_sensitive or {},
            "missing_fields": miss,
            "anomalies": anom,
            "reconciliation": reconciliation or {},
            "justifications": justifications or [],
        })

    for form in pack.forms:
        if form.domain in {"payroll", "payroll_summary"}:
            if not payroll_rows:
                add_result(
                    form,
                    applicable=False,
                    na_fr=f"Aucune donnée de paie employé autorisée détectée pour {pack.country_name_fr} — aucun document fictif généré.",
                    na_en=f"No authorized employee payroll data detected for {pack.country_name_en} — zero synthetic filings generated.",
                )
                continue

            slips: list[dict[str, Any]] = []
            tot_gross = D("0.00")
            tot_emp_soc = D("0.00")
            tot_er_soc = D("0.00")
            tot_wht = D("0.00")
            miss: list[dict[str, Any]] = []
            pay_anom: list[dict[str, Any]] = []
            if not tax_id:
                miss.append({"field": "business_number", "label_fr": f"{pack.tax_id_label_fr} manquant", "label_en": f"Missing {pack.tax_id_label_en}"})

            grouped_payroll: dict[str, list[dict[str, Any]]] = {}
            for r in payroll_rows:
                ekey = str(r.get("sin_raw") or "").strip().lower() or str(r.get("employee_name") or "").strip().lower() or "unnamed"
                grouped_payroll.setdefault(ekey, []).append(r)

            local_pay_rate = sub_ovr.payroll_local_rate if sub_ovr else D("0.00")
            for idx, (_ekey, erows) in enumerate(grouped_payroll.items(), 1):
                emp_name = str(erows[0].get("employee_name") or "Employee")
                sin_raw = next((str(x.get("sin_raw") or "") for x in erows if x.get("sin_raw")), "")
                gross = q2(sum((q2(x["gross_pay"]) for x in erows), D("0.00")))
                decl_wht_sum = q2(sum((q2(x.get("income_tax_deducted") or 0) for x in erows), D("0.00")))
                any_wht_declared = any(
                    bool(x.get("income_tax_declared")) or q2(x.get("income_tax_deducted") or 0) > D("0.00")
                    for x in erows
                )
                tot_gross += gross
                taxable_soc = min(gross, yr.payroll_social_cap) if yr.payroll_social_cap else gross
                emp_soc = q2(taxable_soc * yr.payroll_emp_social_rate)
                er_soc = q2(taxable_soc * (yr.payroll_er_social_rate + local_pay_rate))
                if any_wht_declared:
                    wht = decl_wht_sum
                else:
                    wht = D("0.00")
                    pay_anom.append({
                        "severity": "warning",
                        "field": f"employee_{idx}_withholding",
                        "message_fr": f"Retenue à la source manquante pour {emp_name} : aucune valeur fournie (non estimée automatiquement ; vérification paie requise).",
                        "message_en": f"Income tax withholding missing for {emp_name}: no amount supplied in payroll source (not estimated; review required).",
                    })
                tot_emp_soc += emp_soc
                tot_er_soc += er_soc
                tot_wht += wht
                if not sin_raw:
                    miss.append({"field": f"employee_{idx}_id", "label_fr": f"Identifiant fiscal manquant pour {emp_name}", "label_en": f"Missing tax ID for {emp_name}"})
                slips.append({
                    "employee_name": emp_name,
                    "id_raw": sin_raw,
                    "id_masked": mask_sensitive_id(sin_raw) or "Manquant / Missing",
                    "period_rows": len(erows),
                    "gross_pay": float(gross),
                    "employee_social_contributions": float(emp_soc),
                    "employer_social_contributions": float(er_soc),
                    "income_tax_withheld": float(wht),
                    "withholding_declared": any_wht_declared,
                })

            summary_obj: dict[str, Any] = {
                "authority": form.authority,
                "tax_id_masked": mask_sensitive_id(tax_id) or "Manquant",
                "employee_count": len(slips),
                "total_gross_remuneration": float(tot_gross),
                "total_employee_social": float(tot_emp_soc),
                "total_employer_social": float(tot_er_soc),
                "total_income_tax_withheld": float(tot_wht),
                "total_remittance_due": float(q2(tot_wht + tot_emp_soc + tot_er_soc)),
            }
            if form.domain == "payroll":
                summary_obj["slips"] = _mask_dict_safe(slips)
            add_result(
                form,
                applicable=True,
                summary=summary_obj,
                payload_sensitive={**summary_obj, "slips": slips},
                missing_fields=miss,
                anomalies=pay_anom,
                reconciliation={"gl_payroll_reference": float(q2(gl_exp)), "gross_payroll_total": float(tot_gross)},
                justifications=[{
                    "rule": f"{rule_version} ({yr.official_citation})",
                    "employee_social_pct": float(yr.payroll_emp_social_rate * D("100")),
                    "employer_social_pct": float((yr.payroll_er_social_rate + local_pay_rate) * D("100")),
                    "cap": float(yr.payroll_social_cap) if yr.payroll_social_cap else None,
                    "official_url": pack.official_url,
                }],
            )

        elif form.domain == "indirect_tax":
            if not has_indirect_signal:
                add_result(
                    form,
                    applicable=False,
                    na_fr=f"Taxes non documentées et aucune inscription {pack.indirect_tax_name} enregistrée.",
                    na_en=f"Taxes not documented and no {pack.indirect_tax_name} registration on file.",
                )
                continue

            std_rate = sub_ovr.indirect_rate_override if (sub_ovr and sub_ovr.indirect_rate_override is not None) else yr.indirect_standard_rate
            effective_collected = tax_collected if tax_collected > D("0.00") else ds_tax_sum
            net_tax = q2(effective_collected - tax_itc)
            st_miss: list[dict[str, Any]] = []
            if not indirect_id and not (establishment and establishment.gst_hst_registered):
                st_miss.append({"field": "indirect_tax_id", "label_fr": f"{pack.indirect_id_label_fr} manquant", "label_en": f"Missing {pack.indirect_id_label_en}"})
            if not taxes_documented and ds_tax_sum == D("0.00"):
                st_miss.append({"field": "documented_tax_lines", "label_fr": "Taxes non documentées dans les pièces source", "label_en": "Taxes not documented in source records"})
            ind_sum = {
                "regime": pack.indirect_tax_name,
                "subdivision_code": sub_code or None,
                "standard_rate_pct": float(std_rate * D("100")),
                "reduced_rate_pct": float(yr.indirect_reduced_rate * D("100")),
                "indirect_tax_id_masked": mask_sensitive_id(indirect_id) or "Manquant",
                "taxable_sales_base": float(gl_rev or imported_yr_sales),
                "output_tax_collected": float(effective_collected),
                "input_tax_credits": float(tax_itc),
                "net_tax_payable": float(net_tax),
            }
            add_result(
                form,
                applicable=True,
                summary=ind_sum,
                payload_sensitive=ind_sum,
                missing_fields=st_miss,
                reconciliation={"gl_tax_collected": float(tax_collected), "gl_input_credits": float(tax_itc)},
                justifications=[{"rule": f"{pack.indirect_tax_name} {float(std_rate * D('100')):.2f}% ({yr.official_citation})", "official_url": pack.official_url}],
            )

        elif form.domain == "corporate":
            has_dist = bool(dividend_rows)
            if not is_corp or (not has_activity and not (pack.corporate_tax_base == "distributed_profit" and has_dist)):
                add_result(
                    form,
                    applicable=False,
                    na_fr="Réservé aux sociétés ayant une activité comptable ou commerciale détectée.",
                    na_en="For incorporated entities with detected activity only.",
                )
                continue

            cit_miss = [] if tax_id else [{"field": "business_number", "label_fr": f"{pack.tax_id_label_fr} manquant", "label_en": f"Missing {pack.tax_id_label_en}"}]
            cit_anom: list[dict[str, Any]] = []
            if pack.subdivision_overrides and sub_code and sub_ovr is None:
                cit_miss.append({
                    "field": "subdivision_local_rate",
                    "label_fr": f"Taux d'imposition local manquant pour {sub_code}",
                    "label_en": f"Missing local corporate tax rate for {sub_code}",
                })

            local_cit_rate = sub_ovr.corp_local_rate if sub_ovr else D("0.00")
            if gl_rev == D("0.00") and imported_yr_sales > D("0.00"):
                cit_anom.append({
                    "severity": "warning",
                    "message_fr": f"Ventes commerciales importées non confirmées ({float(imported_yr_sales):,.2f} {currency}) non encore postées au Grand Livre.",
                    "message_en": f"Unconfirmed imported commercial sales ({float(imported_yr_sales):,.2f} {currency}) not yet posted to General Ledger.",
                })

            if pack.corporate_tax_base == "distributed_profit":
                dist_base = q2(sum((q2(r["actual_amount"]) for r in dividend_rows), D("0.00")))
                taxable_inc = dist_base
                est_cit = q2(taxable_inc * (yr.corp_general_rate + local_cit_rate))
                effective_rate_applied = yr.corp_general_rate
            else:
                taxable_inc = max(D("0.00"), gl_net)
                if yr.corp_small_rate != yr.corp_general_rate:
                    if pack.corp_sme_cap is not None:
                        sme_slice = min(taxable_inc, pack.corp_sme_cap)
                        gen_slice = max(D("0.00"), taxable_inc - pack.corp_sme_cap)
                        base_cit = sme_slice * yr.corp_small_rate + gen_slice * yr.corp_general_rate
                        effective_rate_applied = yr.corp_small_rate if taxable_inc <= pack.corp_sme_cap else yr.corp_general_rate
                        if taxable_inc > D("0.00"):
                            cit_anom.append({
                                "severity": "info",
                                "message_fr": f"Barème PME ({float(yr.corp_small_rate*100):.2f}% jusqu'à {float(pack.corp_sme_cap):,.0f} {currency}, puis {float(yr.corp_general_rate*100):.2f}%) : éligibilité PME à confirmer par le comptable.",
                                "message_en": f"SME band ({float(yr.corp_small_rate*100):.2f}% up to {float(pack.corp_sme_cap):,.0f} {currency}, then {float(yr.corp_general_rate*100):.2f}%): accountant must confirm SME eligibility.",
                            })
                    else:
                        base_cit = taxable_inc * yr.corp_general_rate
                        effective_rate_applied = yr.corp_general_rate
                        if taxable_inc > D("0.00"):
                            cit_anom.append({
                                "severity": "info",
                                "message_fr": f"Taux général ({float(yr.corp_general_rate*100):.2f}%) appliqué par prudence — éligibilité au taux réduit ({float(yr.corp_small_rate*100):.2f}%) non présumée.",
                                "message_en": f"Standard corporate rate ({float(yr.corp_general_rate*100):.2f}%) conservatively applied — reduced SME rate ({float(yr.corp_small_rate*100):.2f}%) eligibility not assumed.",
                            })
                    est_cit = q2(base_cit * (D("1.00") + yr.corp_surcharge_rate) + taxable_inc * local_cit_rate)
                else:
                    effective_rate_applied = yr.corp_general_rate
                    est_cit = q2(taxable_inc * (yr.corp_general_rate * (D("1.00") + yr.corp_surcharge_rate) + local_cit_rate))

            cit_sum = {
                "legal_name": getattr(legal_profile, "legal_name", None) or company.name,
                "tax_id_masked": mask_sensitive_id(tax_id) or "Manquant",
                "accounting_standard": pack.accounting_standard,
                "corporate_tax_base": pack.corporate_tax_base,
                "gl_revenue": float(gl_rev),
                "gl_expenses": float(gl_exp),
                "net_income_before_tax": float(gl_net),
                "taxable_base_amount": float(taxable_inc),
                "imported_unposted_sales": float(imported_yr_sales),
                "sme_rate_pct": float(yr.corp_small_rate * D("100")),
                "general_rate_pct": float(yr.corp_general_rate * D("100")),
                "applied_base_rate_pct": float(effective_rate_applied * D("100")),
                "surcharge_or_local_pct": float((effective_rate_applied * yr.corp_surcharge_rate + local_cit_rate) * D("100")),
                "estimated_corporate_tax": float(est_cit),
            }
            if pack.corporate_tax_base == "distributed_profit":
                cit_sum["distributed_profit_base"] = float(taxable_inc)
                cit_sum["retained_earnings_deferred"] = float(max(D("0.00"), gl_net))
            add_result(
                form,
                applicable=True,
                summary=cit_sum,
                payload_sensitive=cit_sum,
                missing_fields=cit_miss,
                anomalies=cit_anom,
                reconciliation={"gl_net_income": float(gl_net), "taxable_base": float(taxable_inc)},
                justifications=[{"rule": f"{rule_version} Corporate Income Tax ({yr.official_citation})", "official_url": pack.official_url}],
            )

        elif form.domain == "self_employed":
            if not is_sole_prop or not has_activity:
                add_result(
                    form,
                    applicable=False,
                    na_fr="Réservé aux travailleurs autonomes / entreprises individuelles.",
                    na_en="For sole proprietors / self-employed individuals only.",
                )
                continue
            gross_rev = gl_rev or imported_yr_sales
            if pack.self_employed_tax_base == "gross_turnover":
                base_inc = max(D("0.00"), gross_rev)
            else:
                base_inc = max(D("0.00"), gross_rev - gl_exp)
            est_pit = q2(base_inc * yr.self_employed_rate)
            se_sum = {
                "business_name": company.name,
                "tax_id_masked": mask_sensitive_id(tax_id) or "Manquant",
                "tax_base_mode": pack.self_employed_tax_base,
                "gross_income": float(gross_rev),
                "expenses": float(gl_exp),
                "net_business_income": float(max(D("0.00"), gross_rev - gl_exp)),
                "taxable_base_amount": float(base_inc),
                "reference_effective_rate_pct": float(yr.self_employed_rate * D("100")),
                "estimated_tax": float(est_pit),
            }
            add_result(
                form,
                applicable=True,
                summary=se_sum,
                payload_sensitive=se_sum,
                missing_fields=[] if tax_id else [{"field": "tax_id", "label_fr": f"{pack.tax_id_label_fr} manquant", "label_en": f"Missing {pack.tax_id_label_en}"}],
                justifications=[{"rule": f"{rule_version} Self-Employed ({yr.official_citation})", "official_url": pack.official_url}],
            )

        elif form.domain == "dividend":
            if not dividend_rows:
                add_result(
                    form,
                    applicable=False,
                    na_fr="Aucun dividende ou revenu de placement détecté.",
                    na_en="No dividends or investment distributions detected.",
                )
                continue
            d_slips: list[dict[str, Any]] = []
            tot_div = D("0.00")
            tot_div_wht = D("0.00")
            div_miss: list[dict[str, Any]] = []
            grouped_div: dict[str, list[dict[str, Any]]] = {}
            for r in dividend_rows:
                dkey = str(r.get("sin_raw") or "").strip().lower() or str(r.get("recipient") or "").strip().lower() or "shareholder"
                grouped_div.setdefault(dkey, []).append(r)
            for idx, (_dkey, drows) in enumerate(grouped_div.items(), 1):
                recip_name = str(drows[0].get("recipient") or "Shareholder")
                s_raw = next((str(x.get("sin_raw") or "") for x in drows if x.get("sin_raw")), "")
                amt = q2(sum((q2(x["actual_amount"]) for x in drows), D("0.00")))
                taxable_div = max(D("0.00"), amt - pack.dividend_exemption_threshold)
                wht = q2(taxable_div * yr.dividend_wht_rate)
                tot_div += amt
                tot_div_wht += wht
                if not s_raw:
                    div_miss.append({"field": f"shareholder_{idx}_id", "label_fr": f"ID fiscal manquant pour {recip_name}", "label_en": f"Missing tax ID for {recip_name}"})
                d_slips.append({
                    "recipient": recip_name,
                    "id_raw": s_raw,
                    "id_masked": mask_sensitive_id(s_raw) or "Manquant",
                    "dividend_type": drows[0]["dividend_type"],
                    "gross_dividend": float(amt),
                    "taxable_dividend_above_threshold": float(taxable_div),
                    "withholding_tax": float(wht),
                    "wht_rate_pct": float(yr.dividend_wht_rate * D("100")),
                })
            add_result(
                form,
                applicable=True,
                summary={"slip_count": len(d_slips), "total_dividends": float(tot_div), "total_withholding_tax": float(tot_div_wht), "slips": _mask_dict_safe(d_slips)},
                payload_sensitive={"slips": d_slips},
                missing_fields=div_miss,
                justifications=[{"rule": f"{rule_version} Dividend WHT {float(yr.dividend_wht_rate*100):.2f}% ({yr.official_citation})", "official_url": pack.official_url}],
            )

        elif form.domain == "contractor":
            if not subcontractor_rows:
                add_result(
                    form,
                    applicable=False,
                    na_fr="Aucun paiement à des sous-traitants ou prestataires externes détecté.",
                    na_en="No subcontractor or non-employee service payments detected.",
                )
                continue
            c_slips = [
                {
                    "contractor": r["recipient"],
                    "id_raw": r.get("id_raw") or "",
                    "id_masked": mask_sensitive_id(r.get("id_raw")) or "Manquant",
                    "amount": float(q2(r["amount"])),
                }
                for r in subcontractor_rows
            ]
            add_result(
                form,
                applicable=True,
                summary={"contractor_count": len(c_slips), "total_payments": float(sum(D(str(x["amount"])) for x in c_slips)), "slips": _mask_dict_safe(c_slips)},
                payload_sensitive={"slips": c_slips},
                missing_fields=[{"field": f"contractor_{i}_id", "label_fr": f"NIF/TIN manquant pour {s['contractor']}", "label_en": f"Missing TIN for {s['contractor']}"} for i, s in enumerate(c_slips, 1) if not s["id_raw"]],
                justifications=[{"rule": f"{rule_version} Contractor Reporting ({yr.official_citation})", "official_url": pack.official_url}],
            )

        elif form.domain == "partnership":
            if not is_partnership and not partnership_rows:
                add_result(
                    form,
                    applicable=False,
                    na_fr="Entité non structurée en société de personnes.",
                    na_en="Entity is not a partnership.",
                )
                continue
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
            add_result(
                form,
                applicable=True,
                summary={"partner_count": len(p_slips), "total_allocated": float(sum(D(str(x["allocated_income"])) for x in p_slips)), "slips": _mask_dict_safe(p_slips)},
                payload_sensitive={"slips": p_slips},
                missing_fields=[] if p_slips else [{"field": "partners_register", "label_fr": "Registre des associés requis", "label_en": "Partners allocation register required"}],
                justifications=[{"rule": f"{rule_version} Partnership Allocation ({yr.official_citation})", "official_url": pack.official_url}],
            )

    return results
