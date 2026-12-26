"use client";

import React from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Bed,
  BookOpen,
  Boxes,
  Briefcase,
  Building2,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Clock,
  Cpu,
  DollarSign,
  Factory,
  FileText,
  FolderKanban,
  Gauge,
  Globe,
  HardHat,
  Layers,
  LayoutDashboard,
  Lightbulb,
  Lock,
  MapPin,
  Newspaper,
  Package,
  PieChart,
  Plug,
  Shield,
  ShoppingCart,
  Sparkles,
  Sprout,
  Star,
  TrendingUp,
  Truck,
  Users,
  Wrench,
} from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";

export interface MyBusinessTabDef {
  id: string;
  label_fr: string;
  label_en: string;
  icon: string;
  kind: string;
  description_fr: string;
  description_en: string;
  data_source_binding: string;
  retail_subtab?: string | null;
  target_route?: string | null;
}

export interface MyBusinessKpi {
  key: string;
  label_fr: string;
  label_en: string;
  formula: string;
  source_binding: string;
  unit: string;
  value: number | null;
  formatted_value: string | null;
  currency?: string | null;
  status: "measured" | "no_data" | "restricted" | "requires_connector";
  explanation_fr?: string;
  explanation_en?: string;
}

export interface MyBusinessConnector {
  id: string;
  label: string;
  category: string;
  status: "connected" | "available" | "configuration_required" | "partner_approval_required";
  last_successful_sync?: string | null;
  records_processed?: number;
}

export interface MyBusinessProactiveItem {
  id?: string;
  category?: string;
  severity?: string;
  title_fr?: string;
  title_en?: string;
  detail_fr?: string;
  detail_en?: string;
  action_label_fr?: string;
  action_label_en?: string;
  action_href?: string;
}

export interface MyBusinessWorkspacePayload {
  title_fr: string;
  title_en: string;
  sector_code: string;
  subsector_code?: string | null;
  sector_label_fr: string;
  sector_label_en: string;
  subtitle_fr: string;
  subtitle_en: string;
  custom_sector_label?: string | null;
  source: string;
  config_version: number;
  ai_credits_consumed: number;
  ai_provider?: string | null;
  ai_model?: string | null;
  source_context: {
    source_name?: string | null;
    source_type?: string | null;
    currency?: string | null;
    datasets_count?: number;
  };
  role_lens: {
    lens_id: string;
    label_fr: string;
    label_en: string;
    position_title: string;
    is_owner_or_admin: boolean;
    can_configure_sector: boolean;
    can_view_financials: boolean;
    restricted_tabs_count: number;
    permissions_enforced: boolean;
  };
  active_modules: string[];
  main_activities_fr: string[];
  main_activities_en: string[];
  tabs: MyBusinessTabDef[];
  kpis: MyBusinessKpi[];
  business_objects: Array<{
    id: string;
    label_fr: string;
    label_en: string;
    icon: string;
    module_route: string;
  }>;
  daily_processes: Array<{
    id: string;
    label_fr: string;
    label_en: string;
    target_route: string;
  }>;
  compatible_connectors: MyBusinessConnector[];
  recommended_modules: string[];
  automations_fr: string[];
  automations_en: string[];
  capabilities_fr: string[];
  capabilities_en: string[];
  limitations_fr: string[];
  limitations_en: string[];
  proactive_items: MyBusinessProactiveItem[];
  sector_data?: {
    transport?: {
      dispatches: Array<{
        id: string;
        reference: string;
        driver_name?: string | null;
        vehicle_code: string;
        origin_city: string;
        destination_city: string;
        status: string;
        eta_at?: string | null;
      }>;
      eld: Array<{
        id: string;
        driver_name: string;
        vehicle_code: string;
        duty_status: string;
        driving_remaining_minutes?: number | null;
        source_provider: string;
      }>;
      documents: Array<{
        id: string;
        doc_type: string;
        file_name: string;
        ocr_status: string;
        accounting_reconciled: boolean;
      }>;
    };
    pharmacy?: {
      inventory: Array<{
        id: string;
        sku: string;
        label: string;
        on_hand_units: number;
        proposed_vision_count?: number | null;
        vision_count_status: string;
        is_synthetic_prototype: boolean;
      }>;
      prep_tasks: Array<{
        id: string;
        reference: string;
        workflow_stage: string;
        is_synthetic_prototype: boolean;
      }>;
    };
    crm_clients_count?: number;
    crm_appointments_count?: number;
  };
}

