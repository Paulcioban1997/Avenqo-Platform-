"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  CreditCard,
  Download,
  Lock,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  User as UserIcon,
  Bell,
  Sliders,
  Users,
  EyeOff,
  Settings2,
  Plug,
  FileCheck2,
} from "lucide-react";
import { CHECKOUT_CONSENT_LABELS, OPTIONAL_CHECKOUT_CONSENTS } from "@/lib/i18n/checkout-consents-copy";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";
import { trialConsentCopy } from "@/lib/i18n/trial-consent-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { CompanyAiAnalysisSettings } from "@/components/settings/company-ai-analysis-settings";
import { CompanySectorSettings } from "@/components/settings/company-sector-settings";
import { BrandingSettingsView } from "@/components/settings/branding-settings-view";
import { ThemeCatalogExplorer } from "@/components/settings/theme-catalog-explorer";

export type SettingsSectionId =
  | "profile"
  | "company"
  | "preferences"
  | "ai"
  | "notifications"
  | "security"
  | "team"
  | "privacy"
  | "subscription"
  | "account";

export interface AccountSettingsData {
  profile: {
    id: string;
    email: string;
    first_name: string;
    last_name: string;
    phone: string;
    job_title: string;
    department: string;
    role: string;
    is_platform_admin: boolean;
  };
  company: {
    id: string;
    name: string;
    slug: string;
    email: string;
    billing_email: string;
    phone: string;
    website: string;
    city: string;
    country: string;
    timezone: string;
    public_description: string;
    sector_code: string | null;
    subsector_code: string | null;
    industry: string;
    ai_analysis_mode: string;
    status: string;
    company_logo_url: string;
    company_emblem_url: string;
    logo_placement: "header" | "sidebar" | "both" | string;
    closure_request: Record<string, unknown> | null;
  };
  preferences: {
    preferred_language: string;
    display_currency: string;
    currency_code: string;
    timezone: string;
    theme_id: string | null;
    mode: string;
  };
  notifications: {
    transactions: boolean;
    deliveries: boolean;
    alerts: boolean;
    appointments: boolean;
    emails: boolean;
  };
  marketing_consents?: { marketing_email: boolean; marketing_sms: boolean };
  privacy: {
    ai_access_datasets: boolean;
    ai_access_documents: boolean;
    ai_access_transactions: boolean;
    retention_days: number;
  };
  security: {
    mfa_enabled: boolean;
    active_sessions_count: number;
  };
  subscription: {
    plan_code: string;
    status: string;
    cancel_at_period_end: boolean;
    current_period_end: string | null;
    acquired_monthly_ai_credits: number | null;
    is_legacy_schedule: boolean;
    has_stripe_subscription: boolean;
  };
}

export const SETTINGS_SECTIONS: Array<{
  id: SettingsSectionId;
  fr: string;
  en: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "profile", fr: "Mon profil", en: "My profile", icon: UserIcon },
  { id: "company", fr: "Mon entreprise", en: "My company", icon: Building2 },
  { id: "preferences", fr: "Préférences", en: "Preferences", icon: Sliders },
  { id: "ai", fr: "Intelligence artificielle", en: "Artificial intelligence", icon: Sparkles },
  { id: "notifications", fr: "Notifications", en: "Notifications", icon: Bell },
  { id: "security", fr: "Sécurité", en: "Security", icon: ShieldCheck },
  { id: "team", fr: "Équipe et permissions", en: "Team & permissions", icon: Users },
  { id: "privacy", fr: "Confidentialité", en: "Privacy", icon: EyeOff },
  { id: "subscription", fr: "Abonnement", en: "Subscription", icon: CreditCard },
  { id: "account", fr: "Gestion du compte", en: "Account management", icon: Settings2 },
];

