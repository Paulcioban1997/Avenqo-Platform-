"use client";

import { useEffect, useState } from "react";
import { ShieldCheck, Truck, FileText, AlertTriangle } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface FleetDriver {
  id: string;
  driver_name: string;
  vehicle_code: string;
  display_status: string;
  driving_remaining_minutes: number | null;
  availability_verified: boolean;
  recommended_for_dispatch: boolean;
  source_provider: string;
}

interface FleetBoard {
  summary: {
    drivers_count: number;
    on_mission_count: number;
    resting_count: number;
    to_verify_count: number;
    available_count: number;
  };
  drivers: FleetDriver[];
  dispatches: Array<{ id: string; reference: string; origin_city: string; destination_city: string; vehicle_code: string; status: string }>;
  documents: Array<{ id: string; doc_type: string; file_name: string; ocr_status: string; accounting_reconciled: boolean }>;
  eld_disclaimer: string;
  connectors: Array<{ provider: string; status: string }>;
}

function fmtHours(min: number | null): string {
  if (min == null) return "—";
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}

export function TransportDispatchView() {
  const [board, setBoard] = useState<FleetBoard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch("/api/v1/transport/dispatch/board", { cache: "no-store" })
      .then(async (res) => {
        if (res.status === 403) {
          setError("Accès réservé au dispatch et à la direction autorisée.");
          return;
        }
        if (!res.ok) {
          setError("Impossible de charger le centre de dispatch.");
          return;
        }
        setBoard((await res.json()) as FleetBoard);
      })
      .catch(() => setError("Impossible de charger le centre de dispatch."));
  }, []);

  return (
    <section className="space-y-5 p-4 sm:p-6" data-testid="transport-dispatch-view">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-cyan-400/25 bg-gradient-to-r from-[#051226] via-[#092145] to-[#061329] p-5 text-white">
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-cyan-500/20 p-2.5 text-cyan-300">
            <Truck size={22} />
          </div>
          <div>
            <h1 className="text-xl font-extrabold">AVENQO Fleet Control</h1>
            <p className="text-xs text-cyan-100/75">
              Dispatch Center · Heures ELD (lecture seule) · Documents BOL/POD & rapprochement comptable
            </p>
          </div>
        </div>
        <span className="rounded-full border border-white/20 bg-white/10 px-3 py-1 text-[11px] font-bold">
          Décision humaine finale
        </span>
      </div>

      {error && (
        <div role="alert" className="rounded-2xl border border-rose-400/40 bg-rose-500/10 p-4 text-xs font-semibold text-rose-700 dark:text-rose-200">
          {error}
        </div>
      )}

      {board && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">Chauffeurs</p>
              <p className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">{board.summary.drivers_count}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">En mission</p>
              <p className="mt-1 text-2xl font-extrabold text-cyan-500">{board.summary.on_mission_count}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">En repos</p>
              <p className="mt-1 text-2xl font-extrabold text-amber-500">{board.summary.resting_count}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">À vérifier (ELD périmé)</p>
              <p className="mt-1 text-2xl font-extrabold text-rose-500">{board.summary.to_verify_count}</p>
            </div>
          </div>

          <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-cyan-400/20 dark:bg-[#07152a]">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300">
                <tr>
                  <th className="px-4 py-3 font-bold">Chauffeur / Véhicule</th>
                  <th className="px-4 py-3 font-bold">Conduite restante</th>
                  <th className="px-4 py-3 font-bold">Source</th>
                  <th className="px-4 py-3 font-bold">Statut</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                {board.drivers.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-slate-500 dark:text-slate-400">
                      Aucun relevé ELD reçu. Connectez Samsara, ISAAC Instruments ou Geotab (statut partenaire vérifié requis).
                    </td>
                  </tr>
                ) : (
                  board.drivers.map((d) => (
                    <tr key={d.id}>
                      <td className="px-4 py-3 font-semibold text-slate-900 dark:text-white">
                        {d.driver_name} · <span className="font-mono text-[11px] opacity-80">{d.vehicle_code}</span>
                      </td>
                      <td className="px-4 py-3 font-mono">{fmtHours(d.driving_remaining_minutes)}</td>
                      <td className="px-4 py-3">{d.source_provider}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                            !d.availability_verified
                              ? "bg-amber-500/20 text-amber-700 dark:text-amber-200"
                              : d.display_status === "Disponible"
                                ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-200"
                                : d.display_status === "En mission"
                                  ? "bg-cyan-500/20 text-cyan-700 dark:text-cyan-200"
                                  : "bg-slate-500/20 text-slate-700 dark:text-slate-200"
                          }`}
                        >
                          {d.display_status}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <h2 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
                <FileText size={16} className="text-cyan-400" />
                Documents BOL / POD ({board.documents.length})
              </h2>
              {board.documents.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Aucun document BOL ou POD enregistré.</p>
              ) : (
                <ul className="mt-3 space-y-2 text-xs">
                  {board.documents.map((doc) => (
                    <li key={doc.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10">
                      <span>{doc.doc_type} — {doc.file_name}</span>
                      <span className="font-semibold text-cyan-500">
                        {doc.accounting_reconciled ? "Rapproché comptabilité" : `OCR : ${doc.ocr_status}`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-2xl border border-amber-400/30 bg-amber-500/10 p-5 text-xs text-amber-900 dark:text-amber-100">
              <p className="flex items-center gap-2 font-bold">
                <AlertTriangle size={15} />
                Conformité ELD (Transports Canada)
              </p>
              <p className="mt-2 leading-relaxed">{board.eld_disclaimer}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {board.connectors.map((c) => (
                  <span key={c.provider} className="inline-flex items-center gap-1 rounded-full border border-current/20 px-2.5 py-0.5 text-[10px] font-bold">
                    <ShieldCheck size={11} />
                    {c.provider}: {c.status}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
