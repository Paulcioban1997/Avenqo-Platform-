"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileSpreadsheet,
  FileText,
  Globe2,
  History,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { getAuthHeaders } from "@/lib/api-headers";
import { getTaxIntelligenceCopy } from "@/lib/i18n/tax-intelligence-copy";
import type { LocaleCode } from "@/lib/i18n/types";

interface SubdivisionOption {
  code: string;
  name_en: string;
  name_fr: string;
  local_authority: string;
  subdivision_tax_system: string;
}

interface CountryJurisdiction {
  country_code: string;
  name_en: string;
  name_fr: string;
  currency_code: string;
  tax_authority: string;
  indirect_tax_label: string;
  accounting_standard: string;
  coverage_status: "full_rules_validated" | "catalog_registered_pending_rules";
  supports_fiscal_engine: boolean;
  subdivision_label_en: string;
  subdivision_label_fr: string;
  official_reference_url?: string;
  rules_disclaimer_fr: string;
  rules_disclaimer_en: string;
  subdivisions: SubdivisionOption[];
}

interface TaxFormItem {
  id: string | null;
  form_code: string;
  authority: string;
  form_category: string;
  form_scope?: string;
  title_fr: string;
  title_en: string;
  deadline: string;
  applicable: boolean;
  status: string;
  version: number;
  persisted?: boolean;
  rule_version: string;
  currency_code: string;
  official_reference_url?: string;
  summary: Record<string, unknown>;
  missing_fields: Array<{ field?: string; label_fr?: string; label_en?: string }>;
  anomalies: Array<{ severity?: string; message_fr?: string; message_en?: string }>;
  reconciliation: Record<string, unknown>;
  justifications: Array<Record<string, unknown>>;
  approved_at?: string | null;
}

interface TaxOverviewResponse {
  company_name: string;
  legal_name: string;
  legal_profile_verified: boolean;
  fiscal_year: number;
  jurisdiction: CountryJurisdiction & {
    subdivision_code: string | null;
    subdivision_name_en: string | null;
    subdivision_name_fr: string | null;
    local_authority: string;
    available_subdivisions: SubdivisionOption[];
  };
  inspected_sources: string[];
  kpis: {
    prepared_documents: number;
    to_validate: number;
    missing_information: number;
    applicable_documents: number;
  };
  federal_forms: TaxFormItem[];
  provincial_forms: TaxFormItem[];
  all_forms: TaxFormItem[];
  preparatory_notice_fr: string;
  preparatory_notice_en: string;
}

interface TaxAuditRow {
  id: string;
  event_type: string;
  rule_version: string;
  safe_metadata: Record<string, unknown>;
  created_at: string | null;
}

const STATUS_COLORS: Record<string, string> = {
  not_applicable: "bg-slate-100 dark:bg-white/[0.06] text-slate-600 dark:text-slate-300",
  incomplete: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30",
  draft_generated: "bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-500/30",
  ready_for_cpa: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30",
  approved: "bg-emerald-600/20 text-emerald-700 dark:text-emerald-200 border border-emerald-500/40",
  amended: "bg-purple-500/15 text-purple-700 dark:text-purple-300 border border-purple-500/30",
  cancelled: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30",
};

