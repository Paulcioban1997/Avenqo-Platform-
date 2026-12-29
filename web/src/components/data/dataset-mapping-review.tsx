"use client";

import { useEffect, useState } from "react";
import { getAuthHeaders } from "@/lib/api-headers";

type Conflict = { canonical_field: string; columns: string[] };

const fieldLabels: Record<string, [string, string]> = {
  total_amount: ["Montant", "Amount"],
  order_id: ["Identifiant de commande", "Order identifier"],
  currency: ["Devise", "Currency"],
  customer_id: ["Identifiant du client", "Customer identifier"],
  product_id: ["Identifiant du produit", "Product identifier"],
  order_timestamp: ["Date de commande", "Order date"],
  quantity: ["Quantité", "Quantity"],
  city: ["Ville", "City"],
  country: ["Pays", "Country"],
};

export function DatasetMappingReview({ datasetId, isFr, onSaved }: {
  datasetId: string; isFr: boolean; onSaved: () => void;
}) {
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(false);
    setChoices({});
    fetch(`/api/v1/datasets/${encodeURIComponent(datasetId)}/profile`, {
      headers: getAuthHeaders(), signal: controller.signal,
    }).then(async response => {
      if (!response.ok) throw new Error("profile");
      const data = await response.json();
      if (!controller.signal.aborted) setConflicts(Array.isArray(data.required_confirmation) ? data.required_confirmation : []);
    }).catch(() => {
      if (!controller.signal.aborted) setError(true);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [datasetId]);

  async function confirm() {
    if (saving || !conflicts.length || !conflicts.every(conflict => conflict.columns.includes(choices[conflict.canonical_field]))) return;
    const mapping = Object.fromEntries(conflicts.map(conflict => [choices[conflict.canonical_field], conflict.canonical_field]));
    if (Object.keys(mapping).length !== conflicts.length) { setError(true); return; }
    setSaving(true);
    setError(false);
    try {
      const headers = new Headers(getAuthHeaders());
      headers.set("Content-Type", "application/json");
      const response = await fetch(`/api/v1/datasets/${encodeURIComponent(datasetId)}/mapping`, {
        method: "POST", headers, body: JSON.stringify({ mapping }),
      });
      if (!response.ok) throw new Error("mapping");
      const result = await response.json();
      if (!result.approved || String(result.status).toLowerCase() !== "ready") throw new Error("mapping");
      onSaved();
    } catch {
      setError(true);
    } finally {
      setSaving(false);
    }
  }

  return <section className="w-full rounded-xl border border-amber-500/40 p-3 space-y-3" aria-label={isFr ? "Validation des colonnes" : "Confirm columns"}>
    <p className="text-sm font-semibold">{isFr ? "Plusieurs colonnes correspondent au même champ. Choisissez celle à utiliser." : "Several columns match the same field. Choose which one to use."}</p>
    {loading && <p role="status">{isFr ? "Chargement…" : "Loading…"}</p>}
    {error && <p role="alert" className="text-sm text-red-500">{isFr ? "Validation impossible. Réessayez ou actualisez la page." : "Could not confirm. Try again or refresh the page."}</p>}
    {!loading && !error && conflicts.length === 0 && <p role="status">{isFr ? "Aucune correspondance à confirmer. Actualisez la liste." : "No matches to confirm. Refresh the list."}</p>}
    {conflicts.map(conflict => <label key={conflict.canonical_field} className="block text-sm">
      {fieldLabels[conflict.canonical_field]?.[isFr ? 0 : 1] ?? conflict.canonical_field}
      <select className="block w-full rounded-lg border border-slate-500/40 bg-transparent p-2 mt-1" value={choices[conflict.canonical_field] ?? ""}
        onChange={event => setChoices(previous => ({ ...previous, [conflict.canonical_field]: event.target.value }))}>
        <option value="">{isFr ? "Choisir une colonne" : "Choose a column"}</option>
        {conflict.columns.map(column => <option key={column} value={column}>{column}</option>)}
      </select>
    </label>)}
    <button type="button" className="rounded-lg bg-blue-600 text-white px-3 py-2 text-sm font-semibold disabled:opacity-40"
      onClick={() => void confirm()} disabled={loading || saving || !conflicts.length || !conflicts.every(conflict => conflict.columns.includes(choices[conflict.canonical_field]))}>
      {saving ? (isFr ? "Validation…" : "Confirming…") : (isFr ? "Confirmer les colonnes" : "Confirm columns")}
    </button>
  </section>;
}
