"""7-format Tax Preparation Export Service (PDF, Summary PDF, XLSX, CSV, JSON, XML, ZIP).

All exports are explicitly labeled as preparatory accountant-review drafts
(`DOCUMENT PRÉPARATOIRE — VALIDATION CPA REQUISE — NON TRANSMIS À L'ARC / REVENU QUÉBEC`)
and mask sensitive identifiers (`SIN`/`NAS`/`TIN`) by default.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
from typing import Any
from uuid import UUID
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import zipfile

import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.tax_intelligence import TaxAuditEvent, TaxPreparation
from backend.app.models.user import User
from backend.app.services.tax_intelligence_engine import (
    TaxIntelligenceEngine,
    _mask_dict_recursive,
)
from backend.app.services.tax_packs import get_international_form_meta
from backend.app.services.tax_document_presentation import presentation_rows
from backend.app.services.tax_rules_canada import FEDERAL_FORMS_META, QUEBEC_FORMS_META
from shared.ai_engine.contracts import TenantContext


def _draft_banner(locale: str, authority: str | None = None) -> str:
    auth_txt = (authority or "CRA / Revenu Québec").strip()
    if (locale or "fr").lower().startswith("en"):
        return f"PREPARATORY TAX DRAFT — CPA / ACCOUNTANT VALIDATION REQUIRED — NOT TRANSMITTED TO {auth_txt.upper()}"
    return f"DOCUMENT FISCAL PRÉPARATOIRE — VALIDATION CPA REQUISE — NON TRANSMIS À {auth_txt.upper()}"


def _flatten_rows(detail: dict[str, Any]) -> list[tuple[str, str]]:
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
            rows.append((path, "—" if value is None else str(value)))
    visit("", detail.get("summary") or {})
    return rows


class TaxExportService:
    """Génère les 7 formats fiscaux préparatoires et consigne l'audit d'export."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _log_export(
        self,
        company_id: UUID,
        actor_user: User | None,
        fmt: str,
        *,
        preparation: TaxPreparation | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self._db.add(
            TaxAuditEvent(
                company_id=company_id,
                preparation_id=preparation.id if preparation else None,
                actor_user_id=getattr(actor_user, "id", None),
                event_type="export",
                rule_version=preparation.rule_version if preparation else "",
                safe_metadata={
                    "format": fmt,
                    "form_code": preparation.form_code if preparation else "PACK_ZIP",
                    "fiscal_year": preparation.fiscal_year if preparation else (extra or {}).get("fiscal_year"),
                    **(extra or {}),
                },
            )
        )
        self._db.commit()

    def export_preparation(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        preparation_id: UUID,
        *,
        fmt: str = "pdf",
        locale: str = "fr",
    ) -> tuple[bytes, str, str]:
        prep = self._db.scalar(
            select(TaxPreparation).where(
                TaxPreparation.company_id == tenant.company_id,
                TaxPreparation.id == preparation_id,
            )
        )
        if prep is None:
            raise KeyError("Tax preparation not found")

        meta = (
            FEDERAL_FORMS_META.get(prep.form_code)
            or QUEBEC_FORMS_META.get(prep.form_code)
            or get_international_form_meta(prep.country_code, prep.form_code)
            or {}
        )
        masked_summary = _mask_dict_recursive(prep.summary_json or {})
        detail = {
            "id": str(prep.id),
            "form_code": prep.form_code,
            "title": meta.get("title_en" if locale.startswith("en") else "title_fr") or prep.form_code,
            "authority": prep.authority,
            "fiscal_year": prep.fiscal_year,
            "country_code": prep.country_code,
            "subdivision_code": prep.subdivision_code,
            "version": prep.version,
            "status": prep.status,
            "rule_version": prep.rule_version,
            "currency_code": prep.currency_code,
            "preparatory_banner": _draft_banner(locale, prep.authority),
            "summary": masked_summary,
            "missing_fields": prep.missing_fields_json or [],
            "anomalies": prep.anomalies_json or [],
            "reconciliation": prep.reconciliation_json or {},
            "justifications": prep.justifications_json or [],
        }

        norm_fmt = fmt.strip().lower()
        safe_code = prep.form_code.lower().replace("/", "_")
        base_name = f"avenqo-tax-{safe_code}-{prep.fiscal_year}-v{prep.version}"

        if norm_fmt in {"pdf", "summary_pdf"}:
            data = self._build_pdf(detail, compact=(norm_fmt == "summary_pdf"), locale=locale)
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            suffix = "-summary" if norm_fmt == "summary_pdf" else ""
            return data, "application/pdf", f"{base_name}{suffix}.pdf"

        if norm_fmt == "xlsx":
            data = self._build_xlsx(detail)
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            return data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{base_name}.xlsx"

        if norm_fmt in {"docx", "txt", "html"}:
            data = self._build_docx(detail, locale=locale) if norm_fmt == "docx" else self._build_word_preview(detail, locale=locale) if norm_fmt == "html" else self._build_txt(detail, locale=locale)
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if norm_fmt == "docx" else "text/html; charset=utf-8" if norm_fmt == "html" else "text/plain; charset=utf-8"
            return data, media, f"{base_name}.{norm_fmt}"

        if norm_fmt == "csv":
            data = self._build_csv(detail)
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            return data, "text/csv; charset=utf-8", f"{base_name}.csv"

        if norm_fmt == "json":
            data = json.dumps(detail, indent=2, ensure_ascii=False, default=str).encode("utf-8")
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            return data, "application/json; charset=utf-8", f"{base_name}.json"

        if norm_fmt == "xml":
            data = self._build_xml(detail)
            self._log_export(tenant.company_id, actor_user, norm_fmt, preparation=prep)
            return data, "application/xml; charset=utf-8", f"{base_name}.xml"

        raise ValueError(f"Unsupported export format: {fmt}")

    def export_accountant_pack_zip(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        *,
        fiscal_year: int = 2026,
        country_code: str | None = None,
        subdivision_code: str | None = None,
        locale: str = "fr",
    ) -> tuple[bytes, str, str]:
        engine = TaxIntelligenceEngine(self._db)
        gen = engine.generate_preparations(
            tenant,
            actor_user,
            fiscal_year=fiscal_year,
            country_code=country_code,
            subdivision_code=subdivision_code,
        )
        overview = engine.get_overview(
            tenant,
            actor_user,
            fiscal_year=fiscal_year,
            country_code=country_code,
            subdivision_code=subdivision_code,
        )

        buf = BytesIO()
        included_files: list[str] = []
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            manifest = {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "company_name": overview["company_name"],
                "legal_name": overview["legal_name"],
                "fiscal_year": fiscal_year,
                "jurisdiction": overview["jurisdiction"],
                "preparatory_banner": _draft_banner(locale, (overview.get("jurisdiction") or {}).get("tax_authority")),
                "kpis": overview["kpis"],
                "non_applicable_forms": [
                    {
                        "form_code": f["form_code"],
                        "reason_fr": (f.get("summary") or {}).get("reason_fr", ""),
                        "reason_en": (f.get("summary") or {}).get("reason_en", ""),
                    }
                    for f in overview["all_forms"]
                    if not f["applicable"]
                ],
            }
            zf.writestr("MANIFEST-PREPARATORY-DRAFT.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str))
            included_files.append("MANIFEST-PREPARATORY-DRAFT.json")

            for p in gen.get("preparations") or []:
                pid = UUID(str(p["id"]))
                prep_obj = self._db.get(TaxPreparation, pid)
                if prep_obj is None:
                    continue
                for fmt in ("pdf", "summary_pdf", "csv", "json", "xml", "xlsx"):
                    content, _mime, fname = self.export_preparation(
                        tenant, actor_user, pid, fmt=fmt, locale=locale
                    )
                    folder = f"{prep_obj.authority}/{prep_obj.form_code}"
                    arc_path = f"{folder}/{fname}"
                    zf.writestr(arc_path, content)
                    included_files.append(arc_path)

        self._log_export(
            tenant.company_id,
            actor_user,
            "zip",
            extra={"fiscal_year": fiscal_year, "file_count": len(included_files)},
        )
        filename = f"avenqo-pack-fiscal-{fiscal_year}-{(overview['jurisdiction']['country_code'] or 'CA').lower()}.zip"
        return buf.getvalue(), "application/zip", filename

    def _build_pdf(self, detail: dict[str, Any], *, compact: bool, locale: str) -> bytes:
        is_en = (locale or "fr").lower().startswith("en")
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            leftMargin=0.5 * inch,
            rightMargin=0.5 * inch,
            topMargin=0.45 * inch,
            bottomMargin=0.5 * inch,
            title=f"AVENQO Tax {detail['form_code']} {detail['fiscal_year']}",
        )
        styles = getSampleStyleSheet()
        h1 = ParagraphStyle("TaxH1", parent=styles["Heading1"], fontSize=14, textColor=colors.HexColor("#0F172A"), spaceAfter=4)
        banner_style = ParagraphStyle("Banner", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#92400E"), backColor=colors.HexColor("#FEF3C7"), borderPadding=6, spaceAfter=8)
        sub_style = ParagraphStyle("TaxSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#334155"), spaceAfter=6)

        story: list[Any] = [
            Paragraph(escape(str(detail["preparatory_banner"])), banner_style),
            Paragraph(escape(f"{detail['title']} ({detail['fiscal_year']})"), h1),
            Paragraph(
                escape(
                    f"{'Authority' if is_en else 'Autorité'}: {detail['authority']} | "
                    f"{'Rule' if is_en else 'Règle'}: {detail['rule_version']} | "
                    f"v{detail['version']} | {'Status' if is_en else 'Statut'}: {detail['status']}"
                ),
                sub_style,
            ),
            Spacer(1, 6),
        ]

        rows = presentation_rows(detail, locale)
        if compact:
            rows = [r for r in rows if "[" not in r[0]][:20]
        table_data = [["Champ / Case / Box" if not is_en else "Field / Box", "Valeur / Value"]] + [
            [Paragraph(escape(str(k)), sub_style), Paragraph(escape(str(v)), sub_style)] for k, v in rows
        ]
        if len(table_data) == 1:
            table_data.append(["Info", "Aucune ligne détaillée" if not is_en else "No detailed lines"])
        tbl = Table(table_data, colWidths=[2.7 * inch, 4.7 * inch], repeatRows=1, splitInRow=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(tbl)

        if not compact:
            if detail.get("missing_fields"):
                story.append(Spacer(1, 8))
                story.append(Paragraph("Informations manquantes :" if not is_en else "Missing information:", sub_style))
                for m in detail["missing_fields"]:
                    txt = str(m.get("label_en" if is_en else "label_fr") or m.get("field") or "")
                    story.append(Paragraph(f"• {escape(txt)}", sub_style))
            if detail.get("anomalies"):
                story.append(Spacer(1, 6))
                story.append(Paragraph("Alertes & anomalies :" if not is_en else "Alerts & anomalies:", sub_style))
                for a in detail["anomalies"]:
                    txt = str(a.get("message_en" if is_en else "message_fr") or "")
                    story.append(Paragraph(f"• {escape(txt)}", sub_style))

        if not compact:
            for section in ("reconciliation", "justifications"):
                for key, value in presentation_rows({"summary": {section: detail.get(section) or []}}, locale):
                    story.append(Paragraph(escape(f"{key}: {value}"), sub_style))
        def footer(canvas: Any, document: Any) -> None:
            canvas.saveState()
            canvas.setFont("Helvetica", 8)
            canvas.drawRightString(7.9 * inch, 0.25 * inch, f"AVENQO | v{detail['version']} | Page {document.page}")
            canvas.restoreState()
        doc.build(story, onFirstPage=footer, onLaterPages=footer)
        return buf.getvalue()

    def _document_rows(self, detail: dict[str, Any], locale: str = "fr") -> list[tuple[str, str]]:
        rows = presentation_rows(detail, locale)
        for section in ("missing_fields", "anomalies", "reconciliation", "justifications"):
            rows.extend(presentation_rows({"summary": {section: detail.get(section) or []}}, locale))
        return rows

    def _build_txt(self, detail: dict[str, Any], *, locale: str = "fr") -> bytes:
        lines = [str(detail["preparatory_banner"]), str(detail["title"]),
                 f"{detail['fiscal_year']} | {detail['currency_code']} | v{detail['version']} | {detail['rule_version']}"]
        lines.extend(f"{key}: {value}" for key, value in self._document_rows(detail, locale))
        return "\n".join(lines).encode("utf-8")

    def _build_docx(self, detail: dict[str, Any], *, locale: str = "fr") -> bytes:
        from docx import Document
        document = Document()
        document.add_paragraph(str(detail["preparatory_banner"]), style="Subtitle")
        document.add_heading(str(detail["title"]), 0)
        document.add_paragraph(f"{detail['fiscal_year']} | {detail['currency_code']} | v{detail['version']} | {detail['rule_version']}")
        table = document.add_table(rows=1, cols=2)
        table.style = "Light Shading Accent 1"
        table.rows[0].cells[0].text = "Champ / Field"
        table.rows[0].cells[1].text = "Valeur / Value"
        for key, value in self._document_rows(detail, locale):
            cells = table.add_row().cells
            cells[0].text, cells[1].text = key, value
        document.sections[0].footer.paragraphs[0].text = f"AVENQO — {detail['form_code']} — v{detail['version']}"
        output = BytesIO()
        document.save(output)
        return output.getvalue()

    def _build_word_preview(self, detail: dict[str, Any], *, locale: str = "fr") -> bytes:
        # An escaped, script-free preview of the same complete content as DOCX.
        # Word pagination depends on the reader's fonts and printer settings.
        rows = "".join(f"<tr><th>{escape(key)}</th><td>{escape(value)}</td></tr>" for key, value in self._document_rows(detail, locale))
        html = ("<!doctype html><html><head><meta charset='utf-8'><style>"
                "body{font:14px Arial;color:#172033;background:white;margin:2em}table{border-collapse:collapse;width:100%}"
                "th,td{border:1px solid #ccd3df;text-align:left;padding:8px;overflow-wrap:anywhere}"
                "thead{display:table-header-group}tr{break-inside:avoid}header{background:#fff1ca;padding:12px}"
                "@page{size:letter;margin:15mm}</style></head><body>"
                f"<header>{escape(str(detail['preparatory_banner']))}</header>"
                f"<h1>{escape(str(detail['title']))}</h1>"
                f"<p>{detail['fiscal_year']} | {escape(str(detail['currency_code']))} | v{detail['version']}</p>"
                f"<table><thead><tr><th>Champ / Field</th><th>Valeur / Value</th></tr></thead><tbody>{rows}</tbody></table></body></html>")
        return html.encode("utf-8")

    def _build_xlsx(self, detail: dict[str, Any]) -> bytes:
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = str(detail["form_code"])[:31]
        ws.append([detail["preparatory_banner"]])
        ws.append(["Form", detail["form_code"], "Year", detail["fiscal_year"], "Rule", detail["rule_version"], "Status", detail["status"]])
        ws.append([])
        ws.append(["Field", "Value"])
        for k, v in _flatten_rows(detail):
            ws.append([k, v])
        out = BytesIO()
        wb.save(out)
        return out.getvalue()

    def _build_csv(self, detail: dict[str, Any]) -> bytes:
        sio = StringIO()
        writer = csv.writer(sio)
        writer.writerow(["# PREPARATORY DRAFT - NOT TRANSMITTED TO TAX AUTHORITY", detail["form_code"], detail["fiscal_year"], detail["rule_version"]])
        writer.writerow(["field", "value"])
        for k, v in _flatten_rows(detail):
            writer.writerow([k, v])
        return sio.getvalue().encode("utf-8-sig")

    def _build_xml(self, detail: dict[str, Any]) -> bytes:
        root = ET.Element(
            "AvenqoTaxPreparationDraft",
            attrib={
                "preparatory_draft": "true",
                "transmitted": "false",
                "form_code": str(detail["form_code"]),
                "authority": str(detail["authority"]),
                "fiscal_year": str(detail["fiscal_year"]),
                "country_code": str(detail["country_code"]),
                "subdivision_code": str(detail.get("subdivision_code") or ""),
                "rule_version": str(detail["rule_version"]),
                "status": str(detail["status"]),
                "version": str(detail["version"]),
            },
        )
        ET.SubElement(root, "Disclaimer").text = detail["preparatory_banner"]
        summary_el = ET.SubElement(root, "Summary")
        for k, v in _flatten_rows(detail):
            item = ET.SubElement(summary_el, "Entry", attrib={"key": str(k)})
            item.text = str(v)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)
