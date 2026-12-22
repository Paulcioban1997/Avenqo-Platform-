"use client";

import { Fragment, useState } from "react";
import { Check, Download, Edit3, FileText, Save } from "lucide-react";

const labels: Record<string, [string, string]> = {
  fields: ["Informations repérées", "Detected information"],
  invoice_number: ["Numéro de facture", "Invoice number"],
  total: ["Montant total", "Total amount"],
  subtotal: ["Sous-total", "Subtotal"],
  tax: ["Taxes", "Tax"],
  currency: ["Devise", "Currency"],
  invoice_date: ["Date de facture", "Invoice date"],
  due_date: ["Date d’échéance", "Due date"],
  vendor: ["Fournisseur", "Vendor"],
  customer: ["Client", "Customer"],
  confidence: ["Indice de confiance", "Confidence"],
  verification_status: ["État de vérification", "Verification status"],
  extraction_metadata: ["Détails de l’extraction", "Extraction details"],
  extraction_mode: ["Méthode d’extraction", "Extraction method"],
  sheet_name: ["Feuille source", "Source sheet"],
  cell_ref: ["Cellule source", "Source cell"],
  raw_value: ["Valeur originale", "Original value"],
  normalized_value: ["Valeur normalisée", "Normalized value"],
  invoice_extraction: ["Analyse de facture", "Invoice analysis"],
  primary_invoice: ["Facture principale", "Primary invoice"],
  warnings: ["Points à vérifier", "Items to review"],
};

