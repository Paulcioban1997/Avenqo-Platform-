"""AVENQO Accountant-Ready Financial Pack Export Service (PDF, Excel XLSX, CSV).

Generates clean, structured, audit-ready accounting packages strictly from real
company data (confirmed General Ledger entries, Trial Balance, Income Statement,
AR/AP invoices, and analyzed active data source KPIs).

Never fabricates synthetic amounts or official government tax slips (e.g. T4/RL-1).
"""

from __future__ import annotations

import csv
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
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.company import Company
from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine
from backend.app.services.accounting_source_scope import (
    apply_dataset_scope,
    resolve_accounting_dataset_scope,
)
from backend.app.services.financial_integration_service import (
    PAYROLL_CATEGORIES,
    can_access_hr_payroll_summary,
)
from shared.ai_engine.contracts import TenantContext


def _fmt_num(val: Any, unit: str = "currency", currency: str = "CAD") -> str:
    if val is None:
        return "—"
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val)
    if unit == "percent":
        return f"{num:,.1f} %".replace(",", " ")
    if unit == "count":
        return f"{int(round(num)):,}".replace(",", " ")
    if unit == "days":
        return f"{num:,.1f} j".replace(",", " ")
    if unit == "ratio":
        return f"{num:,.2f}x"
    return f"{num:,.2f} {currency}".replace(",", " ")


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "—")).replace("\n", "<br/>"), style)


