"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  CheckSquare,
  Clock,
  Compass,
  FileText,
  Plus,
  Sparkles,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface WorkforceTaskItem {
  id: string;
  assignee_user_id: string;
  title: string;
  description: string | null;
  scheduled_date: string;
  start_time: string | null;
  end_time: string | null;
  duration_minutes: number;
  priority: string;
  status: "todo" | "in_progress" | "blocked" | "done";
  blocker_reason: string | null;
}

interface MyDayPayload {
  date_utc: string;
  user: {
    id: string;
    name: string;
    role: string;
    job_title: string;
    department: string | null;
    is_supervisor?: boolean;
  };
  sector_code: string;
  sector_name_fr: string;
  progress?: { done: number; total: number; blocked: number };
  tasks?: WorkforceTaskItem[];
  appointments?: Array<{ id: string; title: string; start_time: string; status: string; href: string }>;
  team_members?: Array<{ id: string; name: string; role: string }>;
  missions: Array<{ id: string; reference: string; title: string; subtitle: string; status: string; due_at: string | null; href: string }>;
  priority_tasks: Array<{ id: string; reference: string; title: string; status: string; href: string }>;
  deadlines: Array<{ id: string; label: string; due_at: string }>;
  alerts: Array<{ severity: string; title: string; href: string }>;
  required_documents: Array<{ id: string; title: string; status: string; href: string }>;
  authorized_kpis: Array<{ label: string; value: number | string }>;
  ai_prompts: string[];
  ai_credits_consumed: number;
}

const TIMELINE_HOURS = ["08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"];

