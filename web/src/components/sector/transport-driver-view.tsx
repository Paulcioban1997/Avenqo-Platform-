"use client";

import { useEffect, useState } from "react";
import { ShieldAlert, Truck, FileText } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface DriverEld {
  driver_name: string;
  vehicle_code: string;
  duty_status: string;
  display_status: string;
  driving_remaining_minutes: number | null;
  on_duty_remaining_minutes: number | null;
  break_remaining_minutes: number | null;
  cycle_remaining_minutes: number | null;
  availability_verified: boolean;
  source_provider: string;
  synced_at: string | null;
  compliance_notice: string;
}

interface DriverMission {
  id: string;
  reference: string;
  origin_city: string;
  destination_city: string;
  status: string;
  instructions: string | null;
}

interface DriverDoc {
  id: string;
  doc_type: string;
  file_name: string;
  ocr_status: string;
}

function fmtMinutes(min: number | null | undefined): string {
  if (min == null || !Number.isFinite(min)) return "—";
  const h = Math.floor(min / 60);
  const m = min % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function RadialGauge({ label, minutes, maxMinutes, stroke }: { label: string; minutes: number | null | undefined; maxMinutes: number; stroke: string }) {
  const pct = minutes == null ? 0 : Math.max(0, Math.min(1, minutes / maxMinutes));
  const r = 42;
  const c = 2 * Math.PI * r;
  return (
    <div className="flex flex-col items-center rounded-2xl border border-cyan-400/20 bg-[#081730] p-5 text-white">
      <svg viewBox="0 0 100 100" className="size-28">
        <circle cx="50" cy="50" r={r} fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="8" />
        <circle
          cx="50"
          cy="50"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`}
          transform="rotate(-90 50 50)"
        />
        <text x="50" y="49" textAnchor="middle" fill="#ffffff" fontSize="18" fontWeight="800">
          {fmtMinutes(minutes)}
        </text>
        <text x="50" y="64" textAnchor="middle" fill="#94a3b8" fontSize="9">
          h : min
        </text>
      </svg>
      <p className="mt-2 text-xs font-semibold text-slate-200">{label}</p>
    </div>
  );
}

export function TransportDriverView() {
  const [eld, setEld] = useState<DriverEld | null>(null);
  const [missions, setMissions] = useState<DriverMission[]>([]);
  const [documents, setDocuments] = useState<DriverDoc[]>([]);
  const [notice, setNotice] = useState("Aucune interaction distrayante pendant la conduite. Consultez les documents à l'arrêt.");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/api/v1/transport/driver/me", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) return;
        const data = (await res.json()) as {
          eld?: DriverEld | null;
          missions?: DriverMission[];
          documents?: DriverDoc[];
          driving_safety_notice?: string;
        };
        setEld(data.eld ?? null);
        setMissions(data.missions ?? []);
        setDocuments(data.documents ?? []);
        if (data.driving_safety_notice) setNotice(data.driving_safety_notice);
      })
      .finally(() => setLoading(false));
  }, []);

  const nextMission = missions[0] ?? null;

  return (
    <section className="mx-auto max-w-4xl space-y-5 p-4 sm:p-6" data-testid="transport-driver-view">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-cyan-400/25 bg-gradient-to-r from-[#051226] via-[#092145] to-[#061329] p-5 text-white">
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-cyan-500/20 p-2.5 text-cyan-300">
            <Truck size={22} />
          </div>
          <div>
            <h1 className="text-xl font-extrabold">AVENQO Driver</h1>
            <p className="text-xs text-cyan-100/75">
              Heures de service ELD (lecture seule) · Missions · Documents à l&apos;arrêt
            </p>
          </div>
        </div>
        <span className="rounded-full border border-cyan-400/35 bg-cyan-500/15 px-3 py-1 text-[11px] font-bold text-cyan-200">
          {eld ? (eld.availability_verified ? eld.display_status : "À vérifier") : "Aucun ELD lié"}
        </span>
      </div>

      <div className="flex items-start gap-2.5 rounded-2xl border border-amber-400/35 bg-amber-500/10 p-3.5 text-xs text-amber-900 dark:text-amber-100">
        <ShieldAlert size={16} className="mt-0.5 shrink-0" />
        <span>{notice}</span>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <RadialGauge label="Conduite restante" minutes={eld?.driving_remaining_minutes} maxMinutes={780} stroke="#10b981" />
        <RadialGauge label="Service restant" minutes={eld?.on_duty_remaining_minutes} maxMinutes={840} stroke="#22d3ee" />
        <RadialGauge label="Avant la prochaine pause" minutes={eld?.break_remaining_minutes} maxMinutes={480} stroke="#f59e0b" />
        <RadialGauge label="Cycle restant" minutes={eld?.cycle_remaining_minutes} maxMinutes={4200} stroke="#a855f7" />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-cyan-300">Statut actuel</p>
          <p className="mt-2 text-lg font-extrabold text-slate-900 dark:text-white">
            {loading ? "Chargement..." : eld?.display_status || "En attente de synchronisation ELD"}
          </p>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-300">
            {eld ? `${eld.vehicle_code} · Source : ${eld.source_provider}` : "Connectez Samsara, ISAAC ou Geotab."}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-cyan-300">Prochaine mission</p>
          {nextMission ? (
            <>
              <p className="mt-2 text-lg font-extrabold text-slate-900 dark:text-white">
                {nextMission.origin_city} — {nextMission.destination_city}
              </p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-300">
                {nextMission.reference} · {nextMission.instructions || "Instructions et documents disponibles à l'arrêt."}
              </p>
            </>
          ) : (
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Aucune mission assignée pour le moment.</p>
          )}
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
        <h2 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
          <FileText size={16} className="text-cyan-400" />
          Documents de transport (BOL / POD)
        </h2>
        {documents.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Aucun document rattaché à vos missions.</p>
        ) : (
          <ul className="mt-3 space-y-2 text-xs">
            {documents.map((doc) => (
              <li key={doc.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-white/10">
                <span className="font-semibold">{doc.doc_type} — {doc.file_name}</span>
                <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-[10px] font-bold text-cyan-600 dark:text-cyan-200">{doc.ocr_status}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
