"""AVENQO Accountant-Ready Financial Pack Export Service (Multipage PDF, Excel XLSX, CSV).

Generates clean, structured, audit-ready accounting packages strictly from real
company data (Company + CompanyLegalProfile coordinates, accounting period,
confirmed General Ledger entries, Trial Balance, Income Statement, Documented Taxes,
AR/AP invoices, and analyzed active data source KPIs).

Never fabricates synthetic amounts or official government tax slips (e.g. T4/RL-1).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import csv
import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.services.accounting_dynamic_engine import (
    AccountingDynamicEngine,
    is_payment_verified,
    resolve_expense_account,
)
from backend.app.services.accounting_source_scope import (
    apply_dataset_scope,
    resolve_accounting_dataset_scope,
)
from backend.app.services.financial_integration_service import (
    PAYROLL_CATEGORIES,
    can_access_hr_payroll_summary,
)
from backend.app.services.tenant_rls import release_tenant_connection, supports_rls
from shared.ai_engine.contracts import TenantContext

_PERIOD_LABELS_FR: dict[str, str] = {
    "all": "Toutes les périodes",
    "this_month": "Mois en cours",
    "last_30d": "30 derniers jours",
    "quarter": "Trimestre en cours",
    "year": "Année en cours",
}

_PERIOD_LABELS_EN: dict[str, str] = {
    "all": "All periods",
    "this_month": "Current month",
    "last_30d": "Last 30 days",
    "quarter": "Current quarter",
    "year": "Year to date",
}


def _fmt_num(val: Any, unit: str = "currency", currency: str = "CAD", *, is_fr: bool = True) -> str:
    if val is None:
        return "—"
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val)
    if unit == "percent":
        return f"{num:,.1f} %".replace(",", " ") if is_fr else f"{num:,.1f}%"
    if unit == "count":
        return f"{int(round(num)):,}".replace(",", " ") if is_fr else f"{int(round(num)):,}"
    if unit == "days":
        return f"{num:,.1f} j".replace(",", " ") if is_fr else f"{num:,.1f} d"
    if unit == "ratio":
        return f"{num:,.2f}x"
    return f"{num:,.2f} {currency}".replace(",", " ") if is_fr else f"{num:,.2f} {currency}"


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "—")).replace("\n", "<br/>"), style)


class _NumberedCanvas(rl_canvas.Canvas):
    """Canvas supporting `Page X / Y` numbering across multipage PDF reports."""

    def __init__(self, *args: Any, footer_left: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._footer_left = footer_left

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        start_page = getattr(self, "_startPage", None)
        if callable(start_page):
            start_page()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(0.5 * inch, 0.48 * inch, 8.0 * inch, 0.48 * inch)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawString(0.5 * inch, 0.32 * inch, self._footer_left)
        page_no = getattr(self, "_pageNumber", 1)
        self.drawRightString(8.0 * inch, 0.32 * inch, f"Page {page_no} / {total_pages}")
        self.restoreState()


class AccountingExportService:
    """Exports real accounting statements, Grand Livre, invoices, taxes, and company pack."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def generate_export(
        self,
        tenant: TenantContext,
        *,
        actor_user: Any | None = None,
        fmt: str = "pdf",
        period: str = "all",
        locale: str = "fr",
        scope: str = "selected",
        audience: str = "accountant",
    ) -> tuple[bytes, str, str]:
        normalized_fmt = fmt.strip().lower()
        if normalized_fmt not in {"pdf", "xlsx", "csv", "fec", "iif", "json"}:
            raise ValueError(f"Format d'export non supporté : {fmt}")

        is_fr = not locale.lower().startswith("en")
        now = datetime.now(timezone.utc)
        date_stamp = now.strftime("%Y-%m-%d")

        bundle = self._collect_bundle(
            tenant,
            actor_user=actor_user,
            period=period,
            generated_at=now,
            scope=scope,
        )

        if normalized_fmt == "pdf" and str(audience).strip().lower() == "client":
            dossier = bundle.get("source_dossier") if isinstance(bundle, Mapping) else None
            if not (isinstance(dossier, Mapping) and bool(dossier.get("can_export_client_pdf"))):
                raise ValueError(
                    "Le document client (PDF) est uniquement disponible pour une facture client nominative."
                    if is_fr
                    else "Client Document (PDF) is only available for a single named customer invoice."
                )
            raw = self._build_client_pdf(bundle, is_fr=is_fr)
            return (
                raw,
                "application/pdf",
                f"avenqo-document-client-{date_stamp}.pdf",
            )
        if normalized_fmt == "pdf":
            raw = self._build_pdf(bundle, is_fr=is_fr)
            return (
                raw,
                "application/pdf",
                f"avenqo-dossier-comptable-{date_stamp}.pdf",
            )
        if normalized_fmt == "xlsx":
            raw = self._build_xlsx(bundle, is_fr=is_fr)
            return (
                raw,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"avenqo-dossier-comptable-{date_stamp}.xlsx",
            )
        if normalized_fmt == "fec":
            raw = self._build_fec(bundle)
            return (
                raw,
                "text/plain; charset=utf-8",
                f"avenqo-fec-comptable-{date_stamp}.txt",
            )
        if normalized_fmt == "iif":
            raw = self._build_iif(bundle)
            return (
                raw,
                "text/plain; charset=utf-8",
                f"avenqo-quickbooks-{date_stamp}.iif",
            )
        if normalized_fmt == "json":
            raw = self._build_json(bundle)
            return (
                raw,
                "application/json; charset=utf-8",
                f"avenqo-dossier-comptable-{date_stamp}.json",
            )
        raw = self._build_csv(bundle, is_fr=is_fr)
        return (
            raw,
            "text/csv; charset=utf-8",
            f"avenqo-dossier-comptable-{date_stamp}.csv",
        )

    def _collect_bundle(
        self,
        tenant: TenantContext,
        *,
        actor_user: Any | None,
        period: str,
        generated_at: datetime,
        scope: str = "selected",
    ) -> dict[str, Any]:
        company = self._db.get(Company, tenant.company_id)
        legal = self._db.scalar(
            select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == tenant.company_id)
        )
        company_name = (
            getattr(legal, "legal_name", None)
            or getattr(company, "name", None)
            or "Entreprise AVENQO"
        )
        trade_name = getattr(legal, "trade_name", None) or getattr(company, "name", None)
        address_parts = [
            p
            for p in (
                getattr(legal, "registered_address_street", None),
                getattr(legal, "registered_address_city", None),
                getattr(legal, "registered_address_state_province", None),
                getattr(legal, "registered_address_postal_code", None),
                getattr(legal, "registered_address_country", None) or getattr(company, "country", None),
            )
            if p
        ]
        company_profile = {
            "legal_name": company_name,
            "trade_name": trade_name if trade_name and trade_name != company_name else None,
            "address": ", ".join(address_parts) if address_parts else None,
            "phone": getattr(legal, "phone", None) or getattr(company, "phone", None),
            "email": getattr(legal, "billing_email", None)
            or getattr(legal, "general_email", None)
            or getattr(company, "billing_email", None)
            or getattr(company, "email", None),
            "website": getattr(legal, "website", None) or getattr(company, "website", None),
            "registration_number": getattr(legal, "registration_number", None),
            "business_number": getattr(legal, "business_number", None),
            "tax_id_gst": getattr(legal, "tax_id_gst", None),
            "tax_id_qst": getattr(legal, "tax_id_qst", None),
            "tax_id_other": getattr(legal, "tax_id_other", None),
        }

        # Release open Postgres transactions before parsing multi-thousand-row CSV/XLSX
        # files on disk so Railway's idle_in_transaction_session_timeout never kills _db.
        if supports_rls(self._db):
            release_tenant_connection(self._db)

        engine = AccountingDynamicEngine(self._db)
        intelligence = engine.build_intelligence(
            tenant,
            actor_user=actor_user,
            period=period,
        )
        if supports_rls(self._db):
            release_tenant_connection(self._db)

        scope_mode = "company" if str(scope or "selected").strip().lower() == "company" else "selected"
        statements = engine.build_financial_statements(
            tenant,
            actor_user=actor_user,
            scope=scope_mode,
        )
        if supports_rls(self._db):
            release_tenant_connection(self._db)

        can_payroll = False
        if actor_user is not None:
            can_payroll, _ = can_access_hr_payroll_summary(
                self._db, tenant.company_id, actor_user
            )

        dataset_ids, source_context = resolve_accounting_dataset_scope(self._db, tenant)
        scope_empty = (
            source_context.get("state")
            in {"NO_SELECTION", "NO_SOURCES", "SOURCE_UNAVAILABLE", "SOURCE_DISCONNECTED", "SOURCE_ERROR"}
            and isinstance(dataset_ids, frozenset)
            and len(dataset_ids) == 0
        )

        txs: list[AccountingTransaction] = []
        invs: list[AccountingInvoice] = []
        if not scope_empty or scope_mode == "company":
            if scope_mode == "company" or dataset_ids is None:
                tx_filter: Any = (AccountingTransaction.company_id == tenant.company_id)
                inv_filter: Any = (AccountingInvoice.company_id == tenant.company_id)
            else:
                tx_filter = and_(
                    AccountingTransaction.company_id == tenant.company_id,
                    apply_dataset_scope(AccountingTransaction, dataset_ids),
                )
                inv_filter = and_(
                    AccountingInvoice.company_id == tenant.company_id,
                    apply_dataset_scope(AccountingInvoice, dataset_ids),
                )
            txs = list(
                self._db.scalars(
                    select(AccountingTransaction)
                    .where(tx_filter)
                    .order_by(desc(AccountingTransaction.transaction_date))
                    .limit(500)
                ).all()
            )
            if not can_payroll:
                txs = [
                    t
                    for t in txs
                    if (t.category or "").strip().lower() not in PAYROLL_CATEGORIES
                ]
            invs = list(
                self._db.scalars(
                    select(AccountingInvoice)
                    .where(inv_filter)
                    .order_by(desc(AccountingInvoice.due_date))
                    .limit(500)
                ).all()
            )

        currency = str(intelligence.get("currency") or "CAD").upper()
        source_name = str(source_context.get("name") or "Source active")

        if supports_rls(self._db):
            expunge = getattr(self._db, "expunge", None)
            if callable(expunge):
                for obj in (*txs, *invs):
                    try:
                        expunge(obj)
                    except Exception:
                        pass
            release_tenant_connection(self._db)

        return {
            "company_name": company_name,
            "company_profile": company_profile,
            "source_name": source_name,
            "scope": scope_mode,
            "period": period,
            "currency": currency,
            "generated_at": generated_at,
            "intelligence": intelligence,
            "statements": statements,
            "source_dossier": statements.get("source_dossier"),
            "transactions": txs,
            "invoices": invs,
        }

    @staticmethod
    def _selected_source_analysis(bundle: dict[str, Any]) -> dict[str, Any] | None:
        intel = bundle["intelligence"]
        source_name = str(bundle.get("source_name") or "")
        tiers = intel.get("epistemological_tiers") or {}
        imp_totals = tiers.get("imported_financials") or {}
        sources_list = (tiers.get("detected_analysis") or {}).get("sources") or []
        acc_props = tiers.get("accounting_proposals") or {}
        sync_status = acc_props.get("proposal_sync_status")
        if source_name in {"Toutes les sources actives", "All active sources", "all_active", ""}:
            return None
        has_values = any(
            imp_totals.get(k) is not None
            for k in ("imported_sales", "imported_expenses", "imported_cogs", "imported_ar", "imported_bank_balance")
        )
        if not has_values or sync_status not in {"ready_to_propose", "pending_review"}:
            return None
        d_min = str(sources_list[0].get("min_date") or "")[:10] if sources_list else ""
        d_max = str(sources_list[0].get("max_date") or "")[:10] if sources_list else ""
        period_span = f"{d_min} -> {d_max}" if (d_min and d_max and d_min != d_max) else (d_min or d_max or None)
        entities = sources_list[0].get("detected_columns") or {}
        chart_meta = intel.get("chart") or {}
        return {
            "source_name": source_name,
            "period": period_span,
            "context_kind": chart_meta.get("context_kind"),
            "primary_label_fr": chart_meta.get("primary_label_fr"),
            "primary_label_en": chart_meta.get("primary_label_en"),
            "tax_status_note_fr": chart_meta.get("tax_status_note_fr"),
            "tax_status_note_en": chart_meta.get("tax_status_note_en"),
            "sales": imp_totals.get("imported_sales"),
            "expenses": imp_totals.get("imported_expenses") or imp_totals.get("imported_cogs"),
            "profit": imp_totals.get("imported_profit"),
            "ar": imp_totals.get("imported_ar"),
            "taxes": imp_totals.get("imported_taxes"),
            "status": sync_status,
            "has_entity_context": bool(entities),
        }

    def _build_pdf(self, bundle: dict[str, Any], *, is_fr: bool) -> bytes:
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            leftMargin=0.48 * inch,
            rightMargin=0.48 * inch,
            topMargin=0.40 * inch,
            bottomMargin=0.56 * inch,
            title=f"AVENQO - {'Dossier Comptable' if is_fr else 'Accounting Pack'}",
        )
        styles = getSampleStyleSheet()
        navy = colors.HexColor("#0B132B")
        blue = colors.HexColor("#0076FF")
        emerald_bg = colors.HexColor("#DCFCE7")
        emerald_fg = colors.HexColor("#047857")
        amber_bg = colors.HexColor("#FEF3C7")
        amber_fg = colors.HexColor("#B45309")
        info_bg = colors.HexColor("#EFF6FF")
        info_fg = colors.HexColor("#2563EB")
        slate = colors.HexColor("#475569")
        light_bg = colors.HexColor("#F4F7FB")
        zebra_bg = colors.HexColor("#F8FAFC")
        border_col = colors.HexColor("#CBD5E1")

        title_style = ParagraphStyle(
            "AvTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=colors.white,
        )
        sub_banner_style = ParagraphStyle(
            "AvSubBanner",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#CBD5E1"),
        )
        section_style = ParagraphStyle(
            "AvSection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=navy,
            spaceBefore=7,
            spaceAfter=4,
            keepWithNext=True,
        )
        cell_style = ParagraphStyle(
            "AvCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#0F172A"),
        )
        cell_bold = ParagraphStyle("AvCellBold", parent=cell_style, fontName="Helvetica-Bold")
        cell_white_bold = ParagraphStyle(
            "AvCellWhiteBold", parent=cell_style, fontName="Helvetica-Bold", textColor=colors.white
        )
        cell_white_right = ParagraphStyle(
            "AvCellWhiteRight", parent=cell_white_bold, alignment=2
        )
        cell_right = ParagraphStyle("AvCellRight", parent=cell_style, alignment=2)
        cell_right_bold = ParagraphStyle("AvCellRightBold", parent=cell_bold, alignment=2)
        card_label_style = ParagraphStyle(
            "AvCardLbl",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=9.5,
            alignment=1,
            textColor=slate,
        )
        card_val_style = ParagraphStyle(
            "AvCardVal",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=14,
            alignment=1,
            textColor=navy,
        )
        note_style = ParagraphStyle(
            "AvNote",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8,
            leading=11,
            textColor=slate,
        )

        company_name = bundle["company_name"]
        profile = bundle["company_profile"]
        source_name = bundle["source_name"]
        currency = bundle["currency"]
        period = bundle["period"]
        period_lbl = (
            _PERIOD_LABELS_FR.get(period, period) if is_fr else _PERIOD_LABELS_EN.get(period, period)
        )
        gen_str = bundle["generated_at"].strftime("%Y-%m-%d %H:%M UTC")
        intel = bundle["intelligence"]
        statements = bundle["statements"]
        ledger_status = intel.get("ledger_status") or {}
        imp_totals = (intel.get("epistemological_tiers") or {}).get("imported_financials") or {}
        sources_list = ((intel.get("epistemological_tiers") or {}).get("detected_analysis") or {}).get("sources") or []
        txs: list[AccountingTransaction] = bundle["transactions"]
        invs: list[AccountingInvoice] = bundle["invoices"]

        # Observed date range from source or transactions
        date_span = ""
        if sources_list and (sources_list[0].get("min_date") or sources_list[0].get("max_date")):
            d_min = str(sources_list[0].get("min_date") or "")[:10]
            d_max = str(sources_list[0].get("max_date") or "")[:10]
            if d_min and d_max:
                date_span = f" ({d_min} -> {d_max})"

        elements: list[Any] = []

        # Executive Header Banner matching approved mockup
        banner_title = (
            "AVENQO — DOSSIER COMPTABLE PROFESSIONNEL"
            if is_fr
            else "AVENQO — ACCOUNTANT FINANCIAL PACKAGE"
        )
        banner_meta = (
            f"{'Entreprise' if is_fr else 'Company'} : {company_name}  |  "
            f"{'Devise' if is_fr else 'Currency'} : {currency}  |  "
            f"{'Période' if is_fr else 'Period'} : {period_lbl}{date_span}  |  "
            f"{'Généré le' if is_fr else 'Generated'} : {gen_str}"
        )
        banner_tbl = Table(
            [[_p(banner_title, title_style)], [_p(banner_meta, sub_banner_style)]],
            colWidths=[7.5 * inch],
        )
        banner_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, 1), (0, 1), 10),
                ("LINEBELOW", (0, 1), (-1, 1), 2.5, blue),
            ])
        )
        elements.append(banner_tbl)
        elements.append(Spacer(1, 6))

        # Client Company Coordinates & Tax Registration Strip (self-declared profile vs official registries)
        coord_left = [
            (
                "Profil légal enregistré (auto-déclaré — non vérifié auprès des registres officiels)"
                if is_fr
                else "Registered legal profile (self-declared — not officially verified)"
            ),
            f"Raison sociale : {profile['legal_name']}" if is_fr else f"Legal name: {profile['legal_name']}",
        ]
        if profile.get("trade_name"):
            coord_left.append(f"Nom commercial : {profile['trade_name']}" if is_fr else f"Trade name: {profile['trade_name']}")
        if profile.get("address"):
            coord_left.append(f"Adresse : {profile['address']}" if is_fr else f"Address: {profile['address']}")
        coord_left.append(f"Source analysée : {source_name}" if is_fr else f"Active source: {source_name}")

        coord_right: list[str] = []
        if profile.get("email"):
            coord_right.append(f"Courriel : {profile['email']}" if is_fr else f"Email: {profile['email']}")
        if profile.get("phone"):
            coord_right.append(f"Téléphone : {profile['phone']}" if is_fr else f"Phone: {profile['phone']}")
        tax_ids = [
            f"{lbl} {profile[k]}"
            for k, lbl in (
                ("tax_id_gst", "TPS"),
                ("tax_id_qst", "TVQ"),
                ("registration_number", "NEQ"),
                ("business_number", "BN"),
                ("tax_id_other", "Tax"),
            )
            if profile.get(k)
        ]
        if tax_ids:
            coord_right.append(f"Numéros fiscaux : {' · '.join(tax_ids)}" if is_fr else f"Tax IDs: {' · '.join(tax_ids)}")
        if profile.get("website"):
            coord_right.append(f"Site : {profile['website']}")

        coord_tbl = Table(
            [[
                _p("\n".join(coord_left), cell_style),
                _p("\n".join(coord_right) if coord_right else ("Profil fiscal : non renseigné" if is_fr else "Tax profile: not specified"), cell_style),
            ]],
            colWidths=[3.95 * inch, 3.55 * inch],
        )
        coord_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.5, border_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ])
        )
        elements.append(coord_tbl)
        elements.append(Spacer(1, 6))

        tb = statements.get("trial_balance") or {}
        inc = statements.get("income_statement") or {}
        taxes_summary = statements.get("taxes_summary") or {}
        bal_sheet = statements.get("balance_sheet") or {}
        fin_acc = statements.get("financial_accuracy") or {}
        has_confirmed_stmt = bool(statements.get("available") and inc.get("available"))
        conf_cnt = int(ledger_status.get("confirmed_tx_count") or 0)
        is_already_posted = bool(has_confirmed_stmt and conf_cnt > 0)
        taxes_documented = bool(
            taxes_summary.get("taxes_documented") or fin_acc.get("taxes_documented")
        )
        bal_sufficient = bool(
            bal_sheet.get("sufficient_data") or fin_acc.get("balance_sheet_sufficient")
        )

        src0 = sources_list[0] if sources_list else {}
        vol_parts: list[str] = []
        if src0.get("distinct_orders"):
            vol_parts.append(
                f"{_fmt_num(src0['distinct_orders'], 'count')} {'cmd' if is_fr else 'orders'}"
            )
        if src0.get("distinct_customers"):
            vol_parts.append(
                f"{_fmt_num(src0['distinct_customers'], 'count')} {'clients' if is_fr else 'customers'}"
            )
        if not vol_parts and src0.get("row_count"):
            vol_parts.append(
                f"{_fmt_num(src0['row_count'], 'count')} {'lignes' if is_fr else 'rows'}"
            )
        volume_str = (
            " · ".join(vol_parts)
            if vol_parts
            else (
                f"{conf_cnt} {'écriture' if conf_cnt == 1 else 'écritures'}"
                if is_fr
                else f"{conf_cnt} {'entry' if conf_cnt == 1 else 'entries'}"
            )
        )

        selected_src = self._selected_source_analysis(bundle)
        src_dossier = bundle.get("source_dossier")
        if src_dossier is not None:
            if is_already_posted:
                sd_title = (
                    f"Contexte documentaire — {src_dossier['source_name']} (Comptabilisée au Grand Livre)"
                    if is_fr
                    else f"Source Context — {src_dossier['source_name']} (Posted to General Ledger)"
                )
            else:
                sd_title = (
                    f"Analyse contextuelle & préparation comptable — {src_dossier['source_name']}"
                    if is_fr
                    else f"Contextual Recognition & Preparation — {src_dossier['source_name']}"
                )
            sd_lines: list[str] = [
                f"{'Type reconnu' if is_fr else 'Recognized type'} : {src_dossier['document_role_fr'] if is_fr else src_dossier['document_role_en']}",
                f"{'Émetteur' if is_fr else 'Issuer'} : {src_dossier.get('issuer_name') or '—'}"
                + (
                    f"  |  {'Client / Destinataire' if is_fr else 'Client / Recipient'} : {src_dossier['recipient_name']}"
                    if src_dossier.get("recipient_name")
                    else ""
                ),
            ]
            if src_dossier.get("invoice_number") or src_dossier.get("po_number"):
                refs = [
                    f"{'Facture #' if is_fr else 'Invoice #'}: {src_dossier['invoice_number']}" if src_dossier.get("invoice_number") else None,
                    f"PO: {src_dossier['po_number']}" if src_dossier.get("po_number") else None,
                ]
                sd_lines.append("  |  ".join(r for r in refs if r))
            if src_dossier.get("period_label"):
                period_line = f"{'Dates réelles détectées' if is_fr else 'Detected dates'} : {src_dossier['period_label']}"
                if is_already_posted and src0:
                    period_line += f"  |  {'Volume source' if is_fr else 'Source volume'} : {volume_str}"
                    if src0.get("row_count"):
                        period_line += f" ({_fmt_num(src0['row_count'], 'count')} {'lignes' if is_fr else 'rows'})"
                sd_lines.append(period_line)
            if not is_already_posted and src_dossier.get("subtotal_amount") is not None:
                lbl_sub = (
                    (selected_src or {}).get("primary_label_fr") if is_fr else (selected_src or {}).get("primary_label_en")
                ) or ("Montant détecté" if is_fr else "Detected amount")
                sd_lines.append(
                    f"{lbl_sub} : {_fmt_num(src_dossier['subtotal_amount'], 'currency', currency)}"
                )
            tax_note_sd = src_dossier.get("tax_status_note_fr") if is_fr else src_dossier.get("tax_status_note_en")
            if tax_note_sd:
                sd_lines.append(f"{'Statut fiscal' if is_fr else 'Tax context'} : {tax_note_sd}")
            if not is_already_posted:
                for pe in src_dossier.get("prepared_entries") or []:
                    d_lbl = pe["debit_account_fr"] if is_fr else pe["debit_account_en"]
                    c_lbl = pe["credit_account_fr"] if is_fr else pe["credit_account_en"]
                    sd_lines.append(
                        f"{'Écriture préparée' if is_fr else 'Prepared entry'} : "
                        f"Débit {pe['debit_account_code']} {d_lbl} / Crédit {pe['credit_account_code']} {c_lbl} — "
                        f"{_fmt_num(pe['amount'], 'currency', currency)}"
                    )
            note_sd = src_dossier.get("accountant_notes_fr") if is_fr else src_dossier.get("accountant_notes_en")
            if note_sd:
                sd_lines.append(note_sd)
            src_box = Table(
                [[_p(sd_title, cell_bold)], [_p("\n".join(sd_lines), cell_style)]],
                colWidths=[7.5 * inch],
            )
            box_bg = info_bg if is_already_posted else amber_bg
            box_border = info_fg if is_already_posted else amber_fg
            src_box.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), box_bg),
                    ("BOX", (0, 0), (-1, -1), 0.6, box_border),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (0, 0), 5),
                    ("BOTTOMPADDING", (0, 1), (0, 1), 6),
                ])
            )
            elements.append(src_box)
            elements.append(Spacer(1, 6))
        elif selected_src is not None:
            src_title = (
                f"Analyse de la source sélectionnée (non encore comptabilisée) — {selected_src['source_name']}"
                if is_fr
                else f"Selected Source Analysis (unposted) — {selected_src['source_name']}"
            )
            src_lines: list[str] = []
            if selected_src.get("period"):
                src_lines.append(
                    f"{'Dates réelles détectées' if is_fr else 'Detected data dates'} : {selected_src['period']}"
                )
            if selected_src.get("sales") is not None:
                lbl_primary = (
                    selected_src.get("primary_label_fr")
                    if is_fr
                    else selected_src.get("primary_label_en")
                ) or ("Montant détecté (HT/Ventes)" if is_fr else "Detected sales amount")
                src_lines.append(
                    f"{lbl_primary} : {_fmt_num(selected_src['sales'], 'currency', currency)}"
                )
            tax_note = (
                selected_src.get("tax_status_note_fr") if is_fr else selected_src.get("tax_status_note_en")
            )
            if tax_note:
                src_lines.append(f"{'Statut fiscal' if is_fr else 'Tax context'} : {tax_note}")
            ar_val = selected_src.get("ar")
            sales_val = selected_src.get("sales")
            if ar_val is not None and (sales_val is None or abs(float(ar_val) - float(sales_val)) > 0.01):
                src_lines.append(
                    f"{'Total TTC / À recevoir' if is_fr else 'Gross / Receivable'} : {_fmt_num(ar_val, 'currency', currency)}"
                )
            if selected_src.get("expenses") is not None:
                src_lines.append(
                    f"{'Coûts / Charges source' if is_fr else 'Source costs / expenses'} : {_fmt_num(selected_src['expenses'], 'currency', currency)}"
                )
            src_lines.append(
                "Statut : À vérifier — exclu du Grand Livre permanent jusqu'à validation."
                if is_fr
                else "Status: To verify — excluded from the permanent General Ledger until approved."
            )
            src_box = Table(
                [[_p(src_title, cell_bold)], [_p("\n".join(src_lines), cell_style)]],
                colWidths=[7.5 * inch],
            )
            src_box.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), amber_bg),
                    ("BOX", (0, 0), (-1, -1), 0.6, amber_fg),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (0, 0), 5),
                    ("BOTTOMPADDING", (0, 1), (0, 1), 6),
                ])
            )
            elements.append(src_box)
            elements.append(Spacer(1, 6))

        gl_dates = sorted(
            str(row.get("date"))[:10]
            for row in (statements.get("general_ledger") or [])
            if row.get("date")
        )
        gl_span = (
            f" ({gl_dates[0]} -> {gl_dates[-1]})"
            if gl_dates and gl_dates[0] != gl_dates[-1]
            else (f" ({gl_dates[0]})" if gl_dates else "")
        )

        # Section 1 — Synthèse financière (4 cartes sans doublon de montant)
        rev_num = float(inc.get("revenue") or 0.0)
        cogs_num = float(inc.get("cogs") or 0.0)
        opex_num = float(inc.get("operating_expenses") or 0.0)
        charges_num = cogs_num + opex_num
        net_num = float(inc.get("net_income") or 0.0)
        has_rev = abs(rev_num) > 0.005
        has_cogs = abs(cogs_num) > 0.005
        has_opex = abs(opex_num) > 0.005
        has_charges = abs(charges_num) > 0.005

        sec1_title = (
            (f"1. Synthèse financière — Grand Livre permanent confirmé{gl_span}" if has_confirmed_stmt else "1. Synthèse financière")
            if is_fr
            else (f"1. Financial Summary — Confirmed General Ledger{gl_span}" if has_confirmed_stmt else "1. Financial Summary")
        )
        elements.append(_p(sec1_title, section_style))

        card_val_size_overrides: dict[int, ParagraphStyle] = {}
        if has_confirmed_stmt:
            bal_txt = (
                ("ÉQUILIBRÉE ✓" if tb.get("is_balanced") else "À VÉRIFIER")
                if is_fr
                else ("BALANCED ✓" if tb.get("is_balanced") else "CHECK")
            )
            if has_rev and has_charges:
                c1_lbl = "Revenus validés" if is_fr else "Confirmed Revenue"
                c1_val = _fmt_num(rev_num, "currency", currency)
                c2_lbl = "Charges & CMV" if is_fr else "Expenses & COGS"
                c2_val = _fmt_num(charges_num, "currency", currency)
                c3_lbl = "Résultat net" if is_fr else "Net Income"
                c3_val = _fmt_num(net_num, "currency", currency)
            elif has_rev and not has_charges:
                c1_lbl = "Revenus validés" if is_fr else "Confirmed Revenue"
                c1_val = _fmt_num(rev_num, "currency", currency)
                c2_lbl = "Volume analysé" if is_fr else "Analyzed Volume"
                c2_val = volume_str
                card_val_size_overrides[1] = ParagraphStyle(
                    "AvCardValCompact", parent=card_val_style, fontSize=9.5, leading=12
                )
                c3_lbl = "Taxes documentées" if is_fr else "Documented Taxes"
                c3_val = (
                    _fmt_num(taxes_summary.get("net_payable", 0.0), "currency", currency, is_fr=is_fr)
                    if taxes_documented
                    else ("Taxes non documentées" if is_fr else "Undocumented taxes")
                )
                if not taxes_documented:
                    card_val_size_overrides[2] = ParagraphStyle(
                        "AvCardValTaxUndoc", parent=card_val_style, fontSize=8.5, leading=11, textColor=slate
                    )
            elif not has_rev and has_charges:
                c1_lbl = "Charges & CMV validés" if is_fr else "Confirmed Expenses & COGS"
                c1_val = _fmt_num(charges_num, "currency", currency)
                c2_lbl = "Volume / Écritures" if is_fr else "Volume / Entries"
                c2_val = volume_str
                card_val_size_overrides[1] = ParagraphStyle(
                    "AvCardValCompact2", parent=card_val_style, fontSize=9.5, leading=12
                )
                c3_lbl = "Crédits CTI/RTI (1300)" if is_fr else "Input Tax Credits (1300)"
                c3_val = _fmt_num(taxes_summary.get("input_credits", 0.0), "currency", currency)
            else:
                c1_lbl = "Revenus validés" if is_fr else "Confirmed Revenue"
                c1_val = _fmt_num(rev_num, "currency", currency)
                c2_lbl = "Charges & CMV" if is_fr else "Expenses & COGS"
                c2_val = _fmt_num(charges_num, "currency", currency)
                c3_lbl = "Taxes nettes" if is_fr else "Net Taxes"
                c3_val = _fmt_num(taxes_summary.get("net_payable", 0.0), "currency", currency)
        else:
            src_doss = bundle.get("source_dossier") or {}
            chart_info = (bundle.get("intelligence") or {}).get("chart") or {}
            ctx_k = src_doss.get("context_kind") or chart_info.get("context_kind")
            if ctx_k in {"supplier_expenses", "payroll"}:
                c1_val = _fmt_num(None, "currency", currency)
                c2_val = _fmt_num(
                    src_doss.get("subtotal_amount")
                    or imp_totals.get("imported_expenses")
                    or imp_totals.get("imported_cogs"),
                    "currency",
                    currency,
                )
                c3_val = _fmt_num(None, "currency", currency)
                c1_lbl = "Revenus source" if is_fr else "Source Revenue"
                c2_lbl = (chart_info.get("primary_label_fr") if is_fr else chart_info.get("primary_label_en")) or ("Charges détectées" if is_fr else "Detected Expenses")
                c3_lbl = "Résultat" if is_fr else "Net"
            else:
                c1_val = _fmt_num(imp_totals.get("imported_sales"), "currency", currency)
                c2_val = _fmt_num(imp_totals.get("imported_expenses") or imp_totals.get("imported_cogs"), "currency", currency)
                c3_val = _fmt_num(
                    imp_totals.get("imported_taxes")
                    if ctx_k in {"pretax_billing", "customer_invoices"}
                    else imp_totals.get("imported_profit"),
                    "currency",
                    currency,
                )
                c1_lbl = (
                    (chart_info.get("primary_label_fr") if is_fr else chart_info.get("primary_label_en"))
                    or ("Ventes source" if is_fr else "Source Sales")
                )
                c2_lbl = "Coûts / Charges" if is_fr else "Costs / Expenses"
                c3_lbl = "Taxes" if ctx_k in {"pretax_billing", "customer_invoices"} else ("Profit commercial" if is_fr else "Commercial Profit")
            bal_txt = "EN ATTENTE" if is_fr else "PENDING"

        bal_style = ParagraphStyle(
            "AvBalBadge",
            parent=card_val_style,
            fontSize=10,
            textColor=emerald_fg if (has_confirmed_stmt and tb.get("is_balanced")) else amber_fg,
        )
        kpi_grid = Table(
            [
                [
                    _p(c1_lbl, card_label_style),
                    _p(c2_lbl, card_label_style),
                    _p(c3_lbl, card_label_style),
                    _p("Balance" if is_fr else "Trial Balance", card_label_style),
                ],
                [
                    _p(c1_val, card_val_size_overrides.get(0, card_val_style)),
                    _p(c2_val, card_val_size_overrides.get(1, card_val_style)),
                    _p(c3_val, card_val_size_overrides.get(2, card_val_style)),
                    _p(bal_txt, bal_style),
                ],
            ],
            colWidths=[1.875 * inch] * 4,
        )
        kpi_grid.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), zebra_bg),
                ("BACKGROUND", (3, 1), (3, 1), emerald_bg if (has_confirmed_stmt and tb.get("is_balanced")) else amber_bg),
                ("BOX", (0, 0), (0, 1), 0.5, border_col),
                ("BOX", (1, 0), (1, 1), 0.5, border_col),
                ("BOX", (2, 0), (2, 1), 0.5, border_col),
                ("BOX", (3, 0), (3, 1), 0.5, border_col),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, 0), 5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 2),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
            ])
        )
        elements.append(kpi_grid)
        comp_lvl = str(fin_acc.get("completeness_level") or "")
        if comp_lvl == "complete_ledger":
            comp_txt = "Complétude : Comptabilité complète" if is_fr else "Completeness: Complete ledger"
        elif comp_lvl == "partial_sales_only":
            comp_txt = (
                "Complétude : Partielle — ventes uniquement (encaissements, CMV, charges et passifs absents)"
                if is_fr
                else "Completeness: Partial — sales only (cash settlements, COGS, expenses, and liabilities missing)"
            )
        elif comp_lvl == "partial_expenses_only":
            comp_txt = (
                "Complétude : Partielle — dépenses uniquement"
                if is_fr
                else "Completeness: Partial — expenses only"
            )
        else:
            comp_txt = (
                "Complétude : Partielle — pièces ou mouvements complémentaires requis"
                if is_fr
                else "Completeness: Partial — additional records required"
            )
        eq_txt = (
            ("Équilibre : Débit = Crédit ✓" if tb.get("is_balanced") else "Équilibre : À vérifier")
            if is_fr
            else ("Balance: Debit = Credit ✓" if tb.get("is_balanced") else "Balance: Check")
        )
        cpa_txt = "Validation : Révision CPA requise" if is_fr else "Assurance: CPA review required"
        gov_tbl = Table(
            [[_p(f"{eq_txt}  |  {comp_txt}  |  {cpa_txt}", note_style)]],
            colWidths=[7.5 * inch],
        )
        gov_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.35, border_col),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ])
        )
        elements.append(Spacer(1, 3))
        elements.append(gov_tbl)
        econ_audit_note = (
            fin_acc.get("economic_date_audit_note_fr")
            if is_fr
            else fin_acc.get("economic_date_audit_note_en")
        )
        if econ_audit_note:
            elements.append(_p(econ_audit_note, note_style))
        unproven_ar_amt = fin_acc.get("unproven_receivable_revenue")
        if fin_acc.get("receivable_verified") is False and unproven_ar_amt:
            ar_unproven_note = (
                f"Statut des créances : ventes commerciales importées ({_fmt_num(unproven_ar_amt, 'currency', currency)}) "
                "classées en attente de rapprochement / preuve de paiement ou facture — non confirmées comme créances clients exigibles."
                if is_fr
                else f"Receivables status: imported commercial sales ({_fmt_num(unproven_ar_amt, 'currency', currency)}) "
                "flagged pending payment proof or customer invoice — not treated as legally verified Accounts Receivable."
            )
            elements.append(_p(ar_unproven_note, note_style))
        elements.append(Spacer(1, 4))

        # Section 2 — Balance de vérification (Grand Livre)
        elements.append(
            _p(
                "2. Balance de vérification (Grand Livre)"
                if is_fr
                else "2. Trial Balance (General Ledger)",
                section_style,
            )
        )
        tb_accounts = tb.get("accounts") or []
        if statements.get("available") and tb_accounts:
            tb_rows: list[list[Any]] = [[
                _p("Compte" if is_fr else "Code", cell_white_bold),
                _p("Classe" if is_fr else "Class", cell_white_bold),
                _p("Intitulé" if is_fr else "Account Name", cell_white_bold),
                _p("Débit" if is_fr else "Debit", cell_white_right),
                _p("Crédit" if is_fr else "Credit", cell_white_right),
            ]]
            for acc in tb_accounts:
                cls_lbl = (acc.get("account_class_fr") if is_fr else acc.get("account_class_en")) or acc.get("account_type") or "—"
                tb_rows.append([
                    _p(acc.get("account_code"), cell_bold),
                    _p(cls_lbl, cell_style),
                    _p(acc.get("account_name_fr") if is_fr else acc.get("account_name_en"), cell_style),
                    _p(_fmt_num(acc.get("debit"), "currency", currency), cell_right),
                    _p(_fmt_num(acc.get("credit"), "currency", currency), cell_right),
                ])
            tot_status = (
                ("Équilibrée ✓" if tb.get("is_balanced") else "À vérifier")
                if is_fr
                else ("Balanced ✓" if tb.get("is_balanced") else "Check")
            )
            tot_entries_lbl = (
                f"{conf_cnt} {'écriture validée' if conf_cnt == 1 else 'écritures validées'}"
                if is_fr
                else f"{conf_cnt} {'confirmed entry' if conf_cnt == 1 else 'confirmed entries'}"
            )
            tb_rows.append([
                _p("TOTAL", cell_bold),
                _p("", cell_style),
                _p(f"{tot_status} · {tot_entries_lbl}", cell_bold),
                _p(_fmt_num(tb.get("total_debit"), "currency", currency), cell_right_bold),
                _p(_fmt_num(tb.get("total_credit"), "currency", currency), cell_right_bold),
            ])
            tb_tbl = Table(
                tb_rows,
                colWidths=[0.75 * inch, 0.85 * inch, 3.3 * inch, 1.3 * inch, 1.3 * inch],
                repeatRows=1,
            )
            tb_styles: list[Any] = [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("BACKGROUND", (0, -1), (-1, -1), light_bg),
                ("GRID", (0, 0), (-1, -1), 0.4, border_col),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
            for r_idx in range(1, len(tb_rows) - 1):
                if r_idx % 2 == 0:
                    tb_styles.append(("BACKGROUND", (0, r_idx), (-1, r_idx), zebra_bg))
            tb_tbl.setStyle(TableStyle(tb_styles))
            elements.append(tb_tbl)
        else:
            elements.append(
                _p(
                    "Aucune écriture confirmée au Grand Livre pour cette période. Approuvez vos écritures dans « Transactions & Factures » ou ajoutez une écriture manuelle."
                    if is_fr
                    else "No confirmed General Ledger entries for this period yet.",
                    note_style,
                )
            )
        elements.append(Spacer(1, 6))

        # Section 3 — États financiers & Taxes documentées (zéro ligne dupliquée)
        elements.append(
            _p(
                "3. États financiers & Taxes documentées"
                if is_fr
                else "3. Financial Statements & Documented Taxes",
                section_style,
            )
        )
        imp_taxes = imp_totals.get("imported_taxes")
        fin_rows: list[list[Any]] = [[
            _p("État / Poste comptable" if is_fr else "Statement / Line Item", cell_white_bold),
            _p("Détail" if is_fr else "Details", cell_white_bold),
            _p("Montant" if is_fr else "Amount", cell_white_right),
        ]]
        if has_confirmed_stmt:
            if has_rev and not has_cogs and not has_opex:
                fin_rows.append([
                    _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                    _p(
                        "Produits d'exploitation validés (source de ventes uniquement — aucun CMV ni charge saisi)"
                        if is_fr
                        else "Posted operating revenue (sales-only source — no COGS or expenses recorded)",
                        cell_style,
                    ),
                    _p(_fmt_num(rev_num, "currency", currency), cell_right_bold),
                ])
            else:
                if has_rev:
                    fin_rows.append([
                        _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                        _p("Produits d'exploitation validés" if is_fr else "Posted Operating Revenue", cell_style),
                        _p(_fmt_num(inc.get("revenue"), "currency", currency), cell_right),
                    ])
                if has_cogs:
                    fin_rows.append([
                        _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                        _p("Coût des marchandises vendues (CMV)" if is_fr else "Cost of Goods Sold", cell_style),
                        _p(_fmt_num(inc.get("cogs"), "currency", currency), cell_right),
                    ])
                    fin_rows.append([
                        _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                        _p("Marge brute" if is_fr else "Gross Profit", cell_style),
                        _p(_fmt_num(inc.get("gross_profit"), "currency", currency), cell_right),
                    ])
                if has_opex:
                    fin_rows.append([
                        _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                        _p("Charges d'exploitation" if is_fr else "Operating Expenses", cell_style),
                        _p(_fmt_num(inc.get("operating_expenses"), "currency", currency), cell_right),
                    ])
                    for eb in inc.get("expense_breakdown") or []:
                        eb_name = eb.get("account_name_fr") if is_fr else eb.get("account_name_en")
                        fin_rows.append([
                            _p("Détail charges" if is_fr else "Expense detail", cell_style),
                            _p(f"· {eb.get('account_code')} {eb_name}", cell_style),
                            _p(_fmt_num(eb.get("amount"), "currency", currency), cell_right),
                        ])
                if has_charges or not has_rev:
                    fin_rows.append([
                        _p("État des résultats" if is_fr else "Income Statement", cell_bold),
                        _p("Résultat net comptabilisé" if is_fr else "Confirmed Net Income", cell_bold),
                        _p(_fmt_num(inc.get("net_income"), "currency", currency), cell_right_bold),
                    ])
        if bal_sheet.get("available"):
            if bal_sufficient:
                for ab in bal_sheet.get("asset_breakdown") or []:
                    ab_name = ab.get("account_name_fr") if is_fr else ab.get("account_name_en")
                    fin_rows.append([
                        _p("Bilan — Actif" if is_fr else "Balance Sheet — Asset", cell_style),
                        _p(f"· {ab.get('account_code')} {ab_name}", cell_style),
                        _p(_fmt_num(ab.get("amount"), "currency", currency, is_fr=is_fr), cell_right),
                    ])
                fin_rows.append([
                    _p("Bilan" if is_fr else "Balance Sheet", cell_bold),
                    _p("Total Actifs confirmés" if is_fr else "Total Confirmed Assets", cell_bold),
                    _p(_fmt_num(bal_sheet.get("assets"), "currency", currency, is_fr=is_fr), cell_right_bold),
                ])
                for lb in bal_sheet.get("liability_breakdown") or []:
                    lb_name = lb.get("account_name_fr") if is_fr else lb.get("account_name_en")
                    fin_rows.append([
                        _p("Bilan — Passif" if is_fr else "Balance Sheet — Liability", cell_style),
                        _p(f"· {lb.get('account_code')} {lb_name}", cell_style),
                        _p(_fmt_num(lb.get("amount"), "currency", currency, is_fr=is_fr), cell_right),
                    ])
                fin_rows.extend([
                    [_p("Bilan" if is_fr else "Balance Sheet", cell_bold), _p("Total Passifs confirmés" if is_fr else "Total Confirmed Liabilities", cell_style), _p(_fmt_num(bal_sheet.get("liabilities"), "currency", currency, is_fr=is_fr), cell_right)],
                    [_p("Bilan" if is_fr else "Balance Sheet", cell_bold), _p("Capitaux propres / Résultats cumulés" if is_fr else "Retained Earnings", cell_style), _p(_fmt_num(bal_sheet.get("retained_earnings"), "currency", currency, is_fr=is_fr), cell_right)],
                ])
            else:
                fin_rows.append([
                    _p("Bilan" if is_fr else "Balance Sheet", cell_bold),
                    _p(
                        bal_sheet.get("scope_note_fr" if is_fr else "scope_note_en")
                        or ("Informations insuffisantes pour établir un bilan complet." if is_fr else "Insufficient data for a complete balance sheet."),
                        cell_style,
                    ),
                    _p("Données insuffisantes" if is_fr else "Insufficient data", cell_right),
                ])
        t_col = float(taxes_summary.get("collected_payable") or 0.0)
        t_in = float(taxes_summary.get("input_credits") or 0.0)
        t_net = float(taxes_summary.get("net_payable") or 0.0)
        if not taxes_documented and abs(t_col) <= 0.005 and abs(t_in) <= 0.005 and abs(t_net) <= 0.005:
            fin_rows.append([
                _p("Taxes documentées" if is_fr else "Documented Taxes", cell_bold),
                _p(
                    "Aucune colonne ou pièce fiscale documentée dans la source et les écritures (Comptes 2100 / 1300)"
                    if is_fr
                    else "No sales tax column or tax slip documented in source or ledger (2100 / 1300)",
                    cell_style,
                ),
                _p("Taxes non documentées" if is_fr else "Undocumented taxes", cell_right_bold),
            ])
        elif abs(t_col) <= 0.005 and abs(t_in) <= 0.005 and abs(t_net) <= 0.005:
            fin_rows.append([
                _p("Taxes documentées" if is_fr else "Documented Taxes", cell_bold),
                _p(
                    "Solde des comptes fiscaux 2100/1300 nul (taxes sources non postées ou exonérées)"
                    if is_fr
                    else "Ledger tax accounts 2100/1300 are zero (source taxes unposted or exempt)",
                    cell_style,
                ),
                _p(_fmt_num(0.0, "currency", currency, is_fr=is_fr), cell_right),
            ])
        else:
            fin_rows.extend([
                [_p("Taxes documentées" if is_fr else "Documented Taxes", cell_bold), _p("Taxes perçues à remettre (Compte 2100)" if is_fr else "Collected Sales Tax Payable (2100)", cell_style), _p(_fmt_num(taxes_summary.get("collected_payable", 0.0), "currency", currency, is_fr=is_fr), cell_right)],
                [_p("Taxes documentées" if is_fr else "Documented Taxes", cell_bold), _p("Crédits sur intrants CTI/RTI (Compte 1300)" if is_fr else "Input Tax Credits (1300)", cell_style), _p(_fmt_num(taxes_summary.get("input_credits", 0.0), "currency", currency, is_fr=is_fr), cell_right)],
                [_p("Taxes documentées" if is_fr else "Documented Taxes", cell_bold), _p("Solde net de taxes au Grand Livre" if is_fr else "Net Ledger Tax Balance", cell_bold), _p(_fmt_num(taxes_summary.get("net_payable", 0.0), "currency", currency, is_fr=is_fr), cell_right_bold)],
            ])
        if imp_taxes is not None and abs(float(imp_taxes)) > 0.005:
            fin_rows.append([
                _p("Taxes source" if is_fr else "Source Taxes", cell_bold),
                _p(f"{'Taxes détectées dans' if is_fr else 'Taxes detected in'} {source_name}", cell_style),
                _p(_fmt_num(imp_taxes, "currency", currency, is_fr=is_fr), cell_right),
            ])
        fin_tbl = Table(fin_rows, colWidths=[1.55 * inch, 4.35 * inch, 1.6 * inch], repeatRows=1)
        fin_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("GRID", (0, 0), (-1, -1), 0.4, border_col),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ])
        )
        elements.append(fin_tbl)
        elements.append(Spacer(1, 4))

        # Section 4 (dynamique) — Ventilation analytique de la source (années complètes, catégories, segments)
        sec_num = 4
        det_analysis = (intel.get("epistemological_tiers") or {}).get("detected_analysis") or {}
        dept_rows = [
            d for d in (det_analysis.get("profitability_by_department") or [])
            if isinstance(d, Mapping) and (d.get("sales") is not None or d.get("expenses") is not None)
        ]
        seg_rows = [
            s_it for s_it in (fin_acc.get("segment_breakdown") or det_analysis.get("profitability_by_segment") or [])
            if isinstance(s_it, Mapping) and (s_it.get("sales") is not None or s_it.get("expenses") is not None)
        ]
        raw_years = fin_acc.get("yearly_breakdown") or det_analysis.get("yearly_breakdown") or []
        yearly_rows: list[dict[str, Any]] = []
        for yr_it in raw_years:
            if not isinstance(yr_it, Mapping):
                continue
            amt_v = yr_it.get("sales") if yr_it.get("sales") is not None else yr_it.get("expenses")
            if amt_v is not None and abs(float(amt_v)) > 0.005:
                p_v = yr_it.get("profit")
                m_v = round(float(p_v) / float(amt_v) * 100.0, 2) if (p_v is not None and float(amt_v) > 0.0) else None
                yearly_rows.append({
                    "year": str(yr_it.get("year") or ""),
                    "amount": float(amt_v),
                    "profit": float(p_v) if p_v is not None else None,
                    "margin_pct": m_v,
                })

        def _append_analytical_table(
            col_title: str,
            items: Sequence[Mapping[str, Any]],
            name_key: str,
            val_keys: tuple[str, ...],
            *,
            limit: int | None = 6,
        ) -> None:
            display_items = list(items) if limit is None else list(items[:limit])
            has_prof = any(it.get("profit") is not None for it in display_items)
            tot_sum = sum(
                float(next((it.get(vk) for vk in val_keys if it.get(vk) is not None), 0.0) or 0.0)
                for it in items
            )
            denom = float(imp_totals.get("imported_sales") or imp_totals.get("imported_expenses") or tot_sum or 0.0)
            if has_prof:
                rows_tbl: list[list[Any]] = [[
                    _p(col_title, cell_white_bold),
                    _p("Ventes / Montant" if is_fr else "Sales / Amount", cell_white_right),
                    _p("Part" if is_fr else "Share", cell_white_right),
                    _p("Profit / Marge comm." if is_fr else "Comm. Profit / Margin", cell_white_right),
                ]]
                widths = [2.85 * inch, 1.55 * inch, 0.9 * inch, 2.2 * inch]
            else:
                rows_tbl = [[
                    _p(col_title, cell_white_bold),
                    _p("Ventes / Montant" if is_fr else "Sales / Amount", cell_white_right),
                    _p("Part" if is_fr else "Share", cell_white_right),
                ]]
                widths = [4.5 * inch, 1.8 * inch, 1.2 * inch]

            for it in display_items:
                amt_v = float(next((it.get(vk) for vk in val_keys if it.get(vk) is not None), 0.0) or 0.0)
                share = (amt_v / denom * 100.0) if denom > 0.0 else 0.0
                cells: list[Any] = [
                    _p(it.get(name_key) or "—", cell_bold),
                    _p(_fmt_num(amt_v, "currency", currency, is_fr=is_fr), cell_right),
                    _p(_fmt_num(share, "percent", currency, is_fr=is_fr), cell_right),
                ]
                if has_prof:
                    p_v = it.get("profit")
                    m_v = it.get("margin_pct")
                    pm_txt = (
                        f"{_fmt_num(p_v, 'currency', currency, is_fr=is_fr)} ({_fmt_num(m_v, 'percent', currency, is_fr=is_fr)})"
                        if (p_v is not None and m_v is not None)
                        else (_fmt_num(p_v, "currency", currency, is_fr=is_fr) if p_v is not None else "—")
                    )
                    cells.append(_p(pm_txt, cell_right))
                rows_tbl.append(cells)

            tbl = Table(rows_tbl, colWidths=widths, repeatRows=1)
            st: list[Any] = [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("GRID", (0, 0), (-1, -1), 0.35, border_col),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
            for r_i in range(1, len(rows_tbl)):
                if r_i % 2 == 0:
                    st.append(("BACKGROUND", (0, r_i), (-1, r_i), zebra_bg))
            tbl.setStyle(TableStyle(st))
            elements.append(KeepTogether([tbl]))

        imp_comm_profit = fin_acc.get("imported_commercial_profit")
        imp_comm_margin = fin_acc.get("imported_commercial_margin_pct")
        if len(dept_rows) >= 2 or len(seg_rows) >= 2 or len(yearly_rows) >= 2 or imp_comm_profit is not None:
            elements.append(
                _p(
                    f"{sec_num}. {'Ventilation analytique de la source' if is_fr else 'Source Analytical Breakdown'}",
                    section_style,
                )
            )
            if imp_comm_profit is not None:
                m_part = (
                    f" ({_fmt_num(imp_comm_margin, 'percent', currency, is_fr=is_fr)})"
                    if imp_comm_margin is not None
                    else ""
                )
                elements.append(
                    _p(
                        (
                            f"Indicateur analytique (source importée — distinct du résultat net comptable) : "
                            f"Profit commercial = {_fmt_num(imp_comm_profit, 'currency', currency, is_fr=is_fr)}{m_part}."
                            if is_fr
                            else f"Analytical indicator (imported source — distinct from accounting net income): "
                            f"Commercial profit = {_fmt_num(imp_comm_profit, 'currency', currency, is_fr=is_fr)}{m_part}."
                        ),
                        note_style,
                    )
                )
                elements.append(Spacer(1, 3))
            if len(dept_rows) >= 2:
                _append_analytical_table(
                    "Catégorie de produits" if is_fr else "Product Category",
                    dept_rows,
                    "department",
                    ("sales", "expenses"),
                )
            if len(seg_rows) >= 2:
                if len(dept_rows) >= 2:
                    elements.append(Spacer(1, 3))
                _append_analytical_table(
                    "Segment client" if is_fr else "Customer Segment",
                    seg_rows,
                    "segment",
                    ("sales", "expenses"),
                )
            if len(yearly_rows) >= 2:
                if len(dept_rows) >= 2 or len(seg_rows) >= 2:
                    elements.append(Spacer(1, 3))
                _append_analytical_table(
                    "Année économique (données source)" if is_fr else "Economic Year (source data)",
                    yearly_rows,
                    "year",
                    ("amount",),
                    limit=None,
                )
            elements.append(Spacer(1, 4))
            sec_num += 1

        # Section Journal des écritures (Grand Livre, multipage si volume)
        elements.append(
            _p(
                f"{sec_num}. {'Grand Livre — Journal des écritures' if is_fr else 'General Ledger — Transaction Journal'} ({len(txs)})",
                section_style,
            )
        )
        sec_num += 1
        if txs:
            tx_rows: list[list[Any]] = [[
                _p("Date", cell_white_bold),
                _p("Type", cell_white_bold),
                _p("Catégorie" if is_fr else "Category", cell_white_bold),
                _p("Description", cell_white_bold),
                _p("Montant" if is_fr else "Amount", cell_white_right),
                _p("Statut" if is_fr else "Status", cell_white_bold),
            ]]
            tx_styles: list[Any] = [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("GRID", (0, 0), (-1, -1), 0.35, border_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
            for idx, tx in enumerate(txs[:300], start=1):
                dt_s = tx.transaction_date.date().isoformat() if tx.transaction_date else "—"
                extra_tx = tx.extra_data if isinstance(tx.extra_data, dict) else {}
                econ_dt = str(extra_tx.get("economic_period_end") or extra_tx.get("economic_date") or "")[:10]
                dt_cell_txt = f"{econ_dt}\n(imp. {dt_s})" if (econ_dt and econ_dt != dt_s) else dt_s
                is_conf = bool(tx.is_confirmed)
                stat_s = (
                    ("Confirmé" if is_conf else "À vérifier")
                    if is_fr
                    else ("Confirmed" if is_conf else "To verify")
                )
                stat_style = ParagraphStyle(
                    f"AvSt{idx}",
                    parent=cell_bold,
                    alignment=1,
                    textColor=emerald_fg if is_conf else amber_fg,
                )
                tx_rows.append([
                    _p(dt_cell_txt, cell_style),
                    _p(tx.transaction_type, cell_style),
                    _p(tx.category, cell_style),
                    _p(f"{tx.description}" + (f" ({tx.reference_id})" if tx.reference_id else ""), cell_style),
                    _p(_fmt_num(tx.amount, "currency", tx.currency or currency, is_fr=is_fr), cell_right),
                    _p(stat_s, stat_style),
                ])
                if idx % 2 == 0:
                    tx_styles.append(("BACKGROUND", (0, idx), (-1, idx), zebra_bg))
                tx_styles.append(("BACKGROUND", (5, idx), (5, idx), emerald_bg if is_conf else amber_bg))

            tx_tbl = Table(
                tx_rows,
                colWidths=[0.85 * inch, 0.72 * inch, 0.95 * inch, 2.93 * inch, 1.2 * inch, 0.85 * inch],
                repeatRows=1,
            )
            tx_tbl.setStyle(TableStyle(tx_styles))
            elements.append(tx_tbl)
        else:
            elements.append(
                _p(
                    "Aucune écriture enregistrée dans ce périmètre."
                    if is_fr
                    else "No transactions recorded in this scope.",
                    note_style,
                )
            )
        elements.append(Spacer(1, 6))

        # Section Factures (Clients AR & Fournisseurs AP) — compact si aucune facture pour éviter une page 2 quasi vide
        if invs:
            elements.append(
                _p(
                    f"{sec_num}. {'Registre des factures (Clients AR & Fournisseurs AP)' if is_fr else 'Invoice Register (AR & AP)'} ({len(invs)})",
                    section_style,
                )
            )
            inv_rows: list[list[Any]] = [[
                _p("N° Facture" if is_fr else "Invoice #", cell_white_bold),
                _p("Tiers" if is_fr else "Party", cell_white_bold),
                _p("Type", cell_white_bold),
                _p("Échéance" if is_fr else "Due Date", cell_white_bold),
                _p("Taxes", cell_white_right),
                _p("Total", cell_white_right),
                _p("Solde" if is_fr else "Balance", cell_white_right),
                _p("Statut" if is_fr else "Status", cell_white_bold),
            ]]
            inv_styles: list[Any] = [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("GRID", (0, 0), (-1, -1), 0.35, border_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
            for idx, inv in enumerate(invs[:300], start=1):
                due_s = inv.due_date.date().isoformat() if inv.due_date else "—"
                inv_curr = inv.currency or currency
                inv_rows.append([
                    _p(inv.invoice_number, cell_bold),
                    _p(inv.party_name, cell_style),
                    _p("AR" if inv.invoice_type == "receivable" else "AP", cell_style),
                    _p(due_s, cell_style),
                    _p(_fmt_num(inv.tax_amount, "currency", inv_curr), cell_right),
                    _p(_fmt_num(inv.total_amount, "currency", inv_curr), cell_right),
                    _p(_fmt_num(inv.remaining_amount, "currency", inv_curr), cell_right),
                    _p(inv.status, cell_style),
                ])
                if idx % 2 == 0:
                    inv_styles.append(("BACKGROUND", (0, idx), (-1, idx), zebra_bg))

            inv_tbl = Table(
                inv_rows,
                colWidths=[0.95 * inch, 1.75 * inch, 0.45 * inch, 0.8 * inch, 0.85 * inch, 0.95 * inch, 0.95 * inch, 0.8 * inch],
                repeatRows=1,
            )
            inv_tbl.setStyle(TableStyle(inv_styles))
            elements.append(inv_tbl)
            elements.append(Spacer(1, 8))
        else:
            elements.append(
                _p(
                    "Factures AR / AP : aucune facture client ou fournisseur enregistrée dans ce périmètre."
                    if is_fr
                    else "AR / AP Invoices: no receivable or payable invoices recorded in this scope.",
                    note_style,
                )
            )
            elements.append(Spacer(1, 6))
        disclaimer = (
            "Document préparatoire généré par AVENQO à partir des données réelles de l'entreprise — prêt pour votre comptable. Ce dossier ne remplace pas un feuillet fiscal gouvernemental officiel (ex. T4 / RL-1)."
            if is_fr
            else "Preparatory accounting package generated by AVENQO strictly from verified company data — ready for your accountant. Not an official government tax slip (e.g. T4 / RL-1)."
        )
        elements.append(_p(disclaimer, note_style))

        footer_left = (
            f"AVENQO · {company_name} · Prêt pour votre comptable"
            if is_fr
            else f"AVENQO · {company_name} · Ready for your accountant"
        )
        doc.build(
            elements,
            canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
                *args, footer_left=footer_left, **kwargs
            ),
        )
        return buf.getvalue()

    def _build_xlsx(self, bundle: dict[str, Any], *, is_fr: bool) -> bytes:
        wb = Workbook()
        header_fill = PatternFill(start_color="0B132B", end_color="0B132B", fill_type="solid")
        sub_fill = PatternFill(start_color="F4F7FB", end_color="F4F7FB", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
        thin_side = Side(style="thin", color="CBD5E1")
        cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        def style_header(ws: Any, row_idx: int, ncols: int) -> None:
            for col in range(1, ncols + 1):
                c = ws.cell(row=row_idx, column=col)
                c.fill = header_fill
                c.font = header_font
                c.alignment = Alignment(vertical="center")
                c.border = cell_border

        def autofit(ws: Any) -> None:
            for col_cells in ws.columns:
                max_len = 0
                col_letter = get_column_letter(col_cells[0].column)
                for cell in col_cells:
                    val = str(cell.value or "")
                    if len(val) > max_len:
                        max_len = len(val)
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 52)

        currency = bundle["currency"]
        profile = bundle["company_profile"]
        intel = bundle["intelligence"]
        statements = bundle["statements"]
        taxes_summary = statements.get("taxes_summary") or {}
        txs: list[AccountingTransaction] = bundle["transactions"]
        invs: list[AccountingInvoice] = bundle["invoices"]

        # Sheet 1: Synthèse + Coordonnées + Taxes
        ws_sum = wb.active
        assert ws_sum is not None
        ws_sum.title = "Synthèse" if is_fr else "Summary"
        ws_sum.append(["AVENQO — Dossier Comptable", profile["legal_name"]])
        if profile.get("address"):
            ws_sum.append(["Adresse" if is_fr else "Address", profile["address"]])
        if profile.get("email"):
            ws_sum.append(["Courriel" if is_fr else "Email", profile["email"]])
        if profile.get("tax_id_gst") or profile.get("tax_id_qst"):
            ws_sum.append([
                "TPS / TVQ" if is_fr else "GST / QST",
                f"TPS: {profile.get('tax_id_gst') or '—'} | TVQ: {profile.get('tax_id_qst') or '—'}",
            ])
        ws_sum.append(["Source", bundle["source_name"]])
        ws_sum.append(["Devise" if is_fr else "Currency", currency])
        ws_sum.append(["Période" if is_fr else "Period", bundle["period"]])
        ws_sum.append([])
        hdr_row = ws_sum.max_row + 1
        ws_sum.append([
            "Indicateur" if is_fr else "Metric",
            "Valeur" if is_fr else "Value",
            "Unité" if is_fr else "Unit",
            "Provenance",
        ])
        style_header(ws_sum, hdr_row, 4)
        for card in intel.get("visible_kpis") or []:
            ws_sum.append([
                card.get("label_fr") if is_fr else card.get("label_en"),
                card.get("value"),
                card.get("currency") or card.get("unit"),
                (card.get("provenance_fr") if is_fr else card.get("provenance_en")) or "",
            ])
        ws_sum.append([])
        ws_sum.append(["Taxes collectées (2100)" if is_fr else "Collected Taxes (2100)", float(taxes_summary.get("collected_payable") or 0), currency, "Grand Livre"])
        ws_sum.append(["Crédits sur intrants CTI/RTI (1300)" if is_fr else "Input Tax Credits (1300)", float(taxes_summary.get("input_credits") or 0), currency, "Grand Livre"])
        ws_sum.append(["Taxes nettes à remettre" if is_fr else "Net Taxes Payable", float(taxes_summary.get("net_payable") or 0), currency, "Grand Livre"])
        selected_src = self._selected_source_analysis(bundle)
        src_dossier = bundle.get("source_dossier")
        if src_dossier is not None:
            ws_sum.append([])
            ws_sum.append([
                "Analyse contextuelle (source sélectionnée)" if is_fr else "Contextual Analysis (Selected Source)",
                src_dossier["source_name"],
                src_dossier.get("period_label") or "",
                src_dossier["document_role_fr"] if is_fr else src_dossier["document_role_en"],
            ])
            ws_sum.append([
                "Émetteur -> Client" if is_fr else "Issuer -> Client",
                f"{src_dossier.get('issuer_name') or '—'} -> {src_dossier.get('recipient_name') or '—'}",
                "",
                src_dossier.get("invoice_number") or "",
            ])
            if src_dossier.get("subtotal_amount") is not None:
                ws_sum.append([
                    "Montant détecté (source)" if is_fr else "Detected Source Amount",
                    float(src_dossier["subtotal_amount"]),
                    currency,
                    src_dossier.get("tax_status_note_fr") if is_fr else (src_dossier.get("tax_status_note_en") or ""),
                ])
        elif selected_src is not None:
            ws_sum.append([])
            ws_sum.append([
                "Source sélectionnée (non comptabilisée)" if is_fr else "Selected Source (unposted)",
                selected_src["source_name"],
                selected_src.get("period") or "",
                "À vérifier" if is_fr else "To verify",
            ])
            if selected_src.get("sales") is not None:
                ws_sum.append([
                    "Montant détecté dans la source" if is_fr else "Detected Source Amount",
                    float(selected_src["sales"]),
                    currency,
                    selected_src["source_name"],
                ])
        autofit(ws_sum)

        # Sheet 2: Balance & États
        ws_tb = wb.create_sheet("Balance" if is_fr else "Trial Balance")
        tb = statements.get("trial_balance") or {}
        inc = statements.get("income_statement") or {}
        ws_tb.append([
            "Compte" if is_fr else "Account Code",
            "Intitulé" if is_fr else "Account Name",
            "Type",
            "Débit" if is_fr else "Debit",
            "Crédit" if is_fr else "Credit",
        ])
        style_header(ws_tb, 1, 5)
        ws_tb.freeze_panes = "A2"
        for acc in tb.get("accounts") or []:
            ws_tb.append([
                acc.get("account_code"),
                acc.get("account_name_fr") if is_fr else acc.get("account_name_en"),
                (acc.get("account_class_fr") if is_fr else acc.get("account_class_en")) or acc.get("account_type"),
                float(acc.get("debit") or 0),
                float(acc.get("credit") or 0),
            ])
        ws_tb.append([
            "TOTAL",
            "Équilibrée ✓" if tb.get("is_balanced") else "À vérifier",
            "",
            float(tb.get("total_debit") or 0),
            float(tb.get("total_credit") or 0),
        ])
        tot_row = ws_tb.max_row
        for col in range(1, 6):
            cell = ws_tb.cell(row=tot_row, column=col)
            cell.fill = sub_fill
            cell.font = bold_font
        ws_tb.append([])
        ws_tb.append(["État des résultats" if is_fr else "Income Statement", ""])
        for lbl, val in [
            ("Produits comptabilisés" if is_fr else "Posted Revenue", inc.get("revenue")),
            ("CMV" if is_fr else "COGS", inc.get("cogs")),
            ("Charges d'exploitation" if is_fr else "Operating Expenses", inc.get("operating_expenses")),
        ]:
            ws_tb.append([lbl, float(val) if val is not None else None])
        for eb in inc.get("expense_breakdown") or []:
            eb_name = eb.get("account_name_fr") if is_fr else eb.get("account_name_en")
            ws_tb.append([f"  {eb.get('account_code')} {eb_name}", float(eb.get("amount") or 0)])
        net_val = inc.get("net_income")
        ws_tb.append(["Résultat net" if is_fr else "Net Income", float(net_val) if net_val is not None else None])
        autofit(ws_tb)

        # Sheet 3: Grand Livre
        ws_tx = wb.create_sheet("Grand Livre" if is_fr else "General Ledger")
        ws_tx.append([
            "Date",
            "Type",
            "Catégorie" if is_fr else "Category",
            "Description",
            "Référence" if is_fr else "Reference",
            "Montant" if is_fr else "Amount",
            "Taxes",
            "Devise" if is_fr else "Currency",
            "Statut" if is_fr else "Status",
        ])
        style_header(ws_tx, 1, 9)
        ws_tx.freeze_panes = "A2"
        for tx in txs:
            ws_tx.append([
                tx.transaction_date.date().isoformat() if tx.transaction_date else "",
                tx.transaction_type,
                tx.category,
                tx.description,
                tx.reference_id or "",
                float(tx.amount or 0),
                float(tx.tax_amount or 0),
                tx.currency or currency,
                ("Confirmé" if tx.is_confirmed else "À vérifier") if is_fr else ("Confirmed" if tx.is_confirmed else "To verify"),
            ])
        autofit(ws_tx)

        # Sheet 4: Factures AR-AP
        ws_inv = wb.create_sheet("Factures AR-AP" if is_fr else "Invoices AR-AP")
        ws_inv.append([
            "Numéro" if is_fr else "Invoice Number",
            "Tiers" if is_fr else "Party",
            "Type",
            "Date émission" if is_fr else "Issue Date",
            "Échéance" if is_fr else "Due Date",
            "Sous-total" if is_fr else "Subtotal",
            "Taxes",
            "Total",
            "Payé" if is_fr else "Paid",
            "Solde" if is_fr else "Remaining",
            "Devise" if is_fr else "Currency",
            "Statut" if is_fr else "Status",
        ])
        style_header(ws_inv, 1, 12)
        ws_inv.freeze_panes = "A2"
        for inv in invs:
            ws_inv.append([
                inv.invoice_number,
                inv.party_name,
                inv.invoice_type,
                inv.issue_date.date().isoformat() if inv.issue_date else "",
                inv.due_date.date().isoformat() if inv.due_date else "",
                float(inv.subtotal_amount or 0),
                float(inv.tax_amount or 0),
                float(inv.total_amount or 0),
                float(inv.paid_amount or 0),
                float(inv.remaining_amount or 0),
                inv.currency or currency,
                inv.status,
            ])
        autofit(ws_inv)

        out = BytesIO()
        wb.save(out)
        return out.getvalue()

    def _build_csv(self, bundle: dict[str, Any], *, is_fr: bool) -> bytes:
        sio = StringIO()
        writer = csv.writer(sio)
        writer.writerow([
            "Section",
            "Date",
            "Type",
            "Compte_Categorie" if is_fr else "Account_Category",
            "Description_Tiers" if is_fr else "Description_Party",
            "Reference",
            "Montant" if is_fr else "Amount",
            "Taxes",
            "Devise" if is_fr else "Currency",
            "Statut" if is_fr else "Status",
        ])
        currency = bundle["currency"]
        for tx in bundle["transactions"]:
            writer.writerow([
                "Grand Livre" if is_fr else "General Ledger",
                tx.transaction_date.date().isoformat() if tx.transaction_date else "",
                tx.transaction_type,
                tx.category,
                tx.description,
                tx.reference_id or "",
                f"{float(tx.amount or 0):.2f}",
                f"{float(tx.tax_amount or 0):.2f}",
                tx.currency or currency,
                ("Confirmé" if tx.is_confirmed else "À vérifier") if is_fr else ("Confirmed" if tx.is_confirmed else "To verify"),
            ])
        for inv in bundle["invoices"]:
            writer.writerow([
                "Facture AR/AP" if is_fr else "Invoice AR/AP",
                inv.due_date.date().isoformat() if inv.due_date else "",
                inv.invoice_type,
                inv.document_nature or "invoice",
                inv.party_name,
                inv.invoice_number,
                f"{float(inv.total_amount or 0):.2f}",
                f"{float(inv.tax_amount or 0):.2f}",
                inv.currency or currency,
                inv.status,
            ])
        return sio.getvalue().encode("utf-8-sig")

    @staticmethod
    def _clean_delim_text(value: Any) -> str:
        return " ".join(str(value if value is not None else "").replace("\t", " ").split())

    def _build_fec(self, bundle: dict[str, Any]) -> bytes:
        """Build a standard 18-column tab-separated FEC file from confirmed accounting entries & open invoices."""
        headers = [
            "JournalCode", "JournalLib", "EcritureNum", "EcritureDate",
            "CompteNum", "CompteLib", "CompAuxNum", "CompAuxLib",
            "PieceRef", "PieceDate", "EcritureLib", "Debit", "Credit",
            "EcritureLet", "DateLet", "ValidDate", "Montantdevise", "Idevise",
        ]
        lines = ["\t".join(headers)]
        currency = bundle["currency"]
        confirmed_txs = [
            t for t in bundle["transactions"]
            if t.is_confirmed and t.status not in {"rejected", "voided", "draft", "proposed"}
        ]
        confirmed_invs = [
            i for i in bundle["invoices"]
            if i.is_confirmed and i.status not in {"rejected", "void", "to_verify"} and float(i.remaining_amount or 0) > 0.005
        ]

        def fmt_fec(v: float) -> str:
            return f"{abs(v):.2f}".replace(".", ",")

        ecriture_idx = 0
        for tx in confirmed_txs:
            ecriture_idx += 1
            num = f"EC-{ecriture_idx:06d}"
            dt = tx.transaction_date
            dt_str = dt.strftime("%Y%m%d") if dt else bundle["generated_at"].strftime("%Y%m%d")
            amt = abs(float(tx.amount or 0.0))
            tax = max(0.0, float(tx.tax_amount or 0.0))
            net = max(0.0, round(amt - tax, 2)) if tax > 0 and amt >= tax else amt
            cat = (tx.category or "other").strip().lower()
            ref = self._clean_delim_text(tx.reference_id or str(tx.id)[:8])
            label = self._clean_delim_text(tx.description or f"Transaction {cat}")[:120]
            tx_curr = (tx.currency or currency).upper()

            paid_verified = is_payment_verified(tx)
            if tx.transaction_type in {"revenue", "sale", "income"}:
                j_code, j_lib = ("VT", "Ventes") if paid_verified else ("VE", "Ventes a encaisser")
                postings = [
                    ("1000", "Encaisse et banque", amt, 0.0) if paid_verified else ("1100", "Comptes clients (AR)", amt, 0.0),
                    ("4000", "Ventes et produits d'exploitation", 0.0, net),
                ]
                if tax > 0.005:
                    postings.append(("2100", "Taxes a remettre", 0.0, tax))
            else:
                j_code, j_lib = "AC", "Achats et charges"
                exp_code, exp_fr, _ = resolve_expense_account(cat)
                exp_lib = self._clean_delim_text(exp_fr)
                postings = [(exp_code, exp_lib, net, 0.0)]
                if tax > 0.005:
                    postings.append(("1300", "Taxes sur intrants a recevoir", tax, 0.0))
                postings.append(("1000", "Encaisse et banque", 0.0, amt) if paid_verified else ("2000", "Comptes fournisseurs (AP)", 0.0, amt))

            for acct_code, acct_name, deb, cred in postings:
                lines.append("\t".join([
                    j_code, j_lib, num, dt_str, acct_code, acct_name,
                    "", "", ref, dt_str, label,
                    fmt_fec(deb), fmt_fec(cred), "", "", dt_str, fmt_fec(amt), tx_curr,
                ]))

        for inv in confirmed_invs:
            ecriture_idx += 1
            num = f"EC-{ecriture_idx:06d}"
            dt = inv.issue_date or inv.due_date
            dt_str = dt.strftime("%Y%m%d") if dt else bundle["generated_at"].strftime("%Y%m%d")
            amt = abs(float(inv.remaining_amount or 0.0))
            ref = self._clean_delim_text(inv.invoice_number or str(inv.id)[:8])
            party = self._clean_delim_text(inv.party_name)[:60]
            inv_curr = (inv.currency or currency).upper()
            if inv.invoice_type == "receivable":
                j_code, j_lib = "AR", "Comptes clients"
                postings = [
                    ("1100", "Comptes clients (AR)", amt, 0.0),
                    ("4100", "Produits factures a encaisser", 0.0, amt),
                ]
            else:
                j_code, j_lib = "AP", "Comptes fournisseurs"
                postings = [
                    ("6800", "Charges facturees fournisseurs (AP)", amt, 0.0),
                    ("2000", "Comptes fournisseurs (AP)", 0.0, amt),
                ]
            for acct_code, acct_name, deb, cred in postings:
                lines.append("\t".join([
                    j_code, j_lib, num, dt_str, acct_code, acct_name,
                    party[:18], party, ref, dt_str, f"{inv.document_nature or 'Facture'} {ref} - {party}",
                    fmt_fec(deb), fmt_fec(cred), "", "", dt_str, fmt_fec(amt), inv_curr,
                ]))

        return ("\n".join(lines) + "\n").encode("utf-8-sig")

    def _build_iif(self, bundle: dict[str, Any]) -> bytes:
        """Build a valid QuickBooks/Sage IIF general journal file from confirmed entries."""
        lines = [
            "!TRNS\tTRNSID\tTRNSTYPE\tDATE\tACCNT\tNAME\tCLASS\tAMOUNT\tDOCNUM\tMEMO",
            "!SPL\tSPLID\tTRNSTYPE\tDATE\tACCNT\tNAME\tCLASS\tAMOUNT\tDOCNUM\tMEMO",
            "!ENDTRNS",
        ]
        confirmed_txs = [
            t for t in bundle["transactions"]
            if t.is_confirmed and t.status not in {"rejected", "voided", "draft", "proposed"}
        ]
        confirmed_invs = [
            i for i in bundle["invoices"]
            if i.is_confirmed and i.status not in {"rejected", "void", "to_verify"} and float(i.remaining_amount or 0) > 0.005
        ]

        row_id = 0
        for tx in confirmed_txs:
            row_id += 1
            dt = tx.transaction_date
            dt_str = dt.strftime("%m/%d/%Y") if dt else bundle["generated_at"].strftime("%m/%d/%Y")
            amt = round(abs(float(tx.amount or 0.0)), 2)
            tax = round(max(0.0, float(tx.tax_amount or 0.0)), 2)
            net = round(max(0.0, amt - tax), 2) if tax > 0 and amt >= tax else amt
            cat = (tx.category or "other").strip().lower()
            docnum = self._clean_delim_text(tx.reference_id or str(tx.id)[:8])
            memo = self._clean_delim_text(tx.description or f"Transaction {cat}")[:120]

            paid_verified = is_payment_verified(tx)
            if tx.transaction_type in {"revenue", "sale", "income"}:
                debit_acct = "1000 Cash & Bank" if paid_verified else "1100 Accounts Receivable"
                lines.append(f"TRNS\t{row_id}\tGENERAL JOURNAL\t{dt_str}\t{debit_acct}\t\t{cat}\t{amt:.2f}\t{docnum}\t{memo}")
                lines.append(f"SPL\t{row_id}A\tGENERAL JOURNAL\t{dt_str}\t4000 Sales Revenue\t\t{cat}\t{-net:.2f}\t{docnum}\t{memo}")
                if tax > 0.005:
                    lines.append(f"SPL\t{row_id}T\tGENERAL JOURNAL\t{dt_str}\t2100 Sales Tax Payable\t\t{cat}\t{-tax:.2f}\t{docnum}\t{memo}")
            else:
                exp_code, _, exp_en = resolve_expense_account(cat)
                acc = f"{exp_code} {self._clean_delim_text(exp_en)}"
                credit_acct = "1000 Cash & Bank" if paid_verified else "2000 Accounts Payable"
                lines.append(f"TRNS\t{row_id}\tGENERAL JOURNAL\t{dt_str}\t{acc}\t\t{cat}\t{net:.2f}\t{docnum}\t{memo}")
                if tax > 0.005:
                    lines.append(f"SPL\t{row_id}T\tGENERAL JOURNAL\t{dt_str}\t1300 Input Tax Credits\t\t{cat}\t{tax:.2f}\t{docnum}\t{memo}")
                lines.append(f"SPL\t{row_id}A\tGENERAL JOURNAL\t{dt_str}\t{credit_acct}\t\t{cat}\t{-amt:.2f}\t{docnum}\t{memo}")
            lines.append("ENDTRNS")

        for inv in confirmed_invs:
            row_id += 1
            dt = inv.issue_date or inv.due_date
            dt_str = dt.strftime("%m/%d/%Y") if dt else bundle["generated_at"].strftime("%m/%d/%Y")
            amt = round(abs(float(inv.remaining_amount or 0.0)), 2)
            docnum = self._clean_delim_text(inv.invoice_number or str(inv.id)[:8])
            party = self._clean_delim_text(inv.party_name)[:60]
            memo = f"{inv.document_nature or 'Invoice'} {docnum}"
            if inv.invoice_type == "receivable":
                lines.append(f"TRNS\t{row_id}\tGENERAL JOURNAL\t{dt_str}\t1100 Accounts Receivable\t{party}\t\t{amt:.2f}\t{docnum}\t{memo}")
                lines.append(f"SPL\t{row_id}A\tGENERAL JOURNAL\t{dt_str}\t4100 Billed Revenue\t{party}\t\t{-amt:.2f}\t{docnum}\t{memo}")
            else:
                lines.append(f"TRNS\t{row_id}\tGENERAL JOURNAL\t{dt_str}\t6800 Billed Supplier Expenses (AP)\t{party}\t\t{amt:.2f}\t{docnum}\t{memo}")
                lines.append(f"SPL\t{row_id}A\tGENERAL JOURNAL\t{dt_str}\t2000 Accounts Payable\t{party}\t\t{-amt:.2f}\t{docnum}\t{memo}")
            lines.append("ENDTRNS")

        return ("\r\n".join(lines) + "\r\n").encode("utf-8")

    def _build_json(self, bundle: dict[str, Any]) -> bytes:
        """Build a clean, accountant-ready structured JSON export strictly from real tenant data."""
        stmt = bundle["statements"]
        intel = bundle["intelligence"]
        payload = {
            "schema_version": "avenqo.accounting_pack.v2",
            "generated_at": bundle["generated_at"].isoformat(),
            "scope": bundle.get("scope", "selected"),
            "company_profile": bundle["company_profile"],
            "period": bundle["period"],
            "currency": bundle["currency"],
            "source_name": bundle["source_name"],
            "source_dossier": bundle.get("source_dossier"),
            "selected_source_analysis": self._selected_source_analysis(bundle),
            "ledger_status": intel.get("ledger_status") or {},
            "taxes_summary": stmt.get("taxes_summary") or {},
            "financial_statements": {
                "available": bool(stmt.get("available")),
                "trial_balance": stmt.get("trial_balance") or {},
                "income_statement": stmt.get("income_statement") or {},
                "balance_sheet": stmt.get("balance_sheet") or {},
                "bank_reconciliation": stmt.get("bank_reconciliation") or {},
            },
            "visible_kpis": intel.get("visible_kpis") or [],
            "transactions": [
                {
                    "id": str(tx.id),
                    "date": tx.transaction_date.date().isoformat() if tx.transaction_date else None,
                    "type": tx.transaction_type,
                    "category": tx.category,
                    "description": tx.description,
                    "reference": tx.reference_id,
                    "amount": float(tx.amount or 0),
                    "tax_amount": float(tx.tax_amount or 0),
                    "currency": (tx.currency or bundle["currency"]).upper(),
                    "is_confirmed": bool(tx.is_confirmed),
                    "status": tx.status,
                }
                for tx in bundle["transactions"]
            ],
            "invoices": [
                {
                    "id": str(inv.id),
                    "invoice_number": inv.invoice_number,
                    "party_name": inv.party_name,
                    "invoice_type": inv.invoice_type,
                    "document_nature": inv.document_nature,
                    "issue_date": inv.issue_date.date().isoformat() if inv.issue_date else None,
                    "due_date": inv.due_date.date().isoformat() if inv.due_date else None,
                    "subtotal_amount": float(inv.subtotal_amount or 0),
                    "tax_amount": float(inv.tax_amount or 0),
                    "total_amount": float(inv.total_amount or 0),
                    "paid_amount": float(inv.paid_amount or 0),
                    "remaining_amount": float(inv.remaining_amount or 0),
                    "currency": (inv.currency or bundle["currency"]).upper(),
                    "is_confirmed": bool(inv.is_confirmed),
                    "status": inv.status,
                }
                for inv in bundle["invoices"]
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    def _build_client_pdf(self, bundle: dict[str, Any], *, is_fr: bool) -> bytes:
        """Render a clean client-ready PDF (e.g. for JAF 2000) isolated to the active source."""
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            leftMargin=0.5 * inch,
            rightMargin=0.5 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.65 * inch,
            title=f"AVENQO - {'Document Client' if is_fr else 'Client Statement'}",
        )
        styles = getSampleStyleSheet()
        navy = colors.HexColor("#0F172A")
        blue = colors.HexColor("#0076FF")
        slate = colors.HexColor("#475569")
        light_bg = colors.HexColor("#F8FAFC")
        border_col = colors.HexColor("#CBD5E1")
        zebra_bg = colors.HexColor("#F1F5F9")

        title_style = ParagraphStyle(
            "AvCliTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=colors.white, spaceAfter=2
        )
        sub_style = ParagraphStyle(
            "AvCliSub", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=11, textColor=colors.HexColor("#CBD5E1")
        )
        cell_bold = ParagraphStyle("AvCliB", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=11.5, textColor=navy)
        cell_style = ParagraphStyle("AvCliC", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=navy)
        cell_right = ParagraphStyle("AvCliR", parent=cell_style, alignment=2)
        cell_white_bold = ParagraphStyle("AvCliWB", parent=cell_bold, textColor=colors.white)
        cell_white_right = ParagraphStyle("AvCliWR", parent=cell_white_bold, alignment=2)
        note_style = ParagraphStyle("AvCliNote", parent=styles["Normal"], fontName="Helvetica-Oblique", fontSize=8, leading=11, textColor=slate)

        src_dossier = bundle.get("source_dossier") or {}
        profile = bundle["company_profile"]
        currency = bundle["currency"]
        source_name = bundle["source_name"]
        issuer = src_dossier.get("issuer_name") or bundle["company_name"]
        recipient = src_dossier.get("recipient_name") or ("Client" if is_fr else "Client")
        inv_no = src_dossier.get("invoice_number") or source_name
        date_txt = src_dossier.get("issue_date") or src_dossier.get("period_label") or bundle["generated_at"].strftime("%Y-%m-%d")

        is_invoice = (src_dossier.get("context_kind") or "") in {"pretax_billing", "customer_invoices"}
        doc_heading = (
            ("FACTURE / RELEVÉ CLIENT" if is_invoice else "RELEVÉ FINANCIER CLIENT")
            if is_fr
            else ("INVOICE / CLIENT STATEMENT" if is_invoice else "CLIENT FINANCIAL SUMMARY")
        )

        elements: list[Any] = []
        banner = Table(
            [
                [_p(f"{issuer} — {doc_heading}", title_style)],
                [_p(f"{'Référence' if is_fr else 'Reference'} : {inv_no}  |  {'Date / Période' if is_fr else 'Date / Period'} : {date_txt}  |  {'Devise' if is_fr else 'Currency'} : {currency}", sub_style)],
            ],
            colWidths=[7.5 * inch],
        )
        banner.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, 1), (0, 1), 10),
                ("LINEBELOW", (0, 1), (-1, 1), 2.5, blue),
            ])
        )
        elements.append(banner)
        elements.append(Spacer(1, 10))

        # Issuer & Recipient block
        issuer_lines = [f"{'ÉMETTEUR' if is_fr else 'FROM'} : {issuer}"]
        if profile.get("address"):
            issuer_lines.append(str(profile["address"]))
        if profile.get("email"):
            issuer_lines.append(str(profile["email"]))
        if profile.get("phone"):
            issuer_lines.append(str(profile["phone"]))
        tax_ids = [
            f"{lbl} {profile[k]}"
            for k, lbl in (("business_number", "BN"), ("tax_id_gst", "TPS/GST"), ("tax_id_qst", "TVQ/QST"))
            if profile.get(k)
        ]
        if tax_ids:
            issuer_lines.append(" · ".join(tax_ids))

        recip_lines = [f"{'FACTURÉ À / DESTINATAIRE' if is_fr else 'BILL TO'} : {recipient}"]
        if src_dossier.get("invoice_number"):
            recip_lines.append(f"{'Document #' if is_fr else 'Document #'}: {src_dossier['invoice_number']}")
        if src_dossier.get("po_number"):
            recip_lines.append(f"PO : {src_dossier['po_number']}")
        if src_dossier.get("due_date"):
            recip_lines.append(f"{'Échéance' if is_fr else 'Due date'} : {src_dossier['due_date']}")
        recip_lines.append(f"{'Source' if is_fr else 'Source'} : {source_name}")

        party_tbl = Table(
            [[_p("\n".join(issuer_lines), cell_style), _p("\n".join(recip_lines), cell_style)]],
            colWidths=[3.75 * inch, 3.75 * inch],
        )
        party_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.5, border_col),
                ("LINEBEFORE", (1, 0), (1, 0), 0.5, border_col),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ])
        )
        elements.append(party_tbl)
        elements.append(Spacer(1, 10))

        # Line items table
        line_rows: list[list[Any]] = [[
            _p("Description" if is_fr else "Description", cell_white_bold),
            _p("Qté" if is_fr else "Qty", cell_white_right),
            _p("Prix unit." if is_fr else "Unit Price", cell_white_right),
            _p("Montant" if is_fr else "Amount", cell_white_right),
        ]]
        items = src_dossier.get("line_items") or []
        if items:
            for li in items:
                line_rows.append([
                    _p(li.get("description") or "Prestation", cell_style),
                    _p(str(li["quantity"]) if li.get("quantity") is not None else "—", cell_right),
                    _p(_fmt_num(li["unit_price"], "currency", currency) if li.get("unit_price") is not None else "—", cell_right),
                    _p(_fmt_num(li.get("amount"), "currency", currency), cell_right),
                ])
        else:
            line_rows.append([
                _p(f"{src_dossier.get('document_role_fr' if is_fr else 'document_role_en') or source_name}", cell_style),
                _p("1", cell_right),
                _p("—", cell_right),
                _p(_fmt_num(src_dossier.get("subtotal_amount"), "currency", currency), cell_right),
            ])

        items_tbl = Table(line_rows, colWidths=[3.8 * inch, 0.7 * inch, 1.45 * inch, 1.55 * inch], repeatRows=1)
        items_styles: list[Any] = [
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("GRID", (0, 0), (-1, -1), 0.4, border_col),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
        for r_idx in range(1, len(line_rows)):
            if r_idx % 2 == 0:
                items_styles.append(("BACKGROUND", (0, r_idx), (-1, r_idx), zebra_bg))
        items_tbl.setStyle(TableStyle(items_styles))
        elements.append(items_tbl)
        elements.append(Spacer(1, 10))

        # Client summary totals
        sub_val = src_dossier.get("subtotal_amount")
        tax_val = src_dossier.get("tax_amount")
        tot_val = src_dossier.get("total_amount") or sub_val
        has_tax = bool(src_dossier.get("taxes_included_in_document") and tax_val is not None)
        sum_rows = [
            [_p("Sous-total (Hors taxes)" if is_fr else "Subtotal (Pre-tax)", cell_bold), _p(_fmt_num(sub_val, "currency", currency), cell_right)],
            [
                _p(
                    ("Taxes applicables" if has_tax else "Taxes (non incluses sur la pièce — à appliquer selon régime client)")
                    if is_fr
                    else ("Taxes" if has_tax else "Taxes (not included on source document)"),
                    cell_style,
                ),
                _p(_fmt_num(tax_val, "currency", currency) if has_tax else ("En sus / À déterminer" if is_fr else "TBD"), cell_right),
            ],
            [_p("TOTAL" if has_tax else ("TOTAL HORS TAXES (À TAXER)" if is_fr else "TOTAL PRE-TAX"), cell_bold), _p(_fmt_num(tot_val, "currency", currency), cell_right)],
        ]
        sum_tbl = Table(sum_rows, colWidths=[5.4 * inch, 2.1 * inch])
        sum_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, -1), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.6, border_col),
                ("LINEABOVE", (0, -1), (-1, -1), 1.0, blue),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ])
        )
        elements.append(sum_tbl)
        elements.append(Spacer(1, 10))
        elements.append(
            _p(
                f"{issuer} · Document préparé via AVENQO." if is_fr else f"{issuer} · Document prepared via AVENQO.",
                note_style,
            )
        )

        footer_left = f"{issuer} · {recipient}"
        doc.build(
            elements,
            canvasmaker=lambda *a, **kw: _NumberedCanvas(*a, footer_left=footer_left, **kw),
        )
        return buf.getvalue()
