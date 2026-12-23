"use client";

import { useEffect, useState } from "react";
import { ShieldAlert, Pill, ClipboardList } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface PharmacyOverview {
  is_synthetic_prototype: boolean;
  regulatory_notice: string;
  summary: {
    inventory_items: number;
    pending_human_counts: number;
    prep_tasks_open: number;
    awaiting_pharmacist_review: number;
  };
  inventory: Array<{
    id: string;
    sku: string;
    label: string;
    on_hand_units: number;
    proposed_vision_count: number | null;
    vision_count_status: string;
  }>;
  prep_queue: Array<{
    id: string;
    reference: string;
    workflow_stage: string;
    notes_admin: string | null;
  }>;
}

export function PharmacyWorkspaceView() {
  const [data, setData] = useState<PharmacyOverview | null>(null);

  useEffect(() => {
    apiFetch("/api/v1/pharmacy/overview", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) return;
        setData((await res.json()) as PharmacyOverview);
      })
      .catch(() => undefined);
  }, []);

  return (
    <section className="space-y-5 p-4 sm:p-6" data-testid="pharmacy-workspace-view">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-cyan-400/25 bg-gradient-to-r from-[#051226] via-[#092145] to-[#061329] p-5 text-white">
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-cyan-500/20 p-2.5 text-cyan-300">
            <Pill size={22} />
          </div>
          <div>
            <h1 className="text-xl font-extrabold">Pharmacie — Prototype administratif</h1>
            <p className="text-xs text-cyan-100/75">
              Inventaire &amp; comptage assisté (validation humaine) · Flux administratif des ordonnances
            </p>
          </div>
        </div>
        <span className="rounded-full border border-purple-400/40 bg-purple-500/20 px-3 py-1 text-[11px] font-bold text-purple-200">
          Données synthétiques uniquement
        </span>
      </div>

      <div className="flex items-start gap-2.5 rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs text-amber-900 dark:text-amber-100">
        <ShieldAlert size={16} className="mt-0.5 shrink-0" />
        <span>
          {data?.regulatory_notice ||
            "Prototype strictement synthétique et administratif. Aucun diagnostic, choix de médicament, calcul de posologie ni autorisation automatique de délivrance."}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs text-slate-500 dark:text-slate-300">Articles inventaire</p>
          <p className="mt-1 text-2xl font-extrabold">{data?.summary.inventory_items ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs text-slate-500 dark:text-slate-300">Comptages à valider</p>
          <p className="mt-1 text-2xl font-extrabold text-amber-500">{data?.summary.pending_human_counts ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs text-slate-500 dark:text-slate-300">File administrative</p>
          <p className="mt-1 text-2xl font-extrabold text-cyan-500">{data?.summary.prep_tasks_open ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs text-slate-500 dark:text-slate-300">En attente pharmacien</p>
          <p className="mt-1 text-2xl font-extrabold text-purple-400">{data?.summary.awaiting_pharmacist_review ?? 0}</p>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <h2 className="text-sm font-extrabold text-slate-900 dark:text-white">Inventaire &amp; comptage assisté</h2>
          <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
            Toute proposition assistée par vision reste en attente de confirmation humaine explicite.
          </p>
          {(data?.inventory ?? []).length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">Aucun article synthétique chargé.</p>
          ) : (
            <ul className="mt-3 space-y-2 text-xs">
              {(data?.inventory ?? []).map((item) => (
                <li key={item.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10">
                  <span><strong>{item.sku}</strong> — {item.label}</span>
                  <span className="font-mono">{item.on_hand_units} unités</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <h2 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
            <ClipboardList size={16} className="text-cyan-400" />
            File administrative de préparation
          </h2>
          {(data?.prep_queue ?? []).length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">Aucune tâche administrative en attente.</p>
          ) : (
            <ul className="mt-3 space-y-2 text-xs">
              {(data?.prep_queue ?? []).map((t) => (
                <li key={t.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10">
                  <span>{t.reference}</span>
                  <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-[10px] font-bold text-cyan-600 dark:text-cyan-200">
                    {t.workflow_stage}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