export function AccountSettingsShell({
  activeSection,
  onSelectSection,
  securityExtra,
  isAdminOrOwner,
  activeModulesCount,
  moduleLimit,
}: {
  activeSection: SettingsSectionId;
  onSelectSection: (section: SettingsSectionId) => void;
  securityExtra?: React.ReactNode;
  isAdminOrOwner: boolean;
  activeModulesCount: number;
  moduleLimit: number | null;
}) {
  const { locale } = useLocale();
  const trialConsent = trialConsentCopy(locale);
  const tx = (french: string, english: string) => globalV3Text(locale, french, english);

  const [data, setData] = useState<AccountSettingsData | null>(null);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const [profileForm, setProfileForm] = useState({ first_name: "", last_name: "", phone: "", job_title: "", department: "" });
  const [companyForm, setCompanyForm] = useState({
    name: "",
    phone: "",
    website: "",
    city: "",
    country: "",
    timezone: "",
    billing_email: "",
    public_description: "",
  });
  const [notifForm, setNotifForm] = useState({
    transactions: true,
    deliveries: true,
    alerts: true,
    appointments: true,
    emails: true,
  });
  const [marketingForm, setMarketingForm] = useState({ marketing_email: false, marketing_sms: false });
  const [privacyForm, setPrivacyForm] = useState({
    ai_access_datasets: false,
    ai_access_documents: false,
    ai_access_transactions: false,
    retention_days: 365,
  });
  const [pwForm, setPwForm] = useState({ current_password: "", new_password: "", revoke_other_sessions: true });
  const [exportFormat, setExportFormat] = useState<"csv" | "json">("csv");
  const [logoPlacement, setLogoPlacement] = useState<"header" | "sidebar" | "both">("both");
  const logoInputRef = useRef<HTMLInputElement>(null);

  const [deleteUserOpen, setDeleteUserOpen] = useState(false);
  const [deleteUserForm, setDeleteUserForm] = useState({ current_password: "", confirmation_text: "" });
  const [closeCoOpen, setCloseCoOpen] = useState(false);
  const [closeCoForm, setCloseCoForm] = useState({ current_password: "", confirmation_company_name: "", confirm_consequences: false });

  const loadAccountSettings = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/account/settings", { cache: "no-store" });
      if (!res.ok) return;
      const snap = (await res.json()) as AccountSettingsData;
      setData(snap);
      setProfileForm({
        first_name: snap.profile.first_name || "",
        last_name: snap.profile.last_name || "",
        phone: snap.profile.phone || "",
        job_title: snap.profile.job_title || "",
        department: snap.profile.department || "",
      });
      setCompanyForm({
        name: snap.company.name || "",
        phone: snap.company.phone || "",
        website: snap.company.website || "",
        city: snap.company.city || "",
        country: snap.company.country || "",
        timezone: snap.company.timezone || "",
        billing_email: snap.company.billing_email || "",
        public_description: snap.company.public_description || "",
      });
      setLogoPlacement(
        snap.company.logo_placement === "header" || snap.company.logo_placement === "sidebar"
          ? snap.company.logo_placement
          : "both",
      );
      setNotifForm(snap.notifications);
      setMarketingForm(snap.marketing_consents ?? { marketing_email: false, marketing_sms: false });
      setPrivacyForm(snap.privacy);
    } catch {
      // Keep rendering gracefully when optional endpoint is unavailable in isolated unit tests.
    }
  }, []);

  useEffect(() => {
    void loadAccountSettings();
  }, [loadAccountSettings]);

  const showResult = (ok: boolean, okMsg: string, errMsg: string) => {
    setNotice({ type: ok ? "ok" : "err", text: ok ? okMsg : errMsg });
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/profile", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profileForm),
      });
      showResult(res.ok, tx("Profil enregistré.", "Profile saved."), tx("Impossible d'enregistrer le profil.", "Could not save profile."));
      if (res.ok) await loadAccountSettings();
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/company", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(companyForm),
      });
      showResult(res.ok, tx("Entreprise mise à jour.", "Company updated."), tx("Impossible de mettre à jour l'entreprise.", "Could not update company."));
      if (res.ok) await loadAccountSettings();
    } finally {
      setBusy(false);
    }
  };

  const persistBrandingLogo = async (logoUrl: string, placement = logoPlacement) => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/onboarding/branding", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company_logo_url: logoUrl, logo_placement: placement }),
      });
      if (res.ok) {
        const saved = await res.json();
        window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: saved }));
        await loadAccountSettings();
        showResult(true, logoUrl ? tx("Logo enregistré et appliqué à votre espace.", "Logo saved and applied to your workspace.") : tx("Logo supprimé.", "Logo removed."), "");
      } else {
        showResult(false, "", tx("Échec de la mise à jour du logo.", "Failed to update logo."));
      }
    } finally {
      setBusy(false);
    }
  };

  const handleLogoFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      showResult(false, "", tx("L'image ne doit pas dépasser 5 Mo.", "Image must be 5 MB or less."));
      return;
    }
    setBusy(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await apiFetch("/api/v1/onboarding/upload-asset?kind=logo", {
        method: "POST",
        headers: getAuthHeaders(),
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        showResult(false, "", err?.detail || tx("Format non autorisé (PNG, JPEG, WebP uniquement).", "Unsupported format (PNG, JPEG, WebP only)."));
        return;
      }
      const uploaded = await res.json();
      await persistBrandingLogo(uploaded.asset_url, logoPlacement);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleSaveNotifications = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/notifications", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(notifForm),
      });
      showResult(res.ok, tx("Préférences de notification enregistrées.", "Notification preferences saved."), tx("Échec de l'enregistrement.", "Failed to save."));
      if (res.ok) await loadAccountSettings();
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMarketingConsents = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/marketing-consents", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(marketingForm),
      });
      showResult(res.ok, tx("Préférences de notification enregistrées.", "Notification preferences saved."), tx("Échec de l’enregistrement.", "Failed to save."));
      if (res.ok) await loadAccountSettings();
    } catch {
      showResult(false, "", tx("Échec de l’enregistrement.", "Failed to save."));
    } finally {
      setBusy(false);
    }
  };

  const handleSavePrivacy = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/privacy", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(privacyForm),
      });
      showResult(res.ok, tx("Autorisations de confidentialité enregistrées.", "Privacy settings saved."), tx("Échec de l'enregistrement.", "Failed to save."));
      if (res.ok) await loadAccountSettings();
    } finally {
      setBusy(false);
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(pwForm),
      });
      const err = !res.ok ? await res.json().catch(() => null) : null;
      showResult(
        res.ok,
        tx("Mot de passe mis à jour.", "Password updated."),
        err?.detail || tx("Impossible de modifier le mot de passe.", "Could not change password."),
      );
      if (res.ok) setPwForm({ current_password: "", new_password: "", revoke_other_sessions: true });
    } finally {
      setBusy(false);
    }
  };

  const handleAutoRenewToggle = async (action: "cancel" | "reactivate") => {
    if (action === "reactivate" && data?.subscription.status === "trialing" && !window.confirm(trialConsent.confirm)) return;
    setBusy(true);
    try {
      const res = await apiFetch(`/api/v1/billing/${action}`, { method: "POST" });
      const err = !res.ok ? await res.json().catch(() => null) : null;
      showResult(
        res.ok,
        action === "cancel"
          ? tx("Renouvellement automatique désactivé. Votre accès reste actif jusqu'à la fin de la période.", "Auto-renewal disabled. Access continues until period end.")
          : tx("Renouvellement automatique réactivé.", "Auto-renewal reactivated."),
        err?.detail || tx("Action impossible sur cet abonnement.", "Action unavailable for this subscription."),
      );
      if (res.ok) await loadAccountSettings();
    } finally {
      setBusy(false);
    }
  };

  const handleExportData = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ format: exportFormat }),
      });
      if (!res.ok) {
        showResult(false, "", tx("Échec de l'exportation.", "Export failed."));
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `avenqo-export.${exportFormat}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showResult(true, tx("Exportation téléchargée.", "Export downloaded."), "");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/delete-user", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(deleteUserForm),
      });
      if (res.ok) {
        window.location.href = "/login";
        return;
      }
      const err = await res.json().catch(() => null);
      showResult(false, "", err?.detail || tx("Suppression impossible.", "Deletion failed."));
    } finally {
      setBusy(false);
    }
  };

  const handleCloseCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/account/close-company", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(closeCoForm),
      });
      if (res.ok) {
        window.location.href = "/login";
        return;
      }
      const err = await res.json().catch(() => null);
      showResult(false, "", err?.detail || tx("Fermeture impossible.", "Closure failed."));
    } finally {
      setBusy(false);
    }
  };

  const cardCls = "rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs dark:border-cyan-400/15 dark:bg-[#0B132B]/90";
  const inputCls = "w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:border-[#0076FF] focus:outline-none dark:border-white/10 dark:bg-slate-950/70 dark:text-white";
  const labelCls = "mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300";

  const renewalDateStr = data?.subscription.current_period_end
    ? new Date(data.subscription.current_period_end).toLocaleDateString(locale)
    : "—";

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[240px_1fr]">
      {/* Left inner navigation matching Maquette 09 */}
      <aside className="rounded-2xl border border-slate-200/80 bg-white p-3 dark:border-cyan-400/15 dark:bg-[#081226]/90 lg:self-start">
        <nav className="space-y-1" aria-label={tx("Sections des paramètres", "Settings sections")}>
          {SETTINGS_SECTIONS.filter((sec) => {
            if (!isAdminOrOwner && ["company", "ai", "team", "privacy", "subscription"].includes(sec.id)) {
              return false;
            }
            return true;
          }).map((sec) => {
            const Icon = sec.icon;
            const active = activeSection === sec.id;
            return (
              <button
                key={sec.id}
                type="button"
                data-testid={`settings-tab-${sec.id}`}
                onClick={() => onSelectSection(sec.id)}
                className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs font-semibold transition ${
                  active
                    ? "bg-gradient-to-r from-[#0076FF]/20 to-cyan-500/15 text-[#0076FF] ring-1 ring-cyan-400/30 dark:text-cyan-200"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/[0.05]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{tx(sec.fr, sec.en)}</span>
              </button>
            );
          })}
          {isAdminOrOwner && (
            <div className="mt-2 space-y-1 border-t border-slate-200/70 pt-2 dark:border-white/10">
              <Link
                href="/connections"
                className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-xs font-semibold text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/[0.05]"
              >
                <Plug className="h-4 w-4 shrink-0 text-[#0076FF] dark:text-[#00D4FF]" />
                <span className="truncate">{tx("Connexions et synchros", "Connections & syncs")}</span>
              </Link>
              <Link
                href="/settings/contracts"
                className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-xs font-semibold text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/[0.05]"
              >
                <FileCheck2 className="h-4 w-4 shrink-0 text-[#0076FF] dark:text-[#00D4FF]" />
                <span className="truncate">{tx("Contrats et documents légaux", "Contracts & legal docs")}</span>
              </Link>
            </div>
          )}
        </nav>
      </aside>

      {/* Main content area */}
      <div className="space-y-5">
        {notice && (
          <div
            role="status"
            className={`flex items-center gap-2 rounded-xl border px-4 py-3 text-sm ${
              notice.type === "ok"
                ? "border-emerald-300/60 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200"
                : "border-rose-300/60 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
            }`}
          >
            {notice.type === "ok" ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <AlertTriangle className="h-4 w-4 shrink-0" />}
            <span>{notice.text}</span>
          </div>
        )}

        {activeSection === "profile" && (
          <form onSubmit={(e) => void handleSaveProfile(e)} className={`${cardCls} space-y-4`}>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Mon profil", "My profile")}</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div><label className={labelCls}>{tx("Prénom", "First name")}</label><input className={inputCls} value={profileForm.first_name} onChange={(e) => setProfileForm((p) => ({ ...p, first_name: e.target.value }))} /></div>
              <div><label className={labelCls}>{tx("Nom", "Last name")}</label><input className={inputCls} value={profileForm.last_name} onChange={(e) => setProfileForm((p) => ({ ...p, last_name: e.target.value }))} /></div>
              <div><label className={labelCls}>{tx("Poste", "Job title")}</label><input className={inputCls} value={profileForm.job_title} onChange={(e) => setProfileForm((p) => ({ ...p, job_title: e.target.value }))} /></div>
              <div><label className={labelCls}>{tx("Département", "Department")}</label><input className={inputCls} value={profileForm.department} onChange={(e) => setProfileForm((p) => ({ ...p, department: e.target.value }))} /></div>
              <div><label className={labelCls}>{tx("Téléphone", "Phone")}</label><input className={inputCls} value={profileForm.phone} onChange={(e) => setProfileForm((p) => ({ ...p, phone: e.target.value }))} /></div>
              <div><label className={labelCls}>{tx("Courriel (lecture seule)", "Email (read-only)")}</label><input className={inputCls} value={data?.profile.email || ""} disabled /></div>
            </div>
            <button type="submit" disabled={busy} className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
              {tx("Enregistrer le profil", "Save profile")}
            </button>
          </form>
        )}

        {activeSection === "company" && (
          <div className="space-y-5">
            {/* Dedicated Company Logo Card */}
            <div className={`${cardCls} space-y-4`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Logo de votre entreprise", "Company logo")}</h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {tx("PNG, JPEG ou WebP (max 5 Mo, redimensionné automatiquement). Affiché immédiatement dans votre espace Avenqo.", "PNG, JPEG, or WebP (max 5 MB, automatically resized). Displayed immediately in your Avenqo workspace.")}
                  </p>
                </div>
                {data?.company.company_logo_url ? (
                  <img
                    src={data.company.company_logo_url}
                    alt={tx("Logo entreprise", "Company logo")}
                    data-testid="settings-company-logo-preview"
                    className="h-14 w-14 rounded-xl border border-cyan-400/30 bg-slate-950/40 object-contain p-1.5"
                  />
                ) : (
                  <div className="flex h-14 w-14 items-center justify-center rounded-xl border border-dashed border-slate-300 text-xs text-slate-400 dark:border-white/20">
                    {tx("Aucun", "None")}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <input
                  ref={logoInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={(e) => void handleLogoFileChange(e)}
                />
                {isAdminOrOwner && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => logoInputRef.current?.click()}
                      className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white disabled:opacity-50"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>{tx("Ajouter / remplacer le logo", "Upload / replace logo")}</span>
                    </button>
                    {data?.company.company_logo_url && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void persistBrandingLogo("", logoPlacement)}
                        className="rounded-xl border border-rose-400/50 px-3 py-2 text-xs font-semibold text-rose-600 hover:bg-rose-50 dark:text-rose-300 dark:hover:bg-rose-500/10"
                      >
                        {tx("Supprimer le logo", "Remove logo")}
                      </button>
                    )}
                    <select
                      value={logoPlacement}
                      onChange={(e) => {
                        const val = e.target.value === "header" || e.target.value === "sidebar" ? e.target.value : "both";
                        setLogoPlacement(val);
                        if (data?.company.company_logo_url) {
                          void persistBrandingLogo(data.company.company_logo_url, val);
                        }
                      }}
                      className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 dark:border-white/10 dark:bg-slate-950/70 dark:text-white"
                    >
                      <option value="both">{tx("En-tête et barre latérale", "Header & sidebar")}</option>
                      <option value="header">{tx("En-tête uniquement", "Header only")}</option>
                      <option value="sidebar">{tx("Barre latérale uniquement", "Sidebar only")}</option>
                    </select>
                  </>
                )}
              </div>
            </div>

            <form onSubmit={(e) => void handleSaveCompany(e)} className={`${cardCls} space-y-4`}>
              <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Informations commerciales", "Company information")}</h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <div><label className={labelCls}>{tx("Nom de l'entreprise", "Company name")}</label><input className={inputCls} value={companyForm.name} onChange={(e) => setCompanyForm((p) => ({ ...p, name: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Courriel facturation", "Billing email")}</label><input className={inputCls} value={companyForm.billing_email} onChange={(e) => setCompanyForm((p) => ({ ...p, billing_email: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Téléphone", "Phone")}</label><input className={inputCls} value={companyForm.phone} onChange={(e) => setCompanyForm((p) => ({ ...p, phone: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Site web", "Website")}</label><input className={inputCls} value={companyForm.website} onChange={(e) => setCompanyForm((p) => ({ ...p, website: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Ville", "City")}</label><input className={inputCls} value={companyForm.city} onChange={(e) => setCompanyForm((p) => ({ ...p, city: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Pays", "Country")}</label><input className={inputCls} value={companyForm.country} onChange={(e) => setCompanyForm((p) => ({ ...p, country: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Fuseau horaire", "Timezone")}</label><input className={inputCls} value={companyForm.timezone} onChange={(e) => setCompanyForm((p) => ({ ...p, timezone: e.target.value }))} disabled={!isAdminOrOwner} /></div>
                <div><label className={labelCls}>{tx("Description publique", "Public description")}</label><input className={inputCls} value={companyForm.public_description} onChange={(e) => setCompanyForm((p) => ({ ...p, public_description: e.target.value }))} disabled={!isAdminOrOwner} /></div>
              </div>
              {isAdminOrOwner && (
                <button type="submit" disabled={busy} className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
                  {tx("Enregistrer l'entreprise", "Save company")}
                </button>
              )}
            </form>

            <CompanySectorSettings />
          </div>
        )}

        {activeSection === "preferences" && (
          <div className="space-y-5">
            <div className={`${cardCls} space-y-3`}>
              <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Préférences générales", "General preferences")}</h2>
              <div className="grid gap-4 sm:grid-cols-3 text-sm">
                <div className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                  <div className="text-xs text-slate-500">{tx("Langue", "Language")}</div>
                  <div className="mt-1 font-bold text-slate-900 dark:text-white">{locale.toUpperCase()}</div>
                </div>
                <div className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                  <div className="text-xs text-slate-500">{tx("Devise d'affichage", "Display currency")}</div>
                  <div className="mt-1 font-bold text-slate-900 dark:text-white">{data?.preferences.display_currency || "CAD"}</div>
                </div>
                <div className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                  <div className="text-xs text-slate-500">{tx("Fuseau horaire", "Timezone")}</div>
                  <div className="mt-1 font-bold text-slate-900 dark:text-white">{data?.preferences.timezone || "UTC"}</div>
                </div>
              </div>
            </div>
            <div className={cardCls}>
              {isAdminOrOwner ? <BrandingSettingsView /> : <ThemeCatalogExplorer />}
            </div>
          </div>
        )}

        {activeSection === "ai" && (
          <div className="space-y-5">
            <CompanyAiAnalysisSettings />
          </div>
        )}

        {activeSection === "notifications" && (
          <div className={`${cardCls} space-y-4`}>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Notifications", "Notifications")}</h2>
            <div className="space-y-2.5">
              {(
                [
                  ["transactions", tx("Transactions et ventes", "Transactions & sales")],
                  ["deliveries", tx("Livraisons et expéditions", "Deliveries & shipments")],
                  ["alerts", tx("Alertes opérationnelles", "Operational alerts")],
                  ["appointments", tx("Rendez-vous", "Appointments")],
                  ["emails", tx("Notifications par courriel", "Email notifications")],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 px-4 py-3 text-sm dark:border-white/10">
                  <span className="font-medium text-slate-800 dark:text-slate-100">{label}</span>
                  <input
                    type="checkbox"
                    checked={notifForm[key]}
                    onChange={(e) => setNotifForm((p) => ({ ...p, [key]: e.target.checked }))}
                    className="h-4 w-4 accent-[#0076FF]"
                  />
                </label>
              ))}
            </div>
            <button type="button" disabled={busy} onClick={() => void handleSaveNotifications()} className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
              {tx("Enregistrer les notifications", "Save notifications")}
            </button>
            {CHECKOUT_CONSENT_LABELS[locale] && data?.marketing_consents && (
              <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-white/10">
                {OPTIONAL_CHECKOUT_CONSENTS.map((key, index) => (
                  <label key={key} className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm dark:border-white/10">
                    <span className="font-medium text-slate-800 dark:text-slate-100">{CHECKOUT_CONSENT_LABELS[locale][index + 4]}</span>
                    <input type="checkbox" checked={marketingForm[key]} disabled={busy}
                      onChange={e => setMarketingForm(previous => ({ ...previous, [key]: e.target.checked }))}
                      className="h-4 w-4 accent-[#0076FF]" />
                  </label>
                ))}
                <button type="button" disabled={busy} onClick={() => void handleSaveMarketingConsents()}
                  className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
                  {tx("Enregistrer les préférences", "Save preferences")}
                </button>
              </div>
            )}
          </div>
        )}

        {activeSection === "security" && (
          <div className="space-y-5">
            <div className={`${cardCls} grid gap-4 sm:grid-cols-2`}>
              <div>
                <div className="text-xs font-semibold uppercase text-slate-400">{tx("Double authentification (MFA)", "Two-factor authentication (MFA)")}</div>
                <div className="mt-1 flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
                  <ShieldCheck className={`h-4 w-4 ${data?.security.mfa_enabled ? "text-emerald-400" : "text-amber-400"}`} />
                  <span>{data?.security.mfa_enabled ? tx("Activée", "Enabled") : tx("Non activée", "Disabled")}</span>
                </div>
                <Link href="/security" className="mt-2 inline-block text-xs font-semibold text-cyan-600 hover:underline dark:text-cyan-400">
                  {tx("Configurer MFA et sessions →", "Configure MFA & sessions →")}
                </Link>
              </div>
              <div>
                <div className="text-xs font-semibold uppercase text-slate-400">{tx("Sessions actives", "Active sessions")}</div>
                <div className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">{data?.security.active_sessions_count ?? "—"}</div>
              </div>
            </div>

            <form onSubmit={(e) => void handlePasswordChange(e)} className={`${cardCls} space-y-4`}>
              <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900 dark:text-white">
                <Lock className="h-5 w-5 text-[#0076FF]" />
                <span>{tx("Changer le mot de passe", "Change password")}</span>
              </h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <div><label className={labelCls}>{tx("Mot de passe actuel", "Current password")}</label><input type="password" className={inputCls} value={pwForm.current_password} onChange={(e) => setPwForm((p) => ({ ...p, current_password: e.target.value }))} required /></div>
                <div><label className={labelCls}>{tx("Nouveau mot de passe (min. 10 car.)", "New password (min. 10 chars)")}</label><input type="password" minLength={10} className={inputCls} value={pwForm.new_password} onChange={(e) => setPwForm((p) => ({ ...p, new_password: e.target.value }))} required /></div>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                <input type="checkbox" checked={pwForm.revoke_other_sessions} onChange={(e) => setPwForm((p) => ({ ...p, revoke_other_sessions: e.target.checked }))} className="accent-[#0076FF]" />
                <span>{tx("Révoquer les autres sessions actives", "Revoke other active sessions")}</span>
              </label>
              <button type="submit" disabled={busy} className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
                {tx("Mettre à jour le mot de passe", "Update password")}
              </button>
            </form>

            {securityExtra}
          </div>
        )}

        {activeSection === "team" && (
          <div className={`${cardCls} space-y-4`}>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Équipe et permissions", "Team & permissions")}</h2>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {tx(
                `Modules actifs : ${activeModulesCount}${moduleLimit ? ` / ${moduleLimit}` : ""}. Gérez les rôles, les accès par module et la hiérarchie dans l'espace Équipe.`,
                `Active modules: ${activeModulesCount}${moduleLimit ? ` / ${moduleLimit}` : ""}. Manage roles, module access, and hierarchy inside the Team workspace.`,
              )}
            </p>
            <div className="flex flex-wrap gap-3">
              <Link href="/employees" className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white">
                {tx("Ouvrir l'espace Équipe", "Open Team workspace")}
              </Link>
              <Link href="/workspace/modules" className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-800 dark:border-white/15 dark:text-white">
                {tx("Gérer les modules", "Manage modules")}
              </Link>
            </div>
          </div>
        )}

        {activeSection === "privacy" && (
          <div className={`${cardCls} space-y-4`}>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Confidentialité & autorisations IA", "Privacy & AI data permissions")}</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {tx("Aucun accès IA sans consentement explicite de votre entreprise.", "No AI data access without explicit company consent.")}
            </p>
            <div className="space-y-2.5">
              {(
                [
                  ["ai_access_datasets", tx("Autoriser l'IA à lire les datasets importés", "Allow AI access to imported datasets")],
                  ["ai_access_documents", tx("Autoriser l'IA à analyser les documents OCR", "Allow AI access to OCR documents")],
                  ["ai_access_transactions", tx("Autoriser l'IA à analyser les transactions", "Allow AI access to transactions")],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 px-4 py-3 text-sm dark:border-white/10">
                  <span className="font-medium text-slate-800 dark:text-slate-100">{label}</span>
                  <input
                    type="checkbox"
                    disabled={!isAdminOrOwner}
                    checked={privacyForm[key]}
                    onChange={(e) => setPrivacyForm((p) => ({ ...p, [key]: e.target.checked }))}
                    className="h-4 w-4 accent-[#0076FF]"
                  />
                </label>
              ))}
            </div>
            <div>
              <label className={labelCls}>{tx("Durée de conservation numérique (jours)", "Digital retention period (days)")}</label>
              <input
                type="number"
                min={30}
                max={3650}
                disabled={!isAdminOrOwner}
                className={`${inputCls} max-w-xs`}
                value={privacyForm.retention_days}
                onChange={(e) => setPrivacyForm((p) => ({ ...p, retention_days: Number(e.target.value) || 365 }))}
              />
            </div>
            {isAdminOrOwner && (
              <button type="button" disabled={busy} onClick={() => void handleSavePrivacy()} className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
                {tx("Enregistrer la confidentialité", "Save privacy settings")}
              </button>
            )}
          </div>
        )}

        {(activeSection === "subscription" || activeSection === "account") && (
          <div className="space-y-5">
            {/* Abonnement actuel card (Maquette 09) */}
            <div className={`${cardCls} space-y-4`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{tx("Abonnement actuel", "Current subscription")}</p>
                  <div className="mt-1 flex items-center gap-2">
                    <span className="text-2xl font-extrabold capitalize text-slate-900 dark:text-white">
                      {data?.subscription.plan_code || "—"}
                    </span>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${data?.subscription.cancel_at_period_end ? "bg-amber-500/20 text-amber-700 dark:text-amber-300" : "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"}`}>
                      {data?.subscription.cancel_at_period_end ? tx("Résiliation programmée", "Cancellation scheduled") : tx("Actif", "Active")}
                    </span>
                  </div>
                  {data?.subscription.is_legacy_schedule && (
                    <p className="mt-1 text-xs font-semibold text-cyan-600 dark:text-cyan-300">
                      {tx(`Droits acquis préservés (${data.subscription.acquired_monthly_ai_credits?.toLocaleString(locale) ?? "—"} crédits IA/mois)`, `Acquired rights preserved (${data.subscription.acquired_monthly_ai_credits?.toLocaleString(locale) ?? "—"} AI credits/mo)`)}
                    </p>
                  )}
                </div>
                <Link href="/billing/customize" className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white">
                  {tx("Gérer le forfait", "Manage plan")}
                </Link>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-sm dark:border-white/10 dark:bg-slate-950/60">
                <div>
                  <span className="text-xs text-slate-500">
                    {data?.subscription.cancel_at_period_end
                      ? tx("Date effective de résiliation", "Effective cancellation date")
                      : tx("Prochain renouvellement", "Next renewal")}
                  </span>
                  <div className="font-bold text-slate-900 dark:text-white">{renewalDateStr}</div>
                </div>
                {isAdminOrOwner && (
                  data?.subscription.cancel_at_period_end ? (
                    <button type="button" disabled={busy} onClick={() => void handleAutoRenewToggle("reactivate")} className="rounded-xl border border-emerald-400/50 bg-emerald-500/15 px-4 py-2 text-xs font-bold text-emerald-700 dark:text-emerald-200">
                      {data?.subscription.status === "trialing" ? trialConsent.continuePaid : tx("Réactiver le renouvellement automatique", "Reactivate auto-renewal")}
                    </button>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => void handleAutoRenewToggle("cancel")} className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-800 hover:bg-slate-100 dark:border-white/20 dark:text-white dark:hover:bg-white/[0.06]">
                      {tx("Désactiver le renouvellement automatique", "Disable auto-renewal")}
                    </button>
                  )
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {tx("Vous conservez l'accès à votre forfait jusqu'à la fin de la période déjà payée.", "You keep access to your plan until the end of the paid period.")}
              </p>
            </div>

            {activeSection === "account" && (
              <>
                {/* Vos données (Maquette 09) */}
                <div className={`${cardCls} space-y-3`}>
                  <h2 className="text-lg font-bold text-slate-900 dark:text-white">{tx("Vos données", "Your data")}</h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {tx("Exportez une copie de vos données AVENQO autorisées avant fermeture ou archivage.", "Export a copy of your authorized AVENQO data before closing or archiving.")}
                  </p>
                  <div className="flex flex-wrap items-center gap-3">
                    <select value={exportFormat} onChange={(e) => setExportFormat(e.target.value === "json" ? "json" : "csv")} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 dark:border-white/10 dark:bg-slate-950/70 dark:text-white">
                      <option value="csv">{tx("CSV (données structurées)", "CSV (structured data)")}</option>
                      <option value="json">{tx("JSON (archive complète)", "JSON (full archive)")}</option>
                    </select>
                    <button type="button" disabled={busy} onClick={() => void handleExportData()} className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">
                      <Download className="h-3.5 w-3.5" />
                      <span>{tx("Exporter mes données", "Export my data")}</span>
                    </button>
                  </div>
                </div>

                {/* Zone sensible (Maquette 09) */}
                <div className="space-y-4 rounded-2xl border border-rose-400/50 bg-rose-50/40 p-6 dark:border-rose-500/40 dark:bg-rose-950/20">
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-500" />
                    <div>
                      <h2 className="text-base font-bold text-rose-700 dark:text-rose-300">{tx("Zone sensible", "Sensitive zone")}</h2>
                      <p className="text-xs text-rose-700/80 dark:text-rose-200/80">
                        {tx("Ces actions sont distinctes et exigent une réauthentification et une confirmation explicite.", "These actions are distinct and require re-authentication and explicit confirmation.")}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rose-300/40 pt-4 dark:border-rose-500/20">
                    <div>
                      <div className="text-sm font-bold text-slate-900 dark:text-white">{tx("Supprimer mon compte utilisateur", "Delete my user account")}</div>
                      <p className="text-xs text-slate-600 dark:text-slate-300">{tx("Concerne uniquement votre accès personnel.", "Affects only your personal access.")}</p>
                    </div>
                    <button type="button" onClick={() => setDeleteUserOpen(true)} className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/60 px-4 py-2 text-xs font-bold text-rose-700 hover:bg-rose-500/10 dark:text-rose-200">
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>{tx("Supprimer mon compte utilisateur", "Delete my user account")}</span>
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rose-300/40 pt-4 dark:border-rose-500/20">
                    <div>
                      <div className="text-sm font-bold text-slate-900 dark:text-white">{tx("Demander la fermeture de mon entreprise", "Request company closure")}</div>
                      <p className="text-xs text-slate-600 dark:text-slate-300">{tx("Réservé au propriétaire autorisé. Désactive le renouvellement et archive selon les obligations légales.", "Owner only. Disables renewal and archives per legal retention obligations.")}</p>
                    </div>
                    <button type="button" onClick={() => setCloseCoOpen(true)} className="rounded-xl border border-rose-500/60 px-4 py-2 text-xs font-bold text-rose-700 hover:bg-rose-500/10 dark:text-rose-200">
                      {tx("Demander la fermeture de mon entreprise", "Request company closure")}
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* Modal: Delete user account */}
      {deleteUserOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={(e) => void handleDeleteUser(e)} className="w-full max-w-md space-y-4 rounded-2xl border border-rose-500/40 bg-[#0B132B] p-6 text-white shadow-2xl">
            <h3 className="text-lg font-bold text-rose-300">{tx("Confirmer la suppression de votre compte", "Confirm user account deletion")}</h3>
            <p className="text-xs text-slate-300">{tx("Saisissez votre mot de passe actuel et tapez SUPPRIMER.", "Enter your current password and type DELETE.")}</p>
            <input type="password" required placeholder={tx("Mot de passe actuel", "Current password")} className={inputCls} value={deleteUserForm.current_password} onChange={(e) => setDeleteUserForm((p) => ({ ...p, current_password: e.target.value }))} />
            <input type="text" required placeholder="SUPPRIMER / DELETE" className={inputCls} value={deleteUserForm.confirmation_text} onChange={(e) => setDeleteUserForm((p) => ({ ...p, confirmation_text: e.target.value }))} />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setDeleteUserOpen(false)} className="rounded-xl border border-white/20 px-4 py-2 text-xs font-semibold">{tx("Annuler", "Cancel")}</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{tx("Confirmer", "Confirm")}</button>
            </div>
          </form>
        </div>
      )}

      {/* Modal: Close company */}
      {closeCoOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={(e) => void handleCloseCompany(e)} className="w-full max-w-md space-y-4 rounded-2xl border border-rose-500/40 bg-[#0B132B] p-6 text-white shadow-2xl">
            <h3 className="text-lg font-bold text-rose-300">{tx("Fermeture de l'entreprise", "Company closure request")}</h3>
            <p className="text-xs text-slate-300">
              {tx(
                `Saisissez le nom exact (« ${data?.company.name || ""} ») et votre mot de passe propriétaire.`,
                `Enter the exact company name ("${data?.company.name || ""}") and your owner password.`,
              )}
            </p>
            <input type="text" required placeholder={data?.company.name || tx("Nom exact", "Exact name")} className={inputCls} value={closeCoForm.confirmation_company_name} onChange={(e) => setCloseCoForm((p) => ({ ...p, confirmation_company_name: e.target.value }))} />
            <input type="password" required placeholder={tx("Mot de passe actuel", "Current password")} className={inputCls} value={closeCoForm.current_password} onChange={(e) => setCloseCoForm((p) => ({ ...p, current_password: e.target.value }))} />
            <label className="flex items-start gap-2 text-xs text-slate-300">
              <input type="checkbox" required checked={closeCoForm.confirm_consequences} onChange={(e) => setCloseCoForm((p) => ({ ...p, confirm_consequences: e.target.checked }))} className="mt-0.5 accent-rose-500" />
              <span>{tx("Je comprends que l'accès de tous les utilisateurs sera suspendu et que les archives légales sont conservées.", "I understand all users' access will be suspended and legal archives are retained.")}</span>
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setCloseCoOpen(false)} className="rounded-xl border border-white/20 px-4 py-2 text-xs font-semibold">{tx("Annuler", "Cancel")}</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{tx("Demander la fermeture", "Request closure")}</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
