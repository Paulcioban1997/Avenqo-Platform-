"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, FileText, ShieldCheck, Truck, UserPlus, X } from "lucide-react";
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
  synced_at?: string | null;
}

interface FleetDispatch {
  id: string;
  reference: string;
  origin_city: string;
  destination_city: string;
  vehicle_code: string;
  status: string;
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
  dispatches: FleetDispatch[];
  documents: Array<{ id: string; doc_type: string; file_name: string; ocr_status: string; accounting_reconciled: boolean }>;
  eld_disclaimer: string;
  connectors: Array<{ provider: string; status: string }>;
}

function fmtHours(min: number | null): string {
  if (min == null) return "—";
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}

const PROVIDER_LABELS: Record<string, string> = {
  samsara: "Samsara",
  isaac_instruments: "ISAAC Instruments",
  geotab: "Geotab",
  poc_connect: "POC Connect",
};

const CONNECTOR_STATUS_LABELS: Record<string, string> = {
  connected: "Connecté",
  operational: "Opérationnel",
  configuration_required: "Configuration API requise",
  partner_approval_pending: "Approbation partenaire requise",
};

const DISPATCH_STATUS_LABELS: Record<string, string> = {
  pending: "En attente",
  assigned: "Assigné",
  in_transit: "En transit",
  delivered: "Livré",
  cancelled: "Annulé",
};