export function TaxIntelligencePanel({ locale }: { locale: LocaleCode | string }) {
  const isFr = (locale || "fr").toLowerCase().startsWith("fr");
  const copy = getTaxIntelligenceCopy(locale);

  const [jurisdictions, setJurisdictions] = useState<CountryJurisdiction[]>([]);
  const [countrySearch, setCountrySearch] = useState("");
  const [selectedCountry, setSelectedCountry] = useState<string>("");
  const [selectedSubdivision, setSelectedSubdivision] = useState<string>("");
  const [fiscalYear, setFiscalYear] = useState<number>(2026);
  const [overview, setOverview] = useState<TaxOverviewResponse | null>(null);
  const [auditEvents, setAuditEvents] = useState<TaxAuditRow[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [showNonApplicable, setShowNonApplicable] = useState(false);
  const [showAudit, setShowAudit] = useState(false);
  const [inspectedForm, setInspectedForm] = useState<TaxFormItem | null>(null);
  const overviewReqSeqRef = useRef(0);
  const overviewAbortRef = useRef<AbortController | null>(null);
  const openerBtnRef = useRef<HTMLButtonElement | null>(null);
  const closeDialogBtnRef = useRef<HTMLButtonElement | null>(null);
  const dialogPanelRef = useRef<HTMLDivElement | null>(null);

  const closeInspectDialog = useCallback(() => {
    setInspectedForm(null);
    const opener = openerBtnRef.current;
    if (opener) {
      setTimeout(() => opener.focus(), 0);
    }
  }, []);

  useEffect(() => {
    if (!inspectedForm) return;
    closeDialogBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeInspectDialog();
        return;
      }
      if (e.key === "Tab" && dialogPanelRef.current) {
        const focusables = dialogPanelRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [inspectedForm, closeInspectDialog]);

  const fetchJurisdictions = useCallback(async () => {
    try {
      const resp = await fetch("/api/v1/tax/jurisdictions?include_subdivisions=true", {
        headers: getAuthHeaders(),
      });
      if (resp.ok) {
        const data = await resp.json();
        setJurisdictions(Array.isArray(data.countries) ? data.countries : []);
      }
    } catch {
      /* handled gracefully via overview fallback */
    }
  }, []);

  const fetchOverview = useCallback(async (cCode?: string, sCode?: string, yr: number = 2026) => {
    const seq = ++overviewReqSeqRef.current;
    overviewAbortRef.current?.abort();
    const controller = new AbortController();
    overviewAbortRef.current = controller;
    setLoading(true);
    try {
      const params = new URLSearchParams({ fiscal_year: String(yr) });
      if (cCode) params.set("country_code", cCode);
      if (sCode) params.set("subdivision_code", sCode);
      const resp = await fetch(`/api/v1/tax/overview?${params.toString()}`, {
        headers: getAuthHeaders(),
        signal: controller.signal,
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const data: TaxOverviewResponse = await resp.json();
      if (seq !== overviewReqSeqRef.current) return;
      setOverview(data);
      if (!cCode && data.jurisdiction?.country_code) {
        setSelectedCountry(data.jurisdiction.country_code);
      }
      if (!sCode && data.jurisdiction?.subdivision_code) {
        setSelectedSubdivision(data.jurisdiction.subdivision_code);
      }
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError" || seq !== overviewReqSeqRef.current) {
        return;
      }
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Tax overview error",
      });
    } finally {
      if (seq === overviewReqSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  const fetchAudit = useCallback(async () => {
    try {
      const resp = await fetch("/api/v1/tax/audit?limit=50", { headers: getAuthHeaders() });
      if (resp.ok) {
        const data = await resp.json();
        setAuditEvents(Array.isArray(data.events) ? data.events : []);
      }
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    void fetchJurisdictions();
    void fetchOverview();
    void fetchAudit();
  }, [fetchJurisdictions, fetchOverview, fetchAudit]);

  const filteredCountries = useMemo(() => {
    const q = countrySearch.trim().toLowerCase();
    if (!q) return jurisdictions;
    return jurisdictions.filter((c) =>
      `${c.country_code} ${c.name_en} ${c.name_fr} ${c.tax_authority}`.toLowerCase().includes(q),
    );
  }, [jurisdictions, countrySearch]);

  const activeCountryObj = useMemo(() => {
    return (
      jurisdictions.find((c) => c.country_code === selectedCountry) ||
      overview?.jurisdiction ||
      null
    );
  }, [jurisdictions, selectedCountry, overview]);

  const activeSubdivisions = useMemo(() => {
    if (activeCountryObj?.subdivisions?.length) return activeCountryObj.subdivisions;
    if (overview?.jurisdiction?.available_subdivisions?.length) {
      return overview.jurisdiction.available_subdivisions;
    }
    return [];
  }, [activeCountryObj, overview]);

  const triggerDownload = async (url: string, fallbackName: string, key: string) => {
    setBusyAction(key);
    setFeedback(null);
    try {
      const resp = await fetch(url, { headers: getAuthHeaders() });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      const disp = resp.headers.get("content-disposition") || "";
      const match = disp.match(/filename="?([^"]+)"?/i);
      const filename = match?.[1] || fallbackName;
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
      void fetchAudit();
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "Export failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleGenerate = async (formCodes?: string[]) => {
    setBusyAction("generate");
    setFeedback(null);
    try {
      const resp = await fetch("/api/v1/tax/preparations/generate", {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          fiscal_year: fiscalYear,
          country_code: selectedCountry || overview?.jurisdiction.country_code || "CA",
          subdivision_code: selectedSubdivision || overview?.jurisdiction.subdivision_code || null,
          form_codes: formCodes || null,
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const res = await resp.json();
      setFeedback({
        tone: "ok",
        text: isFr
          ? `${res.generated_count} dossier(s) préparé(s) (${res.skipped_non_applicable} non applicable(s)).`
          : `${res.generated_count} draft(s) prepared (${res.skipped_non_applicable} not applicable).`,
      });
      await fetchOverview(selectedCountry || undefined, selectedSubdivision || undefined, fiscalYear);
      await fetchAudit();
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "Generation failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleReview = async (prepId: string, action: "approve" | "amend" | "cancel") => {
    setBusyAction(`review-${action}`);
    setFeedback(null);
    try {
      const resp = await fetch(`/api/v1/tax/preparations/${prepId}/review`, {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const updated = await resp.json();
      setInspectedForm((prev) =>
        prev
          ? {
              ...prev,
              id: updated.id,
              status: updated.status,
              version: updated.version,
              approved_at: updated.approved_at,
            }
          : null,
      );
      await fetchOverview(selectedCountry || undefined, selectedSubdivision || undefined, fiscalYear);
      await fetchAudit();
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "Action failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const statusLabel = (s: string) => {
    switch (s) {
      case "not_applicable":
        return copy.statusNotApplicable;
      case "incomplete":
        return copy.statusIncomplete;
      case "draft_generated":
        return copy.statusDraftGenerated;
      case "ready_for_cpa":
        return copy.statusReadyForCpa;
      case "approved":
        return copy.statusApproved;
      case "amended":
        return copy.statusAmended;
      case "cancelled":
        return copy.statusCancelled;
      default:
        return s;
    }
  };

  const applicableFederal = (overview?.federal_forms || []).filter((f) => f.applicable);
  const applicableProvincial = (overview?.provincial_forms || []).filter((f) => f.applicable);
  const nonApplicable = (overview?.all_forms || []).filter((f) => !f.applicable);

  const handleInspectForm = async (form: TaxFormItem, openerEl: HTMLButtonElement | null) => {
    openerBtnRef.current = openerEl;
    if (!form.id) {
      setInspectedForm(form);
      return;
    }
    try {
      const resp = await fetch(`/api/v1/tax/preparations/${form.id}`, {
        headers: getAuthHeaders(),
      });
      if (resp.ok) {
        const saved = await resp.json();
        setInspectedForm({ ...form, ...saved });
        return;
      }
    } catch {
      /* fall back to card item */
    }
    setInspectedForm(form);
  };

  const renderFormCard = (f: TaxFormItem) => (
    <div
      key={f.form_code}
      className="p-4 rounded-2xl bg-slate-50/70 dark:bg-[#111D3D]/80 border border-slate-200/80 dark:border-white/[0.08] flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm font-extrabold text-slate-900 dark:text-white">
              {isFr ? f.title_fr : f.title_en}
            </span>
            <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${STATUS_COLORS[f.status] || STATUS_COLORS.draft_generated}`}>
              {statusLabel(f.status)}
            </span>
            {f.version > 0 && (
              <span className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-white/10 text-[10px] font-mono">
                v{f.version}
              </span>
            )}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
            {f.authority} • {f.rule_version} • {f.deadline}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={(e) => void handleInspectForm(f, e.currentTarget)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white dark:bg-[#0B132B] border border-slate-200 dark:border-white/10 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-white/10 cursor-pointer"
          >
            <Eye size={13} />
            <span>{copy.previewBtn}</span>
          </button>

          {f.id ? (
            <>
              {(["pdf", "summary_pdf", "xlsx", "csv", "json", "xml"] as const).map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  disabled={busyAction === `${f.id}-${fmt}`}
                  onClick={() =>
                    void triggerDownload(
                      `/api/v1/tax/preparations/${f.id}/export?format=${fmt}&locale=${encodeURIComponent(String(locale || "fr"))}`,
                      `tax-${f.form_code}.${fmt === "summary_pdf" ? "pdf" : fmt}`,
                      `${f.id}-${fmt}`,
                    )
                  }
                  className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-[#0076FF]/10 hover:bg-[#0076FF]/20 text-[#0076FF] dark:text-[#00D4FF] text-[11px] font-bold cursor-pointer"
                >
                  {fmt === "xlsx" ? <FileSpreadsheet size={12} /> : <Download size={12} />}
                  <span>{fmt === "summary_pdf" ? "Sommaire" : fmt.toUpperCase()}</span>
                </button>
              ))}
            </>
          ) : (
            <button
              type="button"
              onClick={() => void handleGenerate([f.form_code])}
              disabled={busyAction === "generate"}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#0076FF] text-white text-xs font-bold hover:bg-[#0062D6] cursor-pointer"
            >
              <Sparkles size={12} />
              <span>{copy.generateBtn}</span>
            </button>
          )}
        </div>
      </div>

      {(f.missing_fields.length > 0 || f.anomalies.length > 0) && (
        <div className="flex flex-wrap gap-2 text-[11px]">
          {f.missing_fields.length > 0 && (
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 text-amber-700 dark:text-amber-300 font-semibold">
              <AlertTriangle size={12} />
              {f.missing_fields.length} {copy.kpiMissing.toLowerCase()}
            </span>
          )}
          {f.anomalies.length > 0 && (
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-rose-500/15 text-rose-700 dark:text-rose-300 font-semibold">
              <AlertTriangle size={12} />
              {f.anomalies.length} {copy.anomaliesTitle.toLowerCase()}
            </span>
          )}
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-5">
      {/* Header + Jurisdiction Selectors */}
      <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-lg font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {copy.centerTitle}
              </h2>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/15 text-amber-700 dark:text-amber-300">
                {copy.preparatoryBadge}
              </span>
              {overview?.jurisdiction && (
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                    overview.jurisdiction.supports_fiscal_engine
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : "bg-slate-200 dark:bg-white/10 text-slate-700 dark:text-slate-300"
                  }`}
                >
                  {overview.jurisdiction.supports_fiscal_engine
                    ? copy.verifiedRulesBadge
                    : copy.pendingRulesBadge}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1">
              {copy.centerSubtitle}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busyAction === "generate"}
              onClick={() => void handleGenerate()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#0076FF] hover:bg-[#0062D6] text-white text-xs font-bold shadow-xs cursor-pointer disabled:opacity-60"
            >
              <RefreshCw size={13} className={busyAction === "generate" ? "animate-spin" : ""} />
              <span>{busyAction === "generate" ? copy.generatingBtn : copy.generateBtn}</span>
            </button>

            <button
              type="button"
              disabled={busyAction === "pack-zip" || !overview?.jurisdiction?.supports_fiscal_engine}
              onClick={() =>
                void triggerDownload(
                  `/api/v1/tax/export/pack?fiscal_year=${fiscalYear}&country_code=${encodeURIComponent(
                    selectedCountry || overview?.jurisdiction.country_code || "CA",
                  )}&subdivision_code=${encodeURIComponent(
                    selectedSubdivision || overview?.jurisdiction.subdivision_code || "",
                  )}&locale=${encodeURIComponent(String(locale || "fr"))}`,
                  `avenqo-pack-fiscal-${fiscalYear}.zip`,
                  "pack-zip",
                )
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
            >
              <Archive size={13} />
              <span>{copy.downloadPackZipBtn}</span>
            </button>

            <button
              type="button"
              onClick={() => setShowAudit((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-white/[0.06] cursor-pointer"
            >
              <History size={13} />
              <span>{copy.auditHistoryTitle} ({auditEvents.length})</span>
            </button>
          </div>
        </div>

        {/* Country (49+), ISO 3166-2 Subdivision, Fiscal Year Controls */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 pt-2 border-t border-slate-100 dark:border-white/[0.06] text-xs">
          <div>
            <label className="block font-semibold text-slate-500 mb-1">
              <Globe2 size={12} className="inline mr-1" />
              {copy.countryLabel} ({jurisdictions.length || 49})
            </label>
            <input
              type="search"
              value={countrySearch}
              onChange={(e) => setCountrySearch(e.target.value)}
              placeholder={copy.countrySearchPlaceholder}
              aria-label={copy.countrySearchPlaceholder}
              className="w-full px-2.5 py-1.5 mb-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-xs"
            />
            <select
              aria-label={copy.countryLabel}
              value={selectedCountry || overview?.jurisdiction.country_code || "CA"}
              onChange={(e) => {
                const nextC = e.target.value;
                const matched = jurisdictions.find((c) => c.country_code === nextC);
                const firstSub = matched?.subdivisions?.[0]?.code || "";
                setSelectedCountry(nextC);
                setSelectedSubdivision(firstSub);
                void fetchOverview(nextC, firstSub || undefined, fiscalYear);
              }}
              className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-[#111D3D] text-xs font-semibold"
            >
              {filteredCountries.map((c) => (
                <option key={c.country_code} value={c.country_code}>
                  {c.country_code} — {isFr ? c.name_fr : c.name_en} ({c.currency_code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-semibold text-slate-500 mb-1">
              {copy.subdivisionLabel}
            </label>
            <select
              aria-label={copy.subdivisionLabel}
              value={selectedSubdivision || overview?.jurisdiction.subdivision_code || ""}
              onChange={(e) => {
                const nextS = e.target.value;
                setSelectedSubdivision(nextS);
                void fetchOverview(selectedCountry || undefined, nextS, fiscalYear);
              }}
              className="w-full px-2.5 py-1.5 mt-7 rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-[#111D3D] text-xs font-semibold"
            >
              {activeSubdivisions.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.code} — {isFr ? s.name_fr : s.name_en}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-semibold text-slate-500 mb-1">
              {copy.fiscalYearLabel}
            </label>
            <select
              aria-label={copy.fiscalYearLabel}
              value={fiscalYear}
              onChange={(e) => {
                const yr = Number(e.target.value);
                setFiscalYear(yr);
                void fetchOverview(selectedCountry || undefined, selectedSubdivision || undefined, yr);
              }}
              className="w-full px-2.5 py-1.5 mt-7 rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-[#111D3D] text-xs font-semibold"
            >
              <option value={2026}>2026</option>
              <option value={2025}>2025</option>
              <option value={2024}>2024</option>
            </select>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] flex flex-col justify-center">
            <div className="flex items-center justify-between gap-2 text-[10px] font-bold uppercase text-slate-400">
              <span>{overview?.jurisdiction.tax_authority || "CRA & Revenu Québec"}</span>
              {overview?.jurisdiction.official_reference_url && (
                <a
                  href={overview.jurisdiction.official_reference_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-0.5 text-[#0076FF] hover:underline normal-case font-semibold"
                >
                  <span>{isFr ? "Source officielle" : "Official portal"}</span>
                  <ExternalLink size={10} />
                </a>
              )}
            </div>
            <div className="font-bold text-slate-800 dark:text-white mt-0.5">
              {overview?.jurisdiction.indirect_tax_label || "GST / HST / QST"}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">
              {overview?.jurisdiction.accounting_standard || "ASPE / IFRS"} •{" "}
              {overview?.jurisdiction.currency_code || "CAD"}
            </div>
          </div>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-xl text-xs font-semibold border ${
            feedback.tone === "ok"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
              : "bg-rose-500/10 border-rose-500/30 text-rose-700 dark:text-rose-300"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* 4 KPI Summary Tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
          <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{copy.kpiPrepared}</div>
          <div className="text-2xl font-extrabold text-emerald-500 mt-1">
            {overview?.kpis.prepared_documents ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
          <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{copy.kpiToValidate}</div>
          <div className="text-2xl font-extrabold text-amber-500 mt-1">
            {overview?.kpis.to_validate ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
          <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{copy.kpiMissing}</div>
          <div className="text-2xl font-extrabold text-orange-500 mt-1">
            {overview?.kpis.missing_information ?? 0}
          </div>
        </div>
        <div className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
          <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{copy.kpiApplicable}</div>
          <div className="text-2xl font-extrabold text-[#0076FF] dark:text-[#00D4FF] mt-1">
            {overview?.kpis.applicable_documents ?? 0}
          </div>
        </div>
      </div>

      {/* Jurisdiction Coverage / Preparatory Notice */}
      {overview && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
          <ShieldCheck size={16} className="shrink-0 mt-0.5 text-amber-500" />
          <div className="space-y-1">
            <div className="font-bold">
              {isFr ? overview.jurisdiction.rules_disclaimer_fr : overview.jurisdiction.rules_disclaimer_en}
            </div>
            <div>{isFr ? overview.preparatory_notice_fr : overview.preparatory_notice_en}</div>
          </div>
        </div>
      )}

      {loading ? (
        <div className="p-8 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] text-center text-xs text-slate-500">
          {copy.noDataYet}
        </div>
      ) : (
        <>
          {applicableFederal.length > 0 && (
            <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-3">
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
                <FileText size={15} className="text-[#0076FF]" />
                <span>
                  {overview?.jurisdiction.country_code && overview.jurisdiction.country_code !== "CA"
                    ? `${isFr ? "Déclarations nationales" : "National tax filings"} — ${overview.jurisdiction.tax_authority}`
                    : copy.federalSection}
                </span>
              </h3>
              <div className="space-y-2.5">{applicableFederal.map(renderFormCard)}</div>
            </div>
          )}

          {applicableProvincial.length > 0 && (
            <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-3">
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
                <FileText size={15} className="text-[#00D4FF]" />
                <span>
                  {overview?.jurisdiction.country_code && overview.jurisdiction.country_code !== "CA"
                    ? `${overview.jurisdiction.local_authority || overview.jurisdiction.subdivision_label_en}`
                    : copy.provincialSection}
                </span>
              </h3>
              <div className="space-y-2.5">{applicableProvincial.map(renderFormCard)}</div>
            </div>
          )}

          {nonApplicable.length > 0 && (
            <div className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-2">
              <button
                type="button"
                onClick={() => setShowNonApplicable((v) => !v)}
                className="w-full flex items-center justify-between text-xs font-bold text-slate-600 dark:text-slate-300 cursor-pointer"
              >
                <span>
                  {copy.nonApplicableSection} ({nonApplicable.length})
                </span>
                <span>{showNonApplicable ? "−" : "+"}</span>
              </button>
              {showNonApplicable && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-2">
                  {nonApplicable.map((na) => (
                    <div
                      key={na.form_code}
                      className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]/60 text-[11px] flex flex-col gap-0.5"
                    >
                      <div className="font-bold text-slate-800 dark:text-white">
                        {isFr ? na.title_fr : na.title_en}
                      </div>
                      <div className="text-slate-500">
                        {String((na.summary as Record<string, unknown>)[isFr ? "reason_fr" : "reason_en"] || copy.statusNotApplicable)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}

      {showAudit && (
        <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-2">
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
            {copy.auditHistoryTitle}
          </h3>
          {auditEvents.length === 0 ? (
            <div className="text-xs text-slate-500">—</div>
          ) : (
            <div className="space-y-1.5 max-h-60 overflow-y-auto text-xs">
              {auditEvents.map((ev) => (
                <div
                  key={ev.id}
                  className="p-2.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] flex flex-wrap items-center justify-between gap-2"
                >
                  <span className="font-bold uppercase text-[#0076FF]">{ev.event_type}</span>
                  <span className="font-mono text-[11px] text-slate-500">
                    {JSON.stringify(ev.safe_metadata)}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {ev.created_at ? ev.created_at.slice(0, 19).replace("T", " ") : ""}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Detail & Review Modal */}
      {inspectedForm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={isFr ? inspectedForm.title_fr : inspectedForm.title_en}
          onClick={closeInspectDialog}
          className="fixed inset-0 z-50 bg-slate-950/70 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            ref={dialogPanelRef}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200 dark:border-white/10 p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-2 border-b border-slate-200 dark:border-white/10 pb-3">
              <div>
                <span className="text-[10px] font-bold uppercase text-amber-600 dark:text-amber-300">
                  {copy.preparatoryBadge}
                </span>
                <h3 className="text-base font-extrabold text-slate-900 dark:text-white">
                  {isFr ? inspectedForm.title_fr : inspectedForm.title_en} ({fiscalYear})
                </h3>
              </div>
              <button
                ref={closeDialogBtnRef}
                type="button"
                aria-label={copy.closeBtn}
                onClick={closeInspectDialog}
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-white/10 cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            {inspectedForm.missing_fields.length > 0 && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs space-y-1">
                <div className="font-bold text-amber-700 dark:text-amber-300">
                  {copy.missingFieldsTitle}
                </div>
                {inspectedForm.missing_fields.map((m, idx) => (
                  <div key={idx}>• {isFr ? m.label_fr : m.label_en}</div>
                ))}
              </div>
            )}

            {inspectedForm.anomalies.length > 0 && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs space-y-1">
                <div className="font-bold text-rose-700 dark:text-rose-300">
                  {copy.anomaliesTitle}
                </div>
                {inspectedForm.anomalies.map((a, idx) => (
                  <div key={idx}>• {isFr ? a.message_fr : a.message_en}</div>
                ))}
              </div>
            )}

            <div className="space-y-1.5 text-xs">
              <div className="font-bold text-slate-700 dark:text-slate-200">
                {copy.justificationsTitle}
              </div>
              <pre className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] overflow-x-auto text-[11px] font-mono">
                {JSON.stringify(
                  {
                    summary: inspectedForm.summary,
                    reconciliation: inspectedForm.reconciliation,
                    justifications: inspectedForm.justifications,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>

            {inspectedForm.id && (
              <div className="flex flex-wrap items-center justify-end gap-2 pt-2 border-t border-slate-200 dark:border-white/10">
                <button
                  type="button"
                  disabled={busyAction === "review-approve"}
                  onClick={() => void handleReview(inspectedForm.id!, "approve")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer"
                >
                  <CheckCircle2 size={13} />
                  <span>{copy.approveBtn}</span>
                </button>
                <button
                  type="button"
                  disabled={busyAction === "review-amend"}
                  onClick={() => void handleReview(inspectedForm.id!, "amend")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold cursor-pointer"
                >
                  <RefreshCw size={13} />
                  <span>{copy.amendBtn}</span>
                </button>
                <button
                  type="button"
                  disabled={busyAction === "review-cancel"}
                  onClick={() => void handleReview(inspectedForm.id!, "cancel")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold cursor-pointer"
                >
                  <XCircle size={13} />
                  <span>{copy.cancelBtn}</span>
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
