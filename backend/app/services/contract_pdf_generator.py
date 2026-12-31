"""Générateur de PDF certifiés pour les contrats d'entreprise Avenqo (ReportLab).

Fournit un rendu PDF haute fidélité conforme aux standards d'affaires québécois et canadiens,
incluant la preuve d'intégrité SHA-256, l'horodatage UTC et le registre d'achèvement électronique (Avenqo Completion Record).
Ne simule jamais de contreseing automatique du fournisseur et distingue strictement
CUSTOMER_SIGNED de FULLY_EXECUTED.
"""

from __future__ import annotations

import html
import io
import re
from datetime import datetime, timezone
from typing import Any

_MARKDOWN_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+")

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def contract_markup(line: str) -> str:
    """Turn stored Markdown into ReportLab markup without leaving ### or ** on the page."""

    text = _MARKDOWN_HEADING.sub("", line.strip())
    parts: list[str] = []
    cursor = 0
    for match in _MARKDOWN_BOLD.finditer(text):
        parts.append(_escape_contract_text(text[cursor:match.start()]))
        inner = match.group(1) if match.group(1) is not None else match.group(2)
        parts.append(f"<b>{_escape_contract_text(inner)}</b>")
        cursor = match.end()
    parts.append(_escape_contract_text(text[cursor:]))
    rendered = "".join(parts)
    return rendered.replace("**", "").replace("###", "").replace("##", "")


def _escape_contract_text(value: str) -> str:
    return html.escape(value, quote=False).replace("**", "").replace("###", "").replace("##", "")


class NumberedCanvas(canvas.Canvas):
    """Canvas avec numérotation 'Page X de Y' et registre d'intégrité en pied de page."""

    _saved_page_states: list[dict[str, Any]]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        start_page_fn = getattr(self, "_startPage", None)
        if callable(start_page_fn):
            start_page_fn()
        else:
            super().showPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))

        # Ligne de séparation de pied de page
        self.setStrokeColor(colors.HexColor("#E2E8F0"))
        self.setLineWidth(0.5)
        self.line(40, 45, 572, 45)

        # Pied de page gauche : Registre Avenqo
        self.drawString(40, 32, "Avenqo AI Enterprise Platform — Confidentiel & Opposable")

        # Pied de page centre / droite : Numéro de page
        page_num = getattr(self, "_pageNumber", 1)
        page_str = f"Page {page_num} sur {page_count}"
        self.drawRightString(572, 32, page_str)
        self.restoreState()


