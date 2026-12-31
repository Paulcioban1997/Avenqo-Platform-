"""Universal AVENQO branded transactional email templates.

Table-based, inline-CSS responsive HTML + matching plain-text multipart bodies
engineered for broad compatibility across Gmail, Google Workspace, Outlook /
Microsoft 365, Yahoo Mail, iCloud Mail and custom corporate mail servers.
Never embeds hardcoded test addresses; every email is personalized from tenant
and recipient metadata in the recipient's language (FR/EN with clean fallback).
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

OFFICIAL_SENDER_EMAIL = "info@avenqo.ca"
OFFICIAL_WEBSITE_URL = "https://avenqo.ca"
LEGAL_ENTITY = "PMC Solutions AI Inc., Canada"
PRODUCTION_LOGO_URL = "https://avenqo.ca/brand/avenqo-logo.png"


def _lang(locale: str | None) -> str:
    value = (locale or "fr").strip().lower()
    return "en" if value.startswith("en") else "fr"


def resolve_logo_url(origin: str | None = None, *, environment: str | None = None) -> str:
    env = (environment or "").strip().lower()
    clean_origin = (origin or "").strip().rstrip("/")
    if env in {"production", "prod"} or not clean_origin:
        return PRODUCTION_LOGO_URL
    if clean_origin.startswith("https://"):
        return f"{clean_origin}/brand/avenqo-logo.png"
    return PRODUCTION_LOGO_URL


def render_avenqo_email(
    *,
    subject: str,
    eyebrow: str,
    heading: str,
    paragraphs: Sequence[str],
    locale: str = "fr",
    origin: str | None = None,
    environment: str | None = None,
    badge_text: str | None = None,
    code_value: str | None = None,
    code_label: str | None = None,
    code_note: str | None = None,
    details: Sequence[tuple[str, str]] | None = None,
    callout_title: str | None = None,
    callout_body: str | None = None,
    callout_tone: str = "info",
    cta_label: str | None = None,
    cta_url: str | None = None,
    secondary_note: str | None = None,
    footer_note: str | None = None,
) -> tuple[str, str, str]:
    """Render a consistent AVENQO branded multipart email (subject, text, html)."""
    is_en = _lang(locale) == "en"
    logo_url = resolve_logo_url(origin, environment=environment)

    # Plain-text version (essential for spam filters, accessibility & text clients)
    text_parts: list[str] = [heading, ""]
    if badge_text:
        text_parts.extend([f"[{badge_text}]", ""])
    for para in paragraphs:
        text_parts.extend([para, ""])
    if callout_title or callout_body:
        if callout_title:
            text_parts.append(callout_title)
        if callout_body:
            text_parts.append(callout_body)
        text_parts.append("")
    if code_value:
        if code_label:
            text_parts.append(code_label)
        text_parts.append(code_value)
        if code_note:
            text_parts.append(code_note)
        text_parts.append("")
    if details:
        for k, v in details:
            text_parts.append(f"- {k}: {v}")
        text_parts.append("")
    if cta_label and cta_url:
        text_parts.extend([f"{cta_label}: {cta_url}", ""])
    if secondary_note:
        text_parts.extend([secondary_note, ""])
    contact_line = (
        f"Need help? Contact us at {OFFICIAL_SENDER_EMAIL} — {OFFICIAL_WEBSITE_URL}"
        if is_en
        else f"Une question ? Contactez-nous à {OFFICIAL_SENDER_EMAIL} — {OFFICIAL_WEBSITE_URL}"
    )
    text_parts.extend(["--", contact_line, LEGAL_ENTITY])
    if footer_note:
        text_parts.append(footer_note)
    text_body = "\n".join(text_parts).strip() + "\n"

    # Tone palette for optional callout box
    tone_styles = {
        "success": ("#ecfdf5", "#10b981", "#065f46"),
        "warning": ("#fffbeb", "#f59e0b", "#92400e"),
        "info": ("#eff6ff", "#0ea5e9", "#0c4a6e"),
    }
    cb_bg, cb_border, cb_title = tone_styles.get(callout_tone, tone_styles["info"])

    # HTML blocks (table-based + inline CSS for Outlook/Gmail/iCloud/Yahoo)
    badge_html = ""
    if badge_text:
        badge_html = (
            f"<div style='display:inline-block;margin:0 0 12px;padding:4px 10px;"
            f"border-radius:999px;background:#e0f2fe;color:#0369a1;font-size:11px;"
            f"font-weight:700;letter-spacing:0.04em;text-transform:uppercase;'>"
            f"{escape(badge_text)}</div>"
        )

    para_html = "".join(
        f"<p style='margin:0 0 14px;font-size:15px;line-height:1.6;color:#1e293b;'>"
        f"{escape(p)}</p>"
        for p in paragraphs
    )

    callout_html = ""
    if callout_title or callout_body:
        callout_html = (
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            f"style='margin:18px 0;background:{cb_bg};border-left:4px solid {cb_border};border-radius:8px;'>"
            f"<tr><td style='padding:14px 18px;'>"
            + (
                f"<div style='font-size:14px;font-weight:700;color:{cb_title};margin:0 0 4px;'>"
                f"{escape(callout_title)}</div>"
                if callout_title
                else ""
            )
            + (
                f"<div style='font-size:13px;line-height:1.5;color:#334155;'>"
                f"{escape(callout_body)}</div>"
                if callout_body
                else ""
            )
            + "</td></tr></table>"
        )

    code_html = ""
    if code_value:
        code_html = (
            "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            "style='margin:20px 0;background:#0b152b;border-radius:12px;border:1px solid #1e3a5f;'>"
            "<tr><td align='center' style='padding:22px 16px;'>"
            + (
                f"<div style='font-size:12px;color:#93c5fd;font-weight:600;letter-spacing:0.05em;"
                f"text-transform:uppercase;margin:0 0 8px;'>{escape(code_label)}</div>"
                if code_label
                else ""
            )
            + f"<div style='font-family:Menlo,Consolas,Courier New,monospace;font-size:30px;"
            f"font-weight:800;letter-spacing:0.22em;color:#38bdf8;'>{escape(code_value)}</div>"
            + (
                f"<div style='font-size:12px;color:#cbd5e1;margin:10px 0 0;line-height:1.4;'>"
                f"{escape(code_note)}</div>"
                if code_note
                else ""
            )
            + "</td></tr></table>"
        )

    details_html = ""
    if details:
        rows = []
        for idx, (k, v) in enumerate(details):
            border = "border-bottom:1px solid #e2e8f0;" if idx < len(details) - 1 else ""
            rows.append(
                f"<tr>"
                f"<td style='padding:10px 14px;font-size:13px;color:#64748b;{border}vertical-align:top;'>{escape(k)}</td>"
                f"<td align='right' style='padding:10px 14px;font-size:13px;font-weight:600;color:#0f172a;{border}word-break:break-word;vertical-align:top;'>{escape(v)}</td>"
                f"</tr>"
            )
        details_html = (
            "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            "style='margin:18px 0;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;'>"
            + "".join(rows)
            + "</table>"
        )

    cta_html = ""
    if cta_label and cta_url:
        safe_url = escape(cta_url, quote=True)
        cta_html = (
            "<table role='presentation' cellpadding='0' cellspacing='0' style='margin:24px auto;'>"
            "<tr><td align='center' bgcolor='#0284c7' style='border-radius:10px;background:#0284c7;'>"
            f"<a href='{safe_url}' target='_blank' "
            "style='display:inline-block;padding:13px 28px;font-size:14px;font-weight:700;"
            "color:#ffffff;text-decoration:none;border-radius:10px;'>"
            f"{escape(cta_label)}</a></td></tr></table>"
            f"<p style='margin:0 0 14px;font-size:12px;line-height:1.5;color:#64748b;word-break:break-all;'>"
            f"{'Button not working? Copy this link:' if is_en else 'Le bouton ne fonctionne pas ? Copiez ce lien :'} "
            f"<a href='{safe_url}' style='color:#0284c7;text-decoration:underline;'>{escape(cta_url)}</a></p>"
        )

    secondary_html = (
        f"<p style='margin:14px 0 0;font-size:13px;line-height:1.5;color:#475569;'>{escape(secondary_note)}</p>"
        if secondary_note
        else ""
    )
    footer_extra = (
        f"<div style='margin:6px 0 0;color:#64748b;font-size:11px;'>{escape(footer_note)}</div>"
        if footer_note
        else ""
    )
    footer_help = (
        "Questions or support:"
        if is_en
        else "Questions ou assistance :"
    )

    lang_attr = escape((locale or "fr").strip().lower()[:2] or "fr")
    html_body = (
        "<!DOCTYPE html>"
        f"<html lang='{lang_attr}'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1.0'/>"
        f"<title>{escape(subject)}</title></head>"
        "<body style='margin:0;padding:0;background:#eef2f7;font-family:Inter,-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Arial,sans-serif;'>"
        "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background:#eef2f7;padding:24px 12px;'>"
        "<tr><td align='center'>"
        "<table role='presentation' width='600' cellpadding='0' cellspacing='0' "
        "style='max-width:600px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #cbd5e1;'>"
        # Header
        "<tr><td style='background:#070d1a;padding:22px 28px;border-bottom:3px solid #0ea5e9;'>"
        "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>"
        "<td align='left' valign='middle'>"
        f"<img src='{escape(logo_url, quote=True)}' alt='AVENQO' height='34' "
        "style='display:block;height:34px;width:auto;border:0;color:#38bdf8;font-size:20px;font-weight:800;'/>"
        "</td>"
        f"<td align='right' valign='middle' style='font-size:11px;font-weight:700;letter-spacing:0.06em;"
        f"text-transform:uppercase;color:#38bdf8;'>{escape(eyebrow)}</td>"
        "</tr></table></td></tr>"
        # Body
        "<tr><td style='padding:28px 28px 24px;'>"
        f"{badge_html}"
        f"<h1 style='margin:0 0 16px;font-size:22px;line-height:1.3;font-weight:800;color:#0f172a;'>{escape(heading)}</h1>"
        f"{para_html}{callout_html}{code_html}{details_html}{cta_html}{secondary_html}"
        "</td></tr>"
        # Footer
        "<tr><td style='background:#f8fafc;border-top:1px solid #e2e8f0;padding:18px 28px;font-size:12px;color:#475569;line-height:1.5;'>"
        f"<div>{footer_help} <a href='mailto:{OFFICIAL_SENDER_EMAIL}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{OFFICIAL_SENDER_EMAIL}</a>"
        f" · <a href='{OFFICIAL_WEBSITE_URL}' style='color:#0284c7;text-decoration:none;font-weight:600;'>avenqo.ca</a></div>"
        f"<div style='margin:4px 0 0;color:#64748b;font-size:11px;'>{escape(LEGAL_ENTITY)}</div>"
        f"{footer_extra}"
        "</td></tr>"
        "</table></td></tr></table></body></html>"
    )
    return subject, text_body, html_body


def build_email_verification_email(
    *,
    locale: str = "fr",
    link: str,
    first_name: str = "",
    company_name: str = "",
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    greeting = f"Hello {first_name}," if (is_en and first_name) else ("Hello," if is_en else (f"Bonjour {first_name}," if first_name else "Bonjour,"))
    company_line = f" for {company_name}" if (is_en and company_name) else (f" pour {company_name}" if company_name else "")
    return render_avenqo_email(
        subject=(f"{env_prefix}Verify your AVENQO email address" if is_en else f"{env_prefix}Vérifiez votre adresse email Avenqo"),
        eyebrow=("Email verification" if is_en else "Vérification courriel"),
        heading=greeting,
        paragraphs=(
            (
                f"Welcome to AVENQO. Please confirm your email address{company_line} to activate your workspace and enable secure contract signing."
                if is_en
                else f"Bienvenue sur AVENQO. Veuillez confirmer votre adresse courriel{company_line} pour activer votre espace et la signature électronique de vos contrats."
            ),
        ),
        callout_title=("Security notice" if is_en else "Information de sécurité"),
        callout_body=(
            "This link expires in 24 hours and can only be used once. If you did not create an AVENQO account, ignore this email."
            if is_en
            else "Ce lien expire dans 24 heures et ne peut être utilisé qu'une seule fois. Si vous n'êtes pas à l'origine de cette inscription, ignorez ce courriel."
        ),
        cta_label=("Verify my email address" if is_en else "Vérifier mon adresse courriel"),
        cta_url=link,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_password_reset_email(
    *,
    locale: str = "fr",
    link: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    return render_avenqo_email(
        subject=(f"{env_prefix}Reset your AVENQO password" if is_en else f"{env_prefix}Réinitialisez votre mot de passe AVENQO"),
        eyebrow=("Account security" if is_en else "Sécurité du compte"),
        heading=("Reset your password" if is_en else "Réinitialisation du mot de passe"),
        paragraphs=(
            (
                "We received a request to reset your AVENQO password. Click the button below to choose a new password."
                if is_en
                else "Nous avons reçu une demande de réinitialisation de votre mot de passe AVENQO. Cliquez sur le bouton ci-dessous pour en choisir un nouveau."
            ),
        ),
        callout_title=("Expires in 1 hour" if is_en else "Expire dans 1 heure"),
        callout_body=(
            "If you did not request this reset, no change has been made to your account."
            if is_en
            else "Si vous n'avez pas demandé cette réinitialisation, aucune modification n'a été apportée à votre compte."
        ),
        callout_tone="warning",
        cta_label=("Choose a new password" if is_en else "Choisir un nouveau mot de passe"),
        cta_url=link,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_signature_otp_email(
    *,
    locale: str = "fr",
    code: str,
    contract_label: str = "",
    company_name: str = "",
    ttl_minutes: int = 15,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    label_suffix = f" — {contract_label}" if contract_label else ""
    details: list[tuple[str, str]] = []
    if company_name:
        details.append(("Company" if is_en else "Entreprise", company_name))
    if contract_label:
        details.append(("Agreement" if is_en else "Contrat", contract_label))
    details.append(("Validity" if is_en else "Validité", f"{ttl_minutes} minutes"))
    return render_avenqo_email(
        subject=(
            f"{env_prefix}Avenqo signature confirmation code{label_suffix}"
            if is_en
            else f"{env_prefix}Code de signature Avenqo{label_suffix}"
        ),
        eyebrow=("Electronic signature" if is_en else "Signature électronique"),
        heading=("Your signature verification code" if is_en else "Votre code de confirmation de signature"),
        paragraphs=(
            (
                "Enter the one-time 8-digit code below in AVENQO to electronically sign your agreement."
                if is_en
                else "Saisissez le code à usage unique à 8 chiffres ci-dessous dans AVENQO pour signer électroniquement votre contrat."
            ),
        ),
        code_label=("One-time security code" if is_en else "Code de sécurité à usage unique"),
        code_value=code,
        code_note=(
            f"Expires in {ttl_minutes} minutes · single use only · never share this code."
            if is_en
            else f"Expire dans {ttl_minutes} minutes · usage unique · ne partagez jamais ce code."
        ),
        details=details,
        secondary_note=(
            "Avenqo never displays signature codes inside shared Team spaces."
            if is_en
            else "Votre code de confirmation de signature n'est jamais affiché dans l'espace Équipe partagé."
        ),
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_signed_contract_customer_email(
    *,
    locale: str = "fr",
    signer_name: str,
    company_name: str,
    contract_title: str,
    contract_type: str,
    version: str,
    transaction_id: str,
    audit_receipt_id: str,
    signed_at_str: str,
    sha256_hash: str,
    pdf_sha256: str,
    pilot: bool,
    portal_url: str,
    secure_download_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    if is_en:
        status_line = (
            "Sandbox pilot signature recorded — not a provider countersignature."
            if pilot
            else "Signed by customer — archived securely."
        )
        return render_avenqo_email(
            subject=f"{env_prefix}AVENQO — Signed Contract PDF: {contract_title} ({transaction_id})",
            eyebrow="Signed contract",
            heading=f"Hello {signer_name},",
            badge_text="PDF attached",
            paragraphs=(
                f"Please find attached the certified PDF copy of your signed agreement for {company_name}, including the signature receipt.",
            ),
            details=(
                ("Agreement", f"{contract_title} ({contract_type} — {version})"),
                ("Transaction ID", transaction_id),
                ("Audit Receipt", audit_receipt_id),
                ("Signed (UTC)", signed_at_str),
                ("Status", status_line),
                ("Contract SHA-256", sha256_hash),
                ("PDF SHA-256", pdf_sha256),
            ),
            cta_label="Open My Contracts",
            cta_url=portal_url,
            secondary_note=f"Direct secure download link: {secure_download_url}",
            locale=locale,
            origin=origin,
            environment=environment,
        )
    status_line = (
        "Signature pilote enregistrée (Sandbox) — pas une contresignature fournisseur."
        if pilot
        else "Signé par le client — archivé de façon sécurisée."
    )
    return render_avenqo_email(
        subject=f"{env_prefix}AVENQO — Contrat signé (PDF) : {contract_title} ({transaction_id})",
        eyebrow="Contrat signé",
        heading=f"Bonjour {signer_name},",
        badge_text="PDF joint",
        paragraphs=(
            f"Veuillez trouver ci-joint l'exemplaire PDF certifié de votre contrat accepté pour {company_name}, incluant le reçu d'audit cryptographique.",
        ),
        details=(
            ("Contrat", f"{contract_title} ({contract_type} — {version})"),
            ("Numéro de transaction", transaction_id),
            ("Reçu d'audit", audit_receipt_id),
            ("Date UTC", signed_at_str),
            ("Statut", status_line),
            ("SHA-256 (contrat)", sha256_hash),
            ("SHA-256 (PDF)", pdf_sha256),
        ),
        cta_label="Ouvrir Mes Contrats",
        cta_url=portal_url,
        secondary_note=f"Lien sécurisé de téléchargement direct : {secure_download_url}",
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_signed_contract_admin_email(
    *,
    company_id: str,
    company_name: str,
    contract_type: str,
    version: str,
    sha256_hash: str,
    signatory_name: str,
    signed_at_iso: str,
    admin_link: str,
    has_pdf_attachment: bool,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    env_label = (environment or "sandbox").strip().lower()
    prefix = "" if env_label in {"production", "prod"} else "[SANDBOX] "
    note = (
        "L'exemplaire PDF signé et scellé est joint à ce courriel administratif et archivé dans le Super Admin."
        if has_pdf_attachment
        else "Par sécurité, aucun PDF n'est joint à cet avis ; consultez l'archive sécurisée dans le Super Admin."
    )
    return render_avenqo_email(
        subject=f"{prefix}AVENQO — Contrat signé : {contract_type} ({company_name})",
        eyebrow="Archive Super Admin",
        heading=f"{prefix}Contrat signé — {contract_type}",
        badge_text="PDF archivé" if has_pdf_attachment else "Notification",
        paragraphs=(
            f"Un contrat vient d'être signé électroniquement sur AVENQO ({env_label}) et archivé automatiquement dans le Super Admin.",
        ),
        details=(
            ("Entreprise", f"{company_name} ({company_id})"),
            ("Contrat", f"{contract_type} — Version {version}"),
            ("Signataire", signatory_name),
            ("Horodatage UTC", signed_at_iso),
            ("Empreinte SHA-256", sha256_hash),
        ),
        callout_title="Archive sécurisée",
        callout_body=note,
        callout_tone="success",
        cta_label="Ouvrir dans le Super Admin",
        cta_url=admin_link,
        locale="fr",
        origin=origin,
        environment=environment,
    )


def build_employee_invitation_email(
    *,
    locale: str = "fr",
    company_name: str,
    job_title: str,
    link: str,
    access_code: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    return render_avenqo_email(
        subject=(
            f"{env_prefix}You are invited to join {company_name} on AVENQO"
            if is_en
            else f"{env_prefix}Invitation à rejoindre {company_name} sur AVENQO"
        ),
        eyebrow=("Team invitation" if is_en else "Invitation équipe"),
        heading=(f"Join {company_name}" if is_en else f"Rejoindre {company_name}"),
        paragraphs=(
            (
                f"You have been invited to join {company_name} as {job_title}. This code opens only this company's isolated workspace."
                if is_en
                else f"Vous êtes invité à rejoindre {company_name} en tant que {job_title}. Ce code ouvre uniquement l'espace isolé de cette entreprise."
            ),
        ),
        code_label=("Personal access code" if is_en else "Code d'accès personnel"),
        code_value=access_code,
        code_note=(
            "Enter your email, this code, then choose your password. Valid for 24 hours."
            if is_en
            else "Entrez votre courriel, ce code, puis choisissez votre mot de passe. Valide 24 heures."
        ),
        cta_label=(f"Open {company_name}" if is_en else f"Rejoindre {company_name}"),
        cta_url=link,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_trial_welcome_day1_email(
    *,
    first_name: str,
    company_name: str,
    plan_label: str,
    sector_label: str,
    start_date: str,
    end_date: str,
    price_label: str,
    workspace_url: str,
    locale: str = "fr",
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    """Official Day 1 Welcome email preserving Paul's exact approved wording."""
    is_en = _lang(locale) == "en"
    name = (first_name or "").strip() or ("there" if is_en else "client")
    if is_en:
        return render_avenqo_email(
            subject="Welcome to AVENQO — Your free trial starts today!",
            eyebrow="Free trial · Day 1",
            heading=f"Hello {name},",
            badge_text="7-day free trial active",
            paragraphs=(
                "Welcome to AVENQO, your intelligent business analytics and management platform.",
                f"We are excited to support {company_name} in optimizing operations, analyzing data and simplifying daily work.",
                f"Your 7-day free trial is now active. Explore all features of your {plan_label} plan and tools adapted to the {sector_label} sector.",
            ),
            callout_title="No charge during your trial.",
            callout_body="When your trial expires, you decide whether to confirm your paid subscription or stop — no automatic charge triggered by trial end.",
            callout_tone="success",
            details=(
                ("Start date", start_date),
                ("Trial end", end_date),
                ("Selected plan", plan_label),
                ("Price after confirmation", price_label),
            ),
            cta_label="Access my AVENQO workspace",
            cta_url=workspace_url,
            secondary_note="Welcome to a new generation of intelligent business management. — The AVENQO Team, PMC Solutions AI Inc.",
            locale=locale,
            origin=origin,
            environment=environment,
        )
    return render_avenqo_email(
        subject="Bienvenue chez AVENQO — Votre essai gratuit commence !",
        eyebrow="Essai gratuit · Jour 1",
        heading=f"Bonjour {name},",
        badge_text="Essai gratuit 7 jours actif",
        paragraphs=(
            "Bienvenue chez AVENQO, votre plateforme intelligente d'analyse et de gestion d'entreprise.",
            f"Nous sommes heureux d'accompagner {company_name} dans l'optimisation de ses opérations, l'analyse de ses données et la simplification de ses activités quotidiennes.",
            f"Votre essai gratuit de sept jours est maintenant actif. Pendant cette période, vous pourrez découvrir les fonctionnalités de votre forfait {plan_label} ainsi que les outils adaptés à votre secteur {sector_label}.",
        ),
        callout_title="Aucun montant ne vous sera prélevé pendant votre essai.",
        callout_body="À son expiration, vous pourrez choisir de poursuivre avec votre abonnement payant ou de ne pas continuer, sans prélèvement automatique lié à la fin de l'essai.",
        callout_tone="success",
        details=(
            ("Début", start_date),
            ("Expiration", end_date),
            ("Forfait sélectionné", plan_label),
            ("Prix après confirmation", price_label),
        ),
        cta_label="Accéder à mon espace AVENQO",
        cta_url=workspace_url,
        secondary_note="Bienvenue dans une nouvelle génération de gestion d'entreprise intelligente. — L'équipe AVENQO, PMC Solutions AI Inc.",
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_trial_lifecycle_branded_email(
    *,
    stage: str,
    locale: str = "fr",
    first_name: str,
    company_name: str,
    plan_label: str,
    sector_label: str,
    start_date: str,
    end_date: str,
    price_label: str,
    workspace_url: str,
    billing_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    if stage == "day1":
        return build_trial_welcome_day1_email(
            first_name=first_name,
            company_name=company_name,
            plan_label=plan_label,
            sector_label=sector_label,
            start_date=start_date,
            end_date=end_date,
            price_label=price_label,
            workspace_url=workspace_url,
            locale=locale,
            origin=origin,
            environment=environment,
        )
    is_en = _lang(locale) == "en"
    name = (first_name or "").strip() or ("there" if is_en else "client")
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    specs_fr = {
        "day3": (
            f"{env_prefix}AVENQO — 3 conseils pour {sector_label} ({company_name})",
            "Essai gratuit · Jour 3",
            f"Optimisez {company_name}",
            f"Votre essai gratuit {plan_label} progresse bien. Connectez vos outils prioritaires ou importez un fichier pour voir vos indicateurs {sector_label} en temps réel.",
            "Aucun prélèvement automatique",
            "Aucun montant ne sera prélevé avant votre confirmation explicite.",
            "success",
            "Ouvrir AVENQO",
            workspace_url,
        ),
        "day5": (
            f"{env_prefix}AVENQO — Découvrez Global Intelligence & l'Assistant IA",
            "Essai gratuit · Jour 5",
            f"Plus que 2 jours pour explorer AVENQO",
            f"Il vous reste 2 jours d'essai gratuit sur {company_name}. Explorez Global Intelligence, Documents & Données et l'Assistant IA adapté à votre métier.",
            "Rappel important",
            "Aucune facturation automatique n'est déclenchée à la fin de l'essai.",
            "info",
            "Explorer mon espace",
            workspace_url,
        ),
        "j_minus_3": (
            f"{env_prefix}AVENQO — Votre essai gratuit se termine dans 3 jours",
            "Rappel J-3",
            f"Votre essai se termine le {end_date}",
            f"Votre essai gratuit pour {company_name} se termine le {end_date}. Pour poursuivre avec le forfait {plan_label} ({price_label}), confirmez votre choix dans Facturation.",
            "Consentement explicite requis",
            "Aucun prélèvement automatique ne sera effectué sans votre accord explicite.",
            "warning",
            "Gérer mon abonnement",
            billing_url,
        ),
        "j_minus_1": (
            f"{env_prefix}AVENQO — Dernier jour avant la fin de votre essai gratuit",
            "Rappel J-1",
            "Votre essai expire demain",
            f"Votre essai gratuit pour {company_name} expire demain ({end_date}). Sans confirmation explicite de votre part, aucun montant ne sera prélevé.",
            "Action requise uniquement si vous continuez",
            f"Forfait {plan_label} : {price_label} (taxes applicables en sus).",
            "warning",
            "Choisir de poursuivre ou non",
            billing_url,
        ),
        "j_0": (
            f"{env_prefix}AVENQO — Fin de votre essai gratuit (aucun prélèvement automatique)",
            "Fin d'essai · J-0",
            "Votre essai gratuit est arrivé à échéance",
            f"Votre essai gratuit de 7 jours pour {company_name} est terminé. Aucun montant n'a été prélevé. Vos données sont conservées et restent exportables.",
            "Aucun prélèvement effectué",
            "Vous pouvez activer votre abonnement ou exporter vos données à tout moment.",
            "info",
            "Activer ou refuser l'abonnement",
            billing_url,
        ),
        "activated": (
            f"{env_prefix}AVENQO — Abonnement {plan_label} confirmé",
            "Abonnement actif",
            "Merci pour votre confiance !",
            f"Votre abonnement {plan_label} ({price_label}) pour {company_name} est confirmé selon votre autorisation explicite.",
            "Abonnement actif",
            "Vos factures et reçus sont disponibles à tout moment dans votre espace Facturation.",
            "success",
            "Gérer ma facturation",
            billing_url,
        ),
        "declined": (
            f"{env_prefix}AVENQO — Essai terminé sans prélèvement",
            "Essai clôturé",
            "Essai terminé sans frais",
            f"Nous confirmons que l'essai gratuit de {company_name} est clôturé sans aucun prélèvement. Vous pouvez exporter vos données depuis Facturation.",
            "Zéro frais prélevés",
            "Vous pourrez réactiver AVENQO à tout moment si vos besoins évoluent.",
            "info",
            "Exporter mes données",
            billing_url,
        ),
    }
    specs_en = {
        "day3": (
            f"{env_prefix}AVENQO — 3 tips for {sector_label} ({company_name})",
            "Free trial · Day 3",
            f"Get more from {company_name}",
            f"Your {plan_label} trial is underway. Connect your core tools or import a file to see {sector_label} KPIs live.",
            "No automatic charge",
            "No amount will be charged before your explicit confirmation.",
            "success",
            "Open AVENQO",
            workspace_url,
        ),
        "day5": (
            f"{env_prefix}AVENQO — Discover Global Intelligence & AI Assistant",
            "Free trial · Day 5",
            "2 days left in your trial",
            f"You have 2 days remaining on {company_name}. Explore Global Intelligence, Documents & Data and your role-aware AI Assistant.",
            "Reminder",
            "No automatic billing occurs at the end of your trial.",
            "info",
            "Explore workspace",
            workspace_url,
        ),
        "j_minus_3": (
            f"{env_prefix}AVENQO — Your free trial ends in 3 days",
            "Reminder D-3",
            f"Your trial ends on {end_date}",
            f"Your free trial for {company_name} ends on {end_date}. To continue with {plan_label} ({price_label}), please confirm in Billing.",
            "Explicit consent required",
            "No automatic charge will occur without your explicit authorization.",
            "warning",
            "Manage my subscription",
            billing_url,
        ),
        "j_minus_1": (
            f"{env_prefix}AVENQO — Final day of your free trial",
            "Reminder D-1",
            "Your trial expires tomorrow",
            f"Your free trial for {company_name} expires tomorrow ({end_date}). Without explicit confirmation, you will not be charged.",
            "Action needed only if continuing",
            f"{plan_label} plan: {price_label} (plus applicable taxes).",
            "warning",
            "Choose whether to continue",
            billing_url,
        ),
        "j_0": (
            f"{env_prefix}AVENQO — Free trial ended (no automatic charge)",
            "Trial end · D-0",
            "Your free trial has ended",
            f"Your 7-day free trial for {company_name} has ended. No charge was made. Your data remains preserved and exportable.",
            "Zero charge made",
            "You can activate your subscription or export your data at any time.",
            "info",
            "Activate or decline",
            billing_url,
        ),
        "activated": (
            f"{env_prefix}AVENQO — {plan_label} subscription confirmed",
            "Active subscription",
            "Thank you for choosing AVENQO!",
            f"Your {plan_label} subscription ({price_label}) for {company_name} is confirmed per your explicit consent.",
            "Subscription active",
            "Invoices and receipts are available anytime in Billing.",
            "success",
            "Manage billing",
            billing_url,
        ),
        "declined": (
            f"{env_prefix}AVENQO — Trial closed with no charge",
            "Trial closed",
            "Trial ended with zero charge",
            f"We confirm your free trial for {company_name} is closed with zero charge. You can export your data from Billing.",
            "Zero charge",
            "You can reactivate AVENQO anytime in the future.",
            "info",
            "Export my data",
            billing_url,
        ),
    }
    table = specs_en if is_en else specs_fr
    subject, eyebrow, heading, body, c_title, c_body, c_tone, cta_lbl, cta_url = table.get(stage, table["j_0"])
    return render_avenqo_email(
        subject=subject,
        eyebrow=eyebrow,
        heading=f"{'Hello' if is_en else 'Bonjour'} {name}, — {heading}",
        paragraphs=(body,),
        callout_title=c_title,
        callout_body=c_body,
        callout_tone=c_tone,
        details=(
            ("Company" if is_en else "Entreprise", company_name),
            ("Plan" if is_en else "Forfait", plan_label),
            ("Trial end" if is_en else "Fin d'essai", end_date),
            ("Price" if is_en else "Tarif", price_label),
        ),
        cta_label=cta_lbl,
        cta_url=cta_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_invoice_paid_email(
    *,
    locale: str = "fr",
    company_name: str,
    invoice_number: str,
    plan_label: str,
    period: str,
    subtotal: str,
    taxes: str,
    total_paid: str,
    status_label: str,
    hosted_url: str | None = None,
    pdf_url: str | None = None,
    is_renewal: bool = False,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    if is_en:
        subject = f"{env_prefix}AVENQO — {'Renewal invoice' if is_renewal else 'Paid invoice'} {invoice_number}"
        eyebrow = "Renewal" if is_renewal else "Invoice paid"
        heading = f"{'Subscription renewed' if is_renewal else 'Payment confirmed'} — {company_name}"
        intro = (
            f"Your recurring AVENQO subscription for {company_name} has been renewed successfully."
            if is_renewal
            else f"Thank you. Your payment for {company_name} has been confirmed."
        )
        details = (
            ("Invoice #", invoice_number),
            ("Plan", plan_label),
            ("Billing period", period),
            ("Subtotal", subtotal),
            ("Taxes", taxes),
            ("Total paid", total_paid),
            ("Status", status_label),
        )
        cta_lbl = "View invoice"
        sec_note = f"Download PDF: {pdf_url}" if pdf_url else None
    else:
        subject = f"{env_prefix}AVENQO — {'Facture de renouvellement' if is_renewal else 'Facture payée'} {invoice_number}"
        eyebrow = "Renouvellement" if is_renewal else "Facture payée"
        heading = f"{'Abonnement renouvelé' if is_renewal else 'Paiement confirmé'} — {company_name}"
        intro = (
            f"Votre abonnement récurrent AVENQO pour {company_name} a été renouvelé avec succès."
            if is_renewal
            else f"Merci. Votre paiement pour {company_name} a été confirmé."
        )
        details = (
            ("Facture n°", invoice_number),
            ("Forfait", plan_label),
            ("Période", period),
            ("Sous-total", subtotal),
            ("Taxes", taxes),
            ("Total payé", total_paid),
            ("Statut", status_label),
        )
        cta_lbl = "Consulter la facture"
        sec_note = f"Télécharger le PDF : {pdf_url}" if pdf_url else None
    return render_avenqo_email(
        subject=subject,
        eyebrow=eyebrow,
        heading=heading,
        badge_text=("Paid" if is_en else "Payée"),
        paragraphs=(intro,),
        details=details,
        cta_label=(cta_lbl if hosted_url else None),
        cta_url=hosted_url,
        secondary_note=sec_note,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_subscription_cancelled_email(
    *,
    locale: str = "fr",
    first_name: str,
    company_name: str,
    plan_label: str,
    effective_date: str,
    billing_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    env_prefix = "[SANDBOX] " if (environment or "").lower() in {"sandbox", "staging"} else ""
    name = (first_name or "").strip() or ("there" if is_en else "client")
    return render_avenqo_email(
        subject=(
            f"{env_prefix}AVENQO — Subscription cancellation confirmed ({company_name})"
            if is_en
            else f"{env_prefix}AVENQO — Confirmation d'annulation d'abonnement ({company_name})"
        ),
        eyebrow=("Cancellation" if is_en else "Annulation"),
        heading=(f"Hello {name}," if is_en else f"Bonjour {name},"),
        paragraphs=(
            (
                f"We confirm that the {plan_label} subscription for {company_name} has been cancelled. No further recurring charges will be made."
                if is_en
                else f"Nous confirmons que l'abonnement {plan_label} de {company_name} a été annulé. Aucun prélèvement récurrent supplémentaire ne sera effectué."
            ),
        ),
        callout_title=("Your data remains exportable" if is_en else "Vos données restent exportables"),
        callout_body=(
            "You can export your documents and records from Billing in accordance with our retention policy."
            if is_en
            else "Vous pouvez exporter vos documents et enregistrements depuis Facturation conformément à notre politique de conservation."
        ),
        callout_tone="info",
        details=(
            ("Company" if is_en else "Entreprise", company_name),
            ("Cancelled plan" if is_en else "Forfait annulé", plan_label),
            ("Effective date" if is_en else "Date d'effet", effective_date),
        ),
        cta_label=("Open Billing & export data" if is_en else "Ouvrir Facturation et exporter"),
        cta_url=billing_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )
