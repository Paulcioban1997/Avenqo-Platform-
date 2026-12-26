"use client";

import React, { useState, useEffect } from "react";
import {
  Users,
  ShieldCheck,
  Briefcase,
  Award,
  Calendar,
  CheckCircle2,
  Clock,
  AlertCircle,
  Plus,
  Search,
  Check,
  X,
  ChevronRight,
  ChevronDown,
  Sparkles,
  PhoneCall,
  Lock,
  Layers,
  ArrowRight,
} from "lucide-react";
import { apiFetch, isModuleInactiveError } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";
import { isAnyModuleActive } from "@/lib/modules/entitlements-check";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { localizeLeaveType, localizeStatus } from "@/lib/i18n/status-labels";
import { occupationTitleFromStored } from "@/lib/workspace/company-responsibilities";

interface HREmployeeItem {
  id: string;
  first_name: string;
  last_name: string;
  email: string;
  phone?: string | null;
  role: string;
  job_title: string;
  department: string;
  hierarchy_level: "executive" | "management" | "operational";
  reports_to_user_id?: string | null;
  reports_to_name?: string | null;
  is_active: boolean;
  has_voice_pin: boolean;
  open_tasks_count: number;
  completed_tasks_count: number;
}

interface HROverview {
  total_employees: number;
  active_employees: number;
  departments_count: number;
  departments: string[];
  hierarchy_breakdown: { executive: number; management: number; operational: number };
  tasks_metrics: { total: number; open: number; completed: number; overdue: number };
  pending_leaves_count: number;
  company_industry: string;
  company_sector_code?: string;
  company_sector_label?: string;
}

interface HRSOPRole {
  role_title: string;
  department: string;
  hierarchy_level: string;
  key_responsibilities: string[];
  standard_operating_procedure: string[];
  safety_and_compliance: string[];
  time_optimization_tips: string[];
  revenue_booster_actions: string[];
}

interface HRSectorSOPResponse {
  sector: string;
  sector_name: string;
  company_sector_code?: string;
  company_sector_label?: string;
  sector_specific?: boolean;
  overview: string;
  job_descriptions: HRSOPRole[];
}

interface HRSkillItem {
  id: string;
  name: string;
  category: string;
  level: number;
  certified: boolean;
  status: "verified" | "self_declared" | "ai_suggested" | "not_assessed";
  evidence_url_or_note?: string | null;
  verified_at?: string | null;
  verified_by?: string | null;
  employee_id: string;
  employee_name: string;
}

interface HRPerformanceReviewItem {
  id: string;
  user_id: string;
  employee_name: string;
  reviewer_name: string;
  review_period: string;
  rating: number;
  strengths?: string | null;
  growth_areas?: string | null;
  goals?: string | null;
  ai_coach_notes?: string | null;
  is_demo?: boolean;
  data_sufficient?: boolean;
  created_at: string;
}

interface HRLeaveItem {
  id: string;
  user_id: string;
  employee_name: string;
  leave_type: string;
  start_date: string;
  end_date: string;
  days_count: number;
  reason?: string | null;
  status: "pending" | "approved" | "rejected";
  approved_by?: string | null;
  created_at: string;
}

