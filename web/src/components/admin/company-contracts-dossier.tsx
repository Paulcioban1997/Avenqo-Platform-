"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, CheckCircle2, Clock, Download, FileCheck2, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";

interface PlatformContractRow {
  id: string;
  company_id: string;
  contract_type: string;
  title: string;
  status: string;
  execution_state?: string | null;
  version: string;
  language?: string | null;
  signature_mode?: string | null;
  signature_method?: string | null;
  signatory_name?: string | null;
  signatory_title?: string | null;
  signatory_email?: string | null;
  signed_at?: string | null;
  otp_verified_at?: string | null;
  signer_timezone?: string | null;
  sha256_hash?: string | null;
  pdf_sha256?: string | null;
  has_pdf?: boolean;
  approval_status?: string | null;
}

const OFFICIAL_CONTRACTS: Array<{ type: string; labelFr: string; labelEn: string }> = [
  { type: "MUTUAL_NDA", labelFr: "Accord de confidentialité (NDA)", labelEn: "Mutual Non-Disclosure Agreement (NDA)" },
  { type: "SAAS_SUBSCRIPTION", labelFr: "Contrat d'abonnement SaaS", labelEn: "SaaS Master Subscription Agreement" },
  { type: "DATA_PROCESSING_ADDENDUM", labelFr: "Accord de traitement des données (DPA)", labelEn: "Data Processing Addendum (DPA)" },
  { type: "PRIVATE_LICENSE", labelFr: "Contrat de licence logicielle privée", labelEn: "Private Software License Agreement" },
];

const SIGNED_STATUSES = new Set(["CUSTOMER_SIGNED", "SIGNED", "FULLY_EXECUTED"]);

export function CompanyContractsDossier({
  companyId,
  companyName,
  locale,
  t,
}: {
  companyId: string;
  companyName: string;
  locale: string;
  t: (fr: string, en: string) => string;
}) {
  const [contracts, setContracts] = useState<PlatformContractRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/v1/platform/companies/${companyId}/contracts`, {
        headers: getAuthHeaders(),
        cache: "no-store",
      });
      if (!res.ok) throw new Error(t("Impossible de charger le dossier contractuel.", "Unable to load contracts dossier."));
      const data = (await res.json()) as { contracts?: PlatformContractRow[] };
      setContracts(Array.isArray(data.contracts) ? data.contracts : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Erreur de chargement.", "Loading error."));
    } finally {
      setLoading(false);
    }
  }, [companyId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleDownload = async (contractType: string) => {
    setDownloading(contractType);
    setError(null);
    try {
      const res = await apiFetch(
        `/api/v1/platform/companies/${companyId}/contracts/${contractType}/download`,
        { headers: getAuthHeaders() },
      );
      if (!res.ok) throw new Error(t("PDF signé indisponible pour ce contrat.", "Signed PDF unavailable for this contract."));
      const blob = await res.blob();
      const disp = res.headers.get("content-disposition") || "";
      const matched = disp.match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = matched?.[1] || `${contractType}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Téléchargement échoué.", "Download failed."));
    } finally {
      setDownloading(null);
    }
  };

  const byType = new Map<string, PlatformContractRow>();
  for (const row of contracts) byType.set(row.contract_type, row);
  const signedCount = OFFICIAL_CONTRACTS.filter(({ type }) => {
    const row = byType.get(type);
    return row && SIGNED_STATUSES.has(row.status);
  }).length;
  const pct = Math.round((signedCount / OFFICIAL_CONTRACTS.length) * 100);

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm dark:border-white/10 dark:bg-[#0B132B]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-700 dark:bg-white/[0.06] dark:text-cyan-300">
            <Building2 size={18} />
          </div>
          <div>
            <h3 className="text-base font-extrabold text-slate-900 dark:text-white">{companyName}</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {t("Dossier contractuel (4 contrats)", "Contractual dossier (4 agreements)")}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`rounded-full px-3 py-1 text-xs font-bold ${
              signedCount === 4
                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
            }`}
          >
            {signedCount}/4 {t("signés", "signed")}
          </span>
          <button
            type="button"
            onClick={() => void load()}
            className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50 dark:border-white/10 dark:text-slate-300 dark:hover:bg-white/5"
            aria-label={t("Actualiser", "Refresh")}
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {/* Progress bar matching Paul's mockup */}
      <div className="mt-4 h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
        <div
          className="h-full rounded-full bg-emerald-500 transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>

      {error && (
        <p role="alert" className="mt-3 rounded-xl border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200">
          {error}
        </p>
      )}

      <div className="mt-4 divide-y divide-slate-200/70 dark:divide-white/[0.07]">
        {OFFICIAL_CONTRACTS.map(({ type, labelFr, labelEn }) => {
          const row = byType.get(type);
          const isSigned = Boolean(row && SIGNED_STATUSES.has(row.status));
          const when = row?.signed_at
            ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(row.signed_at))
            : null;
          const methodLabel =
            row?.signature_method === "DRAWN"
              ? t("Signature manuscrite tracée", "Drawn handwritten signature")
              : row?.signature_method === "TYPED"
              ? t("Signature électronique alternative", "Alternative e-signature")
              : t("Signature électronique enregistrée", "Electronic signature recorded");

          return (
            <div key={type} className="flex flex-wrap items-center justify-between gap-3 py-3.5">
              <div className="flex min-w-0 items-start gap-3">
                <div
                  className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
                    isSigned
                      ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                      : "bg-amber-500/15 text-amber-600 dark:text-amber-300"
                  }`}
                >
                  {isSigned ? <FileCheck2 size={16} /> : <Clock size={16} />}
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-bold text-slate-900 dark:text-white">
                    {t(labelFr, labelEn)}
                    {row?.version && (
                      <span className="ms-2 text-[11px] font-medium text-slate-400">v{row.version}</span>
                    )}
                  </p>
                  {isSigned ? (
                    <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                      {methodLabel}
                      {row?.signatory_name ? ` · ${row.signatory_name}` : ""}
                      {row?.signatory_title ? ` (${row.signatory_title})` : ""}
                      {when ? ` · ${when}` : ""}
                    </p>
                  ) : (
                    <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                      {t("En attente du signataire", "Awaiting signatory")}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold ${
                    isSigned
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                  }`}
                >
                  {isSigned ? <CheckCircle2 size={12} /> : <Clock size={12} />}
                  {isSigned ? t("Signé", "Signed") : t("En attente", "Pending")}
                </span>
                {isSigned && row?.has_pdf && (
                  <button
                    type="button"
                    disabled={downloading === type}
                    onClick={() => void handleDownload(type)}
                    className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] font-bold text-sky-700 hover:bg-sky-500/20 disabled:opacity-50 dark:text-sky-300"
                  >
                    <Download size={12} />
                    {downloading === type ? "..." : "PDF"}
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <p className="mt-4 rounded-xl border border-slate-200/70 bg-slate-50 px-3 py-2 text-[11px] text-slate-600 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300">
        {t(
          "Preuve d'audit horodatée (validation OTP préalable, empreinte SHA-256 et horodatage UTC). Validation juridique recommandée avant certification commerciale définitive.",
          "Timestamped audit evidence (prior OTP verification, SHA-256 digest and UTC timestamp). Legal review recommended prior to final commercial certification.",
        )}
      </p>
    </div>
  );
}
