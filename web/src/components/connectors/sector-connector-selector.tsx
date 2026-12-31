"use client";

import React, { useEffect, useState } from "react";
import { Check, Plug2, Search } from "lucide-react";

export type ConnectorMatrixItem = {
  id: string;
  name: string;
  category: string;
  priority: string;
  status: string;
  countries: string;
  auth_method: string;
  gps: string;
  eld_hos: string;
  fuel: string;
  maintenance: string;
  shipments_deliveries: string;
  transactions_invoices: string;
  official_docs_url: string;
};

export type ConnectorSelectionIntent = "using" | "want_connect" | "discover" | "none" | "later";

export function SectorConnectorSelector({
  sectorCode,
  selected,
  onChange,
}: {
  sectorCode: string;
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const [items, setItems] = useState<ConnectorMatrixItem[]>([]);
  const [search, setSearch] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [intent, setIntent] = useState<ConnectorSelectionIntent>("later");

  useEffect(() => {
    const qs = new URLSearchParams({
      sector: sectorCode || "",
      search,
      include_all: String(showAll),
    });
    void fetch(`/api/v1/connectors-matrix?${qs.toString()}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.connectors) setItems(data.connectors);
      })
      .catch(() => {});
  }, [sectorCode, search, showAll]);

  const toggle = (id: string) => {
    if (selected.includes(id)) {
      onChange(selected.filter((x) => x !== id));
    } else {
      onChange([...selected, id]);
    }
  };

  return (
    <div className="space-y-3 rounded-2xl border border-cyan-500/25 bg-[#071126]/80 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-bold text-white">
          <Plug2 className="w-4 h-4 text-cyan-400" />
          Connecteurs recommandés pour votre secteur ({selected.length} sélectionné{selected.length > 1 ? "s" : ""})
        </div>
        <button
          type="button"
          onClick={() => setShowAll((v) => !v)}
          className="text-[11px] font-semibold text-cyan-300 underline"
        >
          {showAll ? "Voir uniquement mon secteur" : "Explorer tout le catalogue"}
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5 text-[11px]">
        {(
          [
            ["using", "J'utilise déjà"],
            ["want_connect", "Je souhaite connecter"],
            ["discover", "Je souhaite découvrir"],
            ["none", "Aucun système actuellement"],
            ["later", "Configurer plus tard"],
          ] as const
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => {
              setIntent(k);
              if (k === "none") onChange([]);
            }}
            className={`rounded-full border px-2.5 py-1 ${intent === k ? "border-cyan-400 bg-cyan-500/20 text-white" : "border-white/10 text-slate-300"}`}
          >
            {lbl}
          </button>
        ))}
      </div>

      <div className="relative">
        <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Rechercher un fournisseur (ex. ISAAC, Geotab, Square, QuickBooks)…"
          className="w-full rounded-xl border border-white/15 bg-slate-950/60 pl-9 pr-3 py-2 text-xs text-white placeholder:text-slate-400"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-60 overflow-y-auto pr-1">
        {items.map((item) => {
          const active = selected.includes(item.id);
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => toggle(item.id)}
              className={`flex items-start justify-between gap-2 rounded-xl border p-2.5 text-left transition ${
                active ? "border-cyan-400 bg-cyan-500/15" : "border-white/10 bg-white/[0.03] hover:border-white/25"
              }`}
            >
              <div className="min-w-0">
                <div className="text-xs font-bold text-white truncate">{item.name}</div>
                <div className="text-[10px] text-slate-400">{item.category} · {item.status}</div>
              </div>
              <span className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 mt-0.5 ${active ? "bg-cyan-500 border-cyan-400 text-slate-950" : "border-white/25"}`}>
                {active && <Check className="w-3 h-3" />}
              </span>
            </button>
          );
        })}
      </div>
      <p className="text-[10px] text-slate-400">
        Aucune clé API demandée pendant l'inscription. Les connexions ne bloquent jamais la création du compte.
      </p>
    </div>
  );
}