export function TransportDispatchView() {
  const [board, setBoard] = useState<FleetBoard | null>(null);
  const [provider, setProvider] = useState<"samsara" | "isaac_instruments" | "geotab">("samsara");
  const [assignTarget, setAssignTarget] = useState<FleetDispatch | null>(null);
  const [driverName, setDriverName] = useState("");
  const [vehicleCode, setVehicleCode] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/transport/dispatch/board", { cache: "no-store" });
      if (res.status === 403) {
        setError("Accès réservé au dispatch et à la direction autorisée.");
        return;
      }
      if (!res.ok) {
        setError("Impossible de charger le centre de dispatch.");
        return;
      }
      setBoard((await res.json()) as FleetBoard);
    } catch {
      setError("Impossible de charger le centre de dispatch.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const submitAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget || !driverName.trim()) return;
    const res = await apiFetch(`/api/v1/transport/dispatch/${assignTarget.id}/assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        driver_name: driverName.trim(),
        vehicle_code: vehicleCode.trim() || assignTarget.vehicle_code,
      }),
    });
    if (!res.ok) {
      setError("Assignation refusée.");
      return;
    }
    setNotice(`Chargement ${assignTarget.reference} assigné à ${driverName.trim()} (0 crédit IA).`);
    setAssignTarget(null);
    setDriverName("");
    setVehicleCode("");
    await load();
  };

  const selectedConn = board?.connectors.find((c) => c.provider === provider);
  const availPct =
    board && board.summary.drivers_count > 0
      ? Math.round((board.summary.available_count / board.summary.drivers_count) * 100)
      : 0;

  return (
    <section className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6" data-testid="transport-dispatch-view">
      {/* Header matching Maquette D */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-cyan-400/25 bg-gradient-to-r from-[#051226] via-[#092145] to-[#061329] p-5 text-white">
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-cyan-500/20 p-2.5 text-cyan-300">
            <Truck size={22} />
          </div>
          <div>
            <h1 className="text-xl font-extrabold">Transport &amp; Logistique — Dispatch</h1>
            <p className="text-xs text-cyan-100/75">
              Heures ELD (lecture seule) · Chargements · Documents BOL/POD &amp; rapprochement comptable
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-white/15 bg-black/25 p-1 text-[11px] font-bold">
            {(
              [
                ["samsara", "Samsara"],
                ["isaac_instruments", "ISAAC"],
                ["geotab", "Geotab"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setProvider(k)}
                className={`rounded-lg px-2.5 py-1 ${provider === k ? "bg-cyan-500 text-slate-950" : "text-white/75"}`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <span className="rounded-full border border-white/20 bg-white/10 px-3 py-1 text-[11px] font-bold">
            Décision humaine finale
          </span>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-2xl border border-rose-400/40 bg-rose-500/10 p-4 text-xs font-semibold text-rose-700 dark:text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-2xl border border-emerald-400/35 bg-emerald-500/10 p-3 text-xs font-semibold text-emerald-700 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {board && (
        <>
          {/* 4 KPI cards matching Maquette D */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">Chauffeurs en service</p>
              <p className="mt-1 text-2xl font-extrabold">{board.summary.drivers_count}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">Livraisons en cours</p>
              <p className="mt-1 text-2xl font-extrabold text-cyan-500">{board.summary.on_mission_count}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">Disponibilité</p>
              <p className="mt-1 text-2xl font-extrabold text-emerald-500">{availPct} %</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <p className="text-xs text-slate-500 dark:text-slate-300">Alertes (ELD périmé)</p>
              <p className="mt-1 text-2xl font-extrabold text-rose-500">{board.summary.to_verify_count}</p>
            </div>
          </div>

          <div className="rounded-2xl border border-cyan-400/20 bg-white p-4 text-xs dark:bg-[#07152a]">
            <span className="font-bold">Source télématique sélectionnée :</span>{" "}
            {PROVIDER_LABELS[provider] ?? provider} ·{" "}
            <span className="font-semibold text-amber-500">
              {selectedConn?.status === "partner_approval_pending"
                ? "Accès partenaire requis (aucune fausse position GPS affichée)"
                : selectedConn?.status === "connected" || selectedConn?.status === "operational"
                  ? "Connecté"
                  : "Configuration API requise"}
            </span>
          </div>

          {/* Drivers ELD read-only + Loads to dispatch */}
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-cyan-400/20 dark:bg-[#07152a]">
              <div className="border-b border-slate-200 px-4 py-3 text-xs font-extrabold dark:border-white/10">
                Chauffeurs en service (ELD lecture seule)
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-white/10 dark:bg-white/[0.03]">
                  <tr>
                    <th className="px-4 py-2.5">Chauffeur / Véhicule</th>
                    <th className="px-4 py-2.5">Conduite restante</th>
                    <th className="px-4 py-2.5">Statut</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                  {board.drivers.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="px-4 py-8 text-center text-slate-500">
                        Aucun relevé ELD reçu. Connectez Samsara, ISAAC ou Geotab.
                      </td>
                    </tr>
                  ) : (
                    board.drivers.map((d) => (
                      <tr key={d.id}>
                        <td className="px-4 py-3 font-semibold">
                          {d.driver_name} · <span className="font-mono text-[11px] opacity-80">{d.vehicle_code}</span>
                        </td>
                        <td className="px-4 py-3 font-mono">{fmtHours(d.driving_remaining_minutes)}</td>
                        <td className="px-4 py-3">
                          <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-600 dark:text-amber-200">
                            {d.display_status}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-cyan-400/20 dark:bg-[#07152a]">
              <div className="border-b border-slate-200 px-4 py-3 text-xs font-extrabold dark:border-white/10">
                Chargements à dispatcher ({board.dispatches.length})
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-white/10 dark:bg-white/[0.03]">
                  <tr>
                    <th className="px-4 py-2.5">Réf. / Trajet</th>
                    <th className="px-4 py-2.5">Statut</th>
                    <th className="px-4 py-2.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                  {board.dispatches.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="px-4 py-8 text-center text-slate-500">
                        Aucun chargement en attente.
                      </td>
                    </tr>
                  ) : (
                    board.dispatches.map((dp) => (
                      <tr key={dp.id}>
                        <td className="px-4 py-3">
                          <div className="font-mono font-bold">{dp.reference}</div>
                          <div className="text-[11px] text-slate-500">{dp.origin_city} → {dp.destination_city}</div>
                        </td>
                        <td className="px-4 py-3">{DISPATCH_STATUS_LABELS[dp.status] ?? dp.status}</td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              setAssignTarget(dp);
                              setVehicleCode(dp.vehicle_code);
                            }}
                            className="inline-flex items-center gap-1 rounded-lg bg-[#0076FF] px-2.5 py-1 text-[10px] font-bold text-white"
                          >
                            <UserPlus size={11} /> Assigner
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
              <h2 className="flex items-center gap-2 text-sm font-extrabold">
                <FileText size={16} className="text-cyan-400" />
                Documents BOL / POD ({board.documents.length})
              </h2>
              {board.documents.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">Aucun document BOL ou POD enregistré.</p>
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
                    {PROVIDER_LABELS[c.provider] ?? c.provider} — {CONNECTOR_STATUS_LABELS[c.status] ?? c.status}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      {assignTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs">
          <form onSubmit={submitAssign} className="w-full max-w-md space-y-4 rounded-2xl border border-cyan-400/20 bg-white p-6 text-xs shadow-2xl dark:bg-[#0B132B]">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-extrabold">Assigner {assignTarget.reference}</h3>
              <button type="button" onClick={() => setAssignTarget(null)}><X size={16} /></button>
            </div>
            <div>
              <label className="mb-1 block font-bold">Chauffeur</label>
              <input
                required
                value={driverName}
                onChange={(e) => setDriverName(e.target.value)}
                placeholder="Nom du chauffeur"
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
              />
            </div>
            <div>
              <label className="mb-1 block font-bold">Véhicule</label>
              <input
                value={vehicleCode}
                onChange={(e) => setVehicleCode(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setAssignTarget(null)} className="px-4 py-2 font-bold text-slate-500">Annuler</button>
              <button type="submit" className="rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white">Confirmer l&apos;assignation</button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
