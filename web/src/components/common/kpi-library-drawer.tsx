"use client";

import React, { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  HelpCircle,
  Info,
  SlidersHorizontal,
  Sparkles,
  TrendingDown,
  TrendingUp,
  X,
  CheckCircle2,
  EyeOff,
  Building2,
} from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import { getAuthHeaders } from "@/lib/api-headers";

export interface DynamicKpiItem {
  key: string;
  category: string;
  epistemological_tier: string;
  label_fr: string;
  label_en: string;
  unit: "currency" | "percent" | "count" | "days" | "ratio" | "score" | string;
  calculable: boolean;
  visible: boolean;
  enabled_by_user: boolean;
  value: number | null;
  previous_value?: number | null;
  change_percent?: number | null;
  currency?: string | null;
  currency_confirmed?: boolean;
  currency_provenance?: string;
  formula_fr?: string;
  formula_en?: string;
  provenance_fr?: string;
  provenance_en?: string;
  unavailable_reason_fr?: string | null;
  unavailable_reason_en?: string | null;
  enterprise_tiers?: string[];
  order?: number;
  is_estimate?: boolean;
  badge_fr?: string | null;
  badge_en?: string | null;
  sub_value_fr?: string | null;
  sub_value_en?: string | null;
  priority_rank?: number;
  action_target?: {
    tab?: string;
    filter?: string;
    section?: string;
    label_fr?: string;
    label_en?: string;
  } | null;
  provenance_details?: Record<string, unknown> | null;
}

export interface KpiPresetOption {
  key: string;
  label_fr: string;
  label_en: string;
  description_fr: string;
  description_en: string;
}

function resolveIntlLocale(locale: string): string {
  if (!locale) return "fr-CA";
  if (locale === "fr") return "fr-CA";
  if (locale === "en") return "en-CA";
  return locale;
}

