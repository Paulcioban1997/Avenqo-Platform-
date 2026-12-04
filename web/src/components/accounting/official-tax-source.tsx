import { ExternalLink, FileText } from "lucide-react";

export interface OfficialTaxSource {
  authority: string;
  edition: string;
  source_verified_on: string;
  page_fr: string;
  page_en: string;
  pdf_fr: string;
  pdf_en: string;
  pdf_languages: string[];
  pdf_kind: "fillable" | "print";
  document_kind: "government_blank_original";
  automatic_population_supported: false;
  government_submission_supported: false;
}

function safeGovernmentUrl(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.port || url.search || url.hash) return null;
    if (!["www.canada.ca", "www.revenuquebec.ca"].includes(url.hostname)) return null;
    return url.href;
  } catch { return null; }
}

/** Public blank originals only. Never send company fields to a remote viewer. */
export function OfficialTaxSourceLinks({ source, isFr }: { source?: OfficialTaxSource | null; isFr: boolean }) {
  if (!source || source.document_kind !== "government_blank_original") return null;
  const page = safeGovernmentUrl(isFr ? source.page_fr : source.page_en);
  const pdf = safeGovernmentUrl(isFr ? source.pdf_fr : source.pdf_en);
  if (!page || !pdf) return null;
  const frenchOnly = !isFr && !source.pdf_languages.includes("en");
  return <section className="rounded-xl border border-slate-200 bg-white p-3 text-xs dark:border-white/10 dark:bg-white/[0.03]">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <strong className="text-slate-900 dark:text-slate-100">{isFr ? "Formulaire gouvernemental vierge" : "Blank government form"}</strong>
      <span className="text-slate-500 dark:text-slate-400">{source.authority} · {isFr ? "Édition" : "Edition"} {source.edition}</span>
    </div>
    <div className="mt-2 flex flex-wrap gap-3">
      <a href={pdf} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer" className="inline-flex items-center gap-1 font-semibold text-blue-700 underline underline-offset-2 dark:text-blue-300">
        <FileText size={14} />{isFr ? "Ouvrir le PDF officiel vierge" : `Open blank official PDF${frenchOnly ? " (French)" : ""}`}
      </a>
      <a href={page} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer" className="inline-flex items-center gap-1 text-blue-700 underline underline-offset-2 dark:text-blue-300">
        <ExternalLink size={14} />{isFr ? "Instructions de l’autorité" : `Authority instructions${frenchOnly ? " (French)" : ""}`}
      </a>
    </div>
    <p className="mt-2 text-slate-600 dark:text-slate-300">{isFr
      ? "Votre dossier AVENQO reste un document préparatoire. Le remplissage automatique de ce PDF officiel n’est pas encore intégré. Aucune transmission gouvernementale n’est effectuée."
      : "Your AVENQO package remains a preparatory document. Automatic filling of this official PDF is not yet integrated. No government submission is performed."}</p>
    {source.pdf_kind === "fillable" && <p className="mt-1 text-slate-600 dark:text-slate-300">{isFr
      ? "Pour remplir ce PDF, suivez les instructions de l’ARC : téléchargez-le et ouvrez-le dans Acrobat Reader."
      : "To complete this PDF, follow CRA instructions: download it and open it in Acrobat Reader."}</p>}
    <p className="mt-1 text-slate-500 dark:text-slate-400">{isFr ? "Source vérifiée le" : "Source checked on"} {source.source_verified_on}</p>
  </section>;
}
