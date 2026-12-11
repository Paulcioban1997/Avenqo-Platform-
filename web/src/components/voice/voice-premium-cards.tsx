"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Brain,
  CheckCircle2,
  GitBranch,
  Globe,
  PhoneForwarded,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  Zap,
  AlertTriangle,
  Power,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export interface VoicePremiumFeatureItem {
  id: number;
  key: string;
  icon: string;
  title: string;
  title_fr?: string;
  description_fr: string;
  description_en: string;
  is_enabled: boolean;
  can_enable?: boolean;
  missing_dependencies?: string[];
  operational_status: string;
  operational_status_label_fr: string;
  operational_status_label_en: string;
  operational_details: string;
  health?: {
    status: string;
    summary_fr?: string;
    summary_en?: string;
  };
  config?: Record<string, unknown>;
}

interface VoiceRoiSummary {
  total_calls: number;
  succeeded_calls: number;
  failed_calls: number;
  total_duration_seconds: number;
  avg_duration_seconds: number;
  measured_cost_usd: number;
  voice_credits_charged: number;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  appointments_attributed: number;
  resolution_rate_pct: number | null;
  transfers_count: number;
  attributable_conversions: number;
  estimated_time_saved_minutes: number;
  estimated_time_saved_is_estimate: boolean;
}

function renderFeatureIcon(iconKey: string) {
  switch (iconKey) {
    case "zap":
      return <Zap className="w-4 h-4" />;
    case "git-branch":
      return <GitBranch className="w-4 h-4" />;
    case "brain":
      return <Brain className="w-4 h-4" />;
    case "trending-up":
      return <TrendingUp className="w-4 h-4" />;
    case "users":
      return <Users className="w-4 h-4" />;
    case "refresh-cw":
      return <RefreshCw className="w-4 h-4" />;
    case "globe":
      return <Globe className="w-4 h-4" />;
    case "phone-forwarded":
      return <PhoneForwarded className="w-4 h-4" />;
    case "shield-check":
      return <ShieldCheck className="w-4 h-4" />;
    case "bar-chart-3":
    default:
      return <BarChart3 className="w-4 h-4" />;
  }
}