export function sectorIcon(name: string) {
  switch (name) {
    case "shopping-cart":
      return ShoppingCart;
    case "package":
      return Package;
    case "users":
      return Users;
    case "boxes":
      return Boxes;
    case "truck":
      return Truck;
    case "shield":
      return Shield;
    case "map-pin":
      return MapPin;
    case "dollar-sign":
      return DollarSign;
    case "building-2":
      return Building2;
    case "file-text":
      return FileText;
    case "pie-chart":
      return PieChart;
    case "calendar":
      return Calendar;
    case "hard-hat":
      return HardHat;
    case "folder-kanban":
      return FolderKanban;
    case "clock":
      return Clock;
    case "activity":
      return Activity;
    case "briefcase":
      return Briefcase;
    case "gauge":
      return Gauge;
    case "clipboard-list":
      return ClipboardList;
    case "sprout":
      return Sprout;
    case "factory":
      return Factory;
    case "wrench":
      return Wrench;
    case "cpu":
      return Cpu;
    case "newspaper":
      return Newspaper;
    case "bar-chart-3":
      return BarChart3;
    case "bed":
      return Bed;
    case "star":
      return Star;
    case "book-open":
      return BookOpen;
    case "sparkles":
      return Sparkles;
    case "globe":
      return Globe;
    case "trending-up":
      return TrendingUp;
    case "alert-triangle":
      return AlertTriangle;
    case "layout-dashboard":
      return LayoutDashboard;
    default:
      return Layers;
  }
}

function connectorBadge(status: MyBusinessConnector["status"], isFr: boolean) {
  if (status === "connected") {
    return {
      label: isFr ? "Connecté" : "Connected",
      cls: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-400/30",
    };
  }
  if (status === "available") {
    return {
      label: isFr ? "Disponible" : "Available",
      cls: "bg-cyan-50 text-cyan-800 border-cyan-200 dark:bg-cyan-500/15 dark:text-cyan-200 dark:border-cyan-400/30",
    };
  }
  if (status === "configuration_required") {
    return {
      label: isFr ? "Configuration requise" : "Setup required",
      cls: "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-500/15 dark:text-amber-200 dark:border-amber-400/30",
    };
  }
  return {
    label: isFr ? "Partenaire requis" : "Partner required",
    cls: "bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700",
  };
}

