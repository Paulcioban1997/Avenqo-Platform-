"use client";

import React, { useCallback, useEffect, useState } from "react";
import { FolderKanban, Plus, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { localizeModuleName } from "@/lib/i18n/status-labels";

type Overview = {
  projects_count: number;
  projects_by_status: Record<string, number>;
  tasks_by_status: Record<string, number>;
  total_logged_hours: number;
  budget_cents_by_currency: Record<string, number>;
  actual_cost_cents_by_currency: Record<string, number>;
};

type Project = { id: string; code: string; name: string; status: string; currency: string; budget_cents: number; actual_cost_cents: number; target_end_date?: string | null };

export default function ProjectsPage() {
  const { locale } = useLocale();
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [budget, setBudget] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [ovR, listR] = await Promise.all([
        apiFetch("/api/v1/projects/overview", { cache: "no-store" }),
        apiFetch("/api/v1/projects", { cache: "no-store" }),
      ]);
      setOverview((await ovR.json()) as Overview);
      const data = (await listR.json()) as { projects?: Project[] };
      setProjects(Array.isArray(data.projects) ? data.projects : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Module Projets indisponible ou non activé.", "Projects module unavailable or not enabled."));
    } finally {
      setLoading(false);
    }
  }, [locale]);

  useEffect(() => { void load(); }, [load]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true); setError("");
    try {
      await apiFetch("/api/v1/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim(), budget_cents: Math.round((Number(budget) || 0) * 100), status: "active" }),
      });
      setName(""); setBudget("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Échec de création du projet.", "Failed to create project."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400">
              <FolderKanban className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">{localizeModuleName("projects", locale)}</h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {t("Projets, tâches, feuilles de temps et contrôle budgétaire.", "Projects, tasks, timesheets, and budget tracking.")}
              </p>
            </div>
          </div>
          <button type="button" onClick={() => void load()} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-white/10 dark:hover:bg-white/5">
            <RefreshCw className="h-3.5 w-3.5" /> {t("Actualiser", "Refresh")}
          </button>
        </div>

        {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-200">{error}</div>}

        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Projets", "Projects")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.projects_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Heures saisies", "Logged hours")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.total_logged_hours.toFixed(1) : "—"} h</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Tâches actives", "Open tasks")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">
              {overview ? (overview.tasks_by_status.todo ?? 0) + (overview.tasks_by_status.in_progress ?? 0) + (overview.tasks_by_status.review ?? 0) : "—"}
            </p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Tâches terminées", "Completed tasks")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? (overview.tasks_by_status.done ?? 0) : "—"}</p>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
          <h2 className="text-base font-semibold">{t("Nouveau projet", "New project")}</h2>
          <form onSubmit={(e) => void create(e)} className="mt-3 grid gap-3 sm:grid-cols-3">
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Nom du projet", "Project name")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" required />
            <input type="number" step="0.01" min="0" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder={t("Budget (CAD)", "Budget (CAD)")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" />
            <button type="submit" disabled={saving} className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50">
              <Plus className="h-4 w-4" /> {t("Créer", "Create")}
            </button>
          </form>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
          <h2 className="text-base font-semibold">{t("Portefeuille de projets", "Project portfolio")}</h2>
          {loading ? <p className="mt-3 text-sm text-slate-500">{t("Chargement…", "Loading…")}</p>
            : projects.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucun projet enregistré pour cette entreprise.", "No projects recorded yet.")}</p>
              : (
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="text-xs text-slate-500"><tr><th className="py-2">{t("Code", "Code")}</th><th className="py-2">{t("Projet", "Project")}</th><th className="py-2">{t("Statut", "Status")}</th><th className="py-2">{t("Budget", "Budget")}</th><th className="py-2">{t("Réel", "Actual")}</th></tr></thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                      {projects.map((p) => (
                        <tr key={p.id}>
                          <td className="py-2 font-mono text-xs">{p.code}</td>
                          <td className="py-2 font-medium">{p.name}</td>
                          <td className="py-2">{p.status}</td>
                          <td className="py-2 tabular-nums">{(p.budget_cents / 100).toFixed(2)} {p.currency}</td>
                          <td className="py-2 tabular-nums">{(p.actual_cost_cents / 100).toFixed(2)} {p.currency}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
        </section>
      </div>
    </AppShell>
  );
}
