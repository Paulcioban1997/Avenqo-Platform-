"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, ShieldCheck, Sparkles, UserPlus, X } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

type OccupationItem = {
  code: string;
  title: string;
  title_fr: string;
  title_en: string;
  family: string;
};

type RoleProposal = {
  job_title: string;
  archetype: string;
  is_custom_role: boolean;
  home_label: string;
  mobile_first: boolean;
  navigation: Array<{ key: string; href: string; label: string }>;
  kpis: string[];
  quick_actions: string[];
  recurring_missions: string[];
  required_documents: string[];
  recommended_permissions: string[];
  requires_owner_approval: boolean;
  ai_context: string;
  guardrails?: Record<string, boolean>;
};

const PERMISSION_OPTIONS = [
  { key: "data:read", fr: "Consulter ses dossiers assignés", en: "View assigned records" },
  { key: "ai:use", fr: "Utiliser l'assistant Avenqo IA", en: "Use Avenqo AI assistant" },
  { key: "crm:appointments:read", fr: "Consulter le calendrier & rendez-vous", en: "View calendar & appointments" },
  { key: "crm:clients:read", fr: "Consulter les clients autorisés", en: "View authorized clients" },
  { key: "accounting:read", fr: "Consulter les finances (sensible)", en: "View finances (sensitive)" },
  { key: "accounting:write", fr: "Modifier la comptabilité (sensible)", en: "Edit accounting (sensitive)" },
  { key: "marketing:read", fr: "Accéder au marketing", en: "Access marketing" },
  { key: "team:manage", fr: "Administrer les utilisateurs (sensible)", en: "Manage users (sensitive)" },
];

