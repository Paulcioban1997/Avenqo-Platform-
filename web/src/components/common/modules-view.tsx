"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Calculator,
  Layers,
  Megaphone,
  PhoneCall,
  Scale,
  ScanText,
  ShoppingBag,
  Sparkles,
  TrendingUp,
  Users,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { useSession } from "@/lib/session-context";
import { ModulesConnectionsTabs } from "@/components/common/modules-connections-tabs";
import { localizeModuleCategory, localizeModuleDescription, localizeModuleName, localizeStatus } from "@/lib/i18n/status-labels";

type ModuleRow = {
  key: string;
  display_name: string;
  description: string;
  active: boolean;
  state: string;
  availability: string;
  category: string;
};
type Entitlements = {
  modules: ModuleRow[];
  module_limit: number | null;
  active_modules: string[];
  plan_code: string;
};

const PATHS: Record<string, string> = {
  retail: "/enterprise-intelligence",
  crm: "/crm",
  accounting: "/accounting",
  marketing: "/marketing",
  voice: "/voice",
  hr: "/hr",
  ocr: "/ocr",
  legal: "/legal",
  trading: "/trading",
  media: "/marketing",
};

const MODULE_ICONS: Record<string, { icon: LucideIcon; gradient: string }> = {
  retail: { icon: ShoppingBag, gradient: "from-cyan-500 to-blue-600" },
  crm: { icon: Users, gradient: "from-blue-500 to-indigo-600" },
  accounting: { icon: Calculator, gradient: "from-emerald-500 to-teal-600" },
  marketing: { icon: Megaphone, gradient: "from-fuchsia-500 to-purple-600" },
  media: { icon: Megaphone, gradient: "from-fuchsia-500 to-purple-600" },
  voice: { icon: PhoneCall, gradient: "from-violet-500 to-indigo-600" },
  ocr: { icon: ScanText, gradient: "from-sky-500 to-cyan-600" },
  legal: { icon: Scale, gradient: "from-amber-500 to-orange-600" },
  trading: { icon: TrendingUp, gradient: "from-cyan-500 to-emerald-600" },
  workflow: { icon: Workflow, gradient: "from-indigo-500 to-purple-600" },
  ai_agents: { icon: Sparkles, gradient: "from-[#0076FF] to-[#00B4D8]" },
};

const DISPLAY_CURRENCIES = ["CAD", "USD", "EUR", "GBP", "CHF", "AUD", "JPY", "MXN", "NZD", "SEK", "NOK", "DKK"];

function plainName(value: string) {
  return value.replace(/\s+(AI|IA|KI)$/i, "").replace(/^(AI|IA)\s+/i, "").trim();
}

