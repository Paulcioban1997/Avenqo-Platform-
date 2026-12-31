"use client";

import React, { useEffect, useState } from "react";
import type { ConnectorMatrixItem } from "@/components/connectors/sector-connector-selector";

export function ConnectorMatrixPanel() {
  const [items, setItems] = useState<ConnectorMatrixItem[]>([]);
  const [summary, setSummary] = useState<{ total_connectors: number; by_status: Record<string, number> } | null>(null);
  const [search, setSearch] = useState("");

  useEffect(() => {
    const qs = new URLSearchParams({ include_all: "true", search });
    void fetch(`/api/v1/connectors-matrix?${qs.toString()}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.connectors) setItems(d.connectors);
        if (d?.summary) setSummary(d.summary);
      })
      .catch(() => {});
  }, [search]);

  return (
    <div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#091224] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-bold">Matrice de compatibilité connecteurs ({summary?.total_connectors ?? items.length})</h3>
          <p className="text-xs text-slate-500">Lecture seule par défaut. Statuts honnêtes (aucun connecteur planifié affiché comme certifié).</p>
        </div>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filtrer fournisseur…"
          className="rounded-xl border border-slate-300 dark:border-white/15 bg-transparent px-3 py-1.5 text-xs"
        />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-slate-200 dark:border-white/10 text-left text-slate-500">
              <th className="py-2 pr-3">Fournisseur</th>
              <th className="py-2 pr-3">Catégorie</th>
              <th className="py-2 pr-3">Priorité</th>
              <th className="py-2 pr-3">Statut AVENQO</th>
              <th className="py-2 pr-3">Pays</th>
              <th className="py-2 pr-3">Auth</th>
              <th className="py-2 pr-3">GPS</th>
              <th className="py-2 pr-3">ELD/HOS</th>
              <th className="py-2">Carburant</th>
            </tr>
          </thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id} className="border-b border-slate-100 dark:border-white/5">
                <td className="py-2 pr-3 font-semibold">{c.name}</td>
                <td className="py-2 pr-3">{c.category}</td>
                <td className="py-2 pr-3">{c.priority}</td>
                <td className="py-2 pr-3">{c.status}</td>
                <td className="py-2 pr-3">{c.countries}</td>
                <td className="py-2 pr-3">{c.auth_method}</td>
                <td className="py-2 pr-3">{c.gps}</td>
                <td className="py-2 pr-3">{c.eld_hos}</td>
                <td className="py-2">{c.fuel}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
