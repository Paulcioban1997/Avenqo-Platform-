"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Archive,
  Database,
  Download,
  Edit3,
  FileText,
  HardDrive,
  Plug,
  RotateCcw,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { formatCommercialStorageBytes } from "@/lib/commercial-preview";
import { useLocale } from "@/lib/i18n/locale-context";
import { DataHubView } from "@/components/data/data-hub-view";

interface VaultDoc {
  id: string;
  item_type?: "document" | "tenant_document" | "dataset";
  source_module: string;
  category: string;
  document_kind: string | null;
  title: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  version_number: number;
  is_original: boolean;
  is_archived?: boolean;
  rows_count?: number;
  columns_count?: number;
  quality_score?: number | null;
  download_url?: string;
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

type HubTab =
  | "all"
  | "contract"
  | "hr"
  | "sector"
  | "dataset"
  | "imports"
  | "trash";

const HUB_TABS: Array<{ key: HubTab; label: string }> = [
  { key: "all", label: "Tous les documents" },
  { key: "contract", label: "Contrats" },
  { key: "hr", label: "Documents RH" },
  { key: "sector", label: "Documents sectoriels" },
  { key: "dataset", label: "Jeux de données & nettoyage" },
  { key: "imports", label: "Historique des imports" },
  { key: "trash", label: "Corbeille" },
];

export function DocumentStorageCenter({ initialTab = "all" }: { initialTab?: HubTab }) {
  const { locale } = useLocale();
  const fmtBytes = (bytes: number) => formatCommercialStorageBytes(bytes, locale);
  const [docs, setDocs] = useState<VaultDoc[]>([]);
  const [datasetsCount, setDatasetsCount] = useState(0);
  const [quota, setQuota] = useState<QuotaDTO | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<HubTab>(initialTab);
  const [selected, setSelected] = useState<string[]>([]);
  const [inspected, setInspected] = useState<VaultDoc | null>(null);
  const [drawerTab, setDrawerTab] = useState<"preview" | "details" | "activity">("preview");
  const [renameValue, setRenameValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    const qs = new URLSearchParams({
      category,
      limit: "100",
      include_datasets: "true",
      include_archived: category === "trash" ? "true" : "false",
    });
    if (search.trim()) qs.set("search", search.trim());
    const res = await apiFetch(`/api/v1/documents-vault?${qs.toString()}`);
    if (!res.ok) return;
    const data = (await res.json()) as {
      items?: VaultDoc[];
      quota?: QuotaDTO;
      datasets_count?: number;
    };
    setDocs(data.items ?? []);
    if (typeof data.datasets_count === "number") setDatasetsCount(data.datasets_count);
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
      form.append(
        "category",
        category === "all" || category === "dataset" || category === "trash" || category === "imports"
          ? "general"
          : category,
      );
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
    const endpoint =
      doc.item_type === "dataset" && doc.download_url
        ? doc.download_url
        : `/api/v1/documents-vault/${doc.id}/download`;
    const res = await apiFetch(endpoint);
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
    const vaultIds = selected.filter((id) => {
      const hit = docs.find((d) => d.id === id);
      return hit && hit.item_type !== "dataset";
    });
    if (vaultIds.length === 0) return;
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/documents-vault/bulk-zip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: vaultIds }),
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

