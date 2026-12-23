"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, Calendar, CheckSquare, Compass, FileText, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface MyDayPayload {
  date_utc: string;
  user: { id: string; name: string; role: string; job_title: string; department: string | null };
  sector_code: string;
  sector_name_fr: string;
  enterprise_config_summary: { org_structure: string; departments: string[]; work_mode: string; config_version: number };
  missions: Array<{ id: string; reference: string; title: string; subtitle: string; status: string; due_at: string | null; href: string }>;
  priority_tasks: Array<{ id: string; reference: string; title: string; status: string; href: string }>;
  deadlines: Array<{ id: string; label: string; due_at: string }>;
  alerts: Array<{ severity: string; title: string; href: string }>;
  required_documents: Array<{ id: string; title: string; status: string; href: string }>;
  authorized_kpis: Array<{ label: string; value: number | string }>;
  ai_prompts: string[];
  ai_credits_consumed: number;
}

export function MyDayView() {
  const [data, setData] = useState<MyDayPayload | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch("/api/v1/my-day")
      .then(async (res) => {
        if (!res.ok) throw new Error("Impossible de charger votre espace Ma journée.");
        const json = (await res.json()) as MyDayPayload;
        if (active) setData(json);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Erreur de chargement");
      });
    return () => {
      active = false;
    };
  }, []);

  if (error) {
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

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#07152a] via-[#0b1f3d] to-[#0a1630] p-6 text-white shadow-xl">
        <div className="flex items-center gap-3">
          <div className="flex size-12 items-center justify-center rounded-2xl bg-cyan-500/20 text-cyan-300">
            <Compass size={24} />
          </div>
          <div>
            <h1 className="text-xl font-extrabold">Ma journée — {data.user.name}</h1>
            <p className="text-xs text-blue-100/75">
              {data.user.job_title} · {data.sector_name_fr} · {data.date_utc}
            </p>
          </div>
        </div>
        <span className="rounded-full border border-cyan-400/30 bg-cyan-500/15 px-3 py-1 text-xs font-bold text-cyan-200">
          {data.ai_credits_consumed} crédit IA consommé
        </span>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {data.authorized_kpis.map((kpi) => (
          <div key={kpi.label} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-white/10 dark:bg-[#081730]">
            <p className="text-xs text-slate-500 dark:text-slate-400">{kpi.label}</p>
            <p className="mt-1 text-2xl font-extrabold text-cyan-600 dark:text-cyan-300">{kpi.value}</p>
          </div>
        ))}
      </section>

      {data.alerts.length > 0 && (
        <section className="space-y-2">
          {data.alerts.map((al, i) => (
            <Link
              key={`${al.title}-${i}`}
              href={al.href}
              className="flex items-center gap-3 rounded-2xl border border-amber-400/35 bg-amber-500/10 px-4 py-3 text-xs font-semibold text-amber-800 hover:bg-amber-500/15 dark:text-amber-200"
            >
              <AlertTriangle size={16} />
              <span>{al.title}</span>
            </Link>
          ))}
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/10 dark:bg-[#081730]">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-extrabold">
            <Calendar size={16} className="text-cyan-400" />
            Missions assignées ({data.missions.length})
          </h2>
          {data.missions.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">Aucune mission assignée pour aujourd&apos;hui.</p>
          ) : (
            <ul className="space-y-2">
              {data.missions.map((m) => (
                <li key={m.id}>
                  <Link href={m.href} className="block rounded-xl border border-slate-200 p-3 hover:border-cyan-400/50 dark:border-white/10">
                    <div className="flex items-center justify-between gap-2 text-xs font-bold">
                      <span>{m.reference} — {m.title}</span>
                      <span className="rounded-full bg-cyan-500/15 px-2 py-0.5 text-[10px] text-cyan-600 dark:text-cyan-200">{m.status}</span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{m.subtitle}</p>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/10 dark:bg-[#081730]">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-extrabold">
            <CheckSquare size={16} className="text-emerald-400" />
            Tâches prioritaires ({data.priority_tasks.length})
          </h2>
          {data.priority_tasks.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">Aucune tâche prioritaire en attente.</p>
          ) : (
            <ul className="space-y-2">
              {data.priority_tasks.map((task) => (
                <li key={task.id}>
                  <Link href={task.href} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 p-3 text-xs hover:border-cyan-400/50 dark:border-white/10">
                    <span className="font-semibold">{task.reference} — {task.title}</span>
                    <span className="rounded-full bg-purple-500/15 px-2 py-0.5 text-[10px] font-bold text-purple-600 dark:text-purple-200">{task.status}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/10 dark:bg-[#081730]">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-extrabold">
            <FileText size={16} className="text-sky-400" />
            Documents nécessaires ({data.required_documents.length})
          </h2>
          {data.required_documents.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">Aucun document en attente.</p>
          ) : (
            <ul className="space-y-2">
              {data.required_documents.map((doc) => (
                <li key={doc.id}>
                  <Link href={doc.href} className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-xs hover:border-cyan-400/50 dark:border-white/10">
                    <span className="font-semibold">{doc.title}</span>
                    <span className="text-[11px] text-cyan-600 dark:text-cyan-300">{doc.status}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-2xl border border-purple-400/25 bg-purple-500/5 p-5 dark:bg-[#0e1633]">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-extrabold">
            <Sparkles size={16} className="text-purple-400" />
            Assistant IA contextualisé (facultatif)
          </h2>
          <p className="mb-3 text-[11px] text-slate-600 dark:text-slate-300">
            Structure : {data.enterprise_config_summary.org_structure} · Mode : {data.enterprise_config_summary.work_mode} · v{data.enterprise_config_summary.config_version}
          </p>
          <ul className="space-y-2 text-xs">
            {data.ai_prompts.map((prompt) => (
              <li key={prompt} className="rounded-xl border border-purple-400/20 bg-white/70 px-3 py-2 font-medium dark:bg-white/5">
                {prompt}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