function Value({ value, fr, depth = 0 }: { value: unknown; fr: boolean; depth?: number }) {
  if (value == null) return <span>{fr ? "Non renseigné" : "Not provided"}</span>;
  if (typeof value === "boolean") return <span>{value ? (fr ? "Oui" : "Yes") : (fr ? "Non" : "No")}</span>;
  if (typeof value !== "object") return <span className="whitespace-pre-wrap break-words">{String(value)}</span>;
  if (depth > 3) return <pre className="overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(value, null, 2)}</pre>;
  if (Array.isArray(value)) {
    return (
      <ul className="space-y-2">
        {value.map((item, index) => (
          <li key={index}>
            <Value value={item} fr={fr} depth={depth + 1} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <dl className="space-y-3">
      {Object.entries(value).map(([key, item]) => (
        <Fragment key={key}>
          <div className="border-b border-slate-200 pb-2 dark:border-white/10">
            <dt className="mb-1 text-xs font-semibold text-slate-500 dark:text-cyan-200/80">
              {labels[key]?.[fr ? 0 : 1] || key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}
            </dt>
            <dd className="min-w-0 text-sm">
              <Value value={item} fr={fr} depth={depth + 1} />
            </dd>
          </div>
        </Fragment>
      ))}
    </dl>
  );
}

export function DocumentExtractionDetails({
  analysis,
  text,
  fr,
  onSaveFields,
  onExport,
  onPrepareAccounting,
  accountingProposed = false,
}: {
  analysis?: Record<string, unknown> | null;
  text: string;
  fr: boolean;
  onSaveFields?: (fields: Record<string, string>) => Promise<void>;
  onExport?: (format: "docx" | "pdf" | "txt") => Promise<void>;
  onPrepareAccounting?: () => void;
  accountingProposed?: boolean;
}) {
  const [tab, setTab] = useState<"results" | "fields" | "text">("results");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [exporting, setExporting] = useState<string | null>(null);

  const rawFields =
    analysis && typeof analysis.fields === "object" && analysis.fields && !Array.isArray(analysis.fields)
      ? (analysis.fields as Record<string, unknown>)
      : {};

  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(rawFields).map(([k, v]) => [k, v == null ? "" : String(v)])),
  );

  const confidenceValue = (() => {
    const c = analysis?.confidence;
    if (typeof c === "number") return `${Math.round(c <= 1 ? c * 100 : c)} %`;
    const inv = analysis?.invoice_extraction as Record<string, unknown> | undefined;
    const primary = inv?.primary_invoice as Record<string, unknown> | undefined;
    if (typeof primary?.confidence === "number") {
      const p = primary.confidence;
      return `${Math.round(p <= 1 ? p * 100 : p)} %`;
    }
    return null;
  })();

  const handleSave = async () => {
    if (!onSaveFields) return;
    setSaving(true);
    try {
      await onSaveFields(draft);
      setEditing(false);
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 3000);
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async (format: "docx" | "pdf" | "txt") => {
    if (!onExport) return;
    setExporting(format);
    try {
      await onExport(format);
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-bold text-slate-900 dark:text-white">
          {fr ? "Ce qu’AVENQO a trouvé" : "What AVENQO found"}
        </h3>
        {confidenceValue && (
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/30 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
            {fr ? "Confiance" : "Confidence"} : {confidenceValue}
          </span>
        )}
      </div>

      {/* Tabs matching Cosmic Premium OCR mockup */}
      <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1 dark:border-white/10 dark:bg-slate-900">
        {(
          [
            ["results", fr ? "Résultats OCR" : "OCR Results"],
            ["fields", fr ? "Champs détectés" : "Detected Fields"],
            ["text", fr ? "Texte extrait" : "Extracted Text"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              tab === id
                ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {savedNotice && (
        <p className="flex items-center gap-1.5 rounded-xl border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
          <Check className="h-3.5 w-3.5" />
          {fr ? "Corrections enregistrées (document original intact)." : "Corrections saved (original document unchanged)."}
        </p>
      )}

      {/* Results & full details — keep extracted text always rendered in DOM for results tab */}
      {tab === "results" && (
        <div className="space-y-4">
          {analysis && Object.keys(analysis).length > 0 ? (
            <Value value={analysis} fr={fr} />
          ) : (
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {fr ? "Aucun champ structuré disponible pour ce document." : "No structured fields available for this document."}
            </p>
          )}
          <details open>
            <summary className="cursor-pointer font-semibold text-sm text-slate-800 dark:text-cyan-100">
              {fr ? "Texte extrait" : "Extracted text"}
            </summary>
            <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-100 p-4 text-xs text-slate-900 dark:border-white/10 dark:bg-slate-900 dark:text-slate-100">
              {text || (fr ? "Aucun texte extrait." : "No text extracted.")}
            </pre>
          </details>
        </div>
      )}

      {tab === "fields" && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
              {fr ? "Informations extraites" : "Extracted fields"}
            </span>
            {onSaveFields && Object.keys(rawFields).length > 0 && !editing && (
              <button
                type="button"
                onClick={() => setEditing(true)}
                className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-semibold text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-200"
              >
                <Edit3 className="h-3 w-3" />
                {fr ? "Modifier les champs" : "Edit fields"}
              </button>
            )}
          </div>
          {Object.keys(rawFields).length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {fr ? "Aucun champ détecté à modifier." : "No detected fields to edit."}
            </p>
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2">
              {Object.entries(rawFields).map(([key, val]) => (
                <label
                  key={key}
                  className="block rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-xs dark:border-white/10 dark:bg-slate-900/80"
                >
                  <span className="mb-1 block font-semibold text-slate-500 dark:text-cyan-200/80">
                    {labels[key]?.[fr ? 0 : 1] || key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}
                  </span>
                  {editing ? (
                    <input
                      value={draft[key] ?? ""}
                      onChange={(e) => setDraft((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="w-full rounded-lg border border-cyan-400/40 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-400 dark:bg-slate-950 dark:text-white"
                    />
                  ) : (
                    <span className="block font-medium text-slate-900 dark:text-white break-words">
                      {val == null ? (fr ? "Non renseigné" : "Not provided") : String(val)}
                    </span>
                  )}
                </label>
              ))}
            </div>
          )}
          {editing && (
            <div className="flex gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3.5 py-2 text-xs font-bold text-white shadow-sm disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? (fr ? "Enregistrement..." : "Saving...") : (fr ? "Enregistrer" : "Save")}
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="rounded-xl border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 dark:border-white/15 dark:text-slate-200"
              >
                {fr ? "Annuler" : "Cancel"}
              </button>
            </div>
          )}
        </div>
      )}

      {tab === "text" && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 dark:text-cyan-200">
            <FileText className="h-3.5 w-3.5" />
            <span>{fr ? "Texte intégral extrait" : "Full extracted text"}</span>
          </div>
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-100 p-4 text-xs text-slate-900 dark:border-white/10 dark:bg-slate-900 dark:text-slate-100">
            {text || (fr ? "Aucun texte extrait." : "No text extracted.")}
          </pre>
        </div>
      )}

      {/* Actions & Export bar */}
      {(onExport || onPrepareAccounting) && (
        <div className="space-y-2.5 border-t border-slate-200 pt-3 dark:border-white/10">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            {fr ? "Actions & Exports" : "Actions & Exports"}
          </p>
          <div className="flex flex-wrap gap-2">
            {onPrepareAccounting && (
              <button
                type="button"
                disabled={accountingProposed}
                onClick={onPrepareAccounting}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#7B2CBF] px-3.5 py-2 text-xs font-bold text-white shadow-sm disabled:opacity-50"
              >
                <Check className="h-3.5 w-3.5" />
                {accountingProposed
                  ? fr
                    ? "Proposition créée"
                    : "Proposal created"
                  : fr
                  ? "Valider et comptabiliser"
                  : "Validate & send to accounting"}
              </button>
            )}
            {onExport && (
              <>
                {(
                  [
                    ["docx", "Word (.docx)"],
                    ["pdf", "PDF"],
                    ["txt", "TXT"],
                  ] as const
                ).map(([fmt, lbl]) => (
                  <button
                    key={fmt}
                    type="button"
                    disabled={exporting === fmt}
                    onClick={() => void handleExport(fmt)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:border-cyan-400 hover:bg-cyan-50 dark:border-white/15 dark:bg-slate-900 dark:text-slate-100 dark:hover:bg-cyan-500/15 disabled:opacity-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>{exporting === fmt ? "…" : lbl}</span>
                  </button>
                ))}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