  const handleRename = async () => {
    if (!inspected || inspected.item_type === "dataset" || !renameValue.trim()) return;
    setBusy(true);
    try {
      const res = await apiFetch(`/api/v1/documents-vault/${inspected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: renameValue.trim() }),
      });
      if (!res.ok) {
        setFeedback("Impossible de renommer ce document.");
        return;
      }
      setFeedback("Document renommé.");
      setInspected((prev) => (prev ? { ...prev, title: renameValue.trim() } : null));
      await load();
    } finally {
      setBusy(false);
    }
  };

  const handleBulkTrash = async (restore = false) => {
    const ids = selected.filter((id) => {
      const hit = docs.find((d) => d.id === id);
      return hit && hit.item_type !== "dataset";
    });
    if (ids.length === 0) return;
    setBusy(true);
    try {
      const endpoint = restore ? "/api/v1/documents-vault/bulk-restore" : "/api/v1/documents-vault/bulk-trash";
      const res = await apiFetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: ids }),
      });
      if (!res.ok) {
        setFeedback("Action impossible sur la sélection.");
        return;
      }
      setFeedback(restore ? `${ids.length} document(s) restauré(s).` : `${ids.length} document(s) déplacé(s) dans la Corbeille.`);
      setSelected([]);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const handleArchiveToggle = async (doc: VaultDoc, archived: boolean) => {
    if (doc.item_type === "dataset") return;
    setBusy(true);
    try {
      const endpoint = doc.item_type === "tenant_document"
        ? (archived ? "/api/v1/documents-vault/bulk-trash" : "/api/v1/documents-vault/bulk-restore")
        : `/api/v1/documents-vault/${doc.id}/archive`;
      const res = await apiFetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(doc.item_type === "tenant_document" ? { document_ids: [doc.id] } : { archived }),
      });
      if (!res.ok) {
        setFeedback("Action impossible sur ce document.");
        return;
      }
      setFeedback(archived ? "Document déplacé dans la Corbeille." : "Document restauré.");
      setInspected(null);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (doc: VaultDoc) => {
    if (doc.item_type === "dataset") return;
    if (!window.confirm(`Supprimer définitivement « ${doc.title} » ? Cette action est irréversible.`)) return;
    setBusy(true);
    try {
      const res = await apiFetch(`/api/v1/documents-vault/${doc.id}`, { method: "DELETE" });
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setFeedback(err.detail || "Suppression refusée.");
        return;
      }
      setFeedback("Document supprimé définitivement.");
      setInspected(null);
      await load();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold">
            <HardDrive className="text-cyan-400" size={24} />
            Documents &amp; Données
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Espace unifié regroupant votre coffre documentaire et vos jeux de données importés — {datasetsCount} jeu(x) de données · 0 crédit IA.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/connections"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-[#081730] dark:text-slate-100"
          >
            <Plug size={14} /> Connexions
          </Link>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow">
            <Upload size={14} /> Importer
            <input
              type="file"
              className="hidden"
              disabled={busy}
              onChange={(e) => void handleUpload(e.target.files?.[0] ?? null)}
            />
          </label>
          <button
            type="button"
            disabled={selected.length === 0 || busy}
            onClick={() => void downloadBulkZip()}
            className="inline-flex items-center gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/15 px-3.5 py-2 text-xs font-bold text-cyan-800 disabled:opacity-40 dark:text-cyan-100"
          >
            <Archive size={14} /> Télécharger ZIP ({selected.length})
          </button>
          {category === "trash" ? (
            <button
              type="button"
              disabled={selected.length === 0 || busy}
              onClick={() => void handleBulkTrash(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-400/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-bold text-emerald-700 disabled:opacity-40 dark:text-emerald-200"
            >
              <RotateCcw size={14} /> Restaurer ({selected.length})
            </button>
          ) : (
            <button
              type="button"
              disabled={selected.length === 0 || busy}
              onClick={() => void handleBulkTrash(false)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-400/40 bg-rose-500/15 px-3.5 py-2 text-xs font-bold text-rose-700 disabled:opacity-40 dark:text-rose-200"
            >
              <Trash2 size={14} /> Corbeille ({selected.length})
            </button>
          )}
        </div>
      </header>

      {quota && (
        <section className="rounded-2xl border border-cyan-400/20 bg-white p-4 dark:bg-[#081730]">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-bold">
              Stockage utilisé : {fmtBytes(quota.used_bytes)} / {fmtBytes(quota.quota_bytes)} (forfait {quota.plan_code})
            </span>
            <span className="text-slate-500 dark:text-slate-400">
              Disponible : {fmtBytes(quota.available_bytes)}
              {quota.max_file_bytes ? ` · max ${fmtBytes(quota.max_file_bytes)}/fichier` : ""}
              {` · ${quota.documents_count} doc. · ${datasetsCount} jeu(x) · ${quota.storage_backend === "s3" ? "S3 privé" : "Volume persistant"}`}
            </span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
            <div
              className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500"
              style={{ width: `${Math.min(100, Math.max(quota.used_percent, 0.5))}%` }}
            />
          </div>
        </section>
      )}

      {/* 8 Unified Tabs matching Maquette G */}
      <nav className="flex gap-1.5 overflow-x-auto pb-1 text-xs font-bold" aria-label="Onglets Documents & Données">
        {HUB_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => {
              setCategory(t.key);
              setInspected(null);
            }}
            className={`shrink-0 rounded-xl border px-3 py-1.5 transition ${
              category === t.key
                ? "border-cyan-400 bg-cyan-500/20 text-cyan-800 dark:text-cyan-100"
                : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-white/10 dark:bg-[#081730] dark:text-slate-300"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {feedback && (
        <div className="rounded-xl border border-cyan-400/30 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-800 dark:text-cyan-100">
          {feedback}
        </div>
      )}

      {category === "dataset" ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-2 dark:border-white/10 dark:bg-[#07152a]">
          <DataHubView />
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative min-w-[220px] flex-1">
              <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Rechercher un document ou un jeu de données…"
                className="w-full rounded-xl border border-slate-300 bg-white py-2 pe-3 ps-9 text-xs dark:border-white/15 dark:bg-[#081730] dark:text-white"
              />
            </div>
          </div>

          <div className={`grid gap-5 ${inspected ? "lg:grid-cols-[1fr_360px]" : ""}`}>
            <section className="overflow-x-auto rounded-2xl border border-slate-200 bg-white dark:border-white/10 dark:bg-[#081730]">
              <table className="w-full text-start text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500 dark:border-white/10 dark:bg-white/5 dark:text-slate-400">
                  <tr>
                    <th className="w-8 p-3">
                      <input
                        type="checkbox"
                        aria-label="Tout sélectionner"
                        checked={docs.length > 0 && selected.length === docs.length}
                        onChange={(e) => setSelected(e.target.checked ? docs.map((d) => d.id) : [])}
                      />
                    </th>
                    <th className="p-3 text-start">Document / Source</th>
                    <th className="p-3 text-start">Module</th>
                    <th className="p-3 text-start">Catégorie</th>
                    <th className="p-3 text-start">Taille / Lignes</th>
                    <th className="p-3 text-start">Version</th>
                    <th className="p-3 text-end">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-white/5">
                  {docs.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="p-8 text-center text-slate-500 dark:text-slate-400">
                        {category === "trash"
                          ? "La corbeille est vide."
                          : "Aucun document dans cette section pour le moment."}
                      </td>
                    </tr>
                  ) : (
                    docs.map((doc) => {
                      const isDataset = doc.item_type === "dataset";
                      return (
                        <tr
                          key={`${doc.item_type || "document"}-${doc.id}`}
                          onClick={() => {
                            setInspected(doc);
                            setRenameValue(doc.title);
                            setDrawerTab("preview");
                          }}
                          className={`cursor-pointer hover:bg-slate-50 dark:hover:bg-white/[0.03] ${
                            inspected?.id === doc.id ? "bg-cyan-500/10" : ""
                          }`}
                        >
                          <td className="p-3" onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              disabled={isDataset}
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
                              {isDataset ? (
                                <Database size={14} className="text-violet-400" />
                              ) : (
                                <FileText size={14} className="text-cyan-400" />
                              )}
                              <span>{doc.title}</span>
                              {isDataset && (
                                <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[10px] font-bold text-violet-700 dark:text-violet-300">
                                  Dataset
                                </span>
                              )}
                              {!isDataset && doc.is_original && (
                                <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-600 dark:text-emerald-300">
                                  Original
                                </span>
                              )}
                            </span>
                          </td>
                          <td className="p-3 capitalize">{doc.source_module}</td>
                          <td className="p-3 capitalize">{doc.category}</td>
                          <td className="p-3 tabular-nums">
                            {isDataset
                              ? `${(doc.rows_count ?? 0).toLocaleString("fr-CA")} lignes`
                              : fmtBytes(doc.byte_size)}
                          </td>
                          <td className="p-3">v{doc.version_number}</td>
                          <td className="p-3 text-end" onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() => void downloadOne(doc)}
                              className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 px-2.5 py-1 text-[11px] font-bold text-cyan-700 hover:bg-cyan-500/15 dark:text-cyan-200"
                            >
                              <Download size={12} /> {isDataset ? "CSV" : "PDF"}
                            </button>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </section>

            {/* Right Preview Drawer matching Maquette G */}
            {inspected && (
              <aside className="flex flex-col gap-3 rounded-2xl border border-cyan-400/20 bg-white p-4 dark:bg-[#07152a]">
                <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3 dark:border-white/10">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-extrabold">{inspected.title}</div>
                    <div className="text-[11px] text-slate-500">
                      {inspected.item_type === "dataset" ? "Jeu de données importé" : inspected.mime_type}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setInspected(null)}
                    aria-label="Fermer l'aperçu"
                    className="rounded-lg p-1 hover:bg-slate-100 dark:hover:bg-white/10"
                  >
                    <X size={15} />
                  </button>
                </div>

                <div className="flex gap-1 border-b border-slate-200 pb-2 text-[11px] font-bold dark:border-white/10">
                  {(
                    [
                      ["preview", "Aperçu"],
                      ["details", "Détails"],
                      ["activity", "Activité"],
                    ] as const
                  ).map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setDrawerTab(k)}
                      className={`rounded-lg px-2.5 py-1 ${
                        drawerTab === k
                          ? "bg-cyan-500/20 text-cyan-700 dark:text-cyan-200"
                          : "text-slate-500"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>

                {drawerTab === "preview" && (
                  <div className="space-y-3 text-xs">
                    <div className="rounded-xl bg-slate-50 p-4 text-center dark:bg-white/[0.04]">
                      {inspected.item_type === "dataset" ? (
                        <>
                          <Database size={28} className="mx-auto mb-2 text-violet-400" />
                          <p className="font-bold">{(inspected.rows_count ?? 0).toLocaleString("fr-CA")} lignes</p>
                          <p className="text-[11px] text-slate-500">
                            {inspected.columns_count ?? 0} colonnes
                            {inspected.quality_score != null
                              ? ` · Qualité ${Math.round(inspected.quality_score)} %`
                              : ""}
                          </p>
                          <button
                            type="button"
                            onClick={() => setCategory("dataset")}
                            className="mt-3 rounded-lg bg-violet-600 px-3 py-1.5 text-[11px] font-bold text-white"
                          >
                            Ouvrir le nettoyage
                          </button>
                        </>
                      ) : (
                        <>
                          <FileText size={28} className="mx-auto mb-2 text-cyan-400" />
                          <p className="font-bold">{inspected.filename}</p>
                          <p className="text-[11px] text-slate-500">{fmtBytes(inspected.byte_size)}</p>
                        </>
                      )}
                    </div>
                  </div>
                )}

                {drawerTab === "details" && (
                  <div className="space-y-2.5 text-xs">
                    {inspected.item_type !== "dataset" && (
                      <div className="space-y-1.5">
                        <label className="text-[11px] font-semibold text-slate-500">Renommer</label>
                        <div className="flex gap-1.5">
                          <input
                            type="text"
                            value={renameValue}
                            onChange={(e) => setRenameValue(e.target.value)}
                            className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-white/15 dark:bg-[#081730]"
                          />
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleRename()}
                            className="inline-flex items-center gap-1 rounded-lg bg-[#0076FF] px-2.5 py-1.5 text-[11px] font-bold text-white"
                          >
                            <Edit3 size={12} /> OK
                          </button>
                        </div>
                      </div>
                    )}
                    <div className="flex justify-between">
                      <span className="text-slate-500">Module</span>
                      <span className="font-semibold capitalize">{inspected.source_module}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-500">Catégorie</span>
                      <span className="font-semibold capitalize">{inspected.category}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-500">Version</span>
                      <span className="font-semibold">v{inspected.version_number}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-500">Ajouté le</span>
                      <span className="font-semibold">{inspected.created_at?.slice(0, 10) || "—"}</span>
                    </div>
                  </div>
                )}

                {drawerTab === "activity" && (
                  <p className="rounded-xl bg-slate-50 p-3 text-[11px] text-slate-500 dark:bg-white/[0.04]">
                    Conservé dans le registre unique de l&apos;entreprise ({inspected.created_at?.slice(0, 16).replace("T", " ") || "—"}).
                  </p>
                )}

                <div className="mt-auto flex flex-wrap gap-2 border-t border-slate-200 pt-3 dark:border-white/10">
                  <button
                    type="button"
                    onClick={() => void downloadOne(inspected)}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#0076FF] px-3 py-2 text-xs font-bold text-white"
                  >
                    <Download size={13} /> Télécharger
                  </button>
                  {inspected.item_type !== "dataset" && (
                    <>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleArchiveToggle(inspected, !inspected.is_archived)}
                        className="inline-flex items-center gap-1 rounded-xl border border-slate-300 px-3 py-2 text-xs font-semibold dark:border-white/15"
                      >
                        {inspected.is_archived ? <RotateCcw size={13} /> : <Archive size={13} />}
                        {inspected.is_archived ? "Restaurer" : "Archiver"}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleDelete(inspected)}
                        className="inline-flex items-center gap-1 rounded-xl border border-rose-400/40 px-3 py-2 text-xs font-semibold text-rose-600 dark:text-rose-300"
                      >
                        <Trash2 size={13} />
                      </button>
                    </>
                  )}
                </div>
              </aside>
            )}
          </div>
        </>
      )}
    </div>
  );
}