export function HRWorkspace() {
  const { locale } = useLocale();
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  const [activeTab, setActiveTab] = useState<"overview" | "team" | "sops" | "skills" | "leaves">("overview");
  const [loading, setLoading] = useState(true);
  const [overview, setOverview] = useState<HROverview | null>(null);
  const [employees, setEmployees] = useState<HREmployeeItem[]>([]);
  const [sopsData, setSopsData] = useState<HRSectorSOPResponse | null>(null);
  const [skills, setSkills] = useState<HRSkillItem[]>([]);
  const [leaves, setLeaves] = useState<HRLeaveItem[]>([]);
  const [selectedSector, setSelectedSector] = useState<string>("");
  const [moduleInactive, setModuleInactive] = useState(false);

  // Filters & Search
  const [teamSearch, setTeamSearch] = useState("");
  const [hierarchyFilter, setHierarchyFilter] = useState<string>("all");

  // Leave Modal
  const [isLeaveModalOpen, setIsLeaveModalOpen] = useState(false);
  const [leaveForm, setLeaveForm] = useState({
    leave_type: "vacation",
    start_date: "",
    end_date: "",
    days_count: 1,
    reason: "",
  });
  const [leaveSubmitting, setLeaveSubmitting] = useState(false);

  async function loadHRData() {
    try {
      setLoading(true);
      const active = await isAnyModuleActive(["hr"]);
      if (!active) {
        setModuleInactive(true);
        setLoading(false);
        return;
      }
      const sectorQuery = selectedSector ? `?sector=${encodeURIComponent(selectedSector)}` : "";

      const [resOverview, resEmployees, resSOPs, resSkills, resLeaves] = await Promise.allSettled([
        apiFetch("/api/v1/hr/overview"),
        apiFetch("/api/v1/hr/employees"),
        apiFetch(`/api/v1/hr/job-descriptions${sectorQuery}`),
        apiFetch("/api/v1/hr/skills"),
        apiFetch("/api/v1/hr/leaves"),
      ]);

      const results = [resOverview, resEmployees, resSOPs, resSkills, resLeaves];
      if (results.some((result) => result.status === "rejected" && isModuleInactiveError(result.reason, "hr"))) {
        setModuleInactive(true);
        return;
      }
      setModuleInactive(false);

      if (resOverview.status === "fulfilled") setOverview(await resOverview.value.json());
      if (resEmployees.status === "fulfilled") setEmployees(await resEmployees.value.json());
      if (resSOPs.status === "fulfilled") setSopsData(await resSOPs.value.json());
      if (resSkills.status === "fulfilled") setSkills(await resSkills.value.json());
      if (resLeaves.status === "fulfilled") setLeaves(await resLeaves.value.json());
      const failed = results.filter((result) => result.status === "rejected");
      if (failed.length > 0) console.error("Chargement RH partiel:", failed.length, "requête(s) en échec");
    } catch (err) {
      console.error("Erreur de chargement des données RH:", err);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadHRData();
  }, [selectedSector]);

  async function handleLeaveStatusUpdate(leaveId: string, status: "approved" | "rejected") {
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch(`/api/v1/hr/leaves/${leaveId}/status`, {
        method: "PUT",
        headers,
        body: JSON.stringify({ status }),
      });
      if (res.ok) {
        setLeaves((prev) =>
          prev.map((l) => (l.id === leaveId ? { ...l, status } : l))
        );
      }
    } catch (err) {
      console.error("Erreur mise à jour statut congé:", err);
    }
  }

  async function handleCreateLeave(e: React.FormEvent) {
    e.preventDefault();
    try {
      setLeaveSubmitting(true);
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/hr/leaves", {
        method: "POST",
        headers,
        body: JSON.stringify({
          leave_type: leaveForm.leave_type,
          start_date: new Date(leaveForm.start_date).toISOString(),
          end_date: new Date(leaveForm.end_date).toISOString(),
          days_count: Number(leaveForm.days_count),
          reason: leaveForm.reason || undefined,
        }),
      });
      if (res.ok) {
        const newLeave = await res.json();
        setLeaves((prev) => [newLeave, ...prev]);
        setIsLeaveModalOpen(false);
        setLeaveForm({ leave_type: "vacation", start_date: "", end_date: "", days_count: 1, reason: "" });
      }
    } catch (err) {
      console.error("Erreur création congé:", err);
    } finally {
      setLeaveSubmitting(false);
    }
  }

  const filteredEmployees = employees.filter((emp) => {
    if (hierarchyFilter !== "all" && emp.hierarchy_level !== hierarchyFilter) return false;
    if (teamSearch.trim()) {
      const q = teamSearch.toLowerCase();
      const fullName = `${emp.first_name} ${emp.last_name}`.toLowerCase();
      return (
        fullName.includes(q) ||
        emp.email.toLowerCase().includes(q) ||
        emp.job_title.toLowerCase().includes(q) ||
        emp.department.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-4 sm:px-6 py-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-white/[0.08]">
        <div>
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 flex items-center justify-center text-white shadow-lg shadow-blue-500/20">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-extrabold text-white">
                {t("Ressources Humaines & Hiérarchie d'Entreprise", "Human Resources & Company Hierarchy")}
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                {t("Équipe, standards opératoires (SOP) métiers universels, gestion des compétences et coaching vocal.", "Team, universal operating standards, skills management, and voice coaching.")}
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-blue-500/10 text-blue-400 border border-blue-500/20">
            <Sparkles className="w-3.5 h-3.5" />
            {t("Voice Coach Intégré", "Integrated Voice Coach")}
          </span>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            <ShieldCheck className="w-3.5 h-3.5" />
            {t("RBAC Strict Délimité", "Strict scoped RBAC")}
          </span>
        </div>
      </div>

      {/* Tabs */}
      {moduleInactive ? (
        <div className="p-8 rounded-3xl bg-[#0B132B]/80 border border-white/[0.08] text-center max-w-xl mx-auto space-y-4 my-8">
          <div className="w-12 h-12 rounded-2xl bg-blue-500/10 text-blue-400 flex items-center justify-center mx-auto border border-blue-500/20">
            <Layers className="w-6 h-6" />
          </div>
          <h3 className="text-lg font-bold text-white">{t("Module HR AI non activé", "HR AI module is not enabled")}</h3>
          <p className="text-xs text-slate-400 leading-relaxed">
            {t("Le module Ressources Humaines (Hiérarchie d'équipe, SOPs métiers universels, gestion des compétences et congés) n'est pas activé pour cette entreprise. Vous pouvez l'activer directement dans vos paramètres selon vos quotas.", "The Human Resources module (team hierarchy, universal SOPs, skills, and leave) is not enabled for this company. You can enable it in settings within your quotas.")}
          </p>
          <a
            href="/settings"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold bg-[#0076FF] hover:bg-blue-600 text-white transition shadow-sm"
          >
            <span>{t("Gérer les modules dans Paramètres", "Manage modules in Settings")}</span>
            <ArrowRight className="w-4 h-4" />
          </a>
        </div>
      ) : (
        <>
          <div className="flex items-center gap-2 border-b border-white/[0.08] overflow-x-auto pb-px">
            {[
              { key: "overview", label: t("Vue d'ensemble", "Overview"), icon: Layers },
              { key: "team", label: t("Employés & Équipe", "Employees & team"), icon: Users },
              { key: "sops", label: t("Fiches de poste & SOPs", "Job descriptions & SOPs"), icon: Briefcase },
              { key: "skills", label: t("Matrice de Compétences", "Skills matrix"), icon: Award },
              { key: "leaves", label: t("Congés & Absences", "Leave & absences"), icon: Calendar },
            ].map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  onClick={() => setActiveTab(tab.key as any)}
                  className={`flex items-center gap-2 px-4 py-2.5 rounded-t-xl text-xs font-bold transition border-b-2 whitespace-nowrap ${
                    isActive
                      ? "border-[#0076FF] text-[#0076FF] bg-blue-500/10"
                      : "border-transparent text-slate-400 hover:text-white hover:bg-white/[0.02]"
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{tab.label}</span>
                  {tab.key === "leaves" && overview && overview.pending_leaves_count > 0 && (
                    <span className="w-4 h-4 rounded-full bg-amber-500 text-black text-[10px] font-extrabold flex items-center justify-center">
                      {overview.pending_leaves_count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

      {/* TAB 1: OVERVIEW */}
      {activeTab === "overview" && (
        <div className="space-y-6">
          {/* Key Metrics Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="p-5 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] shadow-lg space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{t("Effectif Total", "Total headcount")}</span>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-white">{overview?.total_employees || 0}</span>
                <span className="text-xs font-bold text-emerald-400">
                  {overview?.active_employees || 0} {t("actifs", "active")}
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                {overview?.departments_count || 1} {t("département(s) configuré(s)", "configured department(s)")}
              </p>
            </div>

            <div className="p-5 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] shadow-lg space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{t("Répartition Hiérarchique", "Hierarchy breakdown")}</span>
              <div className="flex items-baseline gap-2">
                <span className="text-xs font-extrabold px-2 py-0.5 rounded bg-purple-500/20 text-purple-300">
                  {overview?.hierarchy_breakdown.executive || 0} Dir.
                </span>
                <span className="text-xs font-extrabold px-2 py-0.5 rounded bg-blue-500/20 text-blue-300">
                  {overview?.hierarchy_breakdown.management || 0} Mgr.
                </span>
                <span className="text-xs font-extrabold px-2 py-0.5 rounded bg-slate-700/50 text-slate-300">
                  {overview?.hierarchy_breakdown.operational || 0} Opér.
                </span>
              </div>
              <p className="text-[11px] text-slate-500">{t("Isolation stricte des données selon le grade", "Data stays isolated by rank")}</p>
            </div>

            <div className="p-5 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] shadow-lg space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{t("Tâches d'Équipe", "Team tasks")}</span>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-white">{overview?.tasks_metrics.open || 0}</span>
                <span className="text-xs font-bold text-blue-400">
                  {overview?.tasks_metrics.completed || 0} {t("clôturées", "completed")}
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                {overview?.tasks_metrics.overdue || 0} {t("en retard", "overdue")}
              </p>
            </div>

            <div className="p-5 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] shadow-lg space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{t("Congés en Attente", "Pending leave")}</span>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-amber-400">{overview?.pending_leaves_count || 0}</span>
                <button
                  type="button"
                  onClick={() => setActiveTab("leaves")}
                  className="text-xs font-bold text-[#0076FF] hover:underline"
                >
                  {t("Examiner →", "Review →")}
                </button>
              </div>
              <p className="text-[11px] text-slate-500">{t("Demandes soumises par les collaborateurs", "Requests submitted by employees")}</p>
            </div>
          </div>

          {/* Performance & Voice Coach Synergy Card */}
          <div className="p-6 rounded-2xl bg-gradient-to-br from-[#0B1536] via-[#0A1026] to-[#070D1F] border border-blue-500/20 shadow-xl space-y-4">
            <div className="flex items-start justify-between flex-wrap gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <PhoneCall className="w-5 h-5 text-[#00D4FF]" />
                  <h3 className="text-sm font-extrabold text-white">
                    {t("Synergie Voice AI Coach & Ressources Humaines", "Voice AI Coach and Human Resources")}
                  </h3>
                </div>
                <p className="text-xs text-slate-300 max-w-2xl leading-relaxed">
                  {t("Chaque employé appelant le numéro d'entreprise avec son NIP vocal reçoit des conseils méthodologiques pas-à-pas pour ses tâches journalières. Aucun indicateur de productivité n'est inventé ici.", "Each employee calling the company number with a voice PIN receives step-by-step guidance for daily tasks. No productivity figure is invented here.")}
                </p>
              </div>

              <div className="flex items-center gap-3">
                <div className="p-3 rounded-xl bg-slate-900/80 border border-white/10 text-center">
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">{t("Secteur Actif", "Active sector")}</span>
                  <span className="text-xs font-extrabold text-white">{overview?.company_sector_label || overview?.company_industry || "—"}</span>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-3 border-t border-white/[0.06]">
              <div className="flex items-start gap-2.5 text-xs text-slate-300">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  {t("Accompagnement continu : le collaborateur demande comment faire une tâche et Voice lui donne la meilleure méthode.", "Ongoing guidance: the employee asks how to do a task and Voice gives the best method.")}
                </span>
              </div>
              <div className="flex items-start gap-2.5 text-xs text-slate-300">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  {t("Isolation hiérarchique : l'employé n'a jamais accès aux marges nettes ou au salaire de la direction.", "Hierarchy isolation: employees never see net margins or leadership salaries.")}
                </span>
              </div>
              <div className="flex items-start gap-2.5 text-xs text-slate-300">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  {t("Autonomie et motivation : valorisation des accomplissements et rituels quotidiens de progression.", "Autonomy and motivation: recognition of accomplishments and daily progress routines.")}
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: EMPLOYEES & TEAM */}
      {activeTab === "team" && (
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2 flex-wrap">
              <div className="relative">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={teamSearch}
                  onChange={(e) => setTeamSearch(e.target.value)}
                  placeholder={t("Rechercher un collaborateur, poste ou courriel...", "Search an employee, role, or email...")}
                  className="pl-9 pr-4 py-2 rounded-xl text-xs bg-slate-900 border border-white/10 text-white placeholder-slate-500 focus:outline-none focus:border-[#0076FF]"
                />
              </div>

              <div className="flex items-center gap-1 bg-slate-900 p-1 rounded-xl border border-white/10">
                {[
                  { id: "all", label: t("Tous", "All") },
                  { id: "executive", label: t("Direction", "Leadership") },
                  { id: "management", label: t("Encadrement", "Management") },
                  { id: "operational", label: t("Opérations", "Operations") },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setHierarchyFilter(f.id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition ${
                      hierarchyFilter === f.id
                        ? "bg-[#0076FF] text-white"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            <span className="text-xs text-slate-400 font-medium">
              {filteredEmployees.length} {t("collaborateur(s)", "employee(s)")}
            </span>
          </div>

          {/* Team Cards Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredEmployees.map((emp) => {
              const hierBadge =
                emp.hierarchy_level === "executive"
                  ? { bg: "bg-purple-500/20 text-purple-300 border-purple-500/30", label: t("Direction / Exécutif", "Leadership / Executive") }
                  : emp.hierarchy_level === "management"
                  ? { bg: "bg-blue-500/20 text-blue-300 border-blue-500/30", label: t("Management / Chef", "Management / Lead") }
                  : { bg: "bg-slate-700/40 text-slate-300 border-slate-600/40", label: t("Opérationnel / Terrain", "Operational / Field") };

              return (
                <div
                  key={emp.id}
                  className="p-5 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] space-y-4 hover:border-white/20 transition shadow-lg flex flex-col justify-between"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-full bg-slate-800 border border-white/10 text-white font-bold flex items-center justify-center text-sm">
                          {emp.first_name?.[0] || emp.email[0].toUpperCase()}
                        </div>
                        <div>
                          <h4 className="text-sm font-bold text-white">
                            {emp.first_name} {emp.last_name}
                          </h4>
                          <span className="text-xs text-slate-400 block">{occupationTitleFromStored(emp.job_title, locale)}</span>
                        </div>
                      </div>

                      <span
                        className={`text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full border ${hierBadge.bg}`}
                      >
                        {hierBadge.label}
                      </span>
                    </div>

                    <div className="space-y-1 text-xs text-slate-400 pt-1">
                      <div className="flex items-center justify-between">
                        <span>{globalV3Text(locale, "Département", "Department")} :</span>
                        <span className="text-white font-medium">{emp.department}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span>{globalV3Text(locale, "Relève de", "Reports to")} :</span>
                        <span className="text-white font-medium">{emp.reports_to_name || globalV3Text(locale, "Non assigné", "Unassigned")}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span>{t("Courriel", "Email")} :</span>
                        <span className="text-white font-mono">{emp.email}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span>{t("Téléphone", "Phone")} :</span>
                        <span className="text-white font-mono">{emp.phone || t("Non configuré", "Not configured")}</span>
                      </div>
                    </div>
                  </div>

                  <div className="pt-3 border-t border-white/[0.06] flex items-center justify-between text-xs">
                    <div className="flex items-center gap-1.5">
                      <Lock className="w-3.5 h-3.5 text-blue-400" />
                      <span className={emp.has_voice_pin ? "text-emerald-400 font-bold" : "text-slate-500"}>
                        {emp.has_voice_pin ? t("NIP Vocal Actif", "Voice PIN active") : t("Sans NIP vocal", "No voice PIN")}
                      </span>
                    </div>
                    <span className="text-slate-400">
                      <strong className="text-white">{emp.open_tasks_count}</strong> tâche(s) ouverte(s)
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB 3: SOPS & JOB DESCRIPTIONS */}
      {activeTab === "sops" && (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08]">
            <div className="space-y-0.5">
              <h3 className="text-sm font-bold text-white">
                {t("Standards Opératoires d'Excellence (SOPs) & Fiches de Poste", "Operating standards (SOPs) & job descriptions")}
              </h3>
              <p className="text-xs text-slate-400">
                {t("Processus par secteur d'activité, règles de sécurité, méthodes de travail et leviers d'activité.", "Sector processes, safety rules, work methods, and activity levers.")}
              </p>
            </div>

            <select
              value={selectedSector || sopsData?.sector || "general"}
              onChange={(e) => setSelectedSector(e.target.value)}
              className="px-3 py-2 rounded-xl text-xs font-bold bg-slate-900 border border-white/10 text-white focus:outline-none focus:border-[#0076FF]"
            >
              <option value="automobile">{t("Automobile & Mécanique", "Automotive & mechanical")}</option>
              <option value="construction">{t("Construction & Rénovation", "Construction & renovation")}</option>
              <option value="beaute">{t("Coiffure & Esthétique", "Hair & beauty")}</option>
              <option value="commerce">{t("Commerce & Vente au Détail", "Retail & sales")}</option>
              <option value="general">{t("Services Généraux & Entreprises", "General services & companies")}</option>
            </select>
          </div>

          {sopsData && sopsData.sector_specific === false && (
            <p
              data-testid="hr-generic-sops-note"
              className="text-xs text-amber-300 rounded-xl border border-amber-500/20 bg-amber-500/10 px-4 py-3"
            >
              {t("Aucun référentiel SOP dédié n'existe encore pour le secteur", "No dedicated SOP catalog exists yet for the sector")} « {sopsData.company_sector_label || sopsData.sector_name} » : {t("les standards ci-dessous sont les standards généraux d'entreprise, à adapter à votre activité.", "the standards below are general company standards, to adapt to your activity.")}
            </p>
          )}

          {sopsData && (
            <div className="space-y-6">
              {sopsData.job_descriptions.map((role, idx) => (
                <div
                  key={idx}
                  className="rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] p-6 space-y-5 shadow-xl"
                >
                  <div className="flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-white/[0.06]">
                    <div>
                      <h4 className="text-base font-extrabold text-white">{role.role_title}</h4>
                      <span className="text-xs text-[#0076FF] font-semibold">{role.department}</span>
                    </div>
                    <span className="text-[10px] font-extrabold uppercase px-2.5 py-1 rounded-full bg-blue-500/10 text-blue-400 border border-blue-500/20">
                      {t("Niveau", "Level")} : {role.hierarchy_level}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                    {/* Responsabilités Clés */}
                    <div className="space-y-2">
                      <h5 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-2">
                        <Briefcase className="w-3.5 h-3.5 text-blue-400" />
                        <span>{t("Missions & Responsabilités Clés", "Key missions & responsibilities")}</span>
                      </h5>
                      <ul className="space-y-1.5 text-xs text-slate-300">
                        {role.key_responsibilities.map((r, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <span className="text-[#0076FF] font-bold">•</span>
                            <span>{r}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {/* SOP Pas-à-Pas */}
                    <div className="space-y-2">
                      <h5 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-2">
                        <Clock className="w-3.5 h-3.5 text-emerald-400" />
                        <span>{t("Procédure Opératoire Standard (SOP)", "Standard operating procedure (SOP)")}</span>
                      </h5>
                      <ol className="space-y-1.5 text-xs text-slate-300">
                        {role.standard_operating_procedure.map((p, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <span className="text-emerald-400 font-bold">{i + 1}.</span>
                            <span>{p}</span>
                          </li>
                        ))}
                      </ol>
                    </div>

                    {/* Optimisation Temps (-20% à -30%) */}
                    <div className="space-y-2 p-4 rounded-xl bg-blue-950/30 border border-blue-500/20">
                      <h5 className="text-xs font-bold text-[#00D4FF] flex items-center gap-2">
                        <Sparkles className="w-4 h-4" />
                        <span>{t("Astuces d'optimisation du temps", "Time-saving tips")}</span>
                      </h5>
                      <ul className="space-y-1 text-xs text-slate-300">
                        {role.time_optimization_tips.map((tip, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <span className="text-[#00D4FF]">⚡</span>
                            <span>{tip}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {/* Leviers Chiffre d'Affaires */}
                    <div className="space-y-2 p-4 rounded-xl bg-emerald-950/30 border border-emerald-500/20">
                      <h5 className="text-xs font-bold text-emerald-400 flex items-center gap-2">
                        <Award className="w-4 h-4" />
                        <span>{t("Leviers d'activité", "Activity levers")}</span>
                      </h5>
                      <ul className="space-y-1 text-xs text-slate-300">
                        {role.revenue_booster_actions.map((act, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <span className="text-emerald-400">📈</span>
                            <span>{act}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 4: SKILLS MATRIX */}
      {activeTab === "skills" && (
        <div className="space-y-4">
          <div className="p-4 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-white">{t("Matrice des Compétences & Certifications", "Skills & certifications matrix")}</h3>
              <p className="text-xs text-slate-400">
                {t("Cartographie des aptitudes techniques, relationnelles et de conformité par collaborateur.", "Technical, interpersonal, and compliance skills by employee.")}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {skills.map((skill) => (
              <div
                key={skill.id}
                className="p-4 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] space-y-3"
              >
                <div className="flex items-start justify-between">
                  <div>
                    <h4 className="text-xs font-bold text-white">{skill.name}</h4>
                    <span className="text-[11px] text-slate-400">{skill.employee_name}</span>
                  </div>
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-300 border border-blue-500/20">
                    {skill.category}
                  </span>
                </div>

                <div className="flex items-center justify-between pt-1 gap-2">
                  {/* Status pill replacing default 1-star rating (Maquette E) */}
                  {(() => {
                    const pill =
                      skill.status === "verified" || skill.certified
                        ? skill.level >= 5
                          ? { label: t("Référent", "Referent"), cls: "bg-violet-500/15 text-violet-300 border-violet-500/30" }
                          : skill.level >= 4
                            ? { label: t("Confirmé", "Confirmed"), cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" }
                            : { label: t("Autonome", "Autonomous"), cls: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30" }
                        : skill.status === "self_declared"
                          ? { label: t("En formation", "In training"), cls: "bg-amber-500/15 text-amber-300 border-amber-500/30" }
                          : { label: t("Non évalué", "Not evaluated"), cls: "bg-white/[0.06] text-slate-300 border-white/10" };
                    return (
                      <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${pill.cls}`}>
                        {pill.label}
                      </span>
                    );
                  })()}

                  <div className="flex items-center gap-1.5 flex-wrap justify-end">
                    {skill.status === "verified" || skill.certified ? (
                      <span className="text-[10px] font-extrabold uppercase px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 flex items-center gap-1">
                        <Check className="w-3 h-3" />
                        <span>{t("Vérifié", "Verified")}</span>
                      </span>
                    ) : skill.status === "self_declared" ? (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20">
                        {t("Auto-déclaré", "Self-declared")}
                      </span>
                    ) : skill.status === "ai_suggested" ? (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-purple-500/10 text-purple-300 border border-purple-500/20">
                        {t("Suggéré IA", "AI suggested")}
                      </span>
                    ) : (
                      <span className="text-[10px] text-slate-400 px-2 py-0.5 rounded bg-white/[0.04] border border-white/[0.06]">
                        {t("Non Évalué", "Not evaluated")}
                      </span>
                    )}
                  </div>
                </div>

                {skill.evidence_url_or_note && (
                  <p className="text-[11px] text-slate-400 bg-black/20 p-2 rounded-lg border border-white/[0.04] italic">
                    {t("Preuve", "Evidence")} : {skill.evidence_url_or_note}
                  </p>
                )}
                {skill.verified_by && (
                  <p className="text-[10px] text-emerald-400/80">
                    {t("Certifié par", "Certified by")} {skill.verified_by}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 5: LEAVES MANAGEMENT */}
      {activeTab === "leaves" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-white">{t("Gestion des Congés & Absences", "Leave & absence management")}</h3>
              <p className="text-xs text-slate-400">
                {t("Validation des congés payés, maladies et autorisations d'absence.", "Review paid leave, sick leave, and absence requests.")}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIsLeaveModalOpen(true)}
              className="flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0076FF] hover:bg-blue-600 text-white transition shadow-sm"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{t("Demander un congé", "Request leave")}</span>
            </button>
          </div>

          <div className="rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] overflow-hidden">
            {leaves.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">
                {t("Aucune demande de congé enregistrée pour le moment.", "No leave requests recorded yet.")}
              </div>
            ) : (
              <div className="divide-y divide-white/[0.06]">
                {leaves.map((l) => (
                  <div key={l.id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <strong className="text-xs text-white">{l.employee_name}</strong>
                        <span className="text-[10px] font-extrabold uppercase px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                          {localizeLeaveType(l.leave_type, locale)}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400">
                        {t("Du", "From")} {new Date(l.start_date).toLocaleDateString(locale)} {t("au", "to")} {new Date(l.end_date).toLocaleDateString(locale)} ({l.days_count} {t("jour(s)", "day(s)")})
                        {l.reason ? ` · ${l.reason}` : ""}
                      </p>
                    </div>

                    <div className="flex items-center gap-3">
                      <span
                        className={`text-xs font-bold px-2.5 py-1 rounded-full ${
                          l.status === "approved"
                            ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                            : l.status === "rejected"
                            ? "bg-rose-500/10 text-rose-400 border border-rose-500/20"
                            : "bg-amber-500/10 text-amber-400 border border-amber-500/20"
                        }`}
                      >
                        {localizeStatus(l.status, locale)}
                      </span>

                      {l.status === "pending" && (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleLeaveStatusUpdate(l.id, "approved")}
                            className="p-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500 text-emerald-300 hover:text-white transition"
                            title={t("Approuver", "Approve")}
                          >
                            <Check className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleLeaveStatusUpdate(l.id, "rejected")}
                            className="p-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500 text-rose-300 hover:text-white transition"
                            title={t("Refuser", "Reject")}
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
        </>
      )}

      {/* LEAVE REQUEST MODAL */}
      {isLeaveModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0B132B] border border-white/10 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
              <h4 className="text-sm font-bold text-white">{t("Demande de Congé / Absence", "Leave / absence request")}</h4>
              <button
                type="button"
                onClick={() => setIsLeaveModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateLeave} className="space-y-4 text-xs">
              <div>
                <label className="block text-slate-300 font-bold mb-1">{t("Type de congé", "Leave type")}</label>
                <select
                  value={leaveForm.leave_type}
                  onChange={(e) => setLeaveForm((prev) => ({ ...prev, leave_type: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-white/10 text-white"
                >
                  <option value="vacation">{t("Congé payé / Vacances", "Paid leave / vacation")}</option>
                  <option value="sickness">{t("Maladie", "Sick leave")}</option>
                  <option value="rtt">{t("RTT / Repos compensatoire", "Compensatory rest")}</option>
                  <option value="training">{t("Formation", "Training")}</option>
                  <option value="unpaid">{t("Congé sans solde", "Unpaid leave")}</option>
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 font-bold mb-1">{t("Date début", "Start date")}</label>
                  <input
                    type="date"
                    required
                    value={leaveForm.start_date}
                    onChange={(e) => {
                      const nextStart = e.target.value;
                      setLeaveForm((prev) => {
                        let days = prev.days_count;
                        if (nextStart && prev.end_date) {
                          const diff = Math.round((new Date(prev.end_date).getTime() - new Date(nextStart).getTime()) / 86_400_000) + 1;
                          if (diff >= 1) days = diff;
                        }
                        return { ...prev, start_date: nextStart, days_count: days };
                      });
                    }}
                    className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-white/10 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-bold mb-1">{t("Date fin", "End date")}</label>
                  <input
                    type="date"
                    required
                    value={leaveForm.end_date}
                    onChange={(e) => {
                      const nextEnd = e.target.value;
                      setLeaveForm((prev) => {
                        let days = prev.days_count;
                        if (prev.start_date && nextEnd) {
                          const diff = Math.round((new Date(nextEnd).getTime() - new Date(prev.start_date).getTime()) / 86_400_000) + 1;
                          if (diff >= 1) days = diff;
                        }
                        return { ...prev, end_date: nextEnd, days_count: days };
                      });
                    }}
                    className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-white/10 text-white"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-300 font-bold mb-1">{t("Nombre de jours ouvrés", "Working days")}</label>
                <input
                  type="number"
                  min="0.5"
                  step="0.5"
                  required
                  value={leaveForm.days_count}
                  onChange={(e) => setLeaveForm((prev) => ({ ...prev, days_count: parseFloat(e.target.value) }))}
                  className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-white/10 text-white"
                />
              </div>

              <div>
                <label className="block text-slate-300 font-bold mb-1">{t("Motif / Commentaire (Optionnel)", "Reason / comment (optional)")}</label>
                <textarea
                  rows={2}
                  value={leaveForm.reason}
                  onChange={(e) => setLeaveForm((prev) => ({ ...prev, reason: e.target.value }))}
                  placeholder={t("Ex: Vacances familiales...", "e.g. Family vacation...")}
                  className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-white/10 text-white resize-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/[0.08]">
                <button
                  type="button"
                  onClick={() => setIsLeaveModalOpen(false)}
                  className="px-4 py-2 rounded-xl text-slate-400 hover:text-white font-bold"
                >
                  {t("Annuler", "Cancel")}
                </button>
                <button
                  type="submit"
                  disabled={leaveSubmitting}
                  className="px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-blue-600 text-white font-bold disabled:opacity-50"
                >
                  {leaveSubmitting ? t("Envoi...", "Sending...") : t("Soumettre la demande", "Submit request")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Connecteurs RH & Paie — catalogue transparent sans fausse disponibilité */}
      <section className="rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#08172c] space-y-3" aria-label={t("Connecteurs RH et paie", "HR and payroll connectors")}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{t("Connecteurs RH & Paie", "HR & Payroll Connectors")}</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {t("Données salariales protégées par RBAC. Aucune décision automatisée d’embauche ou de licenciement.", "Salary data is protected by RBAC. No automated hiring or termination decisions.")}
            </p>
          </div>
          <a href="/integrations" className="text-xs font-semibold text-cyan-600 hover:underline dark:text-cyan-300">
            {t("Voir le catalogue complet", "View full catalog")}
          </a>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
          {[
            ["Workday", t("Partenaire requis", "Partner required")],
            ["BambooHR", t("En développement", "In development")],
            ["ADP", t("Partenaire requis", "Partner required")],
            ["UKG", t("Partenaire requis", "Partner required")],
            ["Dayforce", t("Partenaire requis", "Partner required")],
            ["Personio", t("En développement", "In development")],
            ["HiBob", t("En développement", "In development")],
            ["Deel", t("En développement", "In development")],
          ].map(([name, statusLabel]) => (
            <div key={name} className="rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-slate-950/70 px-3 py-2 flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-900 dark:text-white">{name}</span>
              <span className="text-[10px] text-slate-500 dark:text-slate-400">{statusLabel}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
