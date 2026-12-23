"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useSession } from "@/lib/session-context";
import {
  ACCESS_SUMMARY,
  COMPANY_RESPONSIBILITIES,
  COMPANY_SIZES,
  DEFAULT_RESPONSIBILITY_ID,
  invitationFromResponsibility,
  occupationDepartment,
  occupationTitle,
  occupationTitleFromStored,
  responsibilityById,
} from "@/lib/workspace/company-responsibilities";
import {
  Users,
  UserPlus,
  CheckCircle,
  Clock,
  Briefcase,
  Shield,
  Plus,
  AlertCircle,
  X,
  Sparkles,
  Calendar,
  Check,
  ChevronRight,
  Filter,
  RefreshCw,
  Mail,
  UserCheck,
} from "lucide-react";

type Member = {
  id: string;
  first_name: string;
  last_name: string;
  email?: string;
  role: string;
  job_title: string;
  department: string | null;
  is_active?: boolean;
  responsibilities: string[];
  reports_to_user_id?: string | null;
};

type PendingInvite = {
  id: string;
  email: string;
  job_title: string;
  department?: string | null;
  expires_at: string;
  member_name?: string;
};

type Task = {
  id: string;
  title: string;
  priority: string;
  status: string;
  due_at: string | null;
  assignee_user_id?: string;
};

type Briefing = {
  job_title: string;
  recommendations: string[];
  today_tasks: Task[];
  open_tasks: Task[];
  responsibilities: { title: string }[];
};