export function VoicePremiumCards({
  tenantId,
  canManage,
  isFr,
}: {
  tenantId?: string;
  canManage: boolean;
  isFr: boolean;
}) {
  const { locale } = useLocale();
  const label = (french: string, english: string) => globalV3Text(locale, french, english);
  const [features, setFeatures] = useState<VoicePremiumFeatureItem[]>([]);
  const [roi, setRoi] = useState<VoiceRoiSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadFeatures = useCallback(async () => {
    if (!tenantId) {
      setLoading(false);
      return;
    }
    try {
      const resp = await apiFetch("/api/v1/voice/premium-features", { cache: "no-store" });
      if (resp && resp.ok) {
        const data = await resp.json();
        if (Array.isArray(data?.features)) {
          setFeatures(data.features);
        }
        setRoi(data?.roi_summary ?? null);
      }
    } catch {
      /* Graceful no-op in mocked environments that do not stub /premium-features */
    } finally {
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    void loadFeatures();
  }, [loadFeatures]);

  const handleToggleSingle = async (item: VoicePremiumFeatureItem, nextEnabled: boolean) => {
    if (!canManage || busyKey) return;
    setBusyKey(item.key);
    setErrorMsg(null);
    try {
      const resp = await apiFetch("/api/v1/voice/premium-features", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          feature_key: item.key,
          enabled: nextEnabled,
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      if (Array.isArray(data?.features)) setFeatures(data.features);
      setRoi(data?.roi_summary ?? null);
    } catch (e) {
      setErrorMsg(
        e instanceof Error
          ? e.message
          : isFr
            ? "Impossible d'enregistrer l'interrupteur sur le serveur."
            : "Unable to persist feature toggle on the server."
      );
    } finally {
      setBusyKey(null);
    }
  };

  const handleBulkAction = async (action: "enable_all" | "disable_all") => {
    if (!canManage || busyKey) return;
    setBusyKey(action);
    setErrorMsg(null);
    try {
      const resp = await apiFetch("/api/v1/voice/premium-features", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      if (Array.isArray(data?.features)) setFeatures(data.features);
      setRoi(data?.roi_summary ?? null);
    } catch (e) {
      setErrorMsg(
        e instanceof Error
          ? e.message
          : isFr
            ? "Action globale refusée par le serveur."
            : "Bulk update rejected by the server."
      );
    } finally {
      setBusyKey(null);
    }
  };

  if (loading && features.length === 0) {
    return null;
  }

  if (features.length === 0) {
    return null;
  }

  return (
    <section className="space-y-4 pt-2" data-testid="voice-premium-cards-section">
      {/* Header + Bulk Enable All / Disable All */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF]">
            <Sparkles className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-extrabold text-sm sm:text-base text-slate-900 dark:text-white">
              {label("Capacités Voice Premium", "Voice Premium Capabilities")}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {isFr
                ? "Interrupteurs persistés côté serveur : une capacité désactivée n'est jamais exécutée par l'agent téléphonique."
                : "Server-persisted switches: any disabled capability is strictly gated off in the live Voice runtime."}
            </p>
          </div>
        </div>

        {canManage && (
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={busyKey !== null}
              onClick={() => void handleBulkAction("enable_all")}
              className="px-3 py-1.5 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-bold inline-flex items-center gap-1.5 shadow-2xs transition cursor-pointer"
            >
              <Power className="w-3.5 h-3.5" />
              <span>{label("Tout activer", "Enable all")}</span>
            </button>
            <button
              type="button"
              disabled={busyKey !== null}
              onClick={() => void handleBulkAction("disable_all")}
              className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 text-slate-700 dark:text-slate-300 text-xs font-semibold transition cursor-pointer"
            >
              <span>{label("Tout désactiver", "Disable all")}</span>
            </button>
          </div>
        )}
      </div>

      {errorMsg && (
        <div role="alert" className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* 10 Interactive Modern Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 auto-rows-fr">
        {features.map((feat) => {
          const isReady = feat.operational_status === "ready";
          const isOff = feat.operational_status === "disabled" || !feat.is_enabled;
          const needsConfig =
            feat.operational_status === "configuration_required" ||
            feat.operational_status === "dependency_required";

          const badgeClasses = isReady
            ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800/60"
            : isOff
              ? "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400 border-slate-200 dark:border-slate-700"
              : needsConfig
                ? "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-400 border-amber-200 dark:border-amber-800/60"
                : "bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-400 border-rose-200 dark:border-rose-800/60";

          return (
            <div
              key={feat.key}
              className={`p-4 sm:p-5 rounded-2xl border bg-white dark:bg-[#0B132B] shadow-xs flex flex-col justify-between gap-3 transition-all ${
                feat.is_enabled
                  ? "border-slate-200/90 dark:border-white/[0.10]"
                  : "border-slate-200/60 dark:border-white/[0.05] opacity-85"
              }`}
            >
              <div className="space-y-2">
                {/* Top Row: Icon + Title + ON/OFF Switch */}
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div
                      className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
                        feat.is_enabled
                          ? "bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF]"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-400"
                      }`}
                    >
                      {renderFeatureIcon(feat.icon)}
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-extrabold text-slate-900 dark:text-white leading-snug">
                        {label(feat.title_fr || feat.title, feat.title)}
                      </div>
                      <div className="text-[10px] font-mono text-slate-400">{feat.key}</div>
                    </div>
                  </div>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={feat.is_enabled}
                    aria-label={label(feat.title_fr || feat.title, feat.title)}
                    disabled={!canManage || feat.can_enable === false || busyKey !== null}
                    onClick={() => void handleToggleSingle(feat, !feat.is_enabled)}
                    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                      feat.is_enabled ? "bg-[#0076FF]" : "bg-slate-300 dark:bg-slate-700"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                        feat.is_enabled ? "translate-x-6" : "translate-x-1"
                      }`}
                    />
                  </button>
                </div>

                {/* Description */}
                <p className="text-xs text-slate-600 dark:text-[#94A3B8] leading-relaxed">
                  {isFr ? feat.description_fr : feat.description_en}
                </p>
              </div>

              {/* Footer: Operational Status Badge + Technical Health */}
              <div className="pt-2.5 border-t border-slate-100 dark:border-white/[0.06] flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${badgeClasses}`}>
                  {isFr ? feat.operational_status_label_fr : feat.operational_status_label_en}
                </span>

                <span className="inline-flex items-center gap-1 text-slate-500 dark:text-[#94A3B8] truncate max-w-full">
                  {isReady ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                  ) : (
                    <Activity className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  )}
                  <span className="truncate">
                    {isFr
                      ? feat.health?.summary_fr || feat.operational_details
                      : feat.health?.summary_en || feat.operational_details}
                  </span>
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Real Voice ROI Analytics Strip when Voice ROI Analytics is ON */}
      {roi && (
        <div className="p-4 sm:p-5 rounded-2xl border border-slate-200/80 dark:border-white/[0.08] bg-white dark:bg-[#0B132B] shadow-xs space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-[#0076FF]" />
              <h4 className="text-xs sm:text-sm font-extrabold text-slate-900 dark:text-white">
                {isFr ? "Voice ROI Analytics — Mesures réelles vérifiées" : "Voice ROI Analytics — Verified Real Metrics"}
              </h4>
            </div>
            <span className="text-[10px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {isFr
                ? "Aucun ROI ni revenu fictif — métriques issues des appels réels."
                : "Zero synthetic ROI or revenue — computed strictly from real call records."}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
              <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Appels (Réussis / Échoués)" : "Calls (OK / Failed)"}</div>
              <div className="text-base font-extrabold text-slate-900 dark:text-white mt-0.5 tabular-nums">
                {roi.total_calls}{" "}
                <span className="text-[11px] font-semibold text-emerald-600">({roi.succeeded_calls}</span>
                <span className="text-[11px] text-slate-400"> / </span>
                <span className="text-[11px] font-semibold text-rose-600">{roi.failed_calls})</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
              <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Durée moy. / totale" : "Avg / Total Duration"}</div>
              <div className="text-base font-extrabold text-slate-900 dark:text-white mt-0.5 tabular-nums">
                {roi.avg_duration_seconds}s{" "}
                <span className="text-[11px] font-normal text-slate-500">
                  ({Math.round(roi.total_duration_seconds / 60)} min)
                </span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
              <div className="text-[10px] font-semibold text-slate-500">{isFr ? "RDV attribués Voice" : "Attributed Bookings"}</div>
              <div className="text-base font-extrabold text-emerald-600 dark:text-emerald-400 mt-0.5 tabular-nums">
                {roi.appointments_attributed}
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
              <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Taux résolution / Transferts" : "Resolution / Transfers"}</div>
              <div className="text-base font-extrabold text-slate-900 dark:text-white mt-0.5 tabular-nums">
                {roi.resolution_rate_pct !== null ? `${roi.resolution_rate_pct}%` : "0%"}{" "}
                <span className="text-[11px] font-normal text-slate-500">· {roi.transfers_count} tr.</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
              <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Coût / Crédits Voice" : "Cost / Voice Credits"}</div>
              <div className="text-base font-extrabold text-slate-900 dark:text-white mt-0.5 tabular-nums">
                ${roi.measured_cost_usd.toFixed(2)}{" "}
                <span className="text-[11px] font-normal text-slate-500">({roi.voice_credits_charged} cr.)</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-amber-50/60 dark:bg-amber-950/20 border border-amber-200/60 dark:border-amber-800/30">
              <div className="text-[10px] font-bold text-amber-800 dark:text-amber-300">
                {isFr ? "Temps économisé (Estimé)" : "Time Saved (Est.)"}
              </div>
              <div className="text-base font-extrabold text-amber-900 dark:text-amber-200 mt-0.5 tabular-nums">
                {roi.estimated_time_saved_minutes} min
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
