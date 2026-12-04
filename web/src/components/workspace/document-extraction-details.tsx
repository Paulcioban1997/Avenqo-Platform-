import { Fragment } from "react";

const labels: Record<string, [string, string]> = {
  fields: ["Informations repérées", "Detected information"],
  invoice_number: ["Numéro de facture", "Invoice number"],
  total: ["Montant total", "Total amount"], subtotal: ["Sous-total", "Subtotal"],
  tax: ["Taxes", "Tax"], currency: ["Devise", "Currency"],
  invoice_date: ["Date de facture", "Invoice date"], due_date: ["Date d’échéance", "Due date"],
  vendor: ["Fournisseur", "Vendor"], customer: ["Client", "Customer"],
  confidence: ["Indice de confiance", "Confidence"],
  verification_status: ["État de vérification", "Verification status"],
  extraction_metadata: ["Détails de l’extraction", "Extraction details"],
  extraction_mode: ["Méthode d’extraction", "Extraction method"],
  sheet_name: ["Feuille source", "Source sheet"], cell_ref: ["Cellule source", "Source cell"],
  raw_value: ["Valeur originale", "Original value"], normalized_value: ["Valeur normalisée", "Normalized value"],
  invoice_extraction: ["Analyse de facture", "Invoice analysis"],
  primary_invoice: ["Facture principale", "Primary invoice"],
  warnings: ["Points à vérifier", "Items to review"],
};

function Value({ value, fr, depth = 0 }: { value: unknown; fr: boolean; depth?: number }) {
  if (value == null) return <span>{fr ? "Non renseigné" : "Not provided"}</span>;
  if (typeof value === "boolean") return <span>{value ? (fr ? "Oui" : "Yes") : (fr ? "Non" : "No")}</span>;
  if (typeof value !== "object") return <span className="whitespace-pre-wrap break-words">{String(value)}</span>;
  if (depth > 3) return <pre className="overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(value, null, 2)}</pre>;
  if (Array.isArray(value)) return <ul className="space-y-2">{value.map((item, index) => <li key={index}><Value value={item} fr={fr} depth={depth + 1} /></li>)}</ul>;
  return <dl className="space-y-3">{Object.entries(value).map(([key, item]) => <Fragment key={key}>
    <div className="border-b border-slate-200 pb-2 dark:border-slate-700">
      <dt className="mb-1 text-xs font-semibold text-slate-500 dark:text-slate-400">{labels[key]?.[fr ? 0 : 1] || key.replace(/_/g, " ").replace(/^./, c => c.toUpperCase())}</dt>
      <dd className="min-w-0 text-sm"><Value value={item} fr={fr} depth={depth + 1} /></dd>
    </div>
  </Fragment>)}</dl>;
}

export function DocumentExtractionDetails({ analysis, text, fr }: { analysis?: Record<string, unknown> | null; text: string; fr: boolean }) {
  return <div className="space-y-5">
    <h3 className="text-lg font-bold">{fr ? "Ce qu’AVENQO a trouvé" : "What AVENQO found"}</h3>
    {analysis && Object.keys(analysis).length > 0 ? <Value value={analysis} fr={fr} />
      : <p className="text-sm">{fr ? "Aucun champ structuré disponible pour ce document." : "No structured fields available for this document."}</p>}
    <details open>
      <summary className="cursor-pointer font-semibold">{fr ? "Texte extrait" : "Extracted text"}</summary>
      <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap rounded-xl bg-slate-100 p-4 text-xs dark:bg-slate-800">{text || (fr ? "Aucun texte extrait." : "No text extracted.")}</pre>
    </details>
  </div>;
}