export function WorkforceInviteWizard({
  managers,
  onClose,
  onInvited,
}: {
  managers: Array<{ id: string; first_name: string; last_name: string; job_title?: string }>;
  onClose: () => void;
  onInvited: (result: { email: string; setup_code: string; accept_url: string }) => void;
}) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [occupationCode, setOccupationCode] = useState<string | null>(null);
  const [department, setDepartment] = useState("");
  const [workplace, setWorkplace] = useState("");
  const [managerUserId, setManagerUserId] = useState("");
  const [responsibilitiesText, setResponsibilitiesText] = useState("");
  const [role, setRole] = useState("user");
  // Sensitive permissions (finance, admin, user mgmt) UNCHECKED by default!
  const [approvedPermissions, setApprovedPermissions] = useState<string[]>(["data:read"]);

  const [occupations, setOccupations] = useState<OccupationItem[]>([]);
  const [showDropdown, setShowDropdown] = useState(false);
  const [preview, setPreview] = useState<RoleProposal | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const timer = setTimeout(async () => {
      const qs = new URLSearchParams({ q: jobTitle, locale: isFr ? "fr" : "en", limit: "20" });
      const res = await apiFetch(`/api/v1/workforce/occupations?${qs.toString()}`).catch(() => null);
      if (!active || !res || !res.ok) return;
      const data = await res.json().catch(() => null);
      if (active && Array.isArray(data?.items)) setOccupations(data.items);
    }, 180);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [jobTitle, isFr]);

  const togglePerm = (key: string) => {
    setApprovedPermissions((prev) =>
      prev.includes(key) ? prev.filter((p) => p !== key) : [...prev, key],
    );
  };

  const handlePreview = async () => {
    if (!jobTitle.trim()) {
      setError(isFr ? "Indiquez un poste (catalogue ou saisie libre)." : "Enter a job title.");
      return;
    }
    setError("");
    setAnalyzing(true);
    try {
      const responsibilities = responsibilitiesText
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await apiFetch("/api/v1/workforce/analyze-role", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_title: jobTitle.trim(),
          department: department.trim() || null,
          workplace: workplace.trim() || null,
          responsibilities,
          language: isFr ? "fr" : "en",
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setError(err.detail || (isFr ? "Impossible d'analyser ce poste." : "Could not analyze role."));
        return;
      }
      setPreview(await res.json());
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!firstName.trim() || !lastName.trim() || !email.trim() || !jobTitle.trim()) {
      setError(isFr ? "Remplissez prénom, nom, courriel et poste." : "Fill in first name, last name, email, and role.");
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      const responsibilities = responsibilitiesText
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await apiFetch("/api/v1/workforce/collaborators", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          first_name: firstName.trim(),
          last_name: lastName.trim(),
          email: email.trim().toLowerCase(),
          job_title: jobTitle.trim(),
          occupation_code: occupationCode,
          department: department.trim() || null,
          workplace: workplace.trim() || null,
          manager_user_id: managerUserId || null,
          responsibilities,
          approved_permissions: approvedPermissions,
          role,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || (isFr ? "Invitation refusée." : "Invitation rejected."));
        return;
      }
      onInvited({
        email: data.email,
        setup_code: data.setup_code,
        accept_url: data.accept_url,
      });
    } finally {
      setSubmitting(false);
    }
  };

  const inputCls =
    "w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:border-[#0076FF] focus:outline-none dark:border-white/10 dark:bg-slate-950/80 dark:text-white";
  const labelCls = "mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300";

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-slate-950/75 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-3xl rounded-2xl border border-cyan-400/25 bg-white p-6 shadow-2xl dark:bg-[#0B132B]">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200 pb-3 dark:border-white/10">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#0076FF] to-[#00B4D8] text-white">
              <UserPlus className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-base font-extrabold text-slate-900 dark:text-white">
                {isFr ? "Ajouter un collaborateur" : "Add a collaborator"}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {isFr
                  ? "Workforce Intelligence propose un espace adapté. Vous validez explicitement chaque permission."
                  : "Workforce Intelligence proposes a tailored workspace. You explicitly approve every permission."}
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-white/10">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
          {error && (
            <div role="alert" className="rounded-xl border border-rose-400/40 bg-rose-500/10 px-3 py-2 text-xs font-semibold text-rose-700 dark:text-rose-200">
              {error}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className={labelCls}>{isFr ? "Prénom" : "First name"}</label>
              <input className={inputCls} value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Nom" : "Last name"}</label>
              <input className={inputCls} value={lastName} onChange={(e) => setLastName(e.target.value)} required />
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Adresse courriel professionnelle" : "Work email"}</label>
              <input type="email" className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="relative">
              <label className={labelCls}>
                {isFr ? "Poste (catalogue ou saisie libre)" : "Job title (catalog or custom)"}
              </label>
              <input
                className={inputCls}
                value={jobTitle}
                onFocus={() => setShowDropdown(true)}
                onBlur={() => setTimeout(() => setShowDropdown(false), 180)}
                onChange={(e) => {
                  setJobTitle(e.target.value);
                  setOccupationCode(null);
                  setShowDropdown(true);
                }}
                placeholder={isFr ? "Ex. Dispatcher, Comptable, Sommelier..." : "e.g. Dispatcher, Accountant, Custom..."}
                required
              />
              {showDropdown && occupations.length > 0 && (
                <ul className="absolute left-0 right-0 top-full z-20 mt-1 max-h-48 overflow-y-auto rounded-xl border border-slate-200 bg-white py-1 shadow-xl dark:border-white/15 dark:bg-[#081730]">
                  {occupations.map((occ) => (
                    <li key={occ.code}>
                      <button
                        type="button"
                        onMouseDown={() => {
                          setJobTitle(occ.title);
                          setOccupationCode(occ.code);
                          setShowDropdown(false);
                        }}
                        className="flex w-full items-center justify-between px-3 py-1.5 text-left text-xs hover:bg-cyan-500/10"
                      >
                        <span className="font-semibold text-slate-900 dark:text-white">{occ.title}</span>
                        <span className="text-[10px] text-slate-400">{occ.family}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Département" : "Department"}</label>
              <input className={inputCls} value={department} onChange={(e) => setDepartment(e.target.value)} />
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Lieu de travail" : "Workplace"}</label>
              <input className={inputCls} value={workplace} onChange={(e) => setWorkplace(e.target.value)} />
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Supérieur hiérarchique" : "Manager"}</label>
              <select className={inputCls} value={managerUserId} onChange={(e) => setManagerUserId(e.target.value)}>
                <option value="">{isFr ? "— Aucun —" : "— None —"}</option>
                {managers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.first_name} {m.last_name} {m.job_title ? `(${m.job_title})` : ""}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className={labelCls}>{isFr ? "Rôle système" : "System role"}</label>
              <select className={inputCls} value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="user">{isFr ? "Employé" : "Employee"}</option>
                <option value="analyst">{isFr ? "Analyste / Spécialiste" : "Analyst / Specialist"}</option>
                <option value="manager">{isFr ? "Gestionnaire" : "Manager"}</option>
              </select>
            </div>
          </div>

          <div>
            <label className={labelCls}>
              {isFr ? "Responsabilités / missions (une par ligne, facultatif)" : "Responsibilities (one per line, optional)"}
            </label>
            <textarea
              rows={2}
              className={inputCls}
              value={responsibilitiesText}
              onChange={(e) => setResponsibilitiesText(e.target.value)}
            />
          </div>

          <div>
            <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-slate-700 dark:text-slate-200">
              <ShieldCheck className="h-3.5 w-3.5 text-cyan-500" />
              {isFr ? "Permissions accordées par le propriétaire" : "Permissions granted by owner"}
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {PERMISSION_OPTIONS.map((opt) => (
                <label
                  key={opt.key}
                  className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700 hover:bg-slate-50 dark:border-white/10 dark:text-slate-200 dark:hover:bg-white/5"
                >
                  <input
                    type="checkbox"
                    checked={approvedPermissions.includes(opt.key)}
                    onChange={() => togglePerm(opt.key)}
                    className="rounded border-slate-300 text-[#0076FF]"
                  />
                  <span>{isFr ? opt.fr : opt.en}</span>
                </label>
              ))}
            </div>
          </div>

          <button
            type="button"
            disabled={analyzing}
            onClick={() => void handlePreview()}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-cyan-400/40 bg-cyan-500/10 px-4 py-2.5 text-xs font-bold text-cyan-800 hover:bg-cyan-500/20 disabled:opacity-50 dark:text-cyan-100"
          >
            <Sparkles className="h-4 w-4" />
            {analyzing
              ? (isFr ? "Analyse du métier en cours…" : "Analyzing role…")
              : (isFr ? "Prévisualiser son espace professionnel" : "Preview tailored workspace")}
          </button>

          {preview && (
            <div className="rounded-2xl border border-cyan-400/30 bg-cyan-50/40 p-4 text-xs dark:bg-slate-950/60">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-extrabold text-slate-900 dark:text-white">
                  {preview.home_label} {preview.is_custom_role ? (isFr ? "· Poste personnalisé" : "· Custom role") : ""}
                </p>
                {preview.mobile_first && (
                  <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-700 dark:text-emerald-300">
                    {isFr ? "Priorité mobile" : "Mobile-first"}
                  </span>
                )}
              </div>
              <p className="mt-1 text-slate-600 dark:text-slate-300">{preview.ai_context}</p>
              {preview.guardrails?.no_ai_judicial_decisions && (
                <p className="mt-2 rounded-lg border border-amber-400/40 bg-amber-500/10 px-2.5 py-1.5 font-semibold text-amber-800 dark:text-amber-200">
                  {isFr
                    ? "Garde-fou actif : aucune décision ni recommandation judiciaire automatisée."
                    : "Guardrail active: no automated judicial recommendations or decisions."}
                </p>
              )}
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="font-bold text-slate-700 dark:text-slate-200">{isFr ? "Sections proposées" : "Sections"}</p>
                  <p className="text-slate-500 dark:text-slate-400">
                    {preview.navigation.map((n) => n.label).join(" · ")}
                  </p>
                </div>
                <div>
                  <p className="font-bold text-slate-700 dark:text-slate-200">KPI</p>
                  <p className="text-slate-500 dark:text-slate-400">{preview.kpis.join(" · ")}</p>
                </div>
              </div>
              <p className="mt-2 flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {isFr
                  ? "Aucune permission n'est accordée automatiquement sans votre validation."
                  : "No permission is granted automatically without your approval."}
              </p>
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 pt-3 dark:border-white/10">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 dark:border-white/15 dark:text-slate-200"
            >
              {isFr ? "Annuler" : "Cancel"}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2 text-xs font-bold text-white disabled:opacity-50"
            >
              {submitting
                ? (isFr ? "Création de l'invitation…" : "Creating invite…")
                : (isFr ? "Créer l'invitation sécurisée" : "Create secure invitation")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