class AccountingExportService:
    """Exports real accounting statements, Grand Livre, invoices, and KPIs."""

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
    ) -> tuple[bytes, str, str]:
        normalized_fmt = fmt.strip().lower()
        if normalized_fmt not in {"pdf", "xlsx", "csv"}:
            raise ValueError(f"Format d'export non supporté : {fmt}")

        is_fr = not locale.lower().startswith("en")
        now = datetime.now(timezone.utc)
        date_stamp = now.strftime("%Y-%m-%d")

        bundle = self._collect_bundle(
            tenant,
            actor_user=actor_user,
            period=period,
            generated_at=now,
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
    ) -> dict[str, Any]:
        company = self._db.get(Company, tenant.company_id)
        company_name = getattr(company, "name", None) or "Entreprise AVENQO"

        engine = AccountingDynamicEngine(self._db)
        intelligence = engine.build_intelligence(
            tenant,
            actor_user=actor_user,
            period=period,
        )
        statements = engine.build_financial_statements(
            tenant,
            actor_user=actor_user,
        )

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
        if not scope_empty:
            txs = list(
                self._db.scalars(
                    select(AccountingTransaction)
                    .where(
                        AccountingTransaction.company_id == tenant.company_id,
                        or_(
                            apply_dataset_scope(AccountingTransaction, dataset_ids),
                            and_(
                                AccountingTransaction.dataset_id.is_(None),
                                AccountingTransaction.source_module == "manual",
                            ),
                        ),
                    )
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
                    .where(
                        AccountingInvoice.company_id == tenant.company_id,
                        or_(
                            apply_dataset_scope(AccountingInvoice, dataset_ids),
                            and_(
                                AccountingInvoice.dataset_id.is_(None),
                                AccountingInvoice.source_module == "manual",
                            ),
                        ),
                    )
                    .order_by(desc(AccountingInvoice.due_date))
                    .limit(500)
                ).all()
            )

        currency = str(intelligence.get("currency") or "CAD").upper()
        source_name = str(source_context.get("name") or "Source active")

        return {
            "company_name": company_name,
            "source_name": source_name,
            "period": period,
            "currency": currency,
            "generated_at": generated_at,
            "intelligence": intelligence,
            "statements": statements,
            "transactions": txs,
            "invoices": invs,
        }

    def _build_pdf(self, bundle: dict[str, Any], *, is_fr: bool) -> bytes:
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            leftMargin=0.5 * inch,
            rightMargin=0.5 * inch,
            topMargin=0.55 * inch,
            bottomMargin=0.6 * inch,
            title=f"AVENQO - {'Dossier Comptable' if is_fr else 'Accounting Pack'}",
        )
        styles = getSampleStyleSheet()
        navy = colors.HexColor("#0B132B")
        blue = colors.HexColor("#0076FF")
        slate = colors.HexColor("#475569")
        light_bg = colors.HexColor("#F4F7FB")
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
            spaceBefore=10,
            spaceAfter=4,
        )
        cell_style = ParagraphStyle(
            "AvCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#0F172A"),
        )
        cell_bold = ParagraphStyle(
            "AvCellBold",
            parent=cell_style,
            fontName="Helvetica-Bold",
        )
        cell_right = ParagraphStyle(
            "AvCellRight",
            parent=cell_style,
            alignment=2,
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
        source_name = bundle["source_name"]
        currency = bundle["currency"]
        period = bundle["period"]
        gen_str = bundle["generated_at"].strftime("%Y-%m-%d %H:%M UTC")
        intel = bundle["intelligence"]
        statements = bundle["statements"]
        txs: list[AccountingTransaction] = bundle["transactions"]
        invs: list[AccountingInvoice] = bundle["invoices"]

        elements: list[Any] = []

        # Executive Header Banner
        banner_title = (
            "AVENQO — DOSSIER COMPTABLE PROFESSIONNEL"
            if is_fr
            else "AVENQO — ACCOUNTANT FINANCIAL PACKAGE"
        )
        banner_meta = (
            f"{'Entreprise' if is_fr else 'Company'} : {company_name}  |  "
            f"{'Source' if is_fr else 'Source'} : {source_name}  |  "
            f"{'Période' if is_fr else 'Period'} : {period}  |  "
            f"{'Devise' if is_fr else 'Currency'} : {currency}  |  "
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
        elements.append(Spacer(1, 10))

        # Section 1: KPIs
        elements.append(
            _p(
                "1. Synthèse financière active" if is_fr else "1. Active Financial Summary",
                section_style,
            )
        )
        visible_kpis = intel.get("visible_kpis") or []
        if visible_kpis:
            kpi_rows: list[list[Any]] = [[
                _p("Indicateur" if is_fr else "Metric", cell_bold),
                _p("Valeur" if is_fr else "Value", cell_bold),
                _p("Niveau / Provenance" if is_fr else "Tier / Provenance", cell_bold),
            ]]
            for card in visible_kpis:
                lbl = card.get("label_fr") if is_fr else card.get("label_en")
                val_str = _fmt_num(
                    card.get("value"),
                    str(card.get("unit") or "currency"),
                    str(card.get("currency") or currency),
                )
                prov = (
                    (card.get("badge_fr") or card.get("provenance_fr") or "")
                    if is_fr
                    else (card.get("badge_en") or card.get("provenance_en") or "")
                )
                kpi_rows.append([
                    _p(lbl, cell_style),
                    _p(val_str, cell_bold),
                    _p(prov, cell_style),
                ])
            kpi_tbl = Table(kpi_rows, colWidths=[2.6 * inch, 1.6 * inch, 3.3 * inch])
            kpi_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), light_bg),
                    ("GRID", (0, 0), (-1, -1), 0.4, border_col),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            elements.append(kpi_tbl)
        else:
            elements.append(
                _p(
                    "Aucun indicateur financier calculable sur la sélection actuelle."
                    if is_fr
                    else "No calculable financial KPIs for the current selection.",
                    note_style,
                )
            )
        elements.append(Spacer(1, 8))

        # Section 2: Income Statement & Trial Balance (Confirmed Grand Livre)
        elements.append(
            _p(
                "2. Grand Livre, État des résultats & Balance de vérification (Écritures confirmées)"
                if is_fr
                else "2. General Ledger, Income Statement & Trial Balance (Confirmed Entries)",
                section_style,
            )
        )
        tb = statements.get("trial_balance") or {}
        inc = statements.get("income_statement") or {}
        if statements.get("available") and (tb.get("accounts") or inc.get("available")):
            pnl_rows: list[list[Any]] = [[
                _p("Produits comptabilisés" if is_fr else "Posted Revenue", cell_bold),
                _p("Coût des ventes (CMV)" if is_fr else "COGS", cell_bold),
                _p("Charges d'exploitation" if is_fr else "Operating Expenses", cell_bold),
                _p("Résultat net" if is_fr else "Net Income", cell_bold),
                _p("Équilibre Balance" if is_fr else "Trial Balance", cell_bold),
            ], [
                _p(_fmt_num(inc.get("revenue"), "currency", currency), cell_style),
                _p(_fmt_num(inc.get("cogs"), "currency", currency), cell_style),
                _p(_fmt_num(inc.get("operating_expenses"), "currency", currency), cell_style),
                _p(_fmt_num(inc.get("net_income"), "currency", currency), cell_bold),
                _p(
                    ("ÉQUILIBRÉE ✓" if tb.get("is_balanced") else "À VÉRIFIER")
                    if is_fr
                    else ("BALANCED ✓" if tb.get("is_balanced") else "CHECK"),
                    cell_bold,
                ),
            ]]
            pnl_tbl = Table(pnl_rows, colWidths=[1.5 * inch] * 5)
            pnl_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), light_bg),
                    ("GRID", (0, 0), (-1, -1), 0.4, border_col),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            elements.append(pnl_tbl)
            elements.append(Spacer(1, 6))

            tb_accounts = tb.get("accounts") or []
            if tb_accounts:
                tb_rows: list[list[Any]] = [[
                    _p("Compte" if is_fr else "Code", cell_bold),
                    _p("Intitulé" if is_fr else "Account Name", cell_bold),
                    _p("Débit" if is_fr else "Debit", cell_bold),
                    _p("Crédit" if is_fr else "Credit", cell_bold),
                ]]
                for acc in tb_accounts:
                    tb_rows.append([
                        _p(acc.get("account_code"), cell_bold),
                        _p(
                            acc.get("account_name_fr") if is_fr else acc.get("account_name_en"),
                            cell_style,
                        ),
                        _p(_fmt_num(acc.get("debit"), "currency", currency), cell_right),
                        _p(_fmt_num(acc.get("credit"), "currency", currency), cell_right),
                    ])
                tb_rows.append([
                    _p("TOTAL", cell_bold),
                    _p(
                        "Balance de vérification" if is_fr else "Trial Balance Total",
                        cell_bold,
                    ),
                    _p(_fmt_num(tb.get("total_debit"), "currency", currency), cell_bold),
                    _p(_fmt_num(tb.get("total_credit"), "currency", currency), cell_bold),
                ])
                tb_tbl = Table(
                    tb_rows,
                    colWidths=[0.85 * inch, 3.65 * inch, 1.5 * inch, 1.5 * inch],
                    repeatRows=1,
                )
                tb_tbl.setStyle(
                    TableStyle([
                        ("BACKGROUND", (0, 0), (-1, 0), light_bg),
                        ("BACKGROUND", (0, -1), (-1, -1), light_bg),
                        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ])
                )
                elements.append(tb_tbl)
        else:
            elements.append(
                _p(
                    "Aucune écriture confirmée au Grand Livre pour le moment. Approuvez les propositions dans la file « À valider » ou ajoutez une écriture manuelle."
                    if is_fr
                    else "No confirmed General Ledger entries posted yet. Approve pending proposals or record a manual entry.",
                    note_style,
                )
            )
        elements.append(Spacer(1, 8))

        # Section 3: Journal des écritures (Transactions)
        elements.append(
            _p(
                f"3. {'Journal des transactions' if is_fr else 'Transaction Journal'} ({len(txs)})",
                section_style,
            )
        )
        if txs:
            tx_rows: list[list[Any]] = [[
                _p("Date", cell_bold),
                _p("Type", cell_bold),
                _p("Catégorie" if is_fr else "Category", cell_bold),
                _p("Description", cell_bold),
                _p("Montant" if is_fr else "Amount", cell_bold),
                _p("Statut" if is_fr else "Status", cell_bold),
            ]]
            for tx in txs[:200]:
                dt_s = tx.transaction_date.date().isoformat() if tx.transaction_date else "—"
                stat_s = (
                    ("Confirmé" if tx.is_confirmed else "À vérifier")
                    if is_fr
                    else ("Confirmed" if tx.is_confirmed else "To verify")
                )
                tx_rows.append([
                    _p(dt_s, cell_style),
                    _p(tx.transaction_type, cell_style),
                    _p(tx.category, cell_style),
                    _p(tx.description, cell_style),
                    _p(_fmt_num(tx.amount, "currency", tx.currency or currency), cell_right),
                    _p(stat_s, cell_style),
                ])
            tx_tbl = Table(
                tx_rows,
                colWidths=[0.85 * inch, 0.75 * inch, 1.0 * inch, 2.75 * inch, 1.25 * inch, 0.9 * inch],
                repeatRows=1,
            )
            tx_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), light_bg),
                    ("GRID", (0, 0), (-1, -1), 0.35, border_col),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ])
            )
            elements.append(tx_tbl)
        else:
            elements.append(
                _p(
                    "Aucune écriture enregistrée dans le périmètre sélectionné."
                    if is_fr
                    else "No transactions recorded in the selected scope.",
                    note_style,
                )
            )
        elements.append(Spacer(1, 8))

        # Section 4: Invoices AR / AP
        elements.append(
            _p(
                f"4. {'Registre des factures (Clients AR & Fournisseurs AP)' if is_fr else 'Invoice Register (AR & AP)'} ({len(invs)})",
                section_style,
            )
        )
        if invs:
            inv_rows: list[list[Any]] = [[
                _p("N° Facture" if is_fr else "Invoice #", cell_bold),
                _p("Tiers" if is_fr else "Party", cell_bold),
                _p("Type", cell_bold),
                _p("Échéance" if is_fr else "Due Date", cell_bold),
                _p("Total", cell_bold),
                _p("Solde" if is_fr else "Balance", cell_bold),
                _p("Statut" if is_fr else "Status", cell_bold),
            ]]
            for inv in invs[:200]:
                due_s = inv.due_date.date().isoformat() if inv.due_date else "—"
                inv_curr = inv.currency or currency
                inv_rows.append([
                    _p(inv.invoice_number, cell_bold),
                    _p(inv.party_name, cell_style),
                    _p("AR" if inv.invoice_type == "receivable" else "AP", cell_style),
                    _p(due_s, cell_style),
                    _p(_fmt_num(inv.total_amount, "currency", inv_curr), cell_right),
                    _p(_fmt_num(inv.remaining_amount, "currency", inv_curr), cell_right),
                    _p(inv.status, cell_style),
                ])
            inv_tbl = Table(
                inv_rows,
                colWidths=[1.1 * inch, 2.0 * inch, 0.55 * inch, 0.9 * inch, 1.05 * inch, 1.05 * inch, 0.85 * inch],
                repeatRows=1,
            )
            inv_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), light_bg),
                    ("GRID", (0, 0), (-1, -1), 0.35, border_col),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ])
            )
            elements.append(inv_tbl)
        else:
            elements.append(
                _p(
                    "Aucune facture client (AR) ou fournisseur (AP) dans ce périmètre."
                    if is_fr
                    else "No receivable (AR) or payable (AP) invoices in this scope.",
                    note_style,
                )
            )

        elements.append(Spacer(1, 12))
        disclaimer = (
            "Document préparatoire de gestion comptable généré par AVENQO à partir des données réelles de l'entreprise — prêt pour votre comptable ou import vers Fisqora. Ce dossier ne constitue pas un feuillet fiscal gouvernemental officiel (ex. T4 / RL-1)."
            if is_fr
            else "Management accounting package generated by AVENQO strictly from verified business data — ready for your accountant or Fisqora import. Not an official government tax slip (e.g. T4 / RL-1)."
        )
        elements.append(_p(disclaimer, note_style))

        def draw_footer(canv: Any, _doc: Any) -> None:
            canv.saveState()
            canv.setFont("Helvetica", 7.5)
            canv.setFillColor(colors.HexColor("#64748B"))
            canv.drawString(0.5 * inch, 0.32 * inch, f"AVENQO · {company_name} · {source_name}")
            canv.drawRightString(8.0 * inch, 0.32 * inch, f"Page {canv.getPageNumber()}")
            canv.restoreState()

        doc.build(elements, onFirstPage=draw_footer, onLaterPages=draw_footer)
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
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 48)

        currency = bundle["currency"]
        intel = bundle["intelligence"]
        statements = bundle["statements"]
        txs: list[AccountingTransaction] = bundle["transactions"]
        invs: list[AccountingInvoice] = bundle["invoices"]

        # Sheet 1: Synthèse
        ws_sum = wb.active
        assert ws_sum is not None
        ws_sum.title = "Synthèse" if is_fr else "Summary"
        ws_sum.append(["AVENQO", bundle["company_name"]])
        ws_sum.append(["Source", bundle["source_name"]])
        ws_sum.append(["Devise" if is_fr else "Currency", currency])
        ws_sum.append(["Période" if is_fr else "Period", bundle["period"]])
        ws_sum.append([])
        ws_sum.append([
            "Indicateur" if is_fr else "Metric",
            "Valeur" if is_fr else "Value",
            "Unité" if is_fr else "Unit",
            "Provenance",
        ])
        style_header(ws_sum, 6, 4)
        for card in intel.get("visible_kpis") or []:
            ws_sum.append([
                card.get("label_fr") if is_fr else card.get("label_en"),
                card.get("value"),
                card.get("currency") or card.get("unit"),
                (card.get("provenance_fr") if is_fr else card.get("provenance_en")) or "",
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
                acc.get("account_type"),
                float(acc.get("debit") or 0),
                float(acc.get("credit") or 0),
            ])
        ws_tb.append([
            "TOTAL",
            "Équilibrée" if tb.get("is_balanced") else "À vérifier",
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
            ("Résultat net" if is_fr else "Net Income", inc.get("net_income")),
        ]:
            ws_tb.append([lbl, float(val) if val is not None else None])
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