export function TeamWorkspace() {
  const { locale } = useLocale();
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  const { identity } = useSession();
  const canManage = Boolean(identity?.user.permissions?.includes("users:manage"));
  const isOwner = identity?.user.role === "owner";

  const [team, setTeam] = useState<Member[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [successNotice, setSuccessNotice] = useState("");
  const [pendingInvites, setPendingInvites] = useState<PendingInvite[]>([]);
  const [capacity, setCapacity] = useState<{ active_users: number; max_users: number | null; plan_code?: string } | null>(null);

  // MODALS
  const [isInviteModalOpen, setIsInviteModalOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteResponsibilityId, setInviteResponsibilityId] = useState(DEFAULT_RESPONSIBILITY_ID);
  const [inviting, setInviting] = useState(false);
  const [isTaskModalOpen, setIsTaskModalOpen] = useState(false);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskAssigneeId, setTaskAssigneeId] = useState("");
  const [taskPriority, setTaskPriority] = useState("medium");
  const [creatingTask, setCreatingTask] = useState(false);
  const [correctionMember, setCorrectionMember] = useState<Member | null>(null);
  const [newEmail, setNewEmail] = useState("");
  const [confirmEmail, setConfirmEmail] = useState("");
  const [correcting, setCorrecting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [teamRes, taskRes, guideRes] = await Promise.all([
        apiFetch("/api/v1/workspace/team"),
        apiFetch("/api/v1/workspace/tasks"),
        apiFetch("/api/v1/workspace/guidance"),
      ]);
      if (teamRes.ok) setTeam(await teamRes.json());
      if (taskRes.ok) setTasks(await taskRes.json());
      if (guideRes.ok) setBriefing(await guideRes.json());
      const inviteRes = await apiFetch("/api/v1/workspace/invitations");
      if (inviteRes.ok) {
        const payload = await inviteRes.json();
        setPendingInvites(Array.isArray(payload?.invitations) ? payload.invitations : []);
      }
      try {
        const capRes = await apiFetch("/api/v1/billing/addons/capacity");
        if (capRes && capRes.ok) {
          setCapacity(await capRes.json());
        }
      } catch {
        // Optional capacity card fallback
      }
      setError("");
    } catch {
      setError(t("Impossible de charger l'espace équipe.", "Unable to load the team workspace."));
    } finally {
      setLoading(false);
    }
  }, [locale]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    setInviting(true);
    setError("");
    setSuccessNotice("");

    try {
      const rawList = inviteEmail.split(/[\s,;]+/).map((s) => s.trim()).filter((s) => s.includes("@"));
      if (rawList.length === 0) {
        setError(t("Veuillez entrer une adresse courriel valide.", "Please enter a valid email address."));
        setInviting(false);
        return;
      }

      const invitation = invitationFromResponsibility(inviteResponsibilityId, locale);
      let payload: any = null;
      if (rawList.length > 1) {
        const response = await apiFetch("/api/v1/workspace/invitations/bulk", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            emails: rawList,
            role: invitation.role,
            job_title: invitation.job_title,
            department: invitation.department,
          }),
        });
        if (response.ok) {
          payload = await response.json();
          const deliveries = Array.isArray(payload?.invitations)
            ? payload.invitations.map((item: { delivery?: string }) => item.delivery)
            : [];
          const emailed = deliveries.length > 0 && deliveries.every((item: string | undefined) => item === "email");
          setSuccessNotice(
            emailed
              ? `${rawList.length} ${t("invitations ont été envoyées par courriel.", "invitations were sent by email.")}`
              : t("L'invitation n'a pas été envoyée au destinataire.", "The invitation was not emailed to the recipient.")
          );
          setInviteEmail("");
          setInviteResponsibilityId(DEFAULT_RESPONSIBILITY_ID);
          await load();
        }
      } else {
        const response = await apiFetch("/api/v1/workspace/invitations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: rawList[0],
            role: invitation.role,
            job_title: invitation.job_title,
            department: invitation.department,
          }),
        });

        if (response.ok) {
          payload = await response.json();
          setSuccessNotice(
            payload?.delivery === "email"
              ? `${t("Invitation envoyée à", "Invitation emailed to")} ${rawList[0]}.`
              : t("L'invitation n'a pas été envoyée au destinataire.", "The invitation was not emailed to the recipient.")
          );
          setInviteEmail("");
          setInviteResponsibilityId(DEFAULT_RESPONSIBILITY_ID);
          await load();
        }
      }
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.status === 409) {
          setError(
            t("Limite d'utilisateurs de votre forfait atteinte. Améliorez votre abonnement pour inviter plus d'employés.", "Subscription user limit reached. Upgrade your plan to invite more employees.")
          );
        } else {
          setError(err.publicMessage || (t("Échec de l'envoi de l'invitation.", "Failed to send invitation.")));
        }
      } else {
        setError(t("Erreur de connexion au serveur.", "Server connection error."));
      }
    } finally {
      setInviting(false);
    }
  };

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    const assignee = taskAssigneeId || identity?.user?.id;
    if (!assignee || !taskTitle.trim()) return;
    setCreatingTask(true);
    setError("");

    try {
      const response = await apiFetch("/api/v1/workspace/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          assignee_user_id: assignee,
          title: taskTitle.trim(),
          priority: taskPriority,
        }),
      });

      if (response.ok) {
        setIsTaskModalOpen(false);
        setTaskTitle("");
        await load();
      }
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setError(err.publicMessage || (t("Impossible de créer la tâche.", "Failed to create task.")));
      } else {
        setError(t("Erreur de création de tâche.", "Task creation error."));
      }
    } finally {
      setCreatingTask(false);
    }
  };

  const handleCompleteTask = async (taskId: string) => {
    try {
      const response = await apiFetch(`/api/v1/workspace/tasks/${taskId}/complete`, {
        method: "POST",
      });
      if (response.ok) {
        setTasks((prev) =>
          prev.map((t) => (t.id === taskId ? { ...t, status: "done" } : t))
        );
      }
    } catch {
      setError(t("Impossible de terminer la tâche.", "Failed to complete task."));
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-7 animate-in fade-in duration-300">
      {/* HEADER */}
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold uppercase tracking-widest text-[#0076FF] dark:text-[#00D4FF]">
              {t("Espace équipe Avenqo", "Avenqo Team Workspace")}
            </span>
            <span className="text-xs px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 font-medium">
              {team.length} {t("Collaborateurs", "Team Members")}
            </span>
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            {t("Équipe & Responsabilités", "Team & Responsibilities")}
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            {identity?.company.name
              ? `${identity.company.name}${identity.user.job_title ? ` · ${occupationTitleFromStored(identity.user.job_title, locale)}` : ""}`
              : t("Gestion des invitations, rôles, permissions et tâches assignées.", "Employee invitations, roles, permissions, and assigned tasks.")}
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={() => void load()}
            disabled={loading}
            className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-slate-50 transition"
            title={t("Actualiser", "Refresh")}
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            onClick={() => setIsTaskModalOpen(true)}
            className="flex items-center gap-2 px-3.5 py-2.5 text-xs font-bold rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 hover:bg-slate-50 transition"
          >
            <Plus className="w-4 h-4" />
            <span>{t("Nouvelle tâche", "New Task")}</span>
          </button>
          {canManage && <button
            id="invite-member-button"
            onClick={() => setIsInviteModalOpen(true)}
            className="flex items-center gap-2 px-4 py-2.5 text-xs font-bold rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00D4FF] text-white shadow-md hover:shadow-lg transition"
          >
            <UserPlus className="w-4 h-4" />
            <span>{t("Inviter un collaborateur", "Invite Employee")}</span>
          </button>}
        </div>
      </header>

      {error && (
        <div role="alert" className="flex items-center gap-2.5 p-4 rounded-xl border border-rose-200 bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 text-sm">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successNotice && (
        <div role="status" className="flex items-center gap-2.5 p-4 rounded-xl border border-emerald-200 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-sm">
          <CheckCircle className="w-4 h-4 shrink-0" />
          <span>{successNotice}</span>
        </div>
      )}

      {/* PLAN LIMITS CAPACITY CARD */}
      <section className="space-y-4 rounded-2xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-5 text-white shadow-lg">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
              {t("Abonnement actuel", "Current plan")}
            </p>
            <p className="mt-1 text-lg font-extrabold capitalize">
              {capacity?.plan_code || t("Standard", "Standard")}
            </p>
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
              {t("Utilisateurs actifs", "Active users")}
            </p>
            <p className="mt-1 text-2xl font-extrabold">{capacity ? capacity.active_users : team.length}</p>
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
              {t("Invitations en attente", "Pending invites")}
            </p>
            <p className="mt-1 text-2xl font-extrabold">{pendingInvites.length}</p>
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
              {t("Places disponibles", "Seats available")}
            </p>
            <p className="mt-1 text-2xl font-extrabold">
              {capacity && capacity.max_users !== null
                ? Math.max(0, capacity.max_users - capacity.active_users - pendingInvites.length)
                : t("Selon contrat", "Per contract")}
            </p>
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
              {t("Quota autorisé", "Authorized quota")}
            </p>
            <p className="mt-1 text-lg font-extrabold">
              {capacity && capacity.max_users !== null
                ? `${capacity.max_users} ${t("utilisateurs", "users")}`
                : t("Base 3 · Pro 10 · Ent.", "Base 3 · Pro 10 · Ent.")}
            </p>
          </div>
        </div>
        {capacity && capacity.max_users !== null && capacity.max_users > 0 && (
          <div className="space-y-1">
            <div className="h-2 overflow-hidden rounded-full bg-white/15">
              <div
                className={`h-full rounded-full transition-all ${
                  capacity.active_users + pendingInvites.length >= capacity.max_users
                    ? "bg-amber-400"
                    : "bg-gradient-to-r from-[#00B4D8] to-[#0076FF]"
                }`}
                style={{
                  width: `${Math.min(100, Math.round(((capacity.active_users + pendingInvites.length) / capacity.max_users) * 100))}%`,
                }}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-blue-100/80">
              <span>{t("Aucun utilisateur supprimé lors d'un changement de forfait.", "No user deleted on plan change.")}</span>
              <span className="flex flex-wrap gap-3">
                <a href="/billing/customize" className="font-semibold text-cyan-300 underline hover:text-cyan-200">
                  {t("Changer de forfait / options", "Change plan / options")}
                </a>
                <a href="/settings" className="font-semibold text-blue-100 underline hover:text-white">
                  {t("Résiliation et compte", "Cancel & account")}
                </a>
              </span>
            </div>
          </div>
        )}
      </section>

      {/* BRIEFING IA */}
      {briefing && (
        <section className="rounded-3xl border border-blue-100 dark:border-blue-900/40 bg-gradient-to-r from-blue-50/60 to-white dark:from-blue-950/20 dark:to-[#0B132B] p-6 shadow-xs space-y-3">
          <div className="flex items-center gap-2 text-blue-900 dark:text-blue-200 font-bold text-sm">
            <Sparkles className="w-4 h-4 text-[#0076FF]" />
            <span>{`${t("Priorités du jour", "Today's Priorities")} — ${occupationTitleFromStored(briefing.job_title, locale)}`}</span>
          </div>
          <ul className="space-y-1.5 text-xs sm:text-sm text-slate-700 dark:text-slate-300">
            {briefing.recommendations.map((item, idx) => (
              <li key={idx} className="flex items-center gap-2">
                <ChevronRight className="w-3.5 h-3.5 text-[#0076FF] shrink-0" />
                <span>{localizeBriefingRecommendation(item, locale)}</span>
              </li>
            ))}
            {briefing.recommendations.length === 0 && (
              <li className="text-slate-500 italic">
                {t("Aucune alerte opérationnelle en cours.", "No current operational alerts.")}
              </li>
            )}
          </ul>
        </section>
      )}

      {/* GRID: TEAM & TASKS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        {/* TEAM MEMBERS */}
        <section className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0B132B] p-6 shadow-xs space-y-5">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
            <div className="flex items-center gap-2.5 font-bold text-slate-900 dark:text-white text-base">
              <Users className="w-5 h-5 text-[#0076FF]" />
              <span>{t("Membres de l'entreprise", "Team Members")}</span>
            </div>
            <span className="text-xs px-2.5 py-1 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono">
              {team.length}
            </span>
          </div>

          <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {team.map((member) => (
              <div key={member.id} className="py-3.5 space-y-2">
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-blue-100 to-cyan-100 dark:from-blue-950 dark:to-slate-800 text-[#0076FF] dark:text-[#00D4FF] font-bold text-xs flex items-center justify-center shrink-0">
                    {`${member.first_name?.[0] || ""}${member.last_name?.[0] || ""}`.toUpperCase() || "U"}
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="font-bold text-slate-900 dark:text-white text-sm break-words">
                      {member.first_name} {member.last_name}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400 break-words mt-0.5">
                      {occupationTitleFromStored(member.job_title, locale)} · {localizedDepartment(member.department, locale, t)}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400 break-words mt-0.5">
                      {globalV3Text(locale, "Relève de", "Reports to")}: {team.find((item) => item.id === member.reports_to_user_id)?.first_name
                        ? `${team.find((item) => item.id === member.reports_to_user_id)?.first_name} ${team.find((item) => item.id === member.reports_to_user_id)?.last_name}`
                        : globalV3Text(locale, "Non assigné", "Unassigned")}
                    </p>
                    {canManage && member.email && (
                      <p className="text-xs text-slate-500 dark:text-slate-400 break-all">{member.email}</p>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 pl-[52px]">
                  <span className="px-2.5 py-1 rounded-full bg-slate-100 dark:bg-slate-800 text-[10px] font-bold text-slate-700 dark:text-slate-300 uppercase">
                    {occupationTitleFromStored(member.job_title || member.role, locale)}
                  </span>
                  {isOwner && member.role !== "owner" && member.id !== identity?.user.id && (
                    <button
                      type="button"
                      className="text-[10px] font-bold uppercase text-[#0076FF]"
                      onClick={() => {
                        setCorrectionMember(member);
                        setNewEmail("");
                        setConfirmEmail("");
                        setError("");
                      }}
                    >
                      {t("Corriger l'adresse", "Correct the address")}
                    </button>
                  )}
                  {canManage && member.role !== "owner" && member.id !== identity?.user.id && (
                    <label className="text-[10px] font-bold uppercase text-slate-600 dark:text-slate-300">
                      {globalV3Text(locale, "Relève de", "Reports to")}
                      <select
                        className="ml-2 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[10px] dark:border-slate-700 dark:bg-slate-900"
                        value={member.reports_to_user_id ?? ""}
                        onChange={(event) => {
                          const value = event.target.value || null;
                          void apiFetch(`/api/v1/employees/${member.id}`, {
                            method: "PATCH",
                            body: JSON.stringify({ reports_to_user_id: value }),
                          }).then(() => load());
                        }}
                      >
                        <option value="">{globalV3Text(locale, "Non assigné", "Unassigned")}</option>
                        {team.filter((item) => item.id !== member.id).map((item) => (
                          <option key={item.id} value={item.id}>{item.first_name} {item.last_name}</option>
                        ))}
                      </select>
                    </label>
                  )}
                  {canManage && member.role !== "owner" && member.id !== identity?.user.id && (
                    <button
                      type="button"
                      className="text-[10px] font-bold uppercase text-rose-600"
                      onClick={() => {
                        void apiFetch(`/api/v1/employees/${member.id}`, {
                          method: "PATCH",
                          body: JSON.stringify({ is_active: member.is_active === false }),
                        }).then(() => load());
                      }}
                    >
                      {member.is_active === false ? (t("Réactiver", "Restore")) : (t("Retirer l'accès", "Remove access"))}
                    </button>
                  )}
                </div>
              </div>
            ))}
            {canManage && pendingInvites.map((invite) => {
              const initials = invite.job_title
                .split(/\s+/)
                .slice(0, 2)
                .map((word) => word[0] || "")
                .join("")
                .toUpperCase() || "E";
              return (
                <div key={invite.id} className="py-3.5 space-y-2">
                  <div className="flex items-start gap-3">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-blue-100 to-cyan-100 dark:from-blue-950 dark:to-slate-800 text-[#0076FF] dark:text-[#00D4FF] font-bold text-xs flex items-center justify-center shrink-0">
                      {initials}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="font-bold text-slate-900 dark:text-white text-sm break-words">{occupationTitleFromStored(invite.job_title, locale)}</p>
                      <p className="text-xs text-slate-500 dark:text-slate-400 break-all mt-0.5">
                        {invite.email}
                      </p>
                      {invite.member_name && (
                        <p className="text-[11px] text-amber-700 dark:text-amber-300 break-words">
                          {`${t("Cette adresse appartient déjà à", "This address already belongs to")} ${invite.member_name}. ${t("Corrigez d'abord son accès.", "Correct that access first.")}`}
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pl-[52px]">
                    <span className="px-2.5 py-1 rounded-full bg-slate-100 dark:bg-slate-800 text-[10px] font-bold text-slate-700 dark:text-slate-300 uppercase">
                      {occupationTitleFromStored(invite.job_title, locale)}
                    </span>
                    <button
                      type="button"
                      className="text-[10px] font-bold uppercase text-rose-600"
                      onClick={() => {
                        void apiFetch(`/api/v1/workspace/invitations/${invite.id}/revoke`, { method: "POST" }).then(() => load());
                      }}
                    >
                      {t("Révoquer", "Revoke")}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* TASKS LIST */}
        <section className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0B132B] p-6 shadow-xs space-y-5">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
            <div className="flex items-center gap-2.5 font-bold text-slate-900 dark:text-white text-base">
              <Briefcase className="w-5 h-5 text-purple-600" />
              <span>{t("Missions & Tâches assignées", "Assigned Tasks")}</span>
            </div>
            <span className="text-xs px-2.5 py-1 rounded-full bg-purple-50 dark:bg-purple-950 text-purple-700 dark:text-purple-300 font-mono">
              {tasks.filter((t) => t.status !== "done").length} {t("en cours", "open")}
            </span>
          </div>

          {tasks.length === 0 && !loading && (
            <div className="py-8 text-center text-xs text-slate-400">
              {t("Aucune tâche assignée pour le moment.", "No tasks assigned yet.")}
            </div>
          )}

          <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {tasks.map((task) => {
              const isDone = task.status === "done";
              return (
                <div key={task.id} className="py-3 flex items-center justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <p className={`text-sm font-semibold truncate ${isDone ? "line-through text-slate-400" : "text-slate-900 dark:text-white"}`}>
                      {task.title}
                    </p>
                    <div className="flex items-center gap-2 text-[10px]">
                      <span className={`px-2 py-0.5 rounded-md font-bold uppercase ${
                        task.priority === "high"
                          ? "bg-rose-100 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300"
                          : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                      }`}>
                        {task.priority}
                      </span>
                    </div>
                  </div>

                  {!isDone ? (
                    <button
                      onClick={() => void handleCompleteTask(task.id)}
                      className="px-3 py-1.5 rounded-xl text-xs font-bold bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 hover:bg-emerald-100 transition shrink-0"
                    >
                      {t("Terminer", "Complete")}
                    </button>
                  ) : (
                    <span className="text-emerald-600 flex items-center gap-1 text-xs shrink-0">
                      <Check className="w-4 h-4" />
                      <span>{t("Terminée", "Done")}</span>
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {correctionMember && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
          <form
            className="w-full max-w-lg rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0B132B] shadow-2xl p-6 sm:p-7 space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (newEmail.trim().toLowerCase() !== confirmEmail.trim().toLowerCase()) {
                setError(t("Les deux adresses doivent être identiques.", "The two addresses must match."));
                return;
              }
              setCorrecting(true);
              setError("");
              void apiFetch(`/api/v1/workspace/employees/${correctionMember.id}/email-correction`, {
                method: "POST",
                body: JSON.stringify({ new_email: newEmail.trim(), confirm_email: confirmEmail.trim() }),
              })
                .then(async (response) => {
                  const payload = await response.json().catch(() => ({}));
                  setSuccessNotice(
                    payload.release_required
                      ? t("Cette adresse est déjà un compte. Un message lui a été envoyé. Rien ne change tant qu'elle n'a pas confirmé et choisi une adresse de remplacement pour l'autre compte.", "This address is already an account. A message was sent to it. Nothing changes until that inbox confirms and chooses a replacement address for the other account.")
                      : t("Confirmation envoyée à la nouvelle adresse. Le compte, le poste et les droits restent inchangés jusqu'à cette confirmation.", "Confirmation sent to the new address. The account, job and permissions stay unchanged until then."),
                  );
                  setCorrectionMember(null);
                })
                .catch((err: unknown) => {
                  setError(err instanceof ApiRequestError && err.publicMessage
                    ? err.publicMessage
                    : (t("Cette adresse ne peut pas être utilisée.", "This address cannot be used.")));
                })
                .finally(() => setCorrecting(false));
            }}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-extrabold text-slate-900 dark:text-white text-lg">
                {t("Corriger l'adresse", "Correct the address")}
              </h3>
              <button type="button" onClick={() => setCorrectionMember(null)} className="p-2 text-slate-400">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-slate-500">
              {`${correctionMember.first_name} ${correctionMember.last_name} ${t("garde le même compte, le poste", "keeps the same account, the")} ${occupationTitleFromStored(correctionMember.job_title, locale)} ${t("et ses droits. La nouvelle adresse doit confirmer. Une adresse déjà utilisée par un autre compte est refusée.", "job and the same permissions. The new address must confirm. An address already used by another account is refused.")}`}
            </p>
            <label className="block text-xs font-bold uppercase tracking-wider text-slate-500">
              {t("Nouvelle adresse", "New address")}
              <input required type="email" value={newEmail} onChange={(event) => setNewEmail(event.target.value)} className="mt-1.5 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-4 py-2.5 text-sm font-normal normal-case text-slate-900 dark:text-white" />
            </label>
            <label className="block text-xs font-bold uppercase tracking-wider text-slate-500">
              {t("Confirmer la nouvelle adresse", "Confirm the new address")}
              <input required type="email" value={confirmEmail} onChange={(event) => setConfirmEmail(event.target.value)} className="mt-1.5 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-4 py-2.5 text-sm font-normal normal-case text-slate-900 dark:text-white" />
            </label>
            {error && <p role="alert" className="text-sm text-rose-600">{error}</p>}
            <button type="submit" disabled={correcting} className="w-full rounded-xl bg-[#0076FF] px-4 py-3 text-sm font-bold text-white">
              {correcting ? (t("Envoi...", "Sending...")) : (t("Envoyer la confirmation", "Send the confirmation"))}
            </button>
          </form>
        </div>
      )}

      {/* INVITE MODAL */}
      {isInviteModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="w-full max-w-lg rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0B132B] shadow-2xl p-6 sm:p-7 space-y-5">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="p-2.5 rounded-xl bg-blue-100 dark:bg-blue-950 text-[#0076FF]">
                  <UserPlus className="w-5 h-5" />
                </div>
                <h3 className="font-extrabold text-slate-900 dark:text-white text-lg">
                  {t("Inviter un collaborateur", "Invite Employee")}
                </h3>
              </div>
              <button
                onClick={() => setIsInviteModalOpen(false)}
                className="p-2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-xl"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleInvite} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider mb-1.5">
                  {t("Courriels professionnels (séparés par des virgules pour invitations multiples)", "Work Emails (comma or space separated for bulk invite)")}
                </label>
                <textarea
                  rows={2}
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="alice@votre-entreprise.ca, bob@votre-entreprise.ca"
                  className="w-full px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider mb-1.5" htmlFor="invite-responsibility">
                  {t("Responsabilité", "Responsibility")}
                </label>
                <select
                  id="invite-responsibility"
                  value={inviteResponsibilityId}
                  onChange={(e) => setInviteResponsibilityId(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
                >
                  {COMPANY_SIZES.map((size) => (
                    <optgroup key={size.id} label={t(size.fr, size.en)}>
                      {COMPANY_RESPONSIBILITIES.filter((item) => item.size === size.id).map((item) => (
                        <option key={item.id} value={item.id}>
                          {occupationTitle(item, locale)}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
                {(() => {
                  const chosen = responsibilityById(inviteResponsibilityId);
                  return (
                    <p className="mt-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                      {`${occupationDepartment(chosen, locale)}. ${t(ACCESS_SUMMARY[chosen.access].fr, ACCESS_SUMMARY[chosen.access].en)}. ${t("Le poste n'est saisi qu'une fois.", "The position is entered once.")}`}
                    </p>
                  );
                })()}
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-100 dark:border-slate-800">
                <button
                  type="button"
                  onClick={() => setIsInviteModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl text-slate-600 dark:text-slate-400"
                >
                  {t("Fermer", "Close")}
                </button>
                <button
                  type="submit"
                  disabled={inviting}
                  className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#0076FF] text-white font-bold text-xs shadow-md"
                >
                  {inviting ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Mail className="w-4 h-4" />}
                  <span>{t("Envoyer l'invitation", "Send Invitation")}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* CREATE TASK MODAL */}
      {isTaskModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="w-full max-w-lg rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0B132B] shadow-2xl p-6 sm:p-7 space-y-5">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="p-2.5 rounded-xl bg-purple-100 dark:bg-purple-950 text-purple-600">
                  <Briefcase className="w-5 h-5" />
                </div>
                <h3 className="font-extrabold text-slate-900 dark:text-white text-lg">
                  {t("Créer une tâche", "Create Task")}
                </h3>
              </div>
              <button
                onClick={() => setIsTaskModalOpen(false)}
                className="p-2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-xl"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateTask} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider mb-1.5">
                  {t("Titre de la tâche", "Task Title")}
                </label>
                <input
                  type="text"
                  required
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  placeholder={t("ex: Rappeler le client pour confirmation", "e.g. Call client for confirmation")}
                  className="w-full px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider mb-1.5">
                    {t("Assigner à", "Assign to")}
                  </label>
                  <select
                    value={taskAssigneeId}
                    onChange={(e) => setTaskAssigneeId(e.target.value)}
                    className="w-full px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
                  >
                    <option value="">{t("Moi-même (Par défaut)", "Myself (Default)")}</option>
                    {team.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.first_name} {m.last_name} ({occupationTitleFromStored(m.job_title, locale)})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider mb-1.5">
                    {t("Priorité", "Priority")}
                  </label>
                  <select
                    value={taskPriority}
                    onChange={(e) => setTaskPriority(e.target.value)}
                    className="w-full px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
                  >
                    <option value="low">{t("Basse", "Low")}</option>
                    <option value="medium">{t("Moyenne", "Medium")}</option>
                    <option value="high">{t("Haute / Urgente", "High / Urgent")}</option>
                  </select>
                </div>
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-100 dark:border-slate-800">
                <button
                  type="button"
                  onClick={() => setIsTaskModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl text-slate-600 dark:text-slate-400"
                >
                  {t("Annuler", "Cancel")}
                </button>
                <button
                  type="submit"
                  disabled={creatingTask}
                  className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-purple-600 text-white font-bold text-xs shadow-md"
                >
                  {creatingTask ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                  <span>{t("Créer la mission", "Create Task")}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

function localizedDepartment(
  department: string | null | undefined,
  locale: string,
  t: (french: string, english: string) => string,
): string {
  const value = (department || "").trim();
  if (!value || value.toLowerCase() === "general" || value.toLowerCase() === "général") {
    return t("Général", "General");
  }
  return value;
}

function localizeBriefingRecommendation(item: string, locale: string): string {
  const overdue = item.match(/^(\d+) tâche\(s\) en retard à traiter en priorité\.$/);
  if (overdue) {
    return `${overdue[1]} ${globalV3Text(locale, "tâche(s) en retard à traiter en priorité.", "overdue task(s) to handle first.")}`;
  }
  const dueToday = item.match(/^(\d+) échéance\(s\) aujourd'hui\.$/);
  if (dueToday) {
    return `${dueToday[1]} ${globalV3Text(locale, "échéance(s) aujourd'hui.", "deadline(s) today.")}`;
  }
  if (item === "Aucune responsabilité n'est encore attribuée. Demandez-les à votre gestionnaire.") {
    return globalV3Text(
      locale,
      "Aucune responsabilité n'est encore attribuée. Demandez-les à votre gestionnaire.",
      "No responsibility has been assigned yet. Ask your manager.",
    );
  }
  if (item === "Aucun module métier n'est encore activé pour cette entreprise.") {
    return globalV3Text(
      locale,
      "Aucun module métier n'est encore activé pour cette entreprise.",
      "No business module is active for this company yet.",
    );
  }
  return item;
}
