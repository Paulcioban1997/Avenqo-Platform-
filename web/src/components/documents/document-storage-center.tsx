"use client";

import { useCallback, useEffect, useState } from "react";
import { Archive, Download, FileText, HardDrive, Search, Upload } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { formatCommercialStorageBytes } from "@/lib/commercial-preview";
import { useLocale } from "@/lib/i18n/locale-context";

interface VaultDoc {
  id: string;
  source_module: string;
  category: string;
  document_kind: string | null;
  title: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  version_number: number;
  is_original: boolean;
  created_at: string | null;
}

interface QuotaDTO {
  plan_code: string;
  quota_bytes: number;
  max_file_bytes?: number;
  used_bytes: number;
  available_bytes: number;
  used_percent: number;
  documents_count: number;
  storage_backend: string;
  environment_prefix: string;
}

export function DocumentStorageCenter() {
  const { locale } = useLocale();
  const fmtBytes = (bytes: number) => formatCommercialStorageBytes(bytes, locale);
  const [docs, setDocs] = useState<VaultDoc[]>([]);
  const [quota, setQuota] = useState<QuotaDTO | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ category, limit: "50" });
    if (search.trim()) qs.set("search", search.trim());
    const res = await apiFetch(`/api/v1/documents-vault?${qs.toString()}`);
    if (!res.ok) return;
    const data = (await res.json()) as { items?: VaultDoc[]; quota?: QuotaDTO };
    setDocs(data.items ?? []);
    if (data.quota) setQuota(data.quota);
  }, [category, search]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleUpload = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setFeedback("");
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("title", file.name);
      form.append("category", category === "all" ? "general" : category);
      form.append("source_module", "manual");
      const res = await apiFetch("/api/v1/documents-vault/upload", { method: "POST", body: form });
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setFeedback(err.detail || "Téléversement refusé.");
        return;
      }
      setFeedback("Document archivé en toute sécurité (0 crédit IA consommé).");
      await load();
    } finally {
      setBusy(false);
    }
  };

  const downloadOne = async (doc: VaultDoc) => {
    const res = await apiFetch(`/api/v1/documents-vault/${doc.id}/download`);
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadBulkZip = async () => {
    if (selected.length === 0) return;
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/documents-vault/bulk-zip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: selected }),
      });
      if (!res.ok) return;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "documents-export.zip";
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold">
            <HardDrive className="text-cyan-400" size={24} />
            Documents &amp; Stockage
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Coffre documentaire unique et isolé par entreprise — factures, reçus, contrats, BOL/POD, RH et imports (0 crédit IA).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow">
            <Upload size={14} /> Importer un document
            <input type="file" className="hidden" disabled={busy} onChange={(e) => void handleUpload(e.target.files?.[0] ?? null)} />
          </label>
          <button
            type="button"
            disabled={selected.length === 0 || busy}
            onClick={() => void downloadBulkZip()}
            className="inline-flex items-center gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/15 px-4 py-2 text-xs font-bold text-cyan-800 disabled:opacity-40 dark:text-cyan-100"
          >
            <Archive size={14} /> Télécharger ZIP ({selected.length})
          </button>
        </div>
      </header>

      {quota && (
        <section className="rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#081730]">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-bold">
              Stockage utilisé : {fmtBytes(quota.used_bytes)} / {fmtBytes(quota.quota_bytes)} (forfait {quota.plan_code})
            </span>
            <span className="text-slate-500 dark:text-slate-400">
              Disponible : {fmtBytes(quota.available_bytes)}
              {quota.max_file_bytes ? ` · max ${fmtBytes(quota.max_file_bytes)}/fichier` : ""}
              {` · ${quota.documents_count} doc. · ${quota.storage_backend === "s3" ? "S3 privé" : "Volume persistant"}`}
            </span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
            <div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500" style={{ width: `${Math.min(100, Math.max(quota.used_percent, 0.5))}%` }} />
          </div>
        </section>
      )}

      {feedback && (
        <div className="rounded-xl border border-cyan-400/30 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-800 dark:text-cyan-100">
          {feedback}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Rechercher un document…"
            className="w-full rounded-xl border border-slate-300 bg-white py-2 pe-3 ps-9 text-xs dark:border-white/15 dark:bg-[#081730] dark:text-white"
          />
        </div>
        <select
          aria-label="Catégorie"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-[#081730] dark:text-white"
        >
          <option value="all">Toutes les catégories</option>
          <option value="invoice">Factures</option>
          <option value="receipt">Reçus</option>
          <option value="payment_slip">Relevés de paiement</option>
          <option value="contract">Contrats</option>
          <option value="bol_pod">BOL / POD</option>
          <option value="tax">Fiscalité &amp; Comptabilité</option>
          <option value="hr">Ressources humaines</option>
          <option value="general">Général</option>
        </select>
      </div>

      <section className="overflow-x-auto rounded-2xl border border-slate-200 bg-white dark:border-white/10 dark:bg-[#081730]">
        <table className="w-full text-start text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500 dark:border-white/10 dark:bg-white/5 dark:text-slate-400">
            <tr>
              <th className="p-3 w-8"><input type="checkbox" aria-label="Tout sélectionner" checked={docs.length > 0 && selected.length === docs.length} onChange={(e) => setSelected(e.target.checked ? docs.map((d) => d.id) : [])} /></th>
              <th className="p-3 text-start">Document</th>
              <th className="p-3 text-start">Module</th>
              <th className="p-3 text-start">Catégorie</th>
              <th className="p-3 text-start">Taille</th>
              <th className="p-3 text-start">Version</th>
              <th className="p-3 text-end">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-white/5">
            {docs.length === 0 ? (
              <tr>
                <td colSpan={7} className="p-8 text-center text-slate-500 dark:text-slate-400">
                  Aucun document dans ce coffre pour le moment.
                </td>
              </tr>
            ) : (
              docs.map((doc) => (
                <tr key={doc.id} className="hover:bg-slate-50 dark:hover:bg-white/[0.03]">
                  <td className="p-3">
                    <input
                      type="checkbox"
                      aria-label={`Sélectionner ${doc.title}`}
                      checked={selected.includes(doc.id)}
                      onChange={(e) =>
                        setSelected((prev) =>
                          e.target.checked ? [...prev, doc.id] : prev.filter((id) => id !== doc.id),
                        )
                      }
                    />
                  </td>
                  <td className="p-3 font-semibold">
                    <span className="inline-flex items-center gap-2">
                      <FileText size={14} className="text-cyan-400" />
                      {doc.title}
                      {doc.is_original && (
                        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-600 dark:text-emerald-300">
                          Original
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="p-3 capitalize">{doc.source_module}</td>
                  <td className="p-3 capitalize">{doc.category}</td>
                  <td className="p-3 tabular-nums">{fmtBytes(doc.byte_size)}</td>
                  <td className="p-3">v{doc.version_number}</td>
                  <td className="p-3 text-end">
                    <button
                      type="button"
                      onClick={() => void downloadOne(doc)}
                      className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 px-2.5 py-1 text-[11px] font-bold text-cyan-700 hover:bg-cyan-500/15 dark:text-cyan-200"
                    >
                      <Download size={12} /> PDF
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>
    </div>
  );
}