export function formatDynamicKpiScalar(
  item: DynamicKpiItem,
  locale: string,
  isFr: boolean
): React.ReactNode {
  if (item.value === null || item.value === undefined || !Number.isFinite(Number(item.value))) {
    return null;
  }
  const intlLoc = resolveIntlLocale(locale);
  const num = Number(item.value);

  if (item.unit === "currency") {
    return (
      <DisplayAmount
        amount={num}
        currency={item.currency || "CAD"}
        locale={intlLoc}
      />
    );
  }
  if (item.unit === "percent") {
    const formatted = new Intl.NumberFormat(intlLoc, {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    }).format(num);
    return `${formatted} %`;
  }
  if (item.unit === "days") {
    const formatted = new Intl.NumberFormat(intlLoc, {
      maximumFractionDigits: 1,
    }).format(num);
    return `${formatted} ${isFr ? "j" : "d"}`;
  }
  if (item.unit === "ratio") {
    const formatted = new Intl.NumberFormat(intlLoc, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
    return `${formatted}×`;
  }
  if (item.unit === "km") {
    const formatted = new Intl.NumberFormat(intlLoc, {
      maximumFractionDigits: 1,
    }).format(num);
    return `${formatted} km`;
  }
  if (item.unit === "score") {
    const formatted = new Intl.NumberFormat(intlLoc, {
      maximumFractionDigits: 1,
    }).format(num);
    return `${formatted} / 100`;
  }
  return new Intl.NumberFormat(intlLoc, {
    maximumFractionDigits: Number.isInteger(num) ? 0 : 2,
  }).format(num);
}

export function DynamicKpiTile({
  item,
  locale,
  periodLabel,
  icon,
  onClick,
  actionLabel,
}: {
  item: DynamicKpiItem;
  locale: string;
  periodLabel?: string;
  icon?: React.ReactNode;
  onClick?: () => void;
  actionLabel?: string;
}) {
  const isFr = locale.toLowerCase().startsWith("fr");
  const [tooltipOpen, setTooltipOpen] = useState(false);

  // Strict Dynamic KPI Visibility Engine safeguard: never render non-calculable or null cards
  if (!item.calculable || !item.visible || item.value === null || item.value === undefined) {
    return null;
  }

  const label = isFr ? item.label_fr : item.label_en;
  const formula = isFr ? item.formula_fr : item.formula_en;
  const provenance = isFr ? item.provenance_fr : item.provenance_en;
  const badge = isFr ? item.badge_fr : item.badge_en;
  const subValue = isFr ? item.sub_value_fr : item.sub_value_en;
  const ctaText =
    actionLabel ||
    (isFr ? item.action_target?.label_fr : item.action_target?.label_en) ||
    (onClick ? (isFr ? "Voir détail" : "View detail") : undefined);
  const delta =
    item.change_percent !== null &&
      item.change_percent !== undefined &&
      Number.isFinite(Number(item.change_percent))
      ? Number(item.change_percent)
      : null;

  const badgeTone = item.is_estimate
    ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
    : item.epistemological_tier === "imported_financials" ||
      item.epistemological_tier === "detected_analysis"
      ? "bg-cyan-500/15 text-cyan-800 dark:text-[#00D4FF]"
      : item.epistemological_tier === "accounting_proposals"
        ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
        : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400";

  return (
    <div
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onClick={onClick}
      onKeyDown={
        onClick
          ? (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onClick();
            }
          }
          : undefined
      }
      className={`relative h-full min-w-0 min-h-[112px] sm:min-h-[138px] p-3 sm:p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs flex flex-col justify-between gap-2.5 transition-all group ${onClick
        ? "cursor-pointer hover:border-[#0076FF]/60 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-[#0076FF]"
        : "hover:border-[#0076FF]/40"
        }`}
    >
      {/* Top Row: Meta Badge + Formula Tooltip + Full Readable Label */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            {icon && (
              <span className="p-1.5 rounded-lg bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF] shrink-0">
                {icon}
              </span>
            )}
            {badge && (
              <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold whitespace-nowrap ${badgeTone}`}>
                {badge}
              </span>
            )}
          </div>

          {(formula || provenance) && (
            <button
              type="button"
              aria-label={isFr ? `Formule et provenance : ${label}` : `Formula and provenance: ${label}`}
              aria-expanded={tooltipOpen}
              onClick={(e) => {
                e.stopPropagation();
                setTooltipOpen((v) => !v);
              }}
              onMouseEnter={() => setTooltipOpen(true)}
              onMouseLeave={() => setTooltipOpen(false)}
              onFocus={() => setTooltipOpen(true)}
              onBlur={() => setTooltipOpen(false)}
              className="p-1 rounded-md text-slate-400 hover:text-[#0076FF] dark:hover:text-[#00D4FF] focus:outline-none focus:ring-2 focus:ring-[#0076FF] cursor-pointer shrink-0"
            >
              <HelpCircle size={13} />
            </button>
          )}
        </div>

        <div className="text-xs sm:text-[13px] font-semibold text-slate-700 dark:text-[#CBD5E1] leading-snug [overflow-wrap:anywhere] hyphens-auto">
          {label}
        </div>
      </div>

      {/* Middle Row: Crisp Value */}
      <div className="text-lg sm:text-2xl font-extrabold tabular-nums tracking-tight text-slate-900 dark:text-[#F4F7FB] [overflow-wrap:anywhere]">
        {formatDynamicKpiScalar(item, locale, isFr)}
      </div>

      {/* Bottom Row: Delta + Sub-caption / Action Cue */}
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 pt-1 text-[11px] text-slate-500 dark:text-[#94A3B8]">
        <span className="min-w-0 truncate">
          {subValue || periodLabel || (isFr ? item.provenance_fr : item.provenance_en) || ""}
        </span>
        <div className="flex items-center gap-1.5 shrink-0">
          {delta !== null && (
            <span
              className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded font-bold ${delta > 0
                ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
                : delta < 0
                  ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
                  : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-300"
                }`}
            >
              {delta > 0 ? <TrendingUp size={11} /> : delta < 0 ? <TrendingDown size={11} /> : null}
              {delta > 0 ? "+" : ""}
              {delta.toFixed(1)}%
            </span>
          )}
          {onClick && ctaText && (
            <span className="text-[10px] font-bold text-[#0076FF] dark:text-[#00D4FF] opacity-80 group-hover:opacity-100 whitespace-nowrap">
              {ctaText} →
            </span>
          )}
        </div>
      </div>

      {/* Accessible Formula & Provenance Popover */}
      {tooltipOpen && (formula || provenance) && (
        <div
          role="tooltip"
          className="absolute inset-x-2 top-11 z-30 p-3 sm:inset-x-auto sm:end-3 sm:w-72 sm:max-w-[calc(100vw-2rem)] rounded-xl bg-slate-900 dark:bg-[#111D3D] text-white border border-white/10 shadow-xl text-[11px] space-y-1.5 pointer-events-none"
        >
          <div className="font-bold text-[#00D4FF]">{label}</div>
          {formula && (
            <div>
              <span className="font-semibold text-slate-300">{isFr ? "Formule : " : "Formula: "}</span>
              <span className="text-slate-100">{formula}</span>
            </div>
          )}
          {provenance && (
            <div>
              <span className="font-semibold text-slate-300">{isFr ? "Provenance : " : "Provenance: "}</span>
              <span className="text-slate-200">{provenance}</span>
            </div>
          )}
          {periodLabel && (
            <div>
              <span className="font-semibold text-slate-300">{isFr ? "Période : " : "Period: "}</span>
              <span className="text-slate-200">{periodLabel}</span>
            </div>
          )}
          {item.provenance_details && (
            <div className="pt-1.5 border-t border-white/10 space-y-1 text-[10px] text-slate-300">
              {Boolean(item.provenance_details.source_name) && (
                <div>
                  <span className="text-slate-400">{isFr ? "Source : " : "Source: "}</span>
                  <span className="font-semibold text-white">{String(item.provenance_details.source_name)}</span>
                </div>
              )}
              {Boolean(item.provenance_details.provider) && (
                <div>
                  <span className="text-slate-400">{isFr ? "Connecteur : " : "Connector: "}</span>
                  <span className="uppercase font-semibold">{String(item.provenance_details.provider)}</span>
                </div>
              )}
              {Boolean(item.provenance_details.last_synchronized_at) && (
                <div>
                  <span className="text-slate-400">{isFr ? "Synchro : " : "Synced: "}</span>
                  <span>{String(item.provenance_details.last_synchronized_at).slice(0, 16).replace("T", " ")}</span>
                </div>
              )}
              {typeof item.provenance_details.rows_analyzed === "number" && (
                <div>
                  <span className="text-slate-400">{isFr ? "Lignes : " : "Rows: "}</span>
                  <span>{item.provenance_details.rows_analyzed}</span>
                </div>
              )}
              {Boolean(item.provenance_details.entity_counts) && typeof item.provenance_details.entity_counts === "object" && (
                <div>
                  <span className="text-slate-400">{isFr ? "Enregistrements : " : "Records: "}</span>
                  <span>
                    {Object.entries(item.provenance_details.entity_counts as Record<string, unknown>)
                      .filter(([, v]) => Number(v) > 0)
                      .map(([k, v]) => `${v} ${k}`)
                      .join(" · ")}
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function KpiLibraryDrawer({
  open,
  onClose,
  moduleName,
  locale,
  library,
  currentPreset,
  presets = [],
  canSaveOrgDefault = false,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  moduleName: "dashboard" | "accounting";
  locale: string;
  library: DynamicKpiItem[];
  currentPreset?: string;
  presets?: KpiPresetOption[];
  canSaveOrgDefault?: boolean;
  onSaved: () => Promise<void> | void;
}) {
  const isFr = locale.toLowerCase().startsWith("fr");
  const [preset, setPreset] = useState<string>(currentPreset || (moduleName === "accounting" ? "medium" : "default"));
  const [items, setItems] = useState<DynamicKpiItem[]>(library);
  const [applyOrg, setApplyOrg] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  React.useEffect(() => {
    if (open) {
      setItems(library);
      setPreset(currentPreset || (moduleName === "accounting" ? "medium" : "default"));
      setSaveError(null);
    }
  }, [open, library, currentPreset, moduleName]);

  if (!open) return null;

  const calculableItems = items.filter((i) => i.calculable);
  const unavailableItems = items.filter((i) => !i.calculable);

  const handleApplyPreset = (presetKey: string) => {
    setPreset(presetKey);
    setItems((prev) =>
      prev.map((card) => {
        const inTier =
          !card.enterprise_tiers ||
          card.enterprise_tiers.length === 0 ||
          card.enterprise_tiers.includes(presetKey);
        return { ...card, enabled_by_user: inTier };
      })
    );
  };

  const handleToggle = (key: string) => {
    setPreset("custom");
    setItems((prev) =>
      prev.map((c) => (c.key === key ? { ...c, enabled_by_user: !c.enabled_by_user } : c))
    );
  };

  const handleMove = (key: string, dir: -1 | 1) => {
    setPreset("custom");
    setItems((prev) => {
      const idx = prev.findIndex((c) => c.key === key);
      if (idx < 0) return prev;
      const targetIdx = idx + dir;
      if (targetIdx < 0 || targetIdx >= prev.length) return prev;
      const copy = [...prev];
      const [moved] = copy.splice(idx, 1);
      copy.splice(targetIdx, 0, moved);
      return copy;
    });
  };

  const handleResetEssential = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const res = await fetch(`/api/v1/kpi-preferences/${moduleName}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          ...getAuthHeaders(),
        },
        body: JSON.stringify({
          preset: moduleName === "accounting" ? "small" : "default",
          disabled_keys: [],
          order: [],
          apply_to_organization: applyOrg,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      await onSaved();
      onClose();
    } catch (e) {
      setSaveError(
        e instanceof Error
          ? e.message
          : isFr
            ? "Impossible de réinitialiser l'affichage."
            : "Unable to reset KPI layout."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const enabledKeys = items.filter((i) => i.enabled_by_user).map((i) => i.key);
      const disabledKeys = items.filter((i) => !i.enabled_by_user).map((i) => i.key);
      const order = items.map((i) => i.key);
      const isPresetMode = moduleName === "accounting" && preset !== "custom";
      const bodyPayload: Record<string, unknown> = isPresetMode
        ? {
          preset,
          disabled_keys: [],
          order: [],
          apply_to_organization: applyOrg,
        }
        : {
          preset,
          enabled_keys: enabledKeys,
          disabled_keys: disabledKeys,
          order,
          apply_to_organization: applyOrg,
        };
      const res = await fetch(`/api/v1/kpi-preferences/${moduleName}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          ...getAuthHeaders(),
        },
        body: JSON.stringify(bodyPayload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      await onSaved();
      onClose();
    } catch (e) {
      setSaveError(
        e instanceof Error
          ? e.message
          : isFr
            ? "Impossible d'enregistrer vos préférences KPI."
            : "Unable to save KPI preferences."
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label={isFr ? "Bibliothèque et personnalisation des KPI" : "KPI Library & Customization"}
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl h-full bg-white dark:bg-[#0B132B] border-l border-slate-200 dark:border-white/10 shadow-2xl flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Drawer Header */}
        <div className="p-5 border-b border-slate-200 dark:border-white/10 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF]">
              <SlidersHorizontal size={18} />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {isFr
                  ? "Bibliothèque d'indicateurs & Personnalisation"
                  : "KPI Indicator Library & Customization"}
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                {isFr
                  ? "Seuls les indicateurs réellement calculables à partir de vos sources actives sont affichés sur la grille principale."
                  : "Only indicators genuinely calculable from your active sources appear on the main grid."}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={isFr ? "Fermer" : "Close"}
            className="p-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/10 text-slate-500 cursor-pointer"
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {saveError && (
            <div role="alert" className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
              {saveError}
            </div>
          )}

          {/* Enterprise Presets */}
          {presets.length > 0 && (
            <div className="space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 dark:text-slate-200">
                <Building2 size={14} className="text-[#0076FF]" />
                <span>
                  {isFr
                    ? "Profils recommandés selon la taille d'entreprise (sans verrouillage)"
                    : "Recommended Enterprise Display Presets (non-restrictive)"}
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {presets.map((p) => {
                  const active = preset === p.key;
                  return (
                    <button
                      key={p.key}
                      type="button"
                      onClick={() => handleApplyPreset(p.key)}
                      className={`p-3 rounded-xl border text-left transition-all cursor-pointer ${active
                        ? "border-[#0076FF] bg-blue-50/70 dark:bg-[#0076FF]/15"
                        : "border-slate-200 dark:border-white/10 hover:border-[#0076FF]/50"
                        }`}
                    >
                      <div className="text-xs font-extrabold text-slate-900 dark:text-white">
                        {isFr ? p.label_fr : p.label_en}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-[#94A3B8] mt-1 leading-snug">
                        {isFr ? p.description_fr : p.description_en}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Calculable KPIs: Toggle & Reorder */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-700 dark:text-emerald-400">
                <CheckCircle2 size={14} />
                <span>
                  {isFr
                    ? `Indicateurs disponibles sur la source actuelle (${calculableItems.length})`
                    : `Available indicators for current source (${calculableItems.length})`}
                </span>
              </div>
              <div className="flex items-center gap-2 text-[11px]">
                <button
                  type="button"
                  onClick={() => {
                    setPreset("custom");
                    setItems((prev) => prev.map((c) => (c.calculable ? { ...c, enabled_by_user: true } : c)));
                  }}
                  className="font-semibold text-[#0076FF] dark:text-[#00D4FF] hover:underline cursor-pointer"
                >
                  {isFr ? "Tout activer" : "Enable all"}
                </button>
                <span className="text-slate-300 dark:text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() => {
                    setPreset("custom");
                    setItems((prev) => prev.map((c) => (c.calculable ? { ...c, enabled_by_user: false } : c)));
                  }}
                  className="font-semibold text-slate-500 hover:underline cursor-pointer"
                >
                  {isFr ? "Tout masquer" : "Hide all"}
                </button>
              </div>
            </div>

            {calculableItems.length === 0 ? (
              <div className="p-4 rounded-xl border border-dashed border-slate-200 dark:border-white/10 text-xs text-slate-500 text-center">
                {isFr
                  ? "Aucun indicateur calculable sur la sélection actuelle. Sélectionnez une source de données valide."
                  : "No calculable indicators on the current selection. Select a valid data source."}
              </div>
            ) : (
              <div className="space-y-2">
                {calculableItems.map((item) => (
                  <div
                    key={item.key}
                    className="p-3 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/60 dark:bg-[#111D3D]/60 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-bold text-slate-900 dark:text-white">
                          {isFr ? item.label_fr : item.label_en}
                        </span>
                        {(isFr ? item.badge_fr : item.badge_en) && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-blue-500/10 text-[#0076FF] dark:text-[#00D4FF]">
                            {isFr ? item.badge_fr : item.badge_en}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-[#94A3B8] mt-0.5">
                        {isFr ? item.formula_fr : item.formula_en}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => handleMove(item.key, -1)}
                        aria-label={isFr ? "Monter" : "Move up"}
                        className="p-1.5 rounded-lg border border-slate-200 dark:border-white/10 hover:bg-white dark:hover:bg-white/10 text-slate-500 cursor-pointer"
                      >
                        <ArrowUp size={13} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleMove(item.key, 1)}
                        aria-label={isFr ? "Descendre" : "Move down"}
                        className="p-1.5 rounded-lg border border-slate-200 dark:border-white/10 hover:bg-white dark:hover:bg-white/10 text-slate-500 cursor-pointer"
                      >
                        <ArrowDown size={13} />
                      </button>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={item.enabled_by_user}
                        onClick={() => handleToggle(item.key)}
                        className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors cursor-pointer ${item.enabled_by_user ? "bg-[#0076FF]" : "bg-slate-300 dark:bg-slate-700"
                          }`}
                      >
                        <span
                          className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${item.enabled_by_user ? "translate-x-6" : "translate-x-1"
                            }`}
                        />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Hidden / Unavailable Indicators Library (Explains WHY without polluting dashboard!) */}
          {unavailableItems.length > 0 && (
            <div className="space-y-2.5 pt-2 border-t border-slate-200 dark:border-white/10">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-600 dark:text-slate-300">
                <EyeOff size={14} className="text-slate-400" />
                <span>
                  {isFr
                    ? `Indicateurs masqués automatiquement (${unavailableItems.length})`
                    : `Automatically hidden indicators (${unavailableItems.length})`}
                </span>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                {isFr
                  ? "Ces indicateurs s'activeront automatiquement dès qu'une source connectée contiendra les colonnes ou écritures requises :"
                  : "These indicators will activate automatically as soon as a selected source provides the required columns or ledger entries:"}
              </p>
              <div className="space-y-2">
                {unavailableItems.map((item) => (
                  <div
                    key={item.key}
                    className="p-3 rounded-xl border border-dashed border-slate-200 dark:border-white/[0.08] bg-slate-50/30 dark:bg-white/[0.02] space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                        {isFr ? item.label_fr : item.label_en}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] font-medium text-slate-400">
                        <Info size={11} />
                        {isFr ? "Masqué sur la grille" : "Hidden from grid"}
                      </span>
                    </div>
                    <div className="text-[11px] text-amber-700 dark:text-amber-300/90">
                      {isFr ? item.unavailable_reason_fr : item.unavailable_reason_en}
                    </div>
                    {(isFr ? item.formula_fr : item.formula_en) && (
                      <div className="text-[10px] text-slate-400">
                        {isFr ? "Formule requise : " : "Required formula: "}
                        {isFr ? item.formula_fr : item.formula_en}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-slate-200 dark:border-white/10 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-slate-50/70 dark:bg-[#060B13]/60">
          {canSaveOrgDefault ? (
            <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={applyOrg}
                onChange={(e) => setApplyOrg(e.target.checked)}
                className="rounded border-slate-300"
              />
              <span>
                {isFr
                  ? "Définir aussi comme affichage par défaut de l'organisation"
                  : "Also set as organization default layout"}
              </span>
            </label>
          ) : (
            <span className="text-[11px] text-slate-500">
              {isFr ? "Enregistré pour votre profil utilisateur." : "Saved for your user profile."}
            </span>
          )}

          <div className="flex flex-wrap items-center gap-2 justify-end">
            {moduleName === "accounting" && (
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleResetEssential()}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 hover:bg-slate-100 dark:hover:bg-white/5 text-xs font-semibold text-[#0076FF] dark:text-[#00D4FF] cursor-pointer"
              >
                {isFr ? "Réinitialiser (4 KPI essentiels)" : "Reset (4 Essential KPIs)"}
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-xl border border-slate-200 dark:border-white/10 text-xs font-semibold text-slate-600 dark:text-slate-300 cursor-pointer"
            >
              {isFr ? "Annuler" : "Cancel"}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-bold shadow-xs cursor-pointer"
            >
              {saving
                ? isFr
                  ? "Enregistrement…"
                  : "Saving…"
                : isFr
                  ? "Enregistrer l'affichage"
                  : "Save layout"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
