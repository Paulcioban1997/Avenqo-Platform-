"use client";

import { useEffect, useState } from "react";
import { ArrowUpDown, ChevronLeft, ChevronRight, Search, X } from "lucide-react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { DatasetExportMenu } from "@/components/data/dataset-export-menu";

type Preview = {
  rows: Record<string, unknown>[];
  total: number;
  filtered_total?: number;
  columns?: string[];
  distinct_orders?: number | null;
  valid_transactions?: number | null;
  total_revenue?: number | null;
  preview_snapshot?: string;
};

const cellText = (value: unknown) =>
  value == null ? "" : typeof value === "object" ? JSON.stringify(value) : String(value);

export function CleanedDatasetPreview({
  datasetId,
  name,
  isFr,
  onClose,
}: {
  datasetId: string;
  name: string;
  isFr: boolean;
  onClose: () => void;
}) {
  const [data, setData] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [pageSize, setPageSize] = useState(100);
  const [offset, setOffset] = useState(0);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<string>("");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  // Debounce search input
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError("");
    const params = new URLSearchParams({
      limit: String(pageSize),
      offset: String(offset),
    });
    if (search) params.set("search", search);
    if (sortBy) {
      params.set("sort_by", sortBy);
      params.set("sort_dir", sortDir);
    }
    apiFetch(`/api/v1/datasets/${datasetId}/rows?${params.toString()}`)
      .then((response) => response.json())
      .then((value) => {
        if (current) setData(value);
      })
      .catch((err) => {
        if (current) {
          setError(
            err instanceof ApiRequestError && err.publicMessage
              ? err.publicMessage
              : isFr
                ? "Aperçu indisponible."
                : "Preview unavailable.",
          );
        }
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [datasetId, isFr, pageSize, offset, search, sortBy, sortDir]);

  const rows = data?.rows ?? [];
  const columns =
    data?.columns && data.columns.length > 0
      ? data.columns
      : Array.from(new Set(rows.flatMap((row) => Object.keys(row))));
  const filteredTotal = data?.filtered_total ?? data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(filteredTotal / pageSize));
  const currentPage = Math.floor(offset / pageSize) + 1;

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir("asc");
    }
    setOffset(0);
  };

  const downloadImage = () => {
    const escape = (value: string) =>
      value.replace(
        /[&<>"']/g,
        (char) =>
          ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[char]!,
      );
    const width = Math.max(800, columns.length * 220);
    const text = (x: number, y: number, value: string) =>
      `<text x="${x}" y="${y}" font-family="sans-serif" font-size="13">${escape(value)}</text>`;
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${110 + rows.length * 28}"><rect width="100%" height="100%" fill="white"/>${text(12, 24, name)}${text(12, 48, `${rows.length} / ${filteredTotal} rows — page ${currentPage}/${pageCount}`)}${columns.map((c, i) => text(12 + i * 220, 78, c.slice(0, 28))).join("")}${rows.map((row, ri) => columns.map((c, ci) => text(12 + ci * 220, 106 + ri * 28, cellText(row[c]).slice(0, 28))).join("")).join("")}</svg>`;
    const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name.replace(/\.[^/.]+$/, "") + "-preview.svg";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isFr ? "Aperçu des données nettoyées" : "Cleaned data preview"}
      className="dataset-preview fixed inset-0 z-50 flex flex-col bg-white text-slate-900 dark:bg-[#071124] dark:text-[#F4F7FB]"
    >
      <style>{`@media print { body * { visibility: hidden; } .dataset-preview, .dataset-preview * { visibility: visible; } .dataset-preview { position: absolute; inset: 0; overflow: visible; background: white; color: #0f172a; } .dataset-preview-actions { display: none; } }`}</style>

      {/* Top Cosmic bar */}
      <div className="dataset-preview-actions flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50 px-5 py-3.5 dark:border-cyan-400/15 dark:bg-[#091832]">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-extrabold">{name}</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {isFr
              ? "Exploration complète paginée côté serveur. L'original conserve sa mise en page et ses logos."
              : "Full server-paginated exploration. The original retains its layout and logos."}
          </p>
          {/* Maquette 03 — Honest historical dataset quality badges */}
          <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] font-bold">
            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-emerald-700 dark:text-emerald-300">{isFr ? "Complétude" : "Completeness"}</span>
            <span className="rounded-full bg-cyan-500/15 px-2 py-0.5 text-cyan-700 dark:text-cyan-300">{isFr ? "Validité" : "Validity"}</span>
            <span className="rounded-full bg-blue-500/15 px-2 py-0.5 text-blue-700 dark:text-blue-300">{isFr ? "Doublons contrôlés" : "Duplicates checked"}</span>
            <span className="rounded-full bg-slate-200 px-2 py-0.5 text-slate-700 dark:bg-white/10 dark:text-slate-200">{isFr ? "Fichier historique — pas en direct" : "Historical file — not live"}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!rows.length}
            onClick={() => window.print()}
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-200 dark:hover:bg-white/10"
          >
            {isFr ? "Imprimer / PDF" : "Print / PDF"}
          </button>
          <button
            type="button"
            disabled={!rows.length}
            onClick={downloadImage}
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-200 dark:hover:bg-white/10"
          >
            {isFr ? "Image SVG" : "SVG image"}
          </button>
          <DatasetExportMenu
            datasetId={datasetId}
            datasetName={name}
            isFr={isFr}
            previewSnapshot={data?.preview_snapshot}
            previewRowIndices={rows.map((_, i) => i)}
            onExportError={setError}
          />
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:opacity-95"
          >
            <X size={14} />
            {isFr ? "Fermer" : "Close"}
          </button>
        </div>
      </div>

      {/* Reconciliation summary strip */}
      {data && (
        <div className="dataset-preview-actions grid grid-cols-2 gap-3 border-b border-slate-200 px-5 py-3 dark:border-cyan-400/10 dark:bg-[#08152b] sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-[#0B1D3B]">
            <p className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
              {isFr ? "Lignes totales" : "Total rows"}
            </p>
            <p className="text-lg font-extrabold">{data.total.toLocaleString()}</p>
          </div>
          {data.distinct_orders != null && (
            <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-[#0B1D3B]">
              <p className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                {isFr ? "Commandes distinctes" : "Distinct orders"}
              </p>
              <p className="text-lg font-extrabold text-cyan-600 dark:text-cyan-300">
                {data.distinct_orders.toLocaleString()}
              </p>
            </div>
          )}
          {data.valid_transactions != null && (
            <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-[#0B1D3B]">
              <p className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                {isFr ? "Transactions valides" : "Valid transactions"}
              </p>
              <p className="text-lg font-extrabold text-emerald-600 dark:text-emerald-300">
                {data.valid_transactions.toLocaleString()}
              </p>
            </div>
          )}
          {data.total_revenue != null && (
            <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-white/10 dark:bg-[#0B1D3B]">
              <p className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                {isFr ? "Chiffre d'affaires total" : "Total revenue"}
              </p>
              <p className="text-lg font-extrabold text-blue-600 dark:text-blue-300">
                {data.total_revenue.toLocaleString(isFr ? "fr-CA" : "en-CA", {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}
              </p>
            </div>
          )}
        </div>
      )}

      {/* Search & pagination controls */}
      <div className="dataset-preview-actions flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-2.5 dark:border-white/10">
        <div className="relative w-full max-w-sm">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={isFr ? "Rechercher commande, client, ville..." : "Search order, customer, city..."}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-3 text-xs focus:border-[#0076FF] focus:outline-none dark:border-white/10 dark:bg-[#0B132B] dark:text-white"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={pageSize}
            onChange={(e) => {
              setPageSize(Number(e.target.value));
              setOffset(0);
            }}
            aria-label={isFr ? "Lignes par page" : "Rows per page"}
            className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-semibold dark:border-white/10 dark:bg-[#0B132B] dark:text-slate-100"
          >
            <option value={50}>50 / page</option>
            <option value={100}>100 / page</option>
            <option value={250}>250 / page</option>
          </select>
          <span className="text-slate-500 dark:text-slate-400">
            {rows.length} / {data?.total ?? 0} {isFr ? "lignes affichées" : "rows shown"}
            {filteredTotal > 0 ? ` · ${offset + 1}–${Math.min(offset + rows.length, filteredTotal)} / ${filteredTotal.toLocaleString()}` : ""}
          </span>
          <button
            type="button"
            disabled={offset === 0 || loading}
            onClick={() => setOffset((o) => Math.max(0, o - pageSize))}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 font-semibold disabled:opacity-40 dark:border-white/10 dark:bg-white/5 dark:text-slate-100"
          >
            <ChevronLeft size={14} />
            {isFr ? "Préc." : "Prev"}
          </button>
          <span className="font-semibold">
            {currentPage} / {pageCount}
          </span>
          <button
            type="button"
            disabled={offset + pageSize >= filteredTotal || loading}
            onClick={() => setOffset((o) => o + pageSize)}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 font-semibold disabled:opacity-40 dark:border-white/10 dark:bg-white/5 dark:text-slate-100"
          >
            {isFr ? "Suiv." : "Next"}
            <ChevronRight size={14} />
          </button>
        </div>
      </div>

      {/* Table body */}
      <div className="flex-1 overflow-auto p-5">
        {error && (
          <p role="alert" className="mb-3 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2 text-sm text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-200">
            {error}
          </p>
        )}
        {loading && !data && <p role="status" className="text-sm text-slate-500">{isFr ? "Chargement…" : "Loading…"}</p>}
        {rows.length > 0 && (
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th
                    key={c}
                    className="sticky top-0 border border-slate-200 bg-slate-100 px-3 py-2 text-left font-bold whitespace-nowrap dark:border-white/10 dark:bg-[#0E2042] dark:text-cyan-100"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort(c)}
                      className="inline-flex items-center gap-1 hover:text-[#0076FF] dark:hover:text-cyan-300"
                    >
                      <span>{c}</span>
                      <ArrowUpDown size={11} className={sortBy === c ? "text-[#0076FF] dark:text-cyan-300" : "opacity-40"} />
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="hover:bg-slate-50 dark:hover:bg-white/[0.03]">
                  {columns.map((c) => (
                    <td
                      key={c}
                      className="border border-slate-200 px-3 py-1.5 whitespace-pre-wrap dark:border-white/10"
                    >
                      {cellText(row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {!loading && data && rows.length === 0 && (
          <p className="text-sm text-slate-500">{isFr ? "Aucune ligne trouvée." : "No matching rows."}</p>
        )}
      </div>
    </div>
  );
}