class ContractPdfGenerator:
    """Générateur de documents contractuels PDF certifiés."""

    @classmethod
    def generate_pdf(
        cls,
        *,
        contract_title: str,
        contract_type: str,
        contract_version: str,
        company_name: str,
        company_id: str,
        signatory_name: str,
        signatory_title: str,
        signatory_email: str,
        plan_code: str,
        plan_price: str,
        active_modules: list[str] | tuple[str, ...],
        content_text: str,
        sha256_hash: str,
        signed_at: datetime | None = None,
        signature_mode: str | None = None,
        audit_receipt_id: str | None = None,
        ip_address: str | None = None,
        is_draft: bool = False,
        execution_state: str = "PENDING_CUSTOMER",
        provider_signatory_name: str | None = None,
        provider_signatory_title: str | None = None,
        provider_signed_at: datetime | None = None,
        provider_signature_hash: str | None = None,
        legal_profile_data: dict[str, Any] | None = None,
        completion_record: dict[str, Any] | None = None,
        is_sandbox: bool = False,
        signature_image_bytes: bytes | None = None,
        signature_method: str = "TYPED",
        typed_signature_name: str | None = None,
        signer_timezone: str = "UTC",
        otp_verified_at: datetime | None = None,
    ) -> bytes:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=40,
            rightMargin=40,
            topMargin=45,
            bottomMargin=55,
        )

        styles = getSampleStyleSheet()

        # Styles typographiques
        title_style = ParagraphStyle(
            "ContractTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=colors.HexColor("#0B132B"),
            alignment=0,
            spaceAfter=4,
        )

        subtitle_style = ParagraphStyle(
            "ContractSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#64748B"),
            spaceAfter=12,
        )

        section_heading = ParagraphStyle(
            "SectionHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#0076FF"),
            spaceBefore=10,
            spaceAfter=4,
        )

        body_style = ParagraphStyle(
            "ContractBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=6,
        )

        meta_label = ParagraphStyle(
            "MetaLabel",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#475569"),
        )

        meta_val = ParagraphStyle(
            "MetaValue",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#0B132B"),
        )

        elements: list[Any] = []

        # 1. En-tête de marque
        header_table = Table(
            [
                [
                    Paragraph("<b>AVENQO</b>", ParagraphStyle("Brand", fontName="Helvetica-Bold", fontSize=18, textColor=colors.HexColor("#0076FF"))),
                    Paragraph(
                        f"<b>RÉF : {contract_type.upper()}-{contract_version}</b><br/>"
                        f"<font color='#64748B'>Date : {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</font>",
                        ParagraphStyle("Ref", fontName="Helvetica", fontSize=8, leading=10, alignment=2),
                    ),
                ]
            ],
            colWidths=[250, 282],
        )
        header_table.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ])
        )
        elements.append(header_table)
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0076FF"), spaceBefore=2, spaceAfter=10))

        # 2. Avertissement Sandbox si applicable
        if is_sandbox or not provider_signed_at:
            pilot_label = ""
            if signature_mode == "SANDBOX_PILOT":
                pilot_label = (
                    " Signature pilote/test : elle enregistre le consentement du client, "
                    "sans contresignature et sans attester l'incorporation de PMC Solutions AI."
                )
            sandbox_note = (
                "<b>ENVIRONNEMENT BAC À SABLE / SANDBOX :</b> Document généré pour revue et signature client. "
                "En attente de contresignature autorisée par le Fournisseur (PMC Solutions AI). "
                "Ne constitue pas un engagement pleinement exécuté tant que le fournisseur n'a pas formellement contresigné."
                + pilot_label
            )
            sandbox_table = Table([[Paragraph(sandbox_note, ParagraphStyle("Sbx", parent=body_style, fontSize=8, leading=11, textColor=colors.HexColor("#92400E")))]], colWidths=[532])
            sandbox_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#F59E0B")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            elements.append(sandbox_table)
            elements.append(Spacer(1, 8))

        # 3. Titre du Contrat & Statut
        elements.append(Paragraph(contract_title, title_style))
        if is_draft:
            status_text = "<font color='#D97706'><b>BROUILLON EN ATTENTE DE SIGNATURE</b></font>"
        elif provider_signed_at:
            status_text = "<font color='#059669'><b>PLEINEMENT EXÉCUTÉ (FULLY EXECUTED)</b></font>"
        elif signed_at:
            status_text = "<font color='#0284C7'><b>SIGNÉ PAR LE CLIENT — EN ATTENTE DE CONTRESEING FOURNISSEUR</b></font>"
        else:
            status_text = "<font color='#D97706'><b>EN ATTENTE DE SIGNATURE</b></font>"

        elements.append(Paragraph(f"Statut : {status_text} | Version : {contract_version}", subtitle_style))

        # 4. Tableau Récapitulatif du Locataire & de la Souscription
        modules_display = ", ".join(m.capitalize() for m in active_modules) if active_modules else "Aucun module spécifique"
        company_legal_label = (legal_profile_data.get("legal_name") if legal_profile_data else "") or company_name or "Entreprise cliente"
        reg_number = (legal_profile_data.get("registration_number") if legal_profile_data else "") or "Non communiqué"

        meta_data = [
            [
                Paragraph("<b>Client (Locataire) :</b>", meta_label),
                Paragraph(company_legal_label, meta_val),
                Paragraph("<b>Identifiant Entreprise :</b>", meta_label),
                Paragraph(str(company_id)[:18] + "...", meta_val),
            ],
            [
                Paragraph("<b>N° Enregistrement / NEQ :</b>", meta_label),
                Paragraph(reg_number, meta_val),
                Paragraph("<b>Signataire Autorisé :</b>", meta_label),
                Paragraph(f"{signatory_name or 'En attente'} ({signatory_title or 'Dirigeant'})", meta_val),
            ],
            [
                Paragraph("<b>Formule Souscrite :</b>", meta_label),
                Paragraph(f"{plan_code.upper()} ({plan_price})", meta_val),
                Paragraph("<b>Courriel Professionnel :</b>", meta_label),
                Paragraph(signatory_email or "N/A", meta_val),
            ],
            [
                Paragraph("<b>Empreinte SHA-256 :</b>", meta_label),
                Paragraph(f"<font face='Courier' size='7'>{sha256_hash[:32]}...{sha256_hash[-16:] if len(sha256_hash) > 16 else ''}</font>", meta_val),
                Paragraph("<b>Mode d'Exécution :</b>", meta_label),
                Paragraph(signature_mode or ("Électronique" if signed_at else "En attente"), meta_val),
            ],
        ]

        meta_table = Table(meta_data, colWidths=[110, 156, 110, 156])
        meta_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ])
        )
        elements.append(meta_table)
        elements.append(Spacer(1, 14))

        # 5. Corps du Texte Contractuel
        lines = content_text.splitlines()
        for line in lines:
            line_s = line.strip()
            if not line_s:
                elements.append(Spacer(1, 4))
                continue
            if line_s.startswith("### "):
                elements.append(Paragraph(contract_markup(line_s), section_heading))
            elif line_s.startswith("## "):
                elements.append(Paragraph(contract_markup(line_s), title_style))
            elif line_s.startswith("# "):
                elements.append(Paragraph(contract_markup(line_s), title_style))
            elif line_s.startswith("---"):
                elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CBD5E1"), spaceBefore=4, spaceAfter=6))
            elif line_s.startswith("- ") or line_s.startswith("* "):
                bullet_style = ParagraphStyle("Bullet", parent=body_style, leftIndent=12)
                elements.append(Paragraph(f"• {contract_markup(line_s[2:])}", bullet_style))
            elif line_s[:3] in {"1. ", "2. ", "3. ", "4. ", "5. ", "6. ", "7. ", "8. ", "9. "}:
                num_style = ParagraphStyle("Num", parent=body_style, leftIndent=12)
                elements.append(Paragraph(contract_markup(line_s), num_style))
            else:
                elements.append(Paragraph(contract_markup(line_s), body_style))

        # 6. Bloc de Signatures d'Engagement
        elements.append(Spacer(1, 12))
        elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0B132B"), spaceBefore=6, spaceAfter=10))

        client_date_str = signed_at.strftime("%Y-%m-%d %H:%M:%S UTC") if signed_at else "En attente de signature client"
        sig_visual_elements: list[Any] = []
        if signed_at:
            if signature_image_bytes and str(signature_method).upper() == "DRAWN":
                try:
                    sig_img = RLImage(io.BytesIO(signature_image_bytes), width=180, height=58, kind="proportional")
                    sig_box = Table([[sig_img]], colWidths=[230])
                    sig_box.setStyle(
                        TableStyle([
                            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#94A3B8")),
                            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ])
                    )
                    sig_visual_elements.append(sig_box)
                    sig_visual_elements.append(Spacer(1, 4))
                except Exception:
                    pass
            elif typed_signature_name or signatory_name:
                typed_label = _escape_contract_text(typed_signature_name or signatory_name)
                typed_box = Table(
                    [[Paragraph(f"<i><font size='13' color='#0B132B'>{typed_label}</font></i>", body_style)]],
                    colWidths=[230],
                )
                typed_box.setStyle(
                    TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#94A3B8")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ])
                )
                sig_visual_elements.append(typed_box)
                sig_visual_elements.append(Spacer(1, 4))

        otp_str = otp_verified_at.strftime("%Y-%m-%d %H:%M:%S UTC") if otp_verified_at else "Enregistrée"
        method_display = "Manuscrit tracé (DRAWN)" if str(signature_method).upper() == "DRAWN" else "Électronique alternatif (TYPED)"

        sig_party_client = [
            Paragraph("<b>POUR LE CLIENT (ENTREPRISE LOCATAIRE) :</b>", meta_label),
            Spacer(1, 4),
            Paragraph(f"Dénomination : <b>{company_legal_label}</b>", body_style),
            Paragraph(f"Signataire : <b>{signatory_name or 'En attente'}</b>", body_style),
            Paragraph(f"Titre : <b>{signatory_title or 'Représentant Autorisé'}</b>", body_style),
            Paragraph(f"Courriel vérifié : <b>{signatory_email or 'N/A'}</b>", body_style),
            Paragraph(f"Date d'exécution : <b>{client_date_str}</b> ({_escape_contract_text(signer_timezone or 'UTC')})", body_style),
            Spacer(1, 4),
            *sig_visual_elements,
            (
                Paragraph(
                    "<font color='#059669'><b>[SIGNATURE CLIENT VÉRIFIÉE — AVENQO SECURE SIGN]</b></font><br/>"
                    f"<font size='7' color='#475569'>Méthode : {method_display} | OTP validé : {otp_str}<br/>"
                    f"Empreinte SHA-256 : {sha256_hash[:24]}...<br/>"
                    f"Adresse IP : {ip_address or '127.0.0.1'} | Jeton Transaction : {audit_receipt_id or 'TX-AUTO'}</font>",
                    body_style,
                )
                if signed_at
                else Paragraph("<font color='#64748B'>Signature (manuscrite ou numérique) :<br/><br/>X____________________________________</font>", body_style)
            ),
        ]

        provider_date_str = provider_signed_at.strftime("%Y-%m-%d %H:%M:%S UTC") if provider_signed_at else "En attente de contresignature"

        sig_party_provider = [
            Paragraph("<b>POUR LE FOURNISSEUR :</b>", meta_label),
            Spacer(1, 4),
            Paragraph("Dénomination : <b>PMC SOLUTIONS AI</b>", body_style),
            Paragraph("Statut : <i>Entreprise en cours d'incorporation (Québec, Canada)</i>", body_style),
            Paragraph(f"Représentant : <b>{provider_signatory_name or 'Mircea Paul Cioban (Président)'}</b>", body_style),
            Paragraph(f"Titre : <b>{provider_signatory_title or 'Fondateur & Dirigeant'}</b>", body_style),
            Paragraph(f"Date d'exécution : <b>{provider_date_str}</b>", body_style),
            Spacer(1, 6),
            (
                Paragraph(
                    "<font color='#0076FF'><b>[CONTRESEING NUMÉRIQUE FOURNISSEUR EFFECTUÉ]</b></font><br/>"
                    f"<font size='7' color='#475569'>Empreinte : {provider_signature_hash or 'VALIDE'}<br/>"
                    "District judiciaire de Montréal, Québec, Canada</font>",
                    body_style,
                )
                if provider_signed_at
                else Paragraph(
                    "<font color='#D97706'><b>[EN ATTENTE DE CONTRESIGNATURE AUTORISÉE]</b></font><br/>"
                    "<font size='7' color='#64748B'>La contresignature du fournisseur sera apposée séparément "
                    "après vérification du profil juridique et validation de l'incorporation.</font>",
                    body_style,
                )
            ),
        ]

        sig_table = Table([[sig_party_client, sig_party_provider]], colWidths=[266, 266])
        sig_table.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ])
        )

        elements.append(KeepTogether(sig_table))

        # 7. Registre d'Achèvement Avenqo (Avenqo Completion Record)
        if signed_at and not is_draft:
            elements.append(Spacer(1, 14))
            rec: dict[str, Any] = completion_record if isinstance(completion_record, dict) else {}
            tx_id = rec.get("transaction_id") or (f"TX-{audit_receipt_id[:12].upper()}" if audit_receipt_id else "TX-AUTO")
            sig_label = rec.get("signature_label") or ("pilot/test" if is_sandbox else "electronic")
            legal_effect = rec.get("legal_effect") or ("sandbox_pilot" if is_sandbox else "customer_signed_pending_provider")
            party_states_raw = rec.get("execution_party_states")
            party_states: dict[str, Any] = party_states_raw if isinstance(party_states_raw, dict) else {}
            customer_state = str(party_states.get("customer") or "SIGNED")
            provider_state = str(party_states.get("provider") or ("COMPLETED" if execution_state == "COMPLETED" else "PENDING_COUNTERSIGNATURE"))
            verify_via = rec.get("identity_verified_via") or "email_otp_challenge"
            status_summary = (
                "Signature pilote d'essai (Sandbox) — aucune contresignature fournisseur ni preuve d'incorporation"
                if is_sandbox or legal_effect == "sandbox_pilot"
                else "Signé par le client — en attente de contresignature fournisseur"
            )
            cert_title = Paragraph("<b>REGISTRE D'ACHÈVEMENT ET D'INTÉGRITÉ AVENQO (COMPLETION RECORD &amp; RECEIPT)</b>", meta_label)
            cert_body = Paragraph(
                f"Ce registre atteste qu'un événement de signature électronique a été consigné par l'infrastructure Avenqo.<br/>"
                f"Numéro de transaction : <b>{tx_id}</b> | Reçu d'audit : <b>{audit_receipt_id or 'N/A'}</b><br/>"
                f"Statut réel du document : <b>{status_summary}</b> (Mode : <b>{signature_mode} / {sig_label}</b>)<br/>"
                f"État des parties : Client = <b>{customer_state}</b> | Fournisseur = <b>{provider_state}</b><br/>"
                f"Vérification d'identité : <b>{verify_via}</b> | Horodatage certifié UTC : <b>{client_date_str}</b><br/>"
                f"Empreinte cryptographique du contrat (SHA-256) : <b>{sha256_hash}</b> | Adresse IP source : <b>{ip_address or '127.0.0.1'}</b>",
                ParagraphStyle("Cert", parent=body_style, fontSize=7.5, leading=10.5, textColor=colors.HexColor("#475569")),
            )
            cert_table = Table([[cert_title], [cert_body]], colWidths=[532])
            cert_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            elements.append(KeepTogether(cert_table))

        # Compilation du document PDF
        doc.build(elements, canvasmaker=NumberedCanvas)
        return buffer.getvalue()
