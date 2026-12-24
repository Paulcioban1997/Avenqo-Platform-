"use client";

import { useCallback, useEffect, useState, useRef } from "react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { OriginalDocumentPreview } from "./original-document-preview";
import { DocumentExtractionDetails } from "./document-extraction-details";
import { useSession } from "@/lib/session-context";
import { useLocale } from "@/lib/i18n/locale-context";
import {
  FileText,
  Upload,
  Trash2,
  AlertTriangle,
  Sparkles,
  RefreshCw,
  Lock,
  ArrowRight,
  FileCheck,
} from "lucide-react";

type DocumentRow = {
  id: string;
  filename: string;
  classification: string | null;
  byte_size?: number;
  extracted_text: string;
  analysis?: Record<string, unknown> | null;
  disclaimer?: string | null;
  created_at: string | null;
};

type WorkspaceProps = { kind: "ocr" | "legal"; titleFr: string; titleEn: string };

export function DocumentWorkspace(props: WorkspaceProps) {
  const { identity } = useSession();
  if (!identity || identity.user.is_platform_admin) return null;
  return <TenantDocumentWorkspace key={`${identity.company.id}:${identity.user.id}:${props.kind}`} {...props} />;
}

function TenantDocumentWorkspace({
  kind,
  titleFr,
  titleEn,
}: {
  kind: "ocr" | "legal";
  titleFr: string;
  titleEn: string;
}) {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const [rows, setRows] = useState<DocumentRow[]>([]);
  const [error, setError] = useState<string>("");
  const [preview, setPreview] = useState<DocumentRow | null>(null);
  const [proposed, setProposed] = useState<Record<string, boolean>>({});
  const [proposingId, setProposingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [activating, setActivating] = useState(false);
  const [isInactive, setIsInactive] = useState(false);
  const [accountingActive, setAccountingActive] = useState<boolean | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const downloadControllers = useRef(new Set<AbortController>());

  const endpoint = kind === "ocr" ? "/api/v1/ocr/documents" : "/api/v1/legal/documents";

  const load = useCallback(async () => {
    try {
      const response = await apiFetch(endpoint);
      const data = await response.json();
      setRows(Array.isArray(data) ? data : []);
      setError("");
      setIsInactive(false);
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.status === 403 || err.category === "unauthorized") {
          setRows([]);
          setPreview(null);
          setIsInactive(true);
          setError("");
          return;
        }
        setError(err.publicMessage || (fr ? "Erreur de connexion au serveur." : "Server connection error."));
      } else {
        setError(fr ? "Chargement impossible." : "Unable to load.");
      }
    }
  }, [endpoint, fr]);

  useEffect(() => {
    void load();
    if (kind === "ocr") {
      void apiFetch("/api/v1/modules/entitlements")
        .then(async (r) => {
          if (!r.ok) return;
          const data = (await r.json()) as { active_modules?: string[] };
          if (Array.isArray(data.active_modules)) {
            setAccountingActive(data.active_modules.includes("accounting"));
          }
        })
        .catch(() => {
          /* ignore */
        });
    }
  }, [load, kind]);

  useEffect(() => {
    const controllers = downloadControllers.current;
    return () => {
      for (const controller of controllers) controller.abort();
      controllers.clear();
    };
  }, [endpoint]);

  const activateModule = async () => {
    setActivating(true);
    setError("");
    try {
      const response = await apiFetch(`/api/v1/modules/${kind}/activate`, {
        method: "POST",
      });
      if (response.ok) {
        setIsInactive(false);
        if (typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent("avenqo:sources-changed"));
        }
        await load();
      }
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setError(
          err.publicMessage ||
            (fr
              ? "Impossible d'activer ce module. Vérifiez votre abonnement."
              : "Unable to activate this module. Please check your subscription.")
        );
      } else {
        setError(fr ? "Erreur lors de l'activation." : "Activation error.");
      }
    } finally {
      setActivating(false);
    }
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError("");
    const body = new FormData();
    body.append("file", file);
    try {
      const response = await apiFetch(endpoint, { method: "POST", body });
      if (response.ok) {
        if (fileInputRef.current) fileInputRef.current.value = "";
        await load();
      }
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.status === 403) {
          setIsInactive(true);
        } else {
          setError(
            err.publicMessage ||
              (fr
                ? "Format de fichier non supporté ou analyse impossible. (Formats autorisés : PDF, DOCX, TXT, CSV, XLSX)"
                : "Unsupported file format or extraction failed. (Allowed: PDF, DOCX, TXT, CSV, XLSX)")
          );
        }
      } else {
        setError(
          fr
            ? "Import refusé. Vérifiez le format et l'activation du module."
            : "Upload rejected. Check the file format and module activation."
        );
      }
    } finally {
      setBusy(false);
    }
  };

  const downloadOriginal = async (row: DocumentRow) => {
    if (kind !== "ocr") return;
    const controller = new AbortController();
    downloadControllers.current.add(controller);
    try {
      const response = await apiFetch(`${endpoint}/${row.id}/original`, { signal: controller.signal });
      const blob = await response.blob();
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = row.filename;
      if (controller.signal.aborted) { URL.revokeObjectURL(url); return; }
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof ApiRequestError && err.publicMessage ? err.publicMessage : (fr ? "Original indisponible." : "Original unavailable."));
      }
    } finally {
      downloadControllers.current.delete(controller);
    }
  };

  const prepareAccounting = async (id: string) => {
    setProposingId(id);
    setError("");
    try {
      await apiFetch(`${endpoint}/${id}/accounting-proposal`, { method: "POST" });
      setProposed((current) => ({ ...current, [id]: true }));
    } catch (err) {
      if (err instanceof ApiRequestError && (err.code === "module_inactive" || err.status === 403)) {
        setAccountingActive(false);
        setError(
          fr
            ? "Le module Comptabilité doit être activé (dans Modules) pour préparer une écriture comptable à partir d'un document OCR."
            : "The Accounting module must be activated (in Modules) to prepare an accounting proposal from an OCR document.",
        );
      } else {
        setError(err instanceof ApiRequestError && err.publicMessage ? err.publicMessage : (fr ? "Préparation comptable impossible." : "Unable to prepare accounting proposal."));
      }
    } finally { setProposingId(null); }
  };

  const deleteDoc = async (id: string) => {
    if (!confirm(fr ? "Supprimer ce document ?" : "Delete this document?")) return;
    setDeletingId(id);
    try {
      const response = await apiFetch(`${endpoint}/${id}`, { method: "DELETE" });
      if (response.ok || response.status === 204) {
        setRows((prev) => prev.filter((r) => r.id !== id));
      }
    } catch {
      setError(fr ? "Impossible de supprimer ce document." : "Failed to delete document.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 animate-in fade-in duration-300">
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold uppercase tracking-widest text-[#0076FF] dark:text-[#00D4FF]">
              Avenqo {kind.toUpperCase()} AI
            </span>
            <span className="text-xs px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 font-medium">
              {fr ? "Documents importés" : "Imported documents"}
            </span>
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            {fr ? titleFr : titleEn}
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            {fr
              ? "Traitement et extraction réelle de documents sans données simulées."
              : "Genuine document processing and data extraction with zero simulated data."}
          </p>
        </div>

        <button
          onClick={() => void load()}
          disabled={busy}
          className="self-start sm:self-auto flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-slate-50 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
          <span>{fr ? "Actualiser" : "Refresh"}</span>
        </button>
      </header>

      {/* INACTIVE MODULE CALLOUT WITH 1-CLICK ACTIVATION */}
      {isInactive && (
        <div className="rounded-2xl border border-amber-300/80 bg-amber-50 dark:bg-amber-950/30 dark:border-amber-700/60 p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-amber-900 dark:text-amber-200 font-bold">
              <Lock className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0" />
              <span>{fr ? "Module non activé" : "Module Not Active"}</span>
            </div>
            <p className="text-sm text-amber-800 dark:text-amber-300">
              {fr
                ? `Le module ${titleFr} est inclus dans votre espace mais n'est pas encore activé. Activez-le en 1 clic pour commencer.`
                : `The ${titleEn} module is available in your workspace but not active yet. Activate it in 1 click to get started.`}
            </p>
          </div>
          <button
            onClick={() => void activateModule()}
            disabled={activating}
            className="shrink-0 flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-blue-600 to-cyan-500 text-white font-bold text-xs shadow-md hover:shadow-lg transition"
          >
            {activating ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <Sparkles className="w-4 h-4" />
            )}
            <span>{fr ? "Activer le module maintenant" : "Activate Module Now"}</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {kind === "legal" && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-300/60 bg-amber-50/70 px-4 py-3 text-xs sm:text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-100 dark:border-amber-900/40">
          <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">{fr ? "Clause de non-responsabilité légale : " : "Legal Disclaimer: "}</span>
            {fr
              ? "Avenqo Legal AI fournit une assistance documentaire et d'analyse contractuelle. Ce n’est pas un avis juridique et ne remplace pas un professionnel certifié."
              : "Avenqo Legal AI provides document review and clause extraction assistance. It is not licensed legal representation and cannot substitute for a qualified lawyer."}
          </div>
        </div>
      )}

      {error && (
        <div role="alert" className="flex items-center gap-2.5 p-4 rounded-xl border border-rose-200 bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 text-sm">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* UPLOAD DROPZONE */}
      <div className={`relative rounded-2xl border-2 border-dashed transition p-8 text-center ${
        isInactive
          ? "border-slate-200 dark:border-slate-800 opacity-60 pointer-events-none"
          : "border-slate-300 dark:border-slate-700 hover:border-[#0076FF] dark:hover:border-[#00D4FF] bg-slate-50/50 dark:bg-[#0B132B]/50"
      }`}>
        <input
          ref={fileInputRef}
          type="file"
          id="document-upload-input"
          className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
          disabled={busy || isInactive}
          onChange={(event) => void upload(event.target.files?.[0])}
        />
        <div className="flex flex-col items-center justify-center gap-3">
          <div className="p-3.5 rounded-2xl bg-blue-50 dark:bg-blue-950/60 text-[#0076FF] dark:text-[#00D4FF]">
            {busy ? <RefreshCw className="w-8 h-8 animate-spin" /> : <Upload className="w-8 h-8" />}
          </div>
          <div>
            <p className="font-bold text-slate-800 dark:text-slate-100 text-sm sm:text-base">
              {busy
                ? fr
                  ? "Analyse et extraction en cours..."
                  : "Extracting and analyzing document..."
                : fr
                ? "Cliquez ou glissez un fichier à analyser"
                : "Click or drag a file to analyze"}
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {fr
                ? "Formats pris en charge : PDF, DOCX, TXT, CSV, XLSX (Extraction automatique OCR & IA)"
                : "Supported formats: PDF, DOCX, TXT, CSV, XLSX (Automatic OCR & AI extraction)"}
            </p>
          </div>
        </div>
      </div>

      {preview && (
        <DocumentInspection
          key={preview.id}
          row={preview}
          endpoint={endpoint}
          fr={fr}
          kind={kind}
          accountingProposed={Boolean(proposed[preview.id])}
          onPrepareAccounting={kind === "ocr" ? () => void prepareAccounting(preview.id) : undefined}
          onSaveFields={
            kind === "ocr"
              ? async (fields) => {
                  const res = await apiFetch(`${endpoint}/${preview.id}/fields`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ fields }),
                  });
                  const updated = (await res.json()) as DocumentRow;
                  setPreview(updated);
                  setRows((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
                }
              : undefined
          }
          onExport={
            kind === "ocr"
              ? async (format) => {
                  const res = await apiFetch(`${endpoint}/${preview.id}/export?format=${format}`);
                  const blob = await res.blob();
                  const url = URL.createObjectURL(blob);
                  const link = document.createElement("a");
                  link.href = url;
                  const stem = preview.filename.replace(/\.[^.]+$/, "");
                  link.download = `${stem}_ocr.${format}`;
                  link.click();
                  setTimeout(() => URL.revokeObjectURL(url), 1000);
                }
              : undefined
          }
          onClose={() => setPreview(null)}
          onDownload={kind === "ocr" ? () => void downloadOriginal(preview) : undefined}
        />
      )}

      {/* DOCUMENT LIST */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <FileText className="w-4 h-4 text-[#0076FF]" />
            <span>{fr ? "Documents traités" : "Processed Documents"}</span>
            <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono">
              {rows.length}
            </span>
          </h2>
        </div>

        {rows.length === 0 && !busy && !isInactive && (
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 p-12 text-center text-slate-500 dark:text-slate-400 bg-white dark:bg-[#0B132B]">
            <FileCheck className="w-10 h-10 mx-auto text-slate-400 dark:text-slate-600 mb-3" />
            <p className="text-sm font-semibold">{fr ? "Aucun document traité pour le moment." : "No documents processed yet."}</p>
            <p className="text-xs mt-1 text-slate-400">{fr ? "Téléversez une facture ou un contrat ci-dessus pour lancer l'analyse." : "Upload an invoice or contract above to begin analysis."}</p>
          </div>
        )}

        <ul className="space-y-4">
          {rows.map((row) => (
            <li
              key={row.id}
              className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-[#0B132B] shadow-xs space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-slate-100 dark:border-slate-800">
                <div className="flex items-center gap-3">
                  <div className="p-2.5 rounded-xl bg-blue-50 dark:bg-blue-950 text-[#0076FF] dark:text-[#00D4FF]">
                    <FileText className="w-5 h-5" />
                  </div>
                  <div>
                    <button type="button" onClick={() => setPreview(row)} className="text-left font-bold text-slate-900 hover:underline dark:text-white text-sm">{row.filename}</button>
                    <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 font-medium">
                        {row.classification || (fr ? "Général" : "General")}
                      </span>
                      {row.created_at && (
                        <span>
                          {new Date(row.created_at).toLocaleDateString(fr ? "fr-CA" : "en-US", {
                            day: "numeric",
                            month: "short",
                            year: "numeric",
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <button
                  onClick={() => void deleteDoc(row.id)}
                  disabled={deletingId === row.id}
                  className="self-end sm:self-auto p-2 text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 rounded-xl transition"
                  title={fr ? "Supprimer le document" : "Delete document"}
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>

              {kind === "ocr" && (
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <button type="button" onClick={() => setPreview(row)}>{fr ? "Aperçu / Imprimer" : "Preview / Print"}</button>
                  <button type="button" onClick={() => void downloadOriginal(row)}>{fr ? "Télécharger l’original" : "Download original"}</button>
                  {accountingActive === false ? (
                    <a
                      href="/modules"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/45 bg-amber-500/15 px-3.5 py-2 text-xs font-bold text-amber-800 hover:bg-amber-500/25 dark:text-amber-200"
                    >
                      <Lock className="h-3.5 w-3.5" />
                      {fr ? "Activer le module Comptabilité" : "Activate Accounting module"}
                    </a>
                  ) : (
                    <button type="button" disabled={proposingId === row.id || proposed[row.id]}
                      onClick={() => void prepareAccounting(row.id)}
                      className="rounded-xl bg-blue-600 px-4 py-2 text-white disabled:opacity-50">
                      {proposed[row.id]
                        ? (fr ? "Proposition préparée — à vérifier" : "Proposal prepared — review required")
                        : (fr ? "Préparer en comptabilité" : "Prepare accounting proposal")}
                    </button>
                  )}
                  <a href="/accounting#ocr-documents" className="text-blue-500 underline">
                    {fr ? "Voir les documents comptables" : "View accounting documents"}
                  </a>
                </div>
              )}
              {kind === "ocr" && <button type="button" onClick={() => setPreview(row)}
                aria-label={`${fr ? "Ouvrir l’original" : "Open original"} : ${row.filename}`}
                className="block w-full max-w-sm text-left focus-visible:outline-2 focus-visible:outline-blue-500">
                <OriginalDocumentPreview endpoint={`${endpoint}/${row.id}/original`} filename={row.filename} fr={fr} compact suspended={preview?.id === row.id} />
                <span className="mt-2 block text-xs text-blue-600 dark:text-blue-300">{fr ? "Cliquer pour agrandir et voir l’extraction" : "Click to enlarge and view extraction"}</span>
              </button>}
              {kind === "legal" && <DocumentExtractionDetails analysis={row.analysis} text={row.extracted_text} fr={fr} />}

              {row.disclaimer && (
                <p className="text-xs text-slate-400 italic border-t border-slate-100 dark:border-slate-800/60 pt-2">
                  {row.disclaimer}
                </p>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function DocumentInspection({
  row,
  endpoint,
  fr,
  kind,
  accountingProposed,
  onPrepareAccounting,
  onSaveFields,
  onExport,
  onClose,
  onDownload,
}: {
  row: DocumentRow;
  endpoint: string;
  fr: boolean;
  kind: "ocr" | "legal";
  accountingProposed: boolean;
  onPrepareAccounting?: () => void;
  onSaveFields?: (fields: Record<string, string>) => Promise<void>;
  onExport?: (format: "docx" | "pdf" | "txt") => Promise<void>;
  onClose: () => void;
  onDownload?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open && typeof element.showModal === "function") {
      element.showModal();
    }
    return () => {
      if (element && element.open && typeof element.close === "function") {
        element.close();
      }
    };
  }, []);

  const steps = fr
    ? ["Document importé", "Analyse OCR", "Champs extraits", "Validation", "Comptabilisation"]
    : ["Imported", "OCR Analysis", "Fields Extracted", "Validation", "Accounting"];

  return (
    <dialog
      ref={dialog}
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
      aria-label={fr ? "Document original et extraction" : "Original document and extraction"}
      className="fixed inset-0 m-auto h-[94dvh] w-[96vw] max-w-7xl overflow-auto rounded-2xl border border-cyan-500/30 bg-white p-4 text-slate-900 shadow-2xl backdrop:bg-slate-950/80 dark:bg-[#060D1F] dark:text-slate-100 sm:p-6"
    >
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3 dark:border-white/10">
        <div className="min-w-0">
          <h2 className="min-w-0 break-all text-lg font-bold">{row.filename}</h2>
          <p className="text-xs text-slate-500 dark:text-cyan-200/70">
            {row.classification || (fr ? "Document général" : "General document")}
            {typeof row.byte_size === "number" ? ` · ${(row.byte_size / 1024).toFixed(1)} Ko` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-3 text-sm">
          {onDownload && (
            <button
              type="button"
              onClick={onDownload}
              className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-semibold hover:border-cyan-400 dark:border-white/15"
            >
              {fr ? "Télécharger l’original" : "Download original"}
            </button>
          )}
          <button
            type="button"
            autoFocus
            onClick={onClose}
            className="rounded-xl border border-slate-300 bg-slate-100 px-3 py-2 text-xs font-semibold hover:bg-slate-200 dark:border-white/15 dark:bg-slate-900 dark:hover:bg-slate-800"
          >
            {fr ? "Fermer" : "Close"}
          </button>
        </div>
      </header>
      <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section className="min-w-0">
          <h3 className="mb-2 text-sm font-semibold text-slate-700 dark:text-cyan-100">
            {fr ? "Document original" : "Original document"}
          </h3>
          {endpoint.includes("/ocr/") ? (
            <OriginalDocumentPreview endpoint={`${endpoint}/${row.id}/original`} filename={row.filename} fr={fr} />
          ) : (
            <p>{fr ? "Aperçu original non disponible pour ce type de document." : "Original preview unavailable for this document type."}</p>
          )}
        </section>
        <aside className="min-w-0 rounded-2xl border border-slate-200 bg-slate-50/60 p-4 lg:max-h-[72vh] lg:overflow-auto dark:border-white/10 dark:bg-slate-950/60">
          <DocumentExtractionDetails
            analysis={row.analysis}
            text={row.extracted_text}
            fr={fr}
            onSaveFields={onSaveFields}
            onExport={onExport}
            onPrepareAccounting={onPrepareAccounting}
            accountingProposed={accountingProposed}
          />
        </aside>
      </div>
      {kind === "ocr" && (
        <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3 text-[11px] dark:border-white/10">
          <ol className="flex flex-wrap items-center gap-2">
            {steps.map((step, i) => {
              const done = i <= 2 || (i === 3 && accountingProposed) || (i === 4 && accountingProposed);
              return (
                <li key={step} className="flex items-center gap-1.5">
                  <span
                    className={`inline-flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold ${
                      done ? "bg-emerald-500 text-white" : "border border-slate-400 text-slate-400"
                    }`}
                  >
                    {done ? "✓" : i + 1}
                  </span>
                  <span className={done ? "font-semibold text-emerald-600 dark:text-emerald-300" : "text-slate-500"}>
                    {step}
                  </span>
                  {i < steps.length - 1 && <span className="text-slate-400">→</span>}
                </li>
              );
            })}
          </ol>
          <span className="text-slate-400">{fr ? "Original préservé intégralement" : "Original preserved intact"}</span>
        </footer>
      )}
    </dialog>
  );
}
