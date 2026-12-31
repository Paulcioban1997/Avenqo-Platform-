"""Universal AVENQO corporate branded transactional email templates.

Uses EXCLUSIVELY Paul's official AVENQO logo (`avenqo-email-logo.png`), sender
display name ``AVENQO | PMC Solutions AI Inc.``, ``info@avenqo.ca`` for both
From and Reply-To, uniform corporate signature, dynamic copyright year,
confidentiality notice, official policy links (/privacy, /terms, /trust), and
native 44-language LTR/RTL support. Zero technical IDs leaked to clients and
zero ``[SANDBOX]`` markers anywhere.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from html import escape

from backend.app.services.email_i18n import get_email_locale_copy

OFFICIAL_SENDER_NAME = "AVENQO | PMC Solutions AI Inc."
OFFICIAL_SENDER_EMAIL = "info@avenqo.ca"
OFFICIAL_WEBSITE_URL = "https://avenqo.ca"
LEGAL_ENTITY = "PMC SOLUTIONS AI INC."
PRODUCTION_LOGO_URL = "https://avenqo.ca/brand/avenqo-email-logo.png"
PRODUCTION_SIGNATURE_URL = "https://avenqo.ca/brand/pmc-solutions-signature.png"


def _lang(locale: str | None) -> str:
    value = (locale or "fr").strip().lower()
    return "en" if value.startswith("en") else "fr"


def resolve_logo_url(origin: str | None = None, *, environment: str | None = None) -> str:
    env = (environment or "").strip().lower()
    clean_origin = (origin or "").strip().rstrip("/")
    if env in {"production", "prod"} or not clean_origin:
        return PRODUCTION_LOGO_URL
    if clean_origin.startswith("https://"):
        return f"{clean_origin}/brand/avenqo-email-logo.png"
    return PRODUCTION_LOGO_URL


def resolve_signature_url(origin: str | None = None, *, environment: str | None = None) -> str:
    env = (environment or "").strip().lower()
    clean_origin = (origin or "").strip().rstrip("/")
    if env in {"production", "prod"} or not clean_origin:
        return PRODUCTION_SIGNATURE_URL
    if clean_origin.startswith("https://"):
        return f"{clean_origin}/brand/pmc-solutions-signature.png"
    return PRODUCTION_SIGNATURE_URL


def _policy_base(origin: str | None, *, environment: str | None = None) -> str:
    env = (environment or "").strip().lower()
    clean_origin = (origin or "").strip().rstrip("/")
    if env in {"production", "prod"} or not clean_origin.startswith("https://"):
        return OFFICIAL_WEBSITE_URL
    return clean_origin


def _current_year() -> int:
    return datetime.now(timezone.utc).year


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
    """Render a consistent AVENQO corporate multipart email (subject, text, html)."""
    loc = get_email_locale_copy(locale)
    is_rtl = loc.direction == "rtl"
    text_align = "right" if is_rtl else "left"
    opp_align = "left" if is_rtl else "right"
    logo_url = resolve_logo_url(origin, environment=environment)
    signature_url = resolve_signature_url(origin, environment=environment)
    policy_base = _policy_base(origin, environment=environment)
    year = _current_year()
    copyright_text = loc.copyright_tpl.replace("{year}", str(year))
    privacy_url = f"{policy_base}/privacy"
    terms_url = f"{policy_base}/terms"
    trust_url = f"{policy_base}/trust"

    # Plain-text version (multipart fallback, spam-filter friendly, accessible)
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
    text_parts.extend([
        loc.closing,
        loc.team,
        LEGAL_ENTITY,
        loc.tagline,
        OFFICIAL_SENDER_EMAIL,
        OFFICIAL_WEBSITE_URL,
        "",
        "--",
        copyright_text,
        loc.confidentiality,
        f"{loc.privacy_label}: {privacy_url} | {loc.terms_label}: {terms_url} | {loc.trust_label}: {trust_url}",
    ])
    if footer_note:
        text_parts.append(footer_note)
    text_body = "\n".join(text_parts).strip() + "\n"

    tone_styles = {
        "success": ("#ecfdf5", "#10b981", "#065f46"),
        "warning": ("#fffbeb", "#f59e0b", "#92400e"),
        "info": ("#eff6ff", "#0ea5e9", "#0c4a6e"),
    }
    cb_bg, cb_border, cb_title = tone_styles.get(callout_tone, tone_styles["info"])
    border_side = "border-right" if is_rtl else "border-left"

    badge_html = ""
    if badge_text:
        badge_html = (
            f"<div style='display:inline-block;margin:0 0 12px;padding:4px 11px;"
            f"border-radius:999px;background:#e0f2fe;color:#0369a1;font-size:11px;"
            f"font-weight:700;letter-spacing:0.04em;text-transform:uppercase;'>"
            f"{escape(badge_text)}</div>"
        )

    para_html = "".join(
        f"<p style='margin:0 0 14px;font-size:15px;line-height:1.65;color:#1e293b;text-align:{text_align};'>"
        f"{escape(p)}</p>"
        for p in paragraphs
    )

    callout_html = ""
    if callout_title or callout_body:
        callout_html = (
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            f"style='margin:18px 0;background:{cb_bg};{border_side}:4px solid {cb_border};border-radius:8px;'>"
            f"<tr><td style='padding:14px 18px;text-align:{text_align};'>"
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
            "style='margin:20px 0;background:#070d1a;border-radius:12px;border:1px solid #1e3a5f;'>"
            "<tr><td align='center' style='padding:22px 16px;'>"
            + (
                f"<div style='font-size:12px;color:#93c5fd;font-weight:600;letter-spacing:0.05em;"
                f"text-transform:uppercase;margin:0 0 8px;'>{escape(code_label)}</div>"
                if code_label
                else ""
            )
            + f"<div dir='ltr' style='font-family:Menlo,Consolas,Courier New,monospace;font-size:30px;"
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
                f"<td align='{text_align}' style='padding:10px 14px;font-size:13px;color:#64748b;{border}vertical-align:top;'>{escape(k)}</td>"
                f"<td align='{opp_align}' style='padding:10px 14px;font-size:13px;font-weight:600;color:#0f172a;{border}word-break:break-word;vertical-align:top;'>{escape(v)}</td>"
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
            f"<p style='margin:0 0 14px;font-size:12px;line-height:1.5;color:#64748b;word-break:break-all;text-align:{text_align};'>"
            f"{escape(loc.fallback_link_note)} "
            f"<a href='{safe_url}' style='color:#0284c7;text-decoration:underline;'>{escape(cta_url)}</a></p>"
        )

    secondary_html = (
        f"<p style='margin:14px 0 0;font-size:13px;line-height:1.55;color:#475569;text-align:{text_align};'>{escape(secondary_note)}</p>"
        if secondary_note
        else ""
    )

    signature_html = (
        f"<div style='margin:24px 0 0;padding-top:16px;border-top:1px solid #e2e8f0;"
        f"font-size:13px;line-height:1.6;color:#334155;text-align:{text_align};'>"
        f"<div>{escape(loc.closing)}</div>"
        f"<div style='font-weight:700;color:#0f172a;margin-top:4px;'>{escape(loc.team)}</div>"
        f"<div style='font-weight:700;color:#0284c7;letter-spacing:0.03em;'>{LEGAL_ENTITY}</div>"
        f"<div style='color:#64748b;font-size:12px;'>{escape(loc.tagline)}</div>"
        f"<div style='margin-top:4px;font-size:12px;'>"
        f"<a href='mailto:{OFFICIAL_SENDER_EMAIL}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{OFFICIAL_SENDER_EMAIL}</a>"
        f" · <a href='{OFFICIAL_WEBSITE_URL}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{OFFICIAL_WEBSITE_URL}</a>"
        f"</div>"
        f"<table role='presentation' cellpadding='0' cellspacing='0' align='{text_align}' style='margin:14px 0 0;'>"
        f"<tr><td bgcolor='#050a14' style='background:#050a14;border:1px solid #1e3a5f;border-radius:10px;padding:8px 14px;'>"
        f"<img src='{escape(signature_url, quote=True)}' alt='{LEGAL_ENTITY}' width='300' "
        f"style='display:block;width:300px;max-width:100%;height:auto;border:0;'/>"
        f"</td></tr></table>"
        f"</div>"
    )

    footer_extra = (
        f"<div style='margin:6px 0 0;color:#64748b;font-size:11px;'>{escape(footer_note)}</div>"
        if footer_note
        else ""
    )
    lang_attr = escape((locale or "fr").strip().lower()[:2] or "fr")

    html_body = (
        "<!DOCTYPE html>"
        f"<html lang='{lang_attr}' dir='{loc.direction}'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1.0'/>"
        f"<title>{escape(subject)}</title></head>"
        "<body style='margin:0;padding:0;background:#eef2f7;font-family:Inter,-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Arial,sans-serif;'>"
        f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' dir='{loc.direction}' style='background:#eef2f7;padding:24px 12px;'>"
        "<tr><td align='center'>"
        "<table role='presentation' width='600' cellpadding='0' cellspacing='0' "
        "style='max-width:600px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #cbd5e1;'>"
        # Corporate header with Paul's EXCLUSIVE official logo
        "<tr><td style='background:#050a14;padding:20px 28px;border-bottom:3px solid #0ea5e9;'>"
        "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>"
        f"<td align='{text_align}' valign='middle'>"
        "<table role='presentation' cellpadding='0' cellspacing='0'><tr>"
        "<td valign='middle'>"
        f"<img src='{escape(logo_url, quote=True)}' alt='AVENQO' height='36' "
        "style='display:block;height:36px;width:auto;border:0;'/>"
        "</td>"
        "<td valign='middle' style='padding:0 12px;font-size:18px;font-weight:800;letter-spacing:0.08em;color:#ffffff;'>AVENQO</td>"
        "</tr></table></td>"
        f"<td align='{opp_align}' valign='middle' style='font-size:11px;font-weight:700;letter-spacing:0.06em;"
        f"text-transform:uppercase;color:#38bdf8;'>{escape(eyebrow)}</td>"
        "</tr></table></td></tr>"
        # Body card
        f"<tr><td style='padding:28px 28px 24px;text-align:{text_align};'>"
        f"{badge_html}"
        f"<h1 style='margin:0 0 16px;font-size:21px;line-height:1.3;font-weight:800;color:#0f172a;text-align:{text_align};'>{escape(heading)}</h1>"
        f"{para_html}{callout_html}{code_html}{details_html}{cta_html}{secondary_html}{signature_html}"
        "</td></tr>"
        # Uniform corporate footer with dynamic copyright, confidentiality & policy links
        f"<tr><td style='background:#f8fafc;border-top:1px solid #e2e8f0;padding:18px 28px;font-size:11px;color:#64748b;line-height:1.6;text-align:{text_align};'>"
        f"<div style='font-weight:600;color:#334155;'>{escape(copyright_text)}</div>"
        f"<div style='margin:4px 0 8px;'>{escape(loc.confidentiality)}</div>"
        f"<div>"
        f"<a href='{escape(privacy_url, quote=True)}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{escape(loc.privacy_label)}</a>"
        f" · <a href='{escape(terms_url, quote=True)}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{escape(loc.terms_label)}</a>"
        f" · <a href='{escape(trust_url, quote=True)}' style='color:#0284c7;text-decoration:none;font-weight:600;'>{escape(loc.trust_label)}</a>"
        f"</div>"
        f"<div style='margin:6px 0 0;'>{escape(loc.support_question)} "
        f"<a href='mailto:{OFFICIAL_SENDER_EMAIL}' style='color:#0284c7;text-decoration:none;'>{OFFICIAL_SENDER_EMAIL}</a></div>"
        f"{footer_extra}"
        "</td></tr>"
        "</table></td></tr></table></body></html>"
    )
    return subject, text_body, html_body


def _greet(locale: str, first_name: str | None = None) -> str:
    loc = get_email_locale_copy(locale)
    clean = (first_name or "").strip()
    return loc.greeting_named.replace("{name}", clean) if clean else loc.greeting_plain


def _contract_label(locale: str, contract_type: str, fallback: str = "") -> str:
    loc = get_email_locale_copy(locale)
    return loc.contract_names.get(contract_type, fallback or contract_type)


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
    company_line = f" for {company_name}" if (is_en and company_name) else (f" pour {company_name}" if company_name else "")
    return render_avenqo_email(
        subject=("Verify your AVENQO email address" if is_en else "Vérifiez votre adresse email Avenqo"),
        eyebrow=("Email verification" if is_en else "Vérification courriel"),
        heading=_greet(locale, first_name),
        paragraphs=(
            (
                f"Welcome to AVENQO. Please confirm your email address{company_line} to activate your workspace and enable secure contract signing."
                if is_en
                else f"Bienvenue chez AVENQO. Veuillez confirmer votre adresse courriel{company_line} afin d'activer votre espace et la signature électronique sécurisée de vos contrats."
            ),
        ),
        callout_title=("Security notice" if is_en else "Information de sécurité"),
        callout_body=(
            "This link expires in 24 hours and can only be used once. If you did not create an AVENQO account, please ignore this email."
            if is_en
            else "Ce lien expire dans 24 heures et ne peut être utilisé qu'une seule fois. Si vous n'êtes pas à l'origine de cette inscription, ignorez simplement ce message."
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
    first_name: str = "",
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    return render_avenqo_email(
        subject=("Reset your AVENQO password" if is_en else "Réinitialisez votre mot de passe AVENQO"),
        eyebrow=("Account security" if is_en else "Sécurité du compte"),
        heading=_greet(locale, first_name) if first_name else ("Reset your password" if is_en else "Réinitialisation du mot de passe"),
        paragraphs=(
            (
                "We received a request to reset your AVENQO password. Select the button below to choose a new password."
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
    label_suffix = f" — {contract_label}" if contract_label else ""
    details: list[tuple[str, str]] = []
    if company_name:
        details.append(("Company" if is_en else "Entreprise", company_name))
    if contract_label:
        details.append(("Agreement" if is_en else "Contrat", contract_label))
    details.append(("Validity" if is_en else "Validité", f"{ttl_minutes} minutes"))
    return render_avenqo_email(
        subject=(
            f"AVENQO — Signature verification code{label_suffix}"
            if is_en
            else f"AVENQO — Code de signature{label_suffix}"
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
    """Client-facing signed contract email — ZERO raw UUIDs, ZERO 64-char hashes, ZERO enum codes."""
    is_en = _lang(locale) == "en"
    readable = _contract_label(locale, contract_type, contract_title)
    if is_en:
        return render_avenqo_email(
            subject=f"AVENQO — Signed agreement: {readable} ({company_name})",
            eyebrow="Signed contract",
            heading=_greet(locale, signer_name),
            badge_text="PDF attached",
            paragraphs=(
                f"Thank you for trusting AVENQO. Please find attached your signed PDF copy of the {readable} for {company_name}.",
            ),
            details=(
                ("Agreement", readable),
                ("Company", company_name),
                ("Reference", transaction_id),
                ("Date (UTC)", signed_at_str),
                ("Status", "Signed and archived securely"),
            ),
            cta_label="Open My Contracts",
            cta_url=portal_url,
            secondary_note="Your complete cryptographic certificate is sealed inside the attached PDF copy.",
            locale=locale,
            origin=origin,
            environment=environment,
        )
    return render_avenqo_email(
        subject=f"AVENQO — Contrat signé : {readable} ({company_name})",
        eyebrow="Contrat signé",
        heading=_greet(locale, signer_name),
        badge_text="PDF joint",
        paragraphs=(
            f"Merci de faire confiance à AVENQO. Veuillez trouver ci-joint votre exemplaire PDF signé du document « {readable} » pour {company_name}.",
        ),
        details=(
            ("Document", readable),
            ("Entreprise", company_name),
            ("Référence", transaction_id),
            ("Date (UTC)", signed_at_str),
            ("Statut", "Signé et archivé de façon sécurisée"),
        ),
        cta_label="Ouvrir Mes Contrats",
        cta_url=portal_url,
        secondary_note="L'ensemble des preuves cryptographiques d'audit est scellé dans le PDF joint.",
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
    signatory_title: str = "",
    signatory_email: str = "",
    signer_timezone: str = "UTC",
    signature_method: str = "",
    signed_progress: str = "",
    secure_download_url: str = "",
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    readable_title = _contract_label("fr", contract_type, contract_type)
    method_label = (
        "Signature manuscrite tracée"
        if str(signature_method).upper() == "DRAWN"
        else ("Signature électronique alternative avec consentement" if str(signature_method).upper() == "TYPED" else "Signature électronique")
    )
    details_list: list[tuple[str, str]] = [
        ("Entreprise", company_name),
        ("Signataire", signatory_name),
    ]
    if signatory_title:
        details_list.append(("Fonction du signataire", signatory_title))
    if signatory_email:
        details_list.append(("Courriel vérifié", signatory_email))
    details_list.extend([
        ("Contrat signé", f"{readable_title} — Version {version}"),
        ("Méthode de signature", method_label),
        ("Date, heure et fuseau", f"{signed_at_iso} ({signer_timezone or 'UTC'})"),
    ])
    if signed_progress:
        details_list.append(("Progression du dossier", f"{signed_progress} signés"))
    if sha256_hash:
        details_list.append(("Empreinte SHA-256", f"{sha256_hash[:24]}…{sha256_hash[-12:]}"))

    note = (
        "L'exemplaire PDF signé (avec preuve visuelle, validation OTP et empreinte SHA-256) est joint à ce courriel administratif et archivé dans le Super Admin."
        if has_pdf_attachment
        else "L'exemplaire PDF signé est archivé et téléchargeable de façon sécurisée dans le Super Admin."
    )
    secondary = (
        f"Téléchargement sécurisé : {secure_download_url} — Note : la bannière graphique PMC SOLUTIONS AI INC. présente au bas de ce courriel est un élément visuel corporatif et ne constitue pas une contresignature juridique."
        if secure_download_url
        else "Note : la bannière graphique PMC SOLUTIONS AI INC. présente au bas de ce courriel est un élément visuel corporatif et ne constitue pas une contresignature juridique."
    )
    badge = f"Contrat {signed_progress}" if signed_progress else ("PDF archivé" if has_pdf_attachment else "Archivé")
    return render_avenqo_email(
        subject=(
            f"AVENQO — Contrat signé ({signed_progress}) : {readable_title} ({company_name})"
            if signed_progress
            else f"AVENQO — Contrat signé : {readable_title} ({company_name})"
        ),
        eyebrow="Dossier contractuel Super Admin",
        heading=f"Contrat signé — {readable_title}",
        badge_text=badge,
        paragraphs=(
            "Un contrat vient d'être signé électroniquement par le représentant autorisé sur AVENQO et archivé de façon immuable dans le Super Admin.",
        ),
        details=tuple(details_list),
        callout_title="Archive sécurisée",
        callout_body=note,
        callout_tone="success",
        cta_label="Ouvrir le dossier dans le Super Admin",
        cta_url=admin_link,
        secondary_note=secondary,
        locale="fr",
        origin=origin,
        environment=environment,
    )


def build_contracts_dossier_complete_admin_email(
    *,
    company_id: str,
    company_name: str,
    signatory_name: str,
    signatory_title: str,
    signatory_email: str,
    contracts_summary: Sequence[tuple[str, str]],
    admin_link: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    details_list: list[tuple[str, str]] = [
        ("Entreprise", company_name),
        ("Signataire principal", f"{signatory_name} ({signatory_title or 'Représentant autorisé'})"),
        ("Courriel vérifié", signatory_email),
        ("Progression", "4/4 signés — Dossier complet"),
    ]
    for label, status_str in contracts_summary:
        details_list.append((label, status_str))
    return render_avenqo_email(
        subject=f"AVENQO — Dossier contractuel complet (4/4) : {company_name}",
        eyebrow="Dossier complet 4/4",
        heading=f"Dossier contractuel complet — {company_name}",
        badge_text="4/4 signés",
        paragraphs=(
            f"Les quatre contrats requis pour {company_name} ont été signés électroniquement individuellement avec validation OTP préalable et preuve d'intégrité SHA-256.",
            "L'ensemble des PDF signés est désormais consultable et téléchargeable dans le dossier de l'entreprise du Super Admin.",
        ),
        details=tuple(details_list),
        callout_title="Validation juridique requise avant certification commerciale définitive",
        callout_body="La signature graphique corporative PMC SOLUTIONS AI INC. au bas de ce courriel ne constitue pas une contresignature juridique. Chaque contrat conserve son statut réel et son journal d'audit horodaté.",
        callout_tone="info",
        cta_label="Consulter le dossier 4/4 dans le Super Admin",
        cta_url=admin_link,
        locale="fr",
        origin=origin,
        environment=environment,
    )


def build_admin_commercial_alert_email(
    *,
    subject: str,
    eyebrow: str,
    heading: str,
    summary: str,
    priority_label: str,
    environment_mode: str,
    details: Sequence[tuple[str, str]] = (),
    callout_title: str | None = None,
    callout_body: str | None = None,
    callout_tone: str = "info",
    cta_label: str | None = None,
    cta_url: str | None = None,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    mode_badge = "LIVE" if str(environment_mode).lower() == "live" else "TEST"
    badge = f"{priority_label} · {mode_badge}"
    return render_avenqo_email(
        subject=subject,
        eyebrow=eyebrow,
        heading=heading,
        badge_text=badge,
        paragraphs=(summary,),
        details=tuple(details),
        callout_title=callout_title,
        callout_body=callout_body,
        callout_tone=callout_tone,
        cta_label=cta_label,
        cta_url=cta_url,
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
    return render_avenqo_email(
        subject=(
            f"You are invited to join {company_name} on AVENQO"
            if is_en
            else f"Invitation à rejoindre {company_name} sur AVENQO"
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
        cta_label=(f"Join {company_name}" if is_en else f"Rejoindre {company_name}"),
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
    is_en = _lang(locale) == "en"
    if is_en:
        return render_avenqo_email(
            subject="Welcome to AVENQO — Your free trial starts today!",
            eyebrow="Free trial · Day 1",
            heading=_greet(locale, first_name),
            badge_text="7-day free trial active",
            paragraphs=(
                "Welcome to AVENQO, your intelligent business analytics and management platform.",
                f"We are delighted to support {company_name} in optimizing operations, analyzing data and simplifying daily work.",
                f"Your 7-day free trial is now active. Discover your {plan_label} plan and tools adapted to {sector_label}.",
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
            locale=locale,
            origin=origin,
            environment=environment,
        )
    return render_avenqo_email(
        subject="Bienvenue chez AVENQO — Votre essai gratuit commence !",
        eyebrow="Essai gratuit · Jour 1",
        heading=_greet(locale, first_name),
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
    specs_fr = {
        "day3": (f"AVENQO — 3 conseils pour {sector_label} ({company_name})", "Essai gratuit · Jour 3", f"Votre essai gratuit {plan_label} progresse bien. Connectez vos outils prioritaires ou importez un fichier pour voir vos indicateurs {sector_label} en temps réel.", "Aucun prélèvement automatique", "Aucun montant ne sera prélevé avant votre confirmation explicite.", "success", "Ouvrir AVENQO", workspace_url),
        "day5": ("AVENQO — Découvrez Global Intelligence & l'Assistant IA", "Essai gratuit · Jour 5", f"Il vous reste 2 jours d'essai gratuit sur {company_name}. Explorez Global Intelligence, Documents & Données et l'Assistant IA adapté à votre métier.", "Rappel important", "Aucune facturation automatique n'est déclenchée à la fin de l'essai.", "info", "Explorer mon espace", workspace_url),
        "j_minus_3": ("AVENQO — Votre essai gratuit se termine dans 3 jours", "Rappel J-3", f"Votre essai gratuit pour {company_name} se termine le {end_date}. Pour poursuivre avec le forfait {plan_label} ({price_label}), confirmez votre choix dans Facturation.", "Consentement explicite requis", "Aucun prélèvement automatique ne sera effectué sans votre accord explicite.", "warning", "Gérer mon abonnement", billing_url),
        "j_minus_1": ("AVENQO — Dernier jour avant la fin de votre essai gratuit", "Rappel J-1", f"Votre essai gratuit pour {company_name} expire demain ({end_date}). Sans confirmation explicite de votre part, aucun montant ne sera prélevé.", "Action requise uniquement si vous continuez", f"Forfait {plan_label} : {price_label} (taxes applicables en sus).", "warning", "Choisir de poursuivre ou non", billing_url),
        "j_0": ("AVENQO — Fin de votre essai gratuit", "Fin d'essai", f"Votre essai gratuit de 7 jours pour {company_name} est terminé. Aucun montant n'a été prélevé. Vos données sont conservées et restent exportables.", "Aucun prélèvement effectué", "Vous pouvez activer votre abonnement ou exporter vos données à tout moment.", "info", "Activer ou refuser l'abonnement", billing_url),
        "activated": (f"AVENQO — Abonnement {plan_label} confirmé", "Abonnement actif", f"Votre abonnement {plan_label} ({price_label}) pour {company_name} est confirmé selon votre autorisation explicite.", "Abonnement actif", "Vos factures et reçus sont disponibles à tout moment dans votre espace Facturation.", "success", "Gérer ma facturation", billing_url),
        "declined": ("AVENQO — Essai terminé sans prélèvement", "Essai clôturé", f"Nous confirmons que l'essai gratuit de {company_name} est clôturé sans aucun prélèvement. Vous pouvez exporter vos données depuis Facturation.", "Zéro frais prélevés", "Vous pourrez réactiver AVENQO à tout moment si vos besoins évoluent.", "info", "Exporter mes données", billing_url),
    }
    specs_en = {
        "day3": (f"AVENQO — 3 tips for {sector_label} ({company_name})", "Free trial · Day 3", f"Your {plan_label} trial is underway. Connect your core tools or import a file to see {sector_label} KPIs live.", "No automatic charge", "No amount will be charged before your explicit confirmation.", "success", "Open AVENQO", workspace_url),
        "day5": ("AVENQO — Discover Global Intelligence & AI Assistant", "Free trial · Day 5", f"You have 2 days remaining on {company_name}. Explore Global Intelligence, Documents & Data and your role-aware AI Assistant.", "Reminder", "No automatic billing occurs at the end of your trial.", "info", "Explore workspace", workspace_url),
        "j_minus_3": ("AVENQO — Your free trial ends in 3 days", "Reminder D-3", f"Your free trial for {company_name} ends on {end_date}. To continue with {plan_label} ({price_label}), please confirm in Billing.", "Explicit consent required", "No automatic charge will occur without your explicit authorization.", "warning", "Manage my subscription", billing_url),
        "j_minus_1": ("AVENQO — Final day of your free trial", "Reminder D-1", f"Your free trial for {company_name} expires tomorrow ({end_date}). Without explicit confirmation, you will not be charged.", "Action needed only if continuing", f"{plan_label} plan: {price_label} (plus applicable taxes).", "warning", "Choose whether to continue", billing_url),
        "j_0": ("AVENQO — Free trial ended", "Trial end", f"Your 7-day free trial for {company_name} has ended. No charge was made. Your data remains preserved and exportable.", "Zero charge made", "You can activate your subscription or export your data at any time.", "info", "Activate or decline", billing_url),
        "activated": (f"AVENQO — {plan_label} subscription confirmed", "Active subscription", f"Your {plan_label} subscription ({price_label}) for {company_name} is confirmed per your explicit consent.", "Subscription active", "Invoices and receipts are available anytime in Billing.", "success", "Manage billing", billing_url),
        "declined": ("AVENQO — Trial closed with no charge", "Trial closed", f"We confirm your free trial for {company_name} is closed with zero charge. You can export your data from Billing.", "Zero charge", "You can reactivate AVENQO anytime in the future.", "info", "Export my data", billing_url),
    }
    table = specs_en if is_en else specs_fr
    subject, eyebrow, body, c_title, c_body, c_tone, cta_lbl, cta_url = table.get(stage, table["j_0"])
    return render_avenqo_email(
        subject=subject,
        eyebrow=eyebrow,
        heading=_greet(locale, first_name),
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
    if is_en:
        return render_avenqo_email(
            subject=f"AVENQO — {'Renewal invoice' if is_renewal else 'Paid invoice'} {invoice_number}",
            eyebrow="Renewal" if is_renewal else "Invoice paid",
            heading=f"{'Subscription renewed' if is_renewal else 'Payment confirmed'} — {company_name}",
            badge_text="Paid",
            paragraphs=(
                f"Your recurring AVENQO subscription for {company_name} has been renewed successfully."
                if is_renewal
                else f"Thank you. Your payment for {company_name} has been confirmed.",
            ),
            details=(("Invoice #", invoice_number), ("Plan", plan_label), ("Billing period", period), ("Subtotal", subtotal), ("Taxes", taxes), ("Total paid", total_paid), ("Status", status_label)),
            cta_label=("View invoice" if hosted_url else None),
            cta_url=hosted_url,
            secondary_note=(f"Download PDF: {pdf_url}" if pdf_url else None),
            locale=locale,
            origin=origin,
            environment=environment,
        )
    return render_avenqo_email(
        subject=f"AVENQO — {'Facture de renouvellement' if is_renewal else 'Facture payée'} {invoice_number}",
        eyebrow="Renouvellement" if is_renewal else "Facture payée",
        heading=f"{'Abonnement renouvelé' if is_renewal else 'Paiement confirmé'} — {company_name}",
        badge_text="Payée",
        paragraphs=(
            f"Votre abonnement récurrent AVENQO pour {company_name} a été renouvelé avec succès."
            if is_renewal
            else f"Merci. Votre paiement pour {company_name} a été confirmé.",
        ),
        details=(("Facture n°", invoice_number), ("Forfait", plan_label), ("Période", period), ("Sous-total", subtotal), ("Taxes", taxes), ("Total payé", total_paid), ("Statut", status_label)),
        cta_label=("Consulter la facture" if hosted_url else None),
        cta_url=hosted_url,
        secondary_note=(f"Télécharger le PDF : {pdf_url}" if pdf_url else None),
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
    return render_avenqo_email(
        subject=(
            f"AVENQO — Subscription cancellation confirmed ({company_name})"
            if is_en
            else f"AVENQO — Confirmation d'annulation d'abonnement ({company_name})"
        ),
        eyebrow=("Cancellation" if is_en else "Annulation"),
        heading=_greet(locale, first_name),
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


def build_security_alert_email(
    *,
    locale: str = "fr",
    first_name: str,
    company_name: str,
    event_summary: str,
    action_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    return render_avenqo_email(
        subject=("AVENQO — Security notification" if is_en else "AVENQO — Notification de sécurité"),
        eyebrow=("Security" if is_en else "Sécurité"),
        heading=_greet(locale, first_name),
        paragraphs=(
            event_summary,
            (
                f"If this activity on {company_name} was not authorized by you, please secure your account immediately."
                if is_en
                else f"Si cette action sur {company_name} n'a pas été autorisée par vous, veuillez sécuriser votre compte immédiatement."
            ),
        ),
        callout_title=("Account protection" if is_en else "Protection du compte"),
        callout_body=(
            "Review your security settings and active sessions in AVENQO."
            if is_en
            else "Vérifiez vos paramètres de sécurité et vos sessions actives dans AVENQO."
        ),
        callout_tone="warning",
        cta_label=("Review security settings" if is_en else "Vérifier ma sécurité"),
        cta_url=action_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_support_confirmation_email(
    *,
    locale: str = "fr",
    first_name: str,
    company_name: str,
    ticket_subject: str,
    message_summary: str,
    portal_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    return render_avenqo_email(
        subject=(
            f"AVENQO Support — We received your request: {ticket_subject}"
            if is_en
            else f"Assistance AVENQO — Demande reçue : {ticket_subject}"
        ),
        eyebrow=("Support" if is_en else "Assistance"),
        heading=_greet(locale, first_name),
        paragraphs=(
            (
                f"Thank you for contacting AVENQO Support for {company_name}. Our team has received your message and will reply shortly."
                if is_en
                else f"Merci d'avoir contacté l'équipe d'assistance AVENQO pour {company_name}. Nous avons bien reçu votre demande et vous répondrons rapidement."
            ),
            message_summary,
        ),
        details=(
            ("Company" if is_en else "Entreprise", company_name),
            ("Subject" if is_en else "Objet", ticket_subject),
        ),
        cta_label=("Open AVENQO" if is_en else "Ouvrir mon espace AVENQO"),
        cta_url=portal_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )


def build_workspace_ready_email(
    *,
    locale: str = "fr",
    first_name: str,
    company_name: str,
    action_url: str,
    origin: str | None = None,
    environment: str | None = None,
) -> tuple[str, str, str]:
    is_en = _lang(locale) == "en"
    return render_avenqo_email(
        subject=(
            f"AVENQO — Your workspace for {company_name} is ready"
            if is_en
            else f"AVENQO — Votre espace {company_name} est prêt pour la signature"
        ),
        eyebrow=("Account ready" if is_en else "Espace prêt"),
        heading=_greet(locale, first_name),
        badge_text=("Ready" if is_en else "Disponible"),
        paragraphs=(
            (
                f"We are pleased to let you know that email delivery and one-time signature codes are now active for {company_name}."
                if is_en
                else f"Nous avons le plaisir de vous informer que l'envoi des courriels et des codes de signature à usage unique est désormais actif pour {company_name}."
            ),
            (
                "You can now sign in safely to review your agreements, request your verification codes by email, and launch your 7-day free trial whenever you are ready."
                if is_en
                else "Vous pouvez vous connecter en toute sécurité afin de consulter vos contrats, recevoir vos codes de vérification par courriel et démarrer votre essai gratuit de 7 jours lorsque vous serez prêt."
            ),
        ),
        callout_title=("No charge without your explicit consent" if is_en else "Aucun prélèvement sans votre accord explicite"),
        callout_body=(
            "No contract has been signed and no payment has been charged on your behalf."
            if is_en
            else "Aucun contrat n'a été signé et aucun paiement n'a été effectué à votre place."
        ),
        callout_tone="success",
        cta_label=("Access my workspace" if is_en else "Accéder à mon espace"),
        cta_url=action_url,
        locale=locale,
        origin=origin,
        environment=environment,
    )