export function ModulesView() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const identity = useSession().identity;
  const permissions = identity?.user.permissions ?? [];
  const canManage = permissions.includes("modules:manage");
  const canSetCurrency = permissions.includes("company:manage") || permissions.includes("billing:manage");
  const [data, setData] = useState<Entitlements | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [status, setStatus] = useState("all");
  const [displayCurrency, setDisplayCurrency] = useState("");
  const [swapTarget, setSwapTarget] = useState<ModuleRow | null>(null);
  const [swapOutKey, setSwapOutKey] = useState<string>("");

  const load = async () => {
    const response = await apiFetch("/api/v1/modules/entitlements");
    if (!response.ok) {
      setError(fr ? "Les modules n'ont pas pu être chargés." : "Modules could not be loaded.");
      return;
    }
    setData(await response.json());
    setError("");
    const account = await apiFetch("/api/v1/auth/me");
    if (account.ok) {
      const body = await account.json();
      setDisplayCurrency(body.company?.display_currency || "");
    }
  };

  useEffect(() => {
    void load();
  }, [identity?.company.id]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (data?.modules ?? [])
      .filter((item) => item.availability === "available")
      // Retire commercial Workflow Automation, AI Agents (transversal), and Appointments (inside CRM) from billable catalog
      .filter((item) => !["workflow", "ai_agents", "appointments"].includes(item.key))
      .filter((item) => {
        if (category !== "all" && item.category !== category) return false;
        if (status === "active" && !item.active) return false;
        if (status === "available" && item.active) return false;
        if (!needle) return true;
        return plainName(item.display_name).toLowerCase().includes(needle) || item.key.includes(needle);
      });
  }, [data, query, category, status]);

  const categories = useMemo(
    () =>
      Array.from(
        new Set(
          (data?.modules ?? [])
            .filter((item) => item.availability === "available" && !["workflow", "ai_agents", "appointments"].includes(item.key))
            .map((item) => item.category),
        ),
      ),
    [data],
  );

  const toggle = async (key: string, active: boolean) => {
    if (!active && atLimit) {
      const target = data?.modules.find((m) => m.key === key) ?? null;
      if (target && (data?.active_modules.length ?? 0) > 0) {
        setSwapTarget(target);
        setSwapOutKey(data?.active_modules[0] ?? "");
        return;
      }
    }
    setBusy(key);
    setError("");
    const response = await apiFetch(`/api/v1/modules/${key}/${active ? "deactivate" : "activate"}`, { method: "POST" });
    const body = await response.json().catch(() => ({}));
    setBusy("");
    if (!response.ok) {
      setError(
        typeof body.detail === "string"
          ? body.detail
          : fr
            ? "La limite du forfait est atteinte. Remplacez un module actif ou personnalisez votre abonnement."
            : "Plan limit reached. Swap an active module or customize your subscription.",
      );
      return;
    }
    setData(body);
  };

  const confirmSwap = async () => {
    if (!swapTarget || !swapOutKey) return;
    setBusy(swapTarget.key);
    setError("");
    const offRes = await apiFetch(`/api/v1/modules/${swapOutKey}/deactivate`, { method: "POST" });
    if (!offRes.ok) {
      setBusy("");
      setError(fr ? "Impossible de désactiver le module sélectionné." : "Could not deactivate the selected module.");
      return;
    }
    const onRes = await apiFetch(`/api/v1/modules/${swapTarget.key}/activate`, { method: "POST" });
    const body = await onRes.json().catch(() => ({}));
    setBusy("");
    if (!onRes.ok) {
      await load();
      setError(typeof body.detail === "string" ? body.detail : fr ? "Activation impossible." : "Activation failed.");
      setSwapTarget(null);
      return;
    }
    setData(body);
    setSwapTarget(null);
  };

  const saveCurrency = async (next: string) => {
    setDisplayCurrency(next);
    const response = await apiFetch("/api/v1/auth/display-currency", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ display_currency: next || null }),
    });
    if (!response.ok) setError(fr ? "La devise d'affichage n'a pas été enregistrée." : "Display currency was not saved.");
  };

  const limit = data?.module_limit ?? null;
  const used = data?.active_modules.length ?? 0;
  const pct = limit && limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  const atLimit = limit !== null && used >= limit;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <ModulesConnectionsTabs active="modules" />
      {/* Cosmic Header + Capacity Meter */}
      <div className="rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-6 text-white shadow-xl shadow-blue-950/25">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
              Avenqo Central · Cosmic Premium
            </p>
            <h1 className="mt-1.5 text-3xl font-extrabold tracking-tight">
              {fr ? "Modules de votre entreprise" : "Workspace Modules"}
            </h1>
            <p className="mt-2 max-w-2xl text-sm text-blue-100/80">
              {fr
                ? "Base : 2 modules maximum. Professional : 5 modules maximum. Enterprise : selon contrat. Avenqo Central reste inclus sans consommer de place."
                : "Base: 2 modules maximum. Professional: 5 modules maximum. Enterprise: per contract. Avenqo Central stays included without using a slot."}
            </p>
          </div>
          {data && (
            <div className="min-w-[240px] rounded-2xl border border-cyan-300/20 bg-white/10 p-4 backdrop-blur">
              <div className="flex items-center justify-between text-xs font-semibold text-cyan-100">
                <span>{fr ? "Capacité utilisée" : "Slots used"}</span>
                <span className="capitalize">{data.plan_code}</span>
              </div>
              <p className="mt-1 text-2xl font-extrabold">
                {used} / {limit ?? (fr ? "Contrat" : "Contract")}
              </p>
              {limit !== null && (
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-white/15">
                  <div
                    className={`h-full rounded-full transition-all ${atLimit ? "bg-amber-400" : "bg-gradient-to-r from-cyan-400 to-blue-400"}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              )}
              {atLimit && (
                <Link
                  href="/billing/customize"
                  className="mt-3 inline-flex w-full items-center justify-center rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-1.5 text-xs font-bold text-white shadow-sm hover:opacity-95"
                >
                  {fr ? "Ajouter une capacité →" : "Add capacity →"}
                </Link>
              )}
            </div>
          )}
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-xl border border-rose-400/50 bg-rose-50 p-4 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-200">
          {error}
        </p>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-3 dark:border-cyan-400/15 dark:bg-[#08172c]">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={fr ? "Rechercher un module..." : "Search a module..."}
          className="min-w-[200px] flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 dark:border-white/10 dark:bg-[#0B132B] dark:text-white"
        />
        <select
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-white/10 dark:bg-[#0B132B] dark:text-white"
        >
          <option value="all">{fr ? "Toutes les catégories" : "All categories"}</option>
          {categories.map((item) => (
            <option key={item} value={item}>
              {localizeModuleCategory(item, locale)}
            </option>
          ))}
        </select>
        <select
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-white/10 dark:bg-[#0B132B] dark:text-white"
        >
          <option value="all">{fr ? "Tous les états" : "All statuses"}</option>
          <option value="active">{fr ? "Actifs" : "Active"}</option>
          <option value="available">{fr ? "Disponibles" : "Available"}</option>
        </select>
        {canSetCurrency && (
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 dark:text-slate-300">
            <span>{fr ? "Devise d'affichage" : "Display currency"}</span>
            <select
              value={displayCurrency}
              onChange={(event) => {
                void saveCurrency(event.target.value);
              }}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-white/10 dark:bg-[#0B132B] dark:text-white"
            >
              <option value="">{fr ? "Aucune conversion" : "No conversion"}</option>
              {DISPLAY_CURRENCIES.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {!data ? (
        <p role="status" className="text-sm text-slate-500">
          {fr ? "Chargement…" : "Loading…"}
        </p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((item) => {
            const meta = MODULE_ICONS[item.key] ?? { icon: Layers, gradient: "from-slate-500 to-slate-700" };
            const Icon = meta.icon;
            return (
              <section
                key={item.key}
                className="flex flex-col rounded-2xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-cyan-400/40 dark:border-cyan-400/15 dark:bg-[#0B132B]"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${meta.gradient} text-white shadow-md`}>
                      <Icon size={20} />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-slate-900 dark:text-white">{localizeModuleName(item.key, locale, plainName(item.display_name))}</h2>
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">{localizeModuleCategory(item.category, locale)}</p>
                    </div>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${
                      item.active
                        ? "border border-emerald-400/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                        : "border border-slate-300/60 bg-slate-100 text-slate-600 dark:border-white/10 dark:bg-white/10 dark:text-slate-300"
                    }`}
                  >
                    {item.active ? localizeStatus("active", locale) : localizeStatus("available", locale)}
                  </span>
                </div>
                <p className="my-4 flex-1 text-sm leading-relaxed text-slate-600 dark:text-slate-300">{localizeModuleDescription(item.key, locale, item.description)}</p>
                <div className="flex flex-wrap gap-2">
                  {item.active && PATHS[item.key] && (
                    <Link
                      href={PATHS[item.key]}
                      className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-2 text-xs font-bold text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-200"
                    >
                      {fr ? "Ouvrir" : "Open"}
                    </Link>
                  )}
                  {canManage && (
                    <button
                      type="button"
                      disabled={busy === item.key}
                      onClick={() => void toggle(item.key, item.active)}
                      className={`rounded-xl px-4 py-2 text-xs font-bold transition disabled:opacity-50 ${
                        item.active
                          ? "border border-rose-300 bg-rose-50 text-rose-700 hover:bg-rose-100 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200 dark:hover:bg-rose-500/25"
                          : "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm hover:opacity-95"
                      }`}
                    >
                      {item.active ? (fr ? "Désactiver" : "Deactivate") : atLimit ? (fr ? "Remplacer un module" : "Swap module") : fr ? "Activer" : "Activate"}
                    </button>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {swapTarget && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md space-y-4 rounded-2xl border border-cyan-400/30 bg-white p-6 shadow-2xl dark:bg-[#0B132B]">
            <h2 className="text-lg font-extrabold text-slate-900 dark:text-white">
              {fr ? "Remplacer un module actif" : "Swap an active module"}
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {fr
                ? `Votre forfait permet ${limit} modules actifs. Choisissez le module à désactiver pour activer « ${localizeModuleName(swapTarget.key, locale, plainName(swapTarget.display_name))} » sans frais supplémentaires.`
                : `Your plan allows ${limit} active modules. Choose which active module to deactivate to enable "${localizeModuleName(swapTarget.key, locale, plainName(swapTarget.display_name))}" at no extra cost.`}
            </p>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
              {fr ? "Module à désactiver" : "Module to deactivate"}
              <select
                value={swapOutKey}
                onChange={(e) => setSwapOutKey(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 dark:border-white/15 dark:bg-slate-950 dark:text-white"
              >
                {(data?.active_modules ?? []).map((key) => {
                  const found = data?.modules.find((m) => m.key === key);
                  return (
                    <option key={key} value={key}>
                      {found ? localizeModuleName(found.key, locale, plainName(found.display_name)) : key}
                    </option>
                  );
                })}
              </select>
            </label>
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setSwapTarget(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 dark:border-white/15 dark:text-slate-200"
              >
                {fr ? "Annuler" : "Cancel"}
              </button>
              <button
                type="button"
                disabled={busy === swapTarget.key || !swapOutKey}
                onClick={() => void confirmSwap()}
                className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white disabled:opacity-50"
              >
                {fr ? "Confirmer le remplacement" : "Confirm swap"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