export function MyBusinessSectorTab({
  workspace,
  tab,
  onOpenConfigure,
}: {
  workspace: MyBusinessWorkspacePayload;
  tab: MyBusinessTabDef;
  onOpenConfigure?: () => void;
}) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const Icon = sectorIcon(tab.icon);

  const visibleKpis = workspace.kpis;
  const transport = workspace.sector_data?.transport;
  const pharmacy = workspace.sector_data?.pharmacy;

  return (
    <div className="space-y-5" data-testid={`my-business-sector-tab-${tab.id}`}>
      {/* Tab Header Card */}
      <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs dark:border-cyan-400/20 dark:bg-[#081730]">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500/15 to-cyan-500/20 text-[#0076FF] dark:text-cyan-300 border border-cyan-400/25">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-lg font-extrabold text-slate-900 dark:text-white">
                {isFr ? tab.label_fr : tab.label_en}
              </h2>
              <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-300">
                {isFr ? tab.description_fr : tab.description_en}
              </p>
            </div>
          </div>
          {tab.target_route && (
            <Link
              href={tab.target_route}
              className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 text-xs font-bold text-[#0076FF] transition hover:bg-cyan-500/20 dark:text-cyan-200"
            >
              <span>{isFr ? "Ouvrir l'outil complet" : "Open full workspace"}</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>

      {/* KPIs Grid (Honest measured / no_data / restricted) */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {visibleKpis.map((kpi) => (
          <div
            key={kpi.key}
            className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/[0.08] dark:bg-[#0B1730]"
            data-testid={`my-business-kpi-${kpi.key}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                {isFr ? kpi.label_fr : kpi.label_en}
              </span>
              {kpi.status === "restricted" && (
                <Lock className="h-3.5 w-3.5 text-amber-500" aria-label={isFr ? "Restreint" : "Restricted"} />
              )}
            </div>
            <div className="mt-2 text-2xl font-extrabold tracking-tight text-slate-900 dark:text-white">
              {kpi.status === "measured" && kpi.formatted_value ? (
                kpi.formatted_value
              ) : kpi.status === "restricted" ? (
                <span className="text-sm font-semibold text-amber-600 dark:text-amber-300">
                  {isFr ? "Accès restreint" : "Restricted"}
                </span>
              ) : (
                <span className="text-sm font-semibold text-slate-400 dark:text-slate-500">
                  {isFr ? "Aucune donnée" : "No data yet"}
                </span>
              )}
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
              {isFr ? (kpi.explanation_fr || kpi.formula) : (kpi.explanation_en || kpi.formula)}
            </p>
          </div>
        ))}
      </div>

      {/* Specialized Transport Real Data Binding */}
      {tab.kind === "transport_ops" && transport && (
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/[0.08] dark:bg-[#0B1730]">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              {tab.data_source_binding === "transport_eld"
                ? (isFr ? "Chauffeurs suivis — Lecture seule ELD" : "Tracked Drivers — Read-only ELD")
                : tab.data_source_binding === "transport_routes"
                  ? (isFr ? "Itinéraires origine-destination" : "Origin-destination routes")
                  : (isFr ? "Missions & livraisons réelles" : "Live Dispatches & Deliveries")}
            </h3>
            <Link href="/workspace/transport" className="text-xs font-semibold text-[#0076FF] hover:underline dark:text-cyan-300">
              {isFr ? "Dispatch Center" : "Dispatch Center"}
            </Link>
          </div>
          {tab.data_source_binding === "transport_eld" ? (
            transport.eld.length > 0 ? (
              <div className="divide-y divide-slate-100 dark:divide-white/[0.06]">
                {transport.eld.map((e) => (
                  <div key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                    <div>
                      <span className="font-semibold text-slate-900 dark:text-white">{e.driver_name}</span>
                      <span className="ml-2 text-xs text-slate-500">{e.vehicle_code}</span>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 font-semibold text-cyan-700 dark:text-cyan-200">
                        {e.duty_status}
                      </span>
                      <span className="text-slate-500">{e.source_provider}</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {isFr ? "Aucun relevé ELD importé. Connectez Samsara ou saisissez un relevé en lecture seule dans Dispatch." : "No ELD snapshots imported yet. Connect Samsara or record a read-only snapshot in Dispatch."}
              </p>
            )
          ) : transport.dispatches.length > 0 ? (
            <div className="divide-y divide-slate-100 dark:divide-white/[0.06]">
              {transport.dispatches.map((d) => (
                <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                  <div>
                    <span className="font-semibold text-slate-900 dark:text-white">{d.reference}</span>
                    <span className="ml-2 text-xs text-slate-500">
                      {d.origin_city} → {d.destination_city}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 text-xs">
                    {d.driver_name && <span className="text-slate-600 dark:text-slate-300">{d.driver_name}</span>}
                    <span className="rounded-full bg-blue-500/15 px-2.5 py-0.5 font-semibold text-blue-700 dark:text-blue-200">
                      {d.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {isFr ? "Aucune mission de transport enregistrée pour cette entreprise." : "No transport dispatches recorded for this company yet."}
            </p>
          )}
        </div>
      )}

      {/* Specialized Pharmacy Real Data Binding (Mandatory Human Review Guardrail) */}
      {tab.kind === "pharmacy_ops" && pharmacy && (
        <div className="space-y-3 rounded-2xl border border-amber-300/60 bg-amber-50/40 p-5 dark:border-amber-400/30 dark:bg-amber-950/20">
          <div className="flex items-start gap-2.5 text-xs font-semibold text-amber-900 dark:text-amber-200">
            <Shield className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {isFr
                ? "Prototype strictement administratif et synthétique : aucun diagnostic, choix thérapeutique, calcul de posologie ni délivrance automatique. Validation humaine obligatoire du pharmacien."
                : "Strictly administrative synthetic prototype: no diagnosis, drug selection, dosage calculation or auto-dispensing. Mandatory pharmacist human review."}
            </span>
          </div>
          {pharmacy.inventory.length === 0 && pharmacy.prep_tasks.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {isFr ? "Aucun élément synthétique chargé. Ouvrez l'espace Pharmacie pour initialiser un test." : "No synthetic items loaded yet. Open the Pharmacy workspace to initialize a prototype test."}
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {pharmacy.inventory.slice(0, 6).map((item) => (
                <div key={item.id} className="rounded-xl border border-slate-200 bg-white p-3 text-xs dark:border-white/[0.08] dark:bg-[#0B1730]">
                  <div className="font-bold text-slate-900 dark:text-white">{item.label}</div>
                  <div className="text-slate-500">SKU: {item.sku} · {isFr ? "En stock" : "On hand"}: {item.on_hand_units}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Proactive Alerts & Recommendations (Deterministic first, 0 AI credits) */}
      {(tab.kind === "overview" || tab.kind === "alerts_proactive") && (
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/[0.08] dark:bg-[#0B1730]">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
              <Lightbulb className="h-4 w-4 text-cyan-500" aria-hidden="true" />
              {isFr ? "Intelligence proactive & actions recommandées" : "Proactive Intelligence & recommended actions"}
            </h3>
            <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
              {isFr ? "0 crédit IA (déterministe)" : "0 AI credits (deterministic)"}
            </span>
          </div>
          {workspace.proactive_items.length > 0 ? (
            <div className="grid gap-3 md:grid-cols-2">
              {workspace.proactive_items.slice(0, 6).map((item, idx) => (
                <div key={item.id || idx} className="rounded-xl border border-slate-200/80 p-3.5 dark:border-white/[0.08] dark:bg-white/[0.02]">
                  <div className="text-sm font-bold text-slate-900 dark:text-white">
                    {isFr ? item.title_fr : item.title_en}
                  </div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                    {isFr ? item.detail_fr : item.detail_en}
                  </p>
                  {item.action_href && (
                    <Link href={item.action_href} className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-[#0076FF] hover:underline dark:text-cyan-300">
                      <span>{isFr ? (item.action_label_fr || "Ouvrir") : (item.action_label_en || "Open")}</span>
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {isFr
                ? "Aucune anomalie détectée pour le moment. Connectez ou importez vos données métier pour activer l'analyse proactive."
                : "No anomalies detected yet. Connect or import your business data to activate proactive analysis."}
            </p>
          )}
        </div>
      )}

      {/* Business Objects, Daily Processes & Honest Connectors */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/[0.08] dark:bg-[#0B1730]">
          <h3 className="mb-3 text-sm font-bold text-slate-900 dark:text-white">
            {isFr ? "Objets métier & actions du jour" : "Business objects & daily processes"}
          </h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {workspace.business_objects.map((obj) => {
              const ObjIcon = sectorIcon(obj.icon);
              return (
                <Link
                  key={obj.id}
                  href={obj.module_route}
                  className="flex items-center gap-2.5 rounded-xl border border-slate-200/70 px-3 py-2.5 text-xs font-semibold text-slate-800 transition hover:border-cyan-400/50 hover:bg-cyan-50/40 dark:border-white/[0.08] dark:text-slate-100 dark:hover:bg-white/[0.04]"
                >
                  <ObjIcon className="h-4 w-4 text-[#0076FF] dark:text-cyan-300" aria-hidden="true" />
                  <span className="truncate">{isFr ? obj.label_fr : obj.label_en}</span>
                </Link>
              );
            })}
          </div>
          {workspace.daily_processes.length > 0 && (
            <div className="mt-4 space-y-2 border-t border-slate-100 pt-3 dark:border-white/[0.06]">
              {workspace.daily_processes.map((proc) => (
                <Link
                  key={proc.id}
                  href={proc.target_route}
                  className="flex items-center justify-between text-xs text-slate-700 hover:text-[#0076FF] dark:text-slate-300 dark:hover:text-cyan-300"
                >
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" aria-hidden="true" />
                    {isFr ? proc.label_fr : proc.label_en}
                  </span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/[0.08] dark:bg-[#0B1730]">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
              <Plug className="h-4 w-4 text-cyan-500" aria-hidden="true" />
              {isFr ? "Connecteurs compatibles (statut réel)" : "Compatible connectors (real status)"}
            </h3>
            <Link href="/connections" className="text-xs font-semibold text-[#0076FF] hover:underline dark:text-cyan-300">
              {isFr ? "Gérer" : "Manage"}
            </Link>
          </div>
          <div className="space-y-2">
            {workspace.compatible_connectors.map((c) => {
              const badge = connectorBadge(c.status, isFr);
              return (
                <div key={c.id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200/70 px-3 py-2 text-xs dark:border-white/[0.08]">
                  <span className="font-semibold text-slate-800 dark:text-slate-100">{c.label}</span>
                  <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badge.cls}`}>
                    {badge.label}
                  </span>
                </div>
              );
            })}
          </div>
          {(isFr ? workspace.limitations_fr : workspace.limitations_en).length > 0 && (
            <div className="mt-4 rounded-xl bg-slate-50 p-3 text-[11px] text-slate-600 dark:bg-white/[0.03] dark:text-slate-400">
              <div className="font-bold text-slate-700 dark:text-slate-300">
                {isFr ? "Transparence & limites actuelles" : "Transparency & current limitations"}
              </div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {(isFr ? workspace.limitations_fr : workspace.limitations_en).map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </div>
          )}
          {workspace.role_lens.can_configure_sector && onOpenConfigure && (
            <button
              type="button"
              onClick={onOpenConfigure}
              className="mt-3 inline-flex items-center gap-1.5 text-xs font-bold text-[#0076FF] hover:underline dark:text-cyan-300 cursor-pointer"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              {isFr ? "Adapter ou personnaliser mon secteur" : "Adapt or customize my sector"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