export function MyDayView() {
  const [data, setData] = useState<MyDayPayload | null>(null);
  const [error, setError] = useState("");
  const [viewMode, setViewMode] = useState<"day" | "list" | "calendar">("day");
  const [showCreate, setShowCreate] = useState(false);
  const [createTitle, setCreateTitle] = useState("");
  const [createStart, setCreateStart] = useState("09:00");
  const [createDuration, setCreateDuration] = useState(30);
  const [createPriority, setCreatePriority] = useState("medium");
  const [createAssignee, setCreateAssignee] = useState("");
  const [blockerTaskId, setBlockerTaskId] = useState<string | null>(null);
  const [blockerText, setBlockerText] = useState("");
  const [brief, setBrief] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/my-day");
      if (!res.ok) throw new Error("Impossible de charger votre espace Ma journée.");
      const json = (await res.json()) as MyDayPayload;
      setData(json);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur de chargement");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createTitle.trim()) return;
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/my-day/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: createTitle.trim(),
          start_time: createStart,
          duration_minutes: createDuration,
          priority: createPriority,
          assignee_user_id: createAssignee || null,
        }),
      });
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setError(err.detail || "Création impossible.");
        return;
      }
      setCreateTitle("");
      setCreateAssignee("");
      setShowCreate(false);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const toggleTaskDone = async (task: WorkforceTaskItem) => {
    const nextStatus = task.status === "done" ? "todo" : "done";
    await apiFetch(`/api/v1/my-day/tasks/${task.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: nextStatus }),
    });
    await load();
  };

  const submitBlocker = async () => {
    if (!blockerTaskId || !blockerText.trim()) return;
    setBusy(true);
    try {
      await apiFetch(`/api/v1/my-day/tasks/${blockerTaskId}/blocker`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: blockerText.trim() }),
      });
      setBlockerTaskId(null);
      setBlockerText("");
      await load();
    } finally {
      setBusy(false);
    }
  };

  const loadBrief = async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/my-day/ai-brief", { method: "POST" });
      if (res.ok) {
        const body = (await res.json()) as { summary?: string };
        setBrief(body.summary || "Votre journée est prête.");
      }
    } finally {
      setBusy(false);
    }
  };

  if (error && !data) {
    return (
      <div className="mx-auto max-w-4xl p-6">
        <div className="rounded-2xl border border-rose-400/30 bg-rose-500/10 p-4 text-sm text-rose-200">{error}</div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="mx-auto max-w-6xl p-6 text-sm text-slate-500 dark:text-slate-400">
        Chargement de votre espace Ma journée…
      </div>
    );
  }

  const tasks = data.tasks ?? [];
  const doneCount = data.progress?.done ?? tasks.filter((t) => t.status === "done").length;
  const totalCount = data.progress?.total ?? tasks.length;
  const pct = totalCount > 0 ? Math.round((doneCount / totalCount) * 100) : 0;
  const nextTask = tasks.find((t) => t.status !== "done") ?? null;

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header matching Maquette F */}
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#07152a] via-[#0b1f3d] to-[#0a1630] p-6 text-white shadow-xl">
        <div className="flex items-center gap-4">
          <div className="relative flex size-16 items-center justify-center rounded-full border-4 border-cyan-400/30 bg-[#051226]">
            <span className="text-sm font-extrabold text-cyan-300">
              {doneCount}/{totalCount}
            </span>
          </div>
          <div>
            <h1 className="flex items-center gap-2 text-xl font-extrabold">
              <Compass size={20} className="text-cyan-400" />
              Ma journée — {data.user.name}
            </h1>
            <p className="text-xs text-blue-100/75">
              {data.user.job_title} · {data.sector_name_fr} · {data.date_utc} · {pct} % complété
            </p>
            {nextTask && (
              <p className="mt-1 text-xs font-semibold text-cyan-300">
                Prochaine tâche : {nextTask.title} {nextTask.start_time ? `(${nextTask.start_time})` : ""}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow"
          >
            <Plus size={14} /> Nouvelle tâche
          </button>
          <span className="rounded-full border border-cyan-400/30 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-bold text-cyan-200">
            {data.ai_credits_consumed} crédit IA consommé
          </span>
        </div>
      </header>

      {error && (
        <div className="rounded-xl border border-rose-400/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-700 dark:text-rose-200">
          {error}
        </div>
      )}

      {/* View mode tabs matching Maquette F */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 text-xs font-bold dark:border-white/10 dark:bg-[#081730]">
          {(
            [
              ["day", "Vue journée"],
              ["list", "Liste des tâches"],
              ["calendar", "Calendrier"],
            ] as const
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => setViewMode(k)}
              className={`rounded-lg px-3 py-1.5 ${viewMode === k ? "bg-[#0076FF] text-white" : "text-slate-600 dark:text-slate-300"}`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {/* Main 3-Column Layout matching Maquette F */}
      <div className="grid gap-5 lg:grid-cols-[200px_1fr_320px]">
        {/* Left Hourly Timeline 08:00-17:00 */}
        <aside className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-[#081730]">
          <h2 className="mb-3 flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-slate-500">
            <Clock size={13} className="text-cyan-400" /> Horaire
          </h2>
          <ol className="space-y-2 text-xs">
            {TIMELINE_HOURS.map((hh) => {
              const slotTasks = tasks.filter((t) => (t.start_time || "").startsWith(hh.slice(0, 2)));
              const slotAppts = (data.appointments ?? []).filter((a) => (a.start_time || "").startsWith(hh.slice(0, 2)));
              return (
                <li key={hh} className="flex items-start gap-2 border-b border-slate-100 pb-1.5 last:border-0 dark:border-white/5">
                  <span className="font-mono text-[11px] text-slate-400">{hh}</span>
                  <div className="min-w-0 flex-1 space-y-1">
                    {slotTasks.map((st) => (
                      <div key={st.id} className="truncate rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-bold text-cyan-700 dark:text-cyan-200">
                        {st.title}
                      </div>
                    ))}
                    {slotAppts.map((ap) => (
                      <Link key={ap.id} href={ap.href} className="block truncate rounded bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700 hover:underline dark:text-indigo-200">
                        RDV · {ap.title}
                      </Link>
                    ))}
                  </div>
                </li>
              );
            })}
          </ol>
        </aside>

        {/* Center Interactive Task Table */}
        <section className="space-y-4">
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white dark:border-white/10 dark:bg-[#081730]">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 text-xs font-extrabold dark:border-white/10">
              <span className="flex items-center gap-2">
                <CheckSquare size={15} className="text-emerald-400" />
                Tâches planifiées ({tasks.length})
              </span>
            </div>
            {tasks.length === 0 ? (
              <p className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
                Aucune tâche planifiée pour le moment. Cliquez sur « + Nouvelle tâche » pour démarrer votre journée.
              </p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 dark:bg-white/5">
                  <tr>
                    <th className="p-3 w-8"></th>
                    <th className="p-3">Tâche</th>
                    <th className="p-3">Heure</th>
                    <th className="p-3">Priorité</th>
                    <th className="p-3">Statut</th>
                    <th className="p-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                  {tasks.map((task) => (
                    <tr key={task.id} className="hover:bg-slate-50 dark:hover:bg-white/[0.03]">
                      <td className="p-3">
                        <button
                          type="button"
                          onClick={() => void toggleTaskDone(task)}
                          aria-label={`Marquer ${task.title}`}
                          className={`flex size-5 items-center justify-center rounded-md border ${
                            task.status === "done"
                              ? "border-emerald-400 bg-emerald-500 text-white"
                              : "border-slate-300 dark:border-white/20"
                          }`}
                        >
                          {task.status === "done" && <CheckCircle2 size={13} />}
                        </button>
                      </td>
                      <td className={`p-3 font-semibold ${task.status === "done" ? "line-through opacity-60" : ""}`}>
                        <div>{task.title}</div>
                        {task.blocker_reason && (
                          <div className="mt-0.5 text-[10px] font-normal text-amber-500">
                            Blocage : {task.blocker_reason}
                          </div>
                        )}
                      </td>
                      <td className="p-3 font-mono text-[11px] text-slate-500">{task.start_time || "—"}</td>
                      <td className="p-3 capitalize">{task.priority}</td>
                      <td className="p-3">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            task.status === "done"
                              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                              : task.status === "blocked"
                                ? "bg-amber-500/20 text-amber-700 dark:text-amber-300"
                                : "bg-cyan-500/15 text-cyan-700 dark:text-cyan-200"
                          }`}
                        >
                          {task.status === "done" ? "Terminée" : task.status === "blocked" ? "Bloquée" : "À faire"}
                        </span>
                      </td>
                      <td className="p-3 text-right">
                        {task.status === "done" ? (
                          <button
                            type="button"
                            onClick={() => void toggleTaskDone(task)}
                            className="rounded-lg border border-slate-300 px-2 py-1 text-[10px] font-bold text-slate-600 hover:bg-slate-100 dark:border-white/20 dark:text-slate-300 dark:hover:bg-white/10"
                          >
                            Rouvrir
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              setBlockerTaskId(task.id);
                              setBlockerText(task.blocker_reason || "");
                            }}
                            className="rounded-lg border border-amber-400/40 px-2 py-1 text-[10px] font-bold text-amber-600 dark:text-amber-300"
                          >
                            Blocage
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {data.missions.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-[#081730]">
              <h2 className="mb-2.5 flex items-center gap-2 text-xs font-extrabold">
                <Calendar size={14} className="text-cyan-400" /> Missions sectorielles ({data.missions.length})
              </h2>
              <ul className="space-y-2">
                {data.missions.map((m) => (
                  <li key={m.id}>
                    <Link href={m.href} className="block rounded-xl border border-slate-200 p-3 text-xs hover:border-cyan-400/50 dark:border-white/10">
                      {m.reference} — {m.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        {/* Right Contextual AVENQO IA & Documents Panel */}
        <aside className="space-y-4">
          <div className="rounded-2xl border border-violet-400/25 bg-white p-4 dark:bg-[#081730]">
            <h2 className="mb-2 flex items-center gap-2 text-sm font-extrabold">
              <Sparkles size={15} className="text-violet-400" /> AVENQO IA
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {brief || "Cliquez ci-dessous pour générer un résumé de vos priorités sans consommer de crédit IA."}
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => void loadBrief()}
              className="mt-3 w-full rounded-xl border border-violet-400/40 bg-violet-500/15 px-3 py-2 text-xs font-bold text-violet-700 hover:bg-violet-500/25 dark:text-violet-200"
            >
              Résumer ma journée (0 crédit)
            </button>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-[#081730]">
            <h2 className="mb-2 flex items-center gap-2 text-sm font-extrabold">
              <FileText size={15} className="text-sky-400" /> Documents pertinents ({data.required_documents.length})
            </h2>
            {data.required_documents.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">Aucun document en attente.</p>
            ) : (
              <ul className="space-y-2 text-xs">
                {data.required_documents.map((doc) => (
                  <li key={doc.id}>
                    <Link href={doc.href} className="block rounded-xl border border-slate-200 p-2.5 hover:border-cyan-400/40 dark:border-white/10">
                      {doc.title}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {data.alerts.length > 0 && (
            <div className="space-y-2">
              {data.alerts.map((al, i) => (
                <Link
                  key={`${al.title}-${i}`}
                  href={al.href}
                  className="flex items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-xs font-semibold text-amber-800 dark:text-amber-200"
                >
                  <AlertTriangle size={14} /> <span>{al.title}</span>
                </Link>
              ))}
            </div>
          )}
        </aside>
      </div>

      {/* Create Task Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs">
          <form onSubmit={handleCreateTask} className="w-full max-w-md space-y-4 rounded-2xl border border-cyan-400/20 bg-white p-6 text-xs shadow-2xl dark:bg-[#0B132B]">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-white/10">
              <h3 className="text-sm font-extrabold">Nouvelle tâche</h3>
              <button type="button" onClick={() => setShowCreate(false)}><X size={16} /></button>
            </div>
            <div>
              <label className="mb-1 block font-bold">Titre</label>
              <input
                required
                value={createTitle}
                onChange={(e) => setCreateTitle(e.target.value)}
                placeholder="Ex. Vérifier les livraisons du matin"
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block font-bold">Heure</label>
                <input
                  type="time"
                  value={createStart}
                  onChange={(e) => setCreateStart(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
                />
              </div>
              <div>
                <label className="mb-1 block font-bold">Durée (min)</label>
                <input
                  type="number"
                  min={5}
                  max={480}
                  value={createDuration}
                  onChange={(e) => setCreateDuration(Number(e.target.value) || 30)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block font-bold">Priorité</label>
                <select
                  value={createPriority}
                  onChange={(e) => setCreatePriority(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
                >
                  <option value="low">Faible</option>
                  <option value="medium">Normale</option>
                  <option value="high">Haute</option>
                  <option value="urgent">Urgente</option>
                </select>
              </div>
              {data.user.is_supervisor && (data.team_members?.length ?? 0) > 0 && (
                <div>
                  <label className="mb-1 block font-bold">Assigner à</label>
                  <select
                    value={createAssignee}
                    onChange={(e) => setCreateAssignee(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
                  >
                    <option value="">Me l&apos;assigner</option>
                    {data.team_members?.map((m) => (
                      <option key={m.id} value={m.id}>{m.name} ({m.role})</option>
                    ))}
                  </select>
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowCreate(false)} className="rounded-xl px-4 py-2 font-bold text-slate-500">Annuler</button>
              <button type="submit" disabled={busy} className="rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white">Créer</button>
            </div>
          </form>
        </div>
      )}

      {/* Report Blocker Modal */}
      {blockerTaskId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md space-y-4 rounded-2xl border border-amber-400/30 bg-white p-6 text-xs shadow-2xl dark:bg-[#0B132B]">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-extrabold">Signaler un blocage</h3>
              <button type="button" onClick={() => setBlockerTaskId(null)}><X size={16} /></button>
            </div>
            <textarea
              rows={3}
              value={blockerText}
              onChange={(e) => setBlockerText(e.target.value)}
              placeholder="Décrivez brièvement ce qui bloque cette tâche…"
              className="w-full rounded-xl border border-slate-300 bg-white p-3 dark:border-white/15 dark:bg-slate-900"
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setBlockerTaskId(null)} className="rounded-xl px-4 py-2 font-bold text-slate-500">Annuler</button>
              <button type="button" disabled={busy} onClick={() => void submitBlocker()} className="rounded-xl bg-amber-600 px-4 py-2 font-bold text-white">Signaler</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
