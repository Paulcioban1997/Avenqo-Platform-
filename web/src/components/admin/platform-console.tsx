"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertCircle,
  Bell,
  Building2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDollarSign,
  CreditCard,
  Database,
  Globe2,
  LayoutDashboard,
  LockKeyhole,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { companySectorLabel, isCompanySectorCode } from "@/lib/sectors/company-sectors";
import { ThemeToggle } from "@/components/theme-toggle";
import { EarthGlobe, type EarthMarker } from "@/components/global-intelligence/earth-globe";

type Classification = "commercial" | "test" | "demo" | "to_verify";
type Period = "today" | "week" | "month" | "quarter" | "year";
type CurrencyAmount = { currency: string; amount_minor: number };
type TrendPoint = { date: string; currency: string; amount_minor: number };

interface Company {
  id: string;
  name: string;
  country: string;
  city: string | null;
  latitude: number | null;
  longitude: number | null;
  timezone: string;
  sector: string;
  sector_code?: string | null;
  website: string | null;
  public_description: string | null;
  logo_url: string | null;
  globe_visible: boolean;
  plan: string;
  account_status?: string;
  classification: Classification;
  billing_status: string;
  current_period_end: string | null;
  trial_started_at: string | null;
  cancel_at_period_end: boolean;
  created_at: string;
  last_activity_at?: string | null;
  ai_credits_used: number;
  enabled_modules?: string[];
}

type CompanySortKey = "name" | "country" | "city" | "created_at" | "last_activity_at" | "ai_credits_used";

interface Overview {
  scope: "platform_metadata_only";
  generated_at: string;
  last_reconciliation_at: string | null;
  companies_count: number;
  company_classifications: Record<Classification, number>;
  active_subscriptions: number;
  active_trials: number;
  subscription_statuses: Record<Classification, Record<string, number>>;
  commercial_plans: Record<string, number>;
  commercial_countries: Record<string, number>;
  commercial_sectors: Record<string, number>;
  ai_credits_period: string;
  ai_credits_used: number;
  subscription_collections: CurrencyAmount[];
  credit_pack_sales: CurrencyAmount[];
  credit_pack_refunds: CurrencyAmount[];
  avenqo_collected_revenue: CurrencyAmount[];
  collected_by_period: Record<Period, CurrencyAmount[]>;
  revenue_trend: TrendPoint[];
  commercial_data_status: "connected" | "not_connected";
  financial_data_limits: {
    mrr_arr: string;
    infrastructure_costs: string;
    ai_model_costs: string;
    subscription_refunds: string;
    currency_conversion: string;
  };
  companies: Company[];
  infrastructure: {
    database: string;
    ai_providers: string;
    voice: string;
  };
  business_access: false;
  impersonation: false;
}

interface PlatformNotification {
  id: string;
  event_type: "subscription_created";
  company_id: string;
  company_name: string;
  city: string | null;
  country: string;
  status: string | null;
  plan: string | null;
  created_at: string;
}

interface CatalogPlan {
  code: string;
  name: string;
  monthly_price_cad: number | null;
  included_monthly_credits: number | null;
  max_selectable_modules: number | null;
  max_users: number | null;
  max_sites: number | null;
  max_voice_agents: number | null;
  max_concurrent_calls: number | null;
  requires_sales_contact: boolean;
}

interface CreditAddOn {
  code: string;
  kind: "add_on";
  credits: number;
  price_cad: number;
  plan_code: string;
  included_in_monthly_plan: false;
}

interface CreditAddOnAlias {
  code: string;
  canonical_code: string;
  kind: "add_on";
  included_in_monthly_plan: false;
}

interface CommercialCatalog {
  scope: "platform_metadata_only";
  currency: "CAD";
  read_only: true;
  business_access: false;
  plans: CatalogPlan[];
  credit_add_ons: CreditAddOn[];
  credit_add_on_aliases: CreditAddOnAlias[];
}

const LOCKED_PLAN_FIGURES: Record<string, { price: number | null; credits: number | null }> = {
  base: { price: 29.99, credits: 6500 },
  professional: { price: 49.99, credits: 20000 },
  enterprise: { price: null, credits: null },
};

function isCanonicalCatalog(payload: unknown): payload is CommercialCatalog {
  if (!payload || typeof payload !== "object") return false;
  const catalog = payload as Partial<CommercialCatalog>;
  if (catalog.scope !== "platform_metadata_only" || catalog.currency !== "CAD") return false;
  if (catalog.read_only !== true || catalog.business_access !== false) return false;
  if (!Array.isArray(catalog.plans) || !Array.isArray(catalog.credit_add_ons) || !Array.isArray(catalog.credit_add_on_aliases)) return false;
  const seen = new Set<string>();
  for (const plan of catalog.plans) {
    const locked = LOCKED_PLAN_FIGURES[plan?.code];
    if (!locked || seen.has(plan.code)) return false;
    seen.add(plan.code);
    if (plan.monthly_price_cad !== locked.price || plan.included_monthly_credits !== locked.credits) return false;
  }
  if (seen.size !== Object.keys(LOCKED_PLAN_FIGURES).length) return false;
  const packCodes = new Set<string>();
  for (const pack of catalog.credit_add_ons) {
    if (!pack || pack.kind !== "add_on" || pack.included_in_monthly_plan !== false) return false;
    if (typeof pack.code !== "string" || packCodes.has(pack.code)) return false;
    if (typeof pack.credits !== "number" || typeof pack.price_cad !== "number") return false;
    packCodes.add(pack.code);
  }
  const currentPack = catalog.credit_add_ons.find((pack) => pack.code === "credits_25000");
  const legacyPack = catalog.credit_add_ons.find((pack) => pack.code === "professional_25000");
  if (!currentPack || !legacyPack) return false;
  if (currentPack.credits !== 25000 || currentPack.price_cad !== 35) return false;
  if (legacyPack.credits !== 25000 || legacyPack.price_cad !== 25) return false;
  if (catalog.credit_add_ons.some((pack) => pack.credits === 25000 && pack.code !== "credits_25000" && pack.code !== "professional_25000")) return false;
  if (catalog.plans.some((plan) => plan.included_monthly_credits === 25000)) return false;
  const alias = catalog.credit_add_on_aliases.find((item) => item.code === "professional_extra");
  if (!alias || alias.canonical_code !== "credits_25000" || alias.kind !== "add_on" || alias.included_in_monthly_plan !== false) return false;
  return catalog.credit_add_on_aliases.every((item) => item.kind === "add_on" && item.included_in_monthly_plan === false);
}

interface MoneyAmount {
  currency: string;
  amount_minor: number;
}

interface CommandSlot {
  status: string;
  amounts: MoneyAmount[];
}

interface PlatformCommand {
  scope: "platform_metadata_only";
  read_only: true;
  business_access: false;
  impersonation: false;
  companies_count: number;
  company_classifications: Record<"commercial" | "demo" | "test" | "to_verify", number>;
  active_subscriptions: number;
  active_trials: number;
  revenue: CommandSlot & {
    subscriptions: MoneyAmount[];
    credit_packs: MoneyAmount[];
    credit_pack_refunds: MoneyAmount[];
  };
  cash: CommandSlot;
  mrr: CommandSlot;
  arr: CommandSlot;
  infrastructure_costs: CommandSlot;
  ai_model_costs: CommandSlot;
  subscription_refunds: CommandSlot;
  currency_conversion: CommandSlot;
}

function isMoneyList(values: unknown, allowEmpty: boolean): values is MoneyAmount[] {
  if (!Array.isArray(values)) return false;
  if (!allowEmpty && values.length === 0) return false;
  const seen = new Set<string>();
  return values.every((item) => {
    if (!item || typeof item !== "object") return false;
    const amount = item as Partial<MoneyAmount>;
    if (typeof amount.currency !== "string" || !amount.currency.trim()) return false;
    if (typeof amount.amount_minor !== "number" || !Number.isInteger(amount.amount_minor) || amount.amount_minor === 0) return false;
    if (seen.has(amount.currency)) return false;
    seen.add(amount.currency);
    return true;
  });
}

function isClosedSlot(slot: unknown, status: string): slot is CommandSlot {
  if (!slot || typeof slot !== "object") return false;
  const value = slot as Partial<CommandSlot>;
  return value.status === status && Array.isArray(value.amounts) && value.amounts.length === 0;
}

function isCommandSlot(slot: unknown): slot is CommandSlot {
  if (!slot || typeof slot !== "object") return false;
  const value = slot as Partial<CommandSlot>;
  if (value.status === "stored") return isMoneyList(value.amounts, false);
  return value.status === "not_connected" || value.status === "not_stored" || value.status === "not_reconciled" || value.status === "not_performed"
    ? isClosedSlot(slot, value.status)
    : false;
}

function isPlatformCommand(payload: unknown): payload is PlatformCommand {
  if (!payload || typeof payload !== "object") return false;
  const command = payload as Partial<PlatformCommand>;
  if (command.scope !== "platform_metadata_only" || command.read_only !== true) return false;
  if (command.business_access !== false || command.impersonation !== false) return false;
  if ("total" in command || "converted_total" in command) return false;
  if (typeof command.companies_count !== "number" || !Number.isInteger(command.companies_count) || command.companies_count < 0) return false;
  const counts = command.company_classifications;
  if (!counts) return false;
  for (const key of ["commercial", "demo", "test", "to_verify"] as const) {
    const value = counts[key];
    if (typeof value !== "number" || !Number.isInteger(value) || value < 0) return false;
  }
  if (typeof command.active_subscriptions !== "number" || typeof command.active_trials !== "number") return false;
  if (!isCommandSlot(command.revenue) || !isCommandSlot(command.cash) || !isCommandSlot(command.mrr) || !isCommandSlot(command.arr)) return false;
  if (!isCommandSlot(command.infrastructure_costs) || !isCommandSlot(command.ai_model_costs)) return false;
  if (!isCommandSlot(command.subscription_refunds) || !isCommandSlot(command.currency_conversion)) return false;
  const revenue = command.revenue;
  if (!revenue || !isMoneyList(revenue.subscriptions, true) || !isMoneyList(revenue.credit_packs, true) || !isMoneyList(revenue.credit_pack_refunds, true)) return false;
  if (command.mrr.status !== "stored" && command.mrr.amounts.length > 0) return false;
  if (command.cash.status !== "stored" && command.cash.amounts.length > 0) return false;
  return true;
}

const PAGE_SIZE = 10;

const classificationLabels: Record<Classification, string> = {
  commercial: "Commercial",
  test: "Test",
  demo: "Démonstration",
  to_verify: "À vérifier",
};

const statusLabels: Record<string, string> = {
  active: "Actif",
  trialing: "Essai",
  past_due: "En retard",
  unpaid: "Impayé",
  canceled: "Annulé",
  suspended: "Suspendu",
  inactive: "Inactif",
  none: "Sans abonnement",
};

function amountLabel(amount: CurrencyAmount, locale: string) {
  try {
    const number = new Intl.NumberFormat(locale, {
      style: "currency",
      currency: amount.currency,
    });
    const decimals = number.resolvedOptions().maximumFractionDigits ?? 2;
    return number.format(amount.amount_minor / 10 ** decimals);
  } catch (error) {
    if (error instanceof RangeError) return `Devise invalide (${amount.currency})`;
    throw error;
  }
}

function compactNumber(value: number, locale: string) {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value);
}

function getErrorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiRequestError && error.publicMessage) return error.publicMessage;
  if (error instanceof ApiRequestError && error.category === "timeout") return "La requête a expiré. Réessayez.";
  return fallback;
}

export function PlatformConsole() {
  const router = useRouter();
  const { locale } = useLocale();
  const language = locale;
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<"mission" | "management" | "command">("mission");
  const [period, setPeriod] = useState<Period>("month");
  const [search, setSearch] = useState("");
  const [classificationFilter, setClassificationFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [countryFilter, setCountryFilter] = useState("all");
  const [planFilter, setPlanFilter] = useState("all");
  const [accountStatusFilter, setAccountStatusFilter] = useState("all");
  const [sortKey, setSortKey] = useState<CompanySortKey>("name");
  const [sortAscending, setSortAscending] = useState(true);
  const [page, setPage] = useState(1);
  const [updatingCompany, setUpdatingCompany] = useState("");
  const [actionError, setActionError] = useState("");
  const [command, setCommand] = useState<PlatformCommand | null>(null);
  const [commandLoading, setCommandLoading] = useState(false);
  const [commandError, setCommandError] = useState("");
  const [catalog, setCatalog] = useState<CommercialCatalog | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState("");
  const [notifications, setNotifications] = useState<PlatformNotification[]>([]);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationToast, setNotificationToast] = useState<PlatformNotification | null>(null);
  const [notificationError, setNotificationError] = useState("");
  const lastNotificationRef = useRef<string | null>(null);
  const notificationsInitializedRef = useRef(false);

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await apiFetch("/api/v1/platform/overview", { cache: "no-store" });
      const payload = await response.json() as Overview;
      if (payload.scope !== "platform_metadata_only" || payload.business_access || payload.impersonation) {
        throw new Error("Réponse de périmètre plateforme invalide.");
      }
      setData(payload);
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Les données sont indisponibles. Réessayez."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void reload(), 0);
    const timer = window.setInterval(() => void reload(), 60 * 60 * 1000);
    return () => {
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [reload]);

  const loadNotifications = useCallback(async () => {
    const response = await apiFetch("/api/v1/platform/notifications", { cache: "no-store" });
    const payload = await response.json() as {
      scope: "platform_metadata_only";
      notifications: PlatformNotification[];
    };
    if (payload.scope !== "platform_metadata_only" || !Array.isArray(payload.notifications)) {
      throw new Error("Réponse de notifications plateforme invalide.");
    }
    const latest = payload.notifications[0] ?? null;
    if (
      latest
      && notificationsInitializedRef.current
      && latest.id !== lastNotificationRef.current
    ) {
      setNotificationToast(latest);
    }
    lastNotificationRef.current = latest?.id ?? null;
    notificationsInitializedRef.current = true;
    setNotifications(payload.notifications);
    setNotificationError("");
  }, []);

  useEffect(() => {
    const refresh = () => {
      void loadNotifications().catch((requestError) => {
        setNotificationError(getErrorMessage(
          requestError,
          globalV3Text(
            locale,
            "L’historique des notifications est indisponible.",
            "Notification history is unavailable.",
          ),
        ));
      });
    };
    const initialLoad = window.setTimeout(refresh, 0);
    const timer = window.setInterval(refresh, 15_000);
    return () => {
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [locale, loadNotifications]);

  useEffect(() => {
    if (view !== "management") return;
    let cancelled = false;
    setCatalogLoading(true);
    setCatalogError("");
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/platform/catalog", { cache: "no-store" });
        const payload: unknown = await response.json();
        if (!isCanonicalCatalog(payload)) {
          if (!cancelled) {
            setCatalog(null);
            setCatalogError(globalV3Text(
              locale,
              "Le catalogue reçu ne correspond pas au catalogue canonique.",
              "The received catalog does not match the canonical catalog.",
            ));
          }
          return;
        }
        if (!cancelled) setCatalog(payload);
      } catch (requestError) {
        if (!cancelled) {
          setCatalog(null);
          setCatalogError(getErrorMessage(
            requestError,
            globalV3Text(locale, "Le catalogue canonique est indisponible.", "The canonical catalog is unavailable."),
          ));
        }
      } finally {
        if (!cancelled) setCatalogLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [locale, view]);

  useEffect(() => {
    if (view !== "command") return;
    let cancelled = false;
    setCommandLoading(true);
    setCommandError("");
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/platform/command", { cache: "no-store" });
        const payload: unknown = await response.json();
        if (!isPlatformCommand(payload)) {
          if (!cancelled) {
            setCommand(null);
            setCommandError(globalV3Text(
              locale,
              "La vue PMC reçue ne correspond pas aux métadonnées enregistrées.",
              "The received PMC view does not match stored metadata.",
            ));
          }
          return;
        }
        if (!cancelled) setCommand(payload);
      } catch (requestError) {
        if (!cancelled) {
          setCommand(null);
          setCommandError(getErrorMessage(
            requestError,
            globalV3Text(locale, "La vue PMC est indisponible.", "The PMC view is unavailable."),
          ));
        }
      } finally {
        if (!cancelled) setCommandLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [locale, view]);

  const filteredCompanies = useMemo(() => {
    const query = search.trim().toLocaleLowerCase(language);
    return (data?.companies ?? [])
      .filter((company) => !query || [
        company.name,
        company.country,
        company.city ?? "",
        company.sector,
        isCompanySectorCode(company.sector_code) ? companySectorLabel(company.sector_code, locale) : "",
        company.plan,
        company.account_status ?? "",
        ...(company.enabled_modules ?? []),
      ].some((value) => value.toLocaleLowerCase(language).includes(query)))
      .filter((company) => classificationFilter === "all" || company.classification === classificationFilter)
      .filter((company) => statusFilter === "all" || company.billing_status === statusFilter)
      .filter((company) => accountStatusFilter === "all" || company.account_status === accountStatusFilter)
      .filter((company) => countryFilter === "all" || company.country === countryFilter)
      .filter((company) => planFilter === "all" || company.plan === planFilter)
      .sort((a, b) => {
        const left = companySortValue(a, sortKey);
        const right = companySortValue(b, sortKey);
        const compared = typeof left === "number" && typeof right === "number"
          ? left - right
          : String(left).localeCompare(String(right), language);
        return compared * (sortAscending ? 1 : -1);
      });
  }, [accountStatusFilter, countryFilter, classificationFilter, data, language, locale, planFilter, search, sortAscending, sortKey, statusFilter]);

  const pageCount = Math.max(1, Math.ceil(filteredCompanies.length / PAGE_SIZE));
  const pageCompanies = filteredCompanies.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const countries = [...new Set(data?.companies.map((company) => company.country) ?? [])].sort();
  const plans = [...new Set(data?.companies.map((company) => company.plan) ?? [])].sort();
  const accountStatuses = [...new Set((data?.companies ?? []).flatMap((company) => company.account_status ? [company.account_status] : []))].sort();
  const updatedAt = data?.last_reconciliation_at
    ? new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.last_reconciliation_at))
    : "—";

  const resetFilters = () => {
    setSearch("");
    setClassificationFilter("all");
    setStatusFilter("all");
    setCountryFilter("all");
    setPlanFilter("all");
    setAccountStatusFilter("all");
    setSortKey("name");
    setSortAscending(true);
    setPage(1);
  };

  const changeSort = (key: CompanySortKey) => {
    setPage(1);
    if (sortKey === key) setSortAscending((current) => !current);
    else {
      setSortKey(key);
      setSortAscending(true);
    }
  };

  async function updateClassification(company: Company, classification: Classification) {
    setUpdatingCompany(company.id);
    setActionError("");
    try {
      await apiFetch(`/api/v1/platform/companies/${company.id}/classification`, {
        method: "PATCH",
        body: JSON.stringify({ classification }),
      });
      await reload();
    } catch (requestError) {
      setActionError(getErrorMessage(requestError, "La classification n’a pas pu être enregistrée."));
    } finally {
      setUpdatingCompany("");
    }
  }

  async function logout() {
    setError("");
    try {
      await apiFetch("/api/v1/auth/logout", { method: "POST" });
      router.push("/login");
    } catch (requestError) {
      setError(getErrorMessage(requestError, "La déconnexion a échoué. Réessayez."));
    }
  }

  const t = (french: string, english: string) => globalV3Text(locale, french, english);

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900 dark:bg-[#07111f] dark:text-slate-100">
      <div className="flex min-h-screen">
        <aside className="hidden w-[260px] shrink-0 border-r border-slate-200 bg-white px-4 py-6 dark:border-white/[0.07] dark:bg-[#091525] lg:flex lg:flex-col">
          <div className="mb-9 flex items-center gap-3 px-2">
            <div className="flex size-11 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 to-blue-600 text-white shadow-lg shadow-blue-950/30">
              <ShieldCheck size={23} />
            </div>
            <div>
              <p className="text-sm font-bold tracking-tight">AVENQO</p>
              <p className="text-xs text-slate-500 dark:text-slate-400">Super Admin</p>
            </div>
          </div>
          <p className="mb-2 px-3 text-[10px] font-bold uppercase tracking-[0.2em] text-slate-400">
            {t("Plateforme", "Platform")}
          </p>
          <nav aria-label={t("Navigation plateforme", "Platform navigation")} className="space-y-1">
            <button
              type="button"
              onClick={() => setView("mission")}
              aria-current={view === "mission" ? "page" : undefined}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium transition ${
                view === "mission"
                  ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-cyan-200"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-white/[0.04]"
              }`}
            >
              <Globe2 size={18} />
              Global Mission Control
            </button>
            <button
              type="button"
              onClick={() => { setView("management"); setPage(1); }}
              aria-current={view === "management" ? "page" : undefined}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium transition ${
                view === "management"
                  ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-cyan-200"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-white/[0.04]"
              }`}
            >
              <LayoutDashboard size={18} />
              Platform Management
            </button>
            <button
              type="button"
              onClick={() => setView("command")}
              aria-current={view === "command" ? "page" : undefined}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium transition ${
                view === "command"
                  ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-cyan-200"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-white/[0.04]"
              }`}
            >
              <CircleDollarSign size={18} />
              PMC Command
            </button>
          </nav>
          <div className="mt-auto rounded-2xl border border-emerald-200 bg-emerald-50 p-4 dark:border-emerald-400/15 dark:bg-emerald-400/[0.06]">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
              <LockKeyhole size={15} />
              {t("Périmètre sécurisé", "Protected scope")}
            </div>
            <p className="text-xs leading-5 text-emerald-900/70 dark:text-slate-400">
              {t("Métadonnées SaaS uniquement. Aucun accès aux données métier des clients.", "SaaS metadata only. No access to customer business data.")}
            </p>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/90 backdrop-blur-xl dark:border-white/[0.07] dark:bg-[#07111f]/90">
            <div className="flex min-h-[76px] items-center justify-between gap-4 px-4 sm:px-7">
              <div className="flex min-w-0 items-center gap-3">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-blue-600 text-white lg:hidden">
                  <ShieldCheck size={21} />
                </div>
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold tracking-tight sm:text-base">AVENQO · Super Admin</p>
                  <p className="truncate text-xs text-slate-500 dark:text-slate-400">PMC Solutions AI Inc.</p>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2 sm:gap-4">
                <div className="hidden items-center gap-2 rounded-full border border-emerald-300/70 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 dark:border-emerald-400/20 dark:bg-emerald-400/[0.07] dark:text-emerald-300 md:flex">
                  <span className="size-2 rounded-full bg-emerald-500" />
                  {t("Synchronisé", "Synced")}
                </div>
                <span className="hidden text-xs text-slate-500 xl:block">{updatedAt}</span>
                <ThemeToggle />
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setNotificationsOpen((current) => !current)}
                    aria-label={t("Historique des notifications", "Notification history")}
                    className="relative flex size-9 items-center justify-center rounded-xl border border-slate-200 text-slate-600 transition hover:border-blue-300 hover:text-blue-600 dark:border-white/10 dark:text-slate-300"
                  >
                    <Bell size={16} />
                    {notifications.length > 0 && <span className="absolute right-1 top-1 size-2 rounded-full bg-cyan-400" />}
                  </button>
                  {notificationsOpen && (
                    <div className="absolute right-0 top-11 z-40 w-[min(22rem,calc(100vw-2rem))] rounded-2xl border border-slate-200 bg-white p-3 shadow-2xl dark:border-white/10 dark:bg-[#0b192a]">
                      <p className="px-2 pb-2 text-sm font-bold">{t("Abonnements récents", "Recent subscriptions")}</p>
                      {notificationError && <p role="alert" className="px-2 pb-2 text-xs text-rose-500">{notificationError}</p>}
                      <div className="max-h-80 space-y-2 overflow-y-auto">
                        {notifications.length === 0 ? (
                          <p className="p-3 text-xs text-slate-500">{t("Aucune notification persistée.", "No persisted notification.")}</p>
                        ) : notifications.map((notification) => (
                          <button
                            key={notification.id}
                            type="button"
                            onClick={() => {
                              setView("management");
                              setSearch(notification.company_name);
                              setPage(1);
                              setNotificationsOpen(false);
                            }}
                            className="w-full rounded-xl bg-slate-50 p-3 text-left hover:bg-blue-50 dark:bg-white/[0.04] dark:hover:bg-blue-500/10"
                          >
                            <span className="block text-sm font-semibold">{notification.company_name}</span>
                            <span className="mt-1 block text-xs text-slate-500">{notification.plan ?? "—"} · {notification.status ?? "—"} · {new Intl.DateTimeFormat(language, { dateStyle: "short", timeStyle: "short" }).format(new Date(notification.created_at))}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => void reload()}
                  aria-label={t("Actualiser les données", "Refresh data")}
                  className="flex size-9 items-center justify-center rounded-xl border border-slate-200 text-slate-600 transition hover:border-blue-300 hover:text-blue-600 disabled:opacity-50 dark:border-white/10 dark:text-slate-300 dark:hover:border-cyan-400/40 dark:hover:text-cyan-200"
                >
                  <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
                </button>
                <button type="button" onClick={() => void logout()} className="hidden text-sm font-medium text-slate-500 hover:text-red-500 sm:block">
                  {t("Déconnexion", "Sign out")}
                </button>
              </div>
            </div>
            <nav aria-label={t("Navigation mobile", "Mobile navigation")} className="flex gap-2 overflow-x-auto px-4 pb-3 scrollbar-none lg:hidden">
              <button type="button" onClick={() => setView("mission")} className={`whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold ${view === "mission" ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-600 dark:bg-white/[0.05] dark:text-slate-300"}`}>
                Global Mission Control
              </button>
              <button type="button" onClick={() => { setView("management"); setPage(1); }} className={`whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold ${view === "management" ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-600 dark:bg-white/[0.05] dark:text-slate-300"}`}>
                Platform Management
              </button>
              <button type="button" onClick={() => setView("command")} className={`whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold ${view === "command" ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-600 dark:bg-white/[0.05] dark:text-slate-300"}`}>
                PMC Command
              </button>
            </nav>
          </header>

          <div className="mx-auto max-w-[1600px] space-y-6 px-4 py-6 sm:px-7 sm:py-8">
            {notificationToast && (
              <div role="status" className="fixed right-4 top-24 z-50 w-[min(24rem,calc(100vw-2rem))] rounded-2xl border border-cyan-300/30 bg-[#0b192a] p-4 text-white shadow-2xl">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-xs font-bold uppercase tracking-[0.16em] text-cyan-300">{t("Nouvel abonnement", "New subscription")}</p>
                    <p className="mt-1 font-bold">{notificationToast.company_name}</p>
                    <p className="mt-1 text-xs text-slate-300">{notificationToast.plan ?? "—"} · {notificationToast.status ?? "—"}</p>
                  </div>
                  <button type="button" onClick={() => setNotificationToast(null)} aria-label={t("Fermer", "Close")} className="text-slate-400 hover:text-white">×</button>
                </div>
              </div>
            )}
            {error && (
              <div role="alert" className="flex items-start gap-3 rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-400/20 dark:bg-red-400/[0.07] dark:text-red-200">
                <AlertCircle size={18} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}
            {actionError && (
              <div role="alert" className="flex items-start gap-3 rounded-2xl border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-400/20 dark:bg-red-400/[0.07] dark:text-red-200">
                <AlertCircle size={18} className="mt-0.5 shrink-0" />
                <span>{actionError}</span>
              </div>
            )}
            {loading && !data && <p role="status" className="rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-500 dark:border-white/10 dark:bg-[#0b192a]">{t("Chargement des données administratives vérifiées…", "Loading verified administrative data…")}</p>}

            {data && view === "mission" && (
              <Dashboard
                data={data}
                selectedPeriod={period}
                onPeriodChange={setPeriod}
                locale={language}
                t={t}
              />
            )}

            {data && view === "management" && (
              <CompanyDirectory
                companies={pageCompanies}
                allCompanies={filteredCompanies}
                total={filteredCompanies.length}
                page={page}
                pageCount={pageCount}
                pageSize={PAGE_SIZE}
                search={search}
                classificationFilter={classificationFilter}
                statusFilter={statusFilter}
                countryFilter={countryFilter}
                planFilter={planFilter}
                accountStatusFilter={accountStatusFilter}
                countries={countries}
                plans={plans}
                accountStatuses={accountStatuses}
                sortKey={sortKey}
                sortAscending={sortAscending}
                updatingCompany={updatingCompany}
                locale={language}
                onSearch={(value) => { setSearch(value); setPage(1); }}
                onClassificationFilter={(value) => { setClassificationFilter(value); setPage(1); }}
                onStatusFilter={(value) => { setStatusFilter(value); setPage(1); }}
                onCountryFilter={(value) => { setCountryFilter(value); setPage(1); }}
                onPlanFilter={(value) => { setPlanFilter(value); setPage(1); }}
                onAccountStatusFilter={(value) => { setAccountStatusFilter(value); setPage(1); }}
                onSort={changeSort}
                onReset={resetFilters}
                onPageChange={setPage}
                onClassificationChange={updateClassification}
                catalog={catalog}
                catalogLoading={catalogLoading}
                catalogError={catalogError}
                t={t}
              />
            )}

            {view === "command" && (
              <PlatformCommandPanel command={command} loading={commandLoading} error={commandError} locale={language} t={t} />
            )}
          </div>
        </div>
      </div>
    </main>
  );
}

function Dashboard({
  data,
  selectedPeriod,
  onPeriodChange,
  locale,
  t,
}: {
  data: Overview;
  selectedPeriod: Period;
  onPeriodChange: (value: Period) => void;
  locale: string;
  t: (french: string, english: string) => string;
}) {
  const [selectedCompany, setSelectedCompany] = useState<Company | null>(null);
  const commercialCount = data.company_classifications.commercial ?? 0;
  const selectedRevenue = data.collected_by_period[selectedPeriod] ?? [];
  const verifiedRevenue = data.commercial_data_status === "connected";
  const periodLabels: Record<Period, string> = {
    today: t("Aujourd’hui", "Today"),
    week: t("Cette semaine", "This week"),
    month: t("Ce mois", "This month"),
    quarter: t("Ce trimestre", "This quarter"),
    year: t("Cette année", "This year"),
  };
  const planItems = Object.entries(data.commercial_plans).sort((a, b) => b[1] - a[1]);
  const planTotal = planItems.reduce((sum, [, count]) => sum + count, 0);
  const planGradient = planItems.reduce((state, [, count], index) => {
    const start = state.offset;
    const end = start + (planTotal ? count / planTotal * 100 : 0);
    const colors = ["#38bdf8", "#6366f1", "#a78bfa", "#34d399", "#f59e0b"];
    state.stops.push(`${colors[index % colors.length]} ${start}% ${end}%`);
    state.offset = end;
    return state;
  }, { offset: 0, stops: [] as string[] });
  const trendByCurrency = data.revenue_trend.reduce<Record<string, TrendPoint[]>>((groups, point) => {
    (groups[point.currency] ??= []).push(point);
    return groups;
  }, {});
  const globeCompanies = data.companies.filter(
    (company) => company.globe_visible && Number.isFinite(company.latitude) && Number.isFinite(company.longitude),
  );
  const globeMarkers: EarthMarker[] = globeCompanies.map((company) => ({
    id: company.id,
    name: company.name,
    latitude: company.latitude as number,
    longitude: company.longitude as number,
    color: company.billing_status === "active" ? "#22d3ee" : company.billing_status === "trialing" ? "#a78bfa" : "#f59e0b",
  }));
  const localTime = selectedCompany ? (() => {
    try {
      return new Intl.DateTimeFormat(locale, {
        timeZone: selectedCompany.timezone,
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date());
    } catch (error) {
      if (error instanceof RangeError) return t("Fuseau horaire invalide", "Invalid timezone");
      throw error;
    }
  })() : "";

  return (
    <>
      <section className="flex flex-col justify-between gap-5 rounded-3xl border border-blue-900/10 bg-[radial-gradient(ellipse_at_top_right,_var(--tw-gradient-stops))] from-blue-900 to-[#0b1c34] px-6 py-7 text-white shadow-xl shadow-blue-950/10 dark:border-white/[0.06] sm:flex-row sm:items-end sm:px-8">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-cyan-300/20 bg-cyan-200/[0.08] px-3 py-1 text-[11px] font-bold uppercase tracking-[0.15em] text-cyan-200">
            <Activity size={13} />
            {t("Centre de commandement", "Command center")}
          </div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Global Mission Control</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-blue-100/70">
            {t("Performance SaaS, abonnements, usage IA et santé de la plateforme. Les montants ne sont affichés que si leur provenance commerciale est vérifiée.", "SaaS performance, subscriptions, AI usage and platform health. Amounts appear only when their commercial provenance is verified.")}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2 text-xs text-blue-100/70">
          <Database size={15} />
          {t("Actualisation horaire", "Hourly refresh")}
        </div>
      </section>

      <section className="grid gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(300px,0.72fr)]">
        <div>
          <div className="mb-3 flex items-end justify-between gap-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-cyan-600 dark:text-cyan-300">AVENQO · PMC Solutions AI Inc.</p>
              <h2 className="mt-1 text-xl font-bold">{t("Réseau mondial des abonnés", "Global subscriber network")}</h2>
            </div>
            <span className="text-xs text-slate-500">{compactNumber(globeCompanies.length, locale)} {t("coordonnées vérifiées", "verified coordinates")}</span>
          </div>
          <EarthGlobe
            markers={globeMarkers}
            ariaLabel={t("Globe interactif des entreprises AVENQO", "Interactive globe of AVENQO companies")}
            emptyMessage={t(
              "Aucune entreprise ne possède encore de coordonnées commerciales explicites. Aucun marqueur fictif n’est affiché.",
              "No company has explicit business coordinates yet. No fictional marker is displayed.",
            )}
            fallbackMessage={t(
              "Le rendu terrestre 3D n’est pas disponible sur cet appareil.",
              "3D Earth rendering is unavailable on this device.",
            )}
            onSelect={(marker) => setSelectedCompany(data.companies.find((company) => company.id === marker.id) ?? null)}
          />
        </div>
        <aside className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm dark:border-cyan-400/15 dark:bg-[#08172c]">
          {selectedCompany ? (
            <div className="space-y-3">
              <div className="flex items-start gap-3 border-b border-slate-200 pb-4 dark:border-white/10">
                <div className="flex size-11 items-center justify-center rounded-xl bg-cyan-400/10 text-cyan-500"><Building2 size={22} /></div>
                <div>
                  <h3 className="font-bold">{selectedCompany.name}</h3>
                  <p className="text-sm text-slate-500">{[selectedCompany.city, selectedCompany.country].filter(Boolean).join(", ")}</p>
                </div>
              </div>
              {selectedCompany.public_description && <p className="rounded-xl bg-slate-50 p-3 text-sm dark:bg-white/[0.04]">{selectedCompany.public_description}</p>}
              <CompanyFact label={t("Secteur", "Industry")} value={selectedCompany.sector} />
              <CompanyFact label={t("Fuseau horaire", "Timezone")} value={selectedCompany.timezone} />
              <CompanyFact label={t("Heure locale", "Local time")} value={localTime} />
              <CompanyFact label={t("Forfait", "Plan")} value={selectedCompany.plan} />
              <CompanyFact label={t("Abonnement", "Subscription")} value={statusLabels[selectedCompany.billing_status] ?? selectedCompany.billing_status} />
              <CompanyFact label={t("Inscription", "Registered")} value={new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(selectedCompany.created_at))} />
              <CompanyFact label={t("Prochain renouvellement", "Next renewal")} value={selectedCompany.current_period_end ? new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(selectedCompany.current_period_end)) : t("Non disponible", "Unavailable")} />
              {selectedCompany.website && <a href={selectedCompany.website} target="_blank" rel="noreferrer" className="block rounded-xl bg-blue-600 px-4 py-3 text-center text-sm font-bold text-white hover:bg-blue-500">{t("Site public", "Public website")}</a>}
              <p className="text-xs text-emerald-600 dark:text-emerald-300">{t("Données administratives et publiques uniquement.", "Administrative and public data only.")}</p>
            </div>
          ) : (
            <div className="flex min-h-[420px] flex-col items-center justify-center text-center">
              <Globe2 size={36} className="text-cyan-500" />
              <h3 className="mt-4 font-bold">{t("Sélectionnez une entreprise", "Select a company")}</h3>
              <p className="mt-2 text-sm text-slate-500">{t("Aucune donnée métier privée n’est accessible depuis cette vue.", "No private business data is accessible from this view.")}</p>
            </div>
          )}
        </aside>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard title={t("Entreprises commerciales", "Commercial companies")} value={compactNumber(commercialCount, locale)} sub={`${compactNumber(data.company_classifications.to_verify ?? 0, locale)} ${t("à vérifier", "to verify")}`} icon={<Building2 size={18} />} tone="cyan" />
        <MetricCard title={t("Abonnements payants actifs", "Active paid subscriptions")} value={compactNumber(data.active_subscriptions, locale)} sub={`${compactNumber(data.active_trials, locale)} ${t("essais actifs séparés", "active trials, separate")}`} icon={<CreditCard size={18} />} tone="violet" />
        <MetricCard title={t("Encaissements confirmés", "Confirmed collections")} value={!verifiedRevenue ? t("Données non connectées", "Data not connected") : selectedRevenue.length ? selectedRevenue.map((amount) => amountLabel(amount, locale)).join(" · ") : t("Aucun", "None")} sub={periodLabels[selectedPeriod]} icon={<CircleDollarSign size={18} />} tone="green" />
        <MetricCard title={t("Allocation IA incluse utilisée", "Included AI allocation used")} value={compactNumber(data.ai_credits_used, locale)} sub={`${t("Période", "Period")} ${data.ai_credits_period}`} icon={<Sparkles size={18} />} tone="blue" />
      </section>

      <section className="grid gap-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(300px,0.8fr)]">
        <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
          <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="font-semibold">{t("Encaissements vérifiés par période", "Verified collections by period")}</h2>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{t("Stripe Live uniquement · classés commerciaux · devises non converties", "Stripe Live only · classified commercial · currencies not converted")}</p>
            </div>
            <label className="relative">
              <span className="sr-only">{t("Période des encaissements", "Collections period")}</span>
              <select value={selectedPeriod} onChange={(event) => onPeriodChange(event.target.value as Period)} className="appearance-none rounded-xl border border-slate-200 bg-slate-50 py-2 pl-3 pr-9 text-xs font-semibold dark:border-white/10 dark:bg-white/[0.04]">
                {(Object.keys(periodLabels) as Period[]).map((key) => <option key={key} value={key}>{periodLabels[key]}</option>)}
              </select>
              <ChevronDown size={14} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-500" />
            </label>
          </div>
          {!verifiedRevenue ? (
            <EmptyState icon={<CircleDollarSign size={23} />} title={t("Données commerciales non connectées", "Commercial data not connected")} body={t("Aucun encaissement Live rattaché à une entreprise classée commerciale n’est disponible. Aucun montant de Stripe Test Mode n’est présenté comme un revenu.", "No Live collection linked to a company classified as commercial is available. Stripe Test Mode payments are not presented as revenue.")} />
          ) : selectedRevenue.length ? (
            <div className="grid gap-3 sm:grid-cols-2">
              {selectedRevenue.map((amount) => (
                <div key={amount.currency} className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-5 dark:border-emerald-400/15 dark:bg-emerald-400/[0.05]">
                  <p className="text-xs font-medium text-emerald-800/70 dark:text-emerald-200/70">{amount.currency} · {periodLabels[selectedPeriod]}</p>
                  <p className="mt-2 text-3xl font-bold tracking-tight text-emerald-950 dark:text-emerald-100">{amountLabel(amount, locale)}</p>
                  <p className="mt-2 text-xs text-emerald-800/70 dark:text-emerald-200/60">{t("Montant par devise; aucune conversion appliquée", "Per-currency total; no conversion applied")}</p>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState icon={<CircleDollarSign size={23} />} title={t("Aucun encaissement vérifié pour cette période", "No verified collections for this period")} body={t("Les paiements sans mode Stripe confirmé ou sans classification commerciale sont exclus.", "Payments without confirmed Stripe mode or commercial classification are excluded.")} />
          )}
          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            <SmallMetric label={t("MRR / ARR", "MRR / ARR")} value={t("Non connecté", "Not connected")} />
            <SmallMetric label={t("Coûts d’infrastructure", "Infrastructure costs")} value={t("Non connectés", "Not connected")} />
            <SmallMetric label={t("Coûts des modèles IA", "AI model costs")} value={t("Non connectés", "Not connected")} />
          </div>
        </article>

        <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
          <div className="mb-5 flex items-center justify-between">
            <div>
              <h2 className="font-semibold">{t("Répartition des plans commerciaux", "Commercial plan mix")}</h2>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{t("Comptes explicitement classés", "Explicitly classified accounts")}</p>
            </div>
            <Users size={18} className="text-cyan-500" />
          </div>
          {planTotal ? (
            <div className="flex items-center gap-5">
              <div className="relative size-32 shrink-0 rounded-full" style={{ background: `conic-gradient(${planGradient.stops.join(", ")})` }}>
                <div className="absolute inset-[13px] flex flex-col items-center justify-center rounded-full bg-white dark:bg-[#0b192a]">
                  <span className="text-2xl font-bold">{compactNumber(planTotal, locale)}</span>
                  <span className="text-[10px] text-slate-500">{t("commerciaux", "commercial")}</span>
                </div>
              </div>
              <div className="min-w-0 flex-1 space-y-3">
                {planItems.map(([plan, count], index) => (
                  <div key={plan} className="flex items-center justify-between gap-3 text-xs">
                    <span className="flex min-w-0 items-center gap-2 truncate text-slate-600 dark:text-slate-300">
                      <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: ["#38bdf8", "#6366f1", "#a78bfa", "#34d399", "#f59e0b"][index % 5] }} />
                      {plan}
                    </span>
                    <span className="font-semibold tabular-nums">{count}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <EmptyState icon={<CreditCard size={22} />} title={t("Aucune entreprise commerciale classée", "No classified commercial companies")} body={t("Les comptes restent « À vérifier » tant qu’un administrateur autorisé n’a pas confirmé leur catégorie.", "Accounts remain “To verify” until an authorized administrator confirms their category.")} />
          )}
          <div className="mt-6 grid grid-cols-2 gap-3">
            <SmallMetric label={t("Essais actifs", "Active trials")} value={compactNumber(data.active_trials, locale)} />
            <SmallMetric label={t("Comptes suspendus", "Suspended accounts")} value={compactNumber(data.subscription_statuses.commercial.suspended ?? 0, locale)} />
          </div>
        </article>
      </section>

      <section className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(300px,0.8fr)]">
        <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
          <div className="mb-5 flex items-start justify-between gap-4">
            <div>
              <h2 className="font-semibold">{t("Tendance des encaissements — 30 jours", "Collection trend — 30 days")}</h2>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{t("Séries séparées par devise, sans agrégation multidevise", "Separate series by currency, no mixed-currency totals")}</p>
            </div>
            <Activity size={18} className="text-blue-500" />
          </div>
          {Object.keys(trendByCurrency).length ? (
            <div className="space-y-5">
              {Object.entries(trendByCurrency).map(([currency, points]) => {
                const byDay = new Map(points.map((point) => [point.date, point.amount_minor]));
                const max = Math.max(1, ...byDay.values());
                return (
                  <div key={currency}>
                    <div className="mb-2 flex justify-between text-xs"><span className="font-semibold">{currency}</span><span className="text-slate-500">{t("échelle propre à la devise", "currency-specific scale")}</span></div>
                    <div className="flex h-24 items-end gap-1 rounded-xl bg-slate-50 px-2 pt-2 dark:bg-white/[0.025]" role="img" aria-label={`${t("Tendance des encaissements", "Collection trend")} ${currency}`}>
                      {Array.from({ length: 30 }, (_, index) => {
                        const day = new Date();
                        day.setUTCDate(day.getUTCDate() - (29 - index));
                        const key = day.toISOString().slice(0, 10);
                        const amount = byDay.get(key) ?? 0;
                        const height = amount ? Math.max(5, amount / max * 100) : 2;
                        return <span key={key} title={`${key}: ${amountLabel({ currency, amount_minor: amount }, locale)}`} className={`min-w-0 flex-1 rounded-t-sm ${amount ? "bg-gradient-to-t from-blue-700 to-cyan-400" : "bg-slate-200 dark:bg-white/10"}`} style={{ height: `${height}%` }} />;
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState icon={<Activity size={22} />} title={t("Aucune série vérifiée disponible", "No verified series available")} body={t("Les paiements de test, historiques non documentés et comptes non classés ne sont pas inclus.", "Test payments, undocumented historical records and unclassified accounts are excluded.")} />
          )}
        </article>

        <div className="grid gap-4">
          <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a]">
            <div className="mb-4 flex items-center gap-3">
              <div className="flex size-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-400/10 dark:text-cyan-300"><Globe2 size={19} /></div>
              <div><h2 className="font-semibold">{t("Santé de la plateforme", "Platform health")}</h2><p className="text-xs text-slate-500">{t("Mesures réellement disponibles", "Actually available measurements")}</p></div>
            </div>
            <HealthRow label={t("Base de données", "Database")} value={data.infrastructure.database === "reachable" ? t("Accessible", "Reachable") : t("Indisponible", "Unavailable")} positive={data.infrastructure.database === "reachable"} />
            <HealthRow label={t("Fournisseurs IA", "AI providers")} value={t("Non mesurés", "Not measured")} />
            <HealthRow label="Voice" value={t("Non mesuré", "Not measured")} />
          </article>
          <article className="rounded-2xl border border-amber-300/70 bg-amber-50 p-5 dark:border-amber-300/10 dark:bg-amber-300/[0.04]">
            <div className="flex items-start gap-3">
              <AlertCircle size={18} className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-300" />
              <div>
                <h2 className="text-sm font-semibold text-amber-950 dark:text-amber-100">{t("Flux d’événements", "Event stream")}</h2>
                <p className="mt-1 text-xs leading-5 text-amber-900/70 dark:text-amber-100/60">{t("Les notifications instantanées ne sont pas connectées. Aucun événement récent n’est simulé.", "Instant notifications are not connected. No recent events are simulated.")}</p>
              </div>
            </div>
          </article>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div><h2 className="font-semibold">{t("Indicateurs de provenance", "Data provenance")}</h2><p className="mt-1 text-xs text-slate-500">{t("Sommes monétaires exactes conservées par devise", "Exact monetary amounts retained by currency")}</p></div>
          <div className={`rounded-full px-3 py-1 text-xs font-semibold ${verifiedRevenue ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-300/10 dark:text-emerald-200" : "bg-amber-100 text-amber-800 dark:bg-amber-300/10 dark:text-amber-200"}`}>
            {verifiedRevenue ? t("Source commerciale vérifiée", "Commercial source verified") : t("Données commerciales non connectées", "Commercial data not connected")}
          </div>
        </div>
        <p className="mb-4 text-xs text-slate-500">{t("Encaissements bruts confirmés; remboursements de packs présentés séparément. Les remboursements d’abonnements ne sont pas rapprochés.", "Gross confirmed collections; pack refunds shown separately. Subscription refunds are not reconciled.")}</p>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <SourceCard label={t("Abonnements", "Subscriptions")} values={data.subscription_collections} locale={locale} />
          <SourceCard label={t("Packs de crédits IA", "AI credit packs")} values={data.credit_pack_sales} locale={locale} />
          <SourceCard label={t("Remboursements des packs", "Credit pack refunds")} values={data.credit_pack_refunds} locale={locale} negative />
          <SourceCard label={t("Conversions de devises", "Currency conversion")} values={[]} emptyLabel={t("Aucune conversion appliquée", "No conversion applied")} locale={locale} />
        </div>
      </section>
    </>
  );
}

function CommandMoney({ amounts, locale }: { amounts: MoneyAmount[]; locale: string }) {
  return (
    <div className="mt-3 space-y-2">
      {amounts.map((amount) => (
        <p key={amount.currency} className="text-2xl font-bold tabular-nums tracking-tight">
          <span className="mr-2 text-xs font-semibold text-slate-500">{amount.currency}</span>
          {amountLabel(amount, locale)}
        </p>
      ))}
    </div>
  );
}

function CommandEmpty({ title, body }: { title: string; body: string }) {
  return (
    <div className="mt-3 rounded-xl border border-dashed border-slate-200 bg-slate-50 px-4 py-3 dark:border-white/10 dark:bg-white/[0.02]">
      <p className="text-sm font-semibold">{title}</p>
      <p className="mt-1 text-xs leading-5 text-slate-500">{body}</p>
    </div>
  );
}

function PlatformCommandPanel({
  command,
  loading,
  error,
  locale,
  t,
}: {
  command: PlatformCommand | null;
  loading: boolean;
  error: string;
  locale: string;
  t: (french: string, english: string) => string;
}) {
  const count = (value: number) => compactNumber(value, locale);
  const closed = (status: string) => {
    if (status === "not_reconciled") return t("Non rapproché", "Not reconciled");
    if (status === "not_performed") return t("Non effectuée", "Not performed");
    if (status === "not_stored") return t("Non enregistré", "Not stored");
    return t("Non connecté", "Not connected");
  };
  return (
    <section aria-label={t("Commandement PMC", "PMC command")} className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:flex-row sm:items-end sm:p-8">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-cyan-300">
            <CircleDollarSign size={14} />
            {t("Pilotage PMC", "PMC oversight")}
          </div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">PMC Command</h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-500 dark:text-slate-400">
            {t(
              "Métadonnées SaaS déjà enregistrées. Cette vue ne modifie ni les forfaits, ni les entreprises, ni les crédits.",
              "SaaS metadata that is already stored. This view does not change plans, companies, or credits.",
            )}
          </p>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300">
          <LockKeyhole size={14} />
          {t("Lecture seule", "Read only")}
        </div>
      </div>
      {loading && <p role="status" className="text-sm text-slate-500">{t("Chargement des métadonnées PMC…", "Loading PMC metadata…")}</p>}
      {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}
      {command && (
        <>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard title={t("Commercial", "Commercial")} value={count(command.company_classifications.commercial)} sub={t("Classification enregistrée", "Stored classification")} icon={<Building2 size={18} />} tone="cyan" />
            <MetricCard title={t("Démonstration", "Demo")} value={count(command.company_classifications.demo)} sub={t("Classification enregistrée", "Stored classification")} icon={<Building2 size={18} />} tone="blue" />
            <MetricCard title={t("Test", "Test")} value={count(command.company_classifications.test)} sub={t("Classification enregistrée", "Stored classification")} icon={<Building2 size={18} />} tone="amber" />
            <MetricCard title={t("À vérifier", "To verify")} value={count(command.company_classifications.to_verify)} sub={`${count(command.companies_count)} ${t("entreprises au total", "companies in total")}`} icon={<AlertCircle size={18} />} tone="violet" />
          </section>
          <section className="grid gap-4 lg:grid-cols-2">
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="font-semibold">{t("Encaissements enregistrés", "Stored collections")}</h2>
              <p className="mt-1 text-xs text-slate-500">{t("Stripe Live, entreprises commerciales, une ligne par devise. Aucune conversion.", "Stripe Live, commercial companies, one line per currency. No conversion.")}</p>
              {command.revenue.status === "stored" ? (
                <>
                  <CommandMoney amounts={command.revenue.amounts} locale={locale} />
                  {command.revenue.subscriptions.length > 0 && <p className="mt-3 text-xs text-slate-500">{t("Abonnements", "Subscriptions")}</p>}
                  {command.revenue.subscriptions.length > 0 && <CommandMoney amounts={command.revenue.subscriptions} locale={locale} />}
                  {command.revenue.credit_packs.length > 0 && <p className="mt-3 text-xs text-slate-500">{t("Packs de crédits", "Credit packs")}</p>}
                  {command.revenue.credit_packs.length > 0 && <CommandMoney amounts={command.revenue.credit_packs} locale={locale} />}
                  {command.revenue.credit_pack_refunds.length > 0 && <p className="mt-3 text-xs text-slate-500">{t("Remboursements de packs", "Credit-pack refunds")}</p>}
                  {command.revenue.credit_pack_refunds.length > 0 && <CommandMoney amounts={command.revenue.credit_pack_refunds} locale={locale} />}
                </>
              ) : (
                <CommandEmpty title={t("Aucun encaissement enregistré", "No stored collections")} body={t("Aucun paiement Live rattaché à une entreprise commerciale n’est enregistré.", "No Live payment linked to a commercial company is stored.")} />
              )}
            </article>
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="font-semibold">{t("Trésorerie", "Cash")}</h2>
              {command.cash.status === "stored" ? <CommandMoney amounts={command.cash.amounts} locale={locale} /> : <CommandEmpty title={closed(command.cash.status)} body={t("Aucune trésorerie enregistrée. Les encaissements ne sont pas présentés comme un solde de caisse.", "No cash balance is stored. Collections are not presented as a cash balance.")} />}
              <h2 className="mt-5 font-semibold">{t("MRR", "MRR")}</h2>
              {command.mrr.status === "stored" ? <CommandMoney amounts={command.mrr.amounts} locale={locale} /> : <CommandEmpty title={closed(command.mrr.status)} body={t("MRR non calculé. Les prix du catalogue ne sont pas transformés en revenu récurrent.", "MRR is not computed. Catalog prices are not turned into recurring revenue.")} />}
              <h2 className="mt-5 font-semibold">{t("ARR", "ARR")}</h2>
              {command.arr.status === "stored" ? <CommandMoney amounts={command.arr.amounts} locale={locale} /> : <CommandEmpty title={closed(command.arr.status)} body={t("ARR non calculé.", "ARR is not computed.")} />}
            </article>
          </section>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="text-sm font-semibold">{t("Coûts d’infrastructure", "Infrastructure costs")}</h2>
              {command.infrastructure_costs.status === "stored" ? <CommandMoney amounts={command.infrastructure_costs.amounts} locale={locale} /> : <CommandEmpty title={closed(command.infrastructure_costs.status)} body={t("Aucun coût d’infrastructure enregistré.", "No infrastructure cost is stored.")} />}
            </article>
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="text-sm font-semibold">{t("Coûts des modèles IA", "AI model costs")}</h2>
              {command.ai_model_costs.status === "stored" ? <CommandMoney amounts={command.ai_model_costs.amounts} locale={locale} /> : <CommandEmpty title={closed(command.ai_model_costs.status)} body={t("Aucun coût de modèle enregistré.", "No model cost is stored.")} />}
            </article>
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="text-sm font-semibold">{t("Remboursements d’abonnements", "Subscription refunds")}</h2>
              {command.subscription_refunds.status === "stored" ? <CommandMoney amounts={command.subscription_refunds.amounts} locale={locale} /> : <CommandEmpty title={closed(command.subscription_refunds.status)} body={t("Les remboursements d’abonnements ne sont pas rapprochés.", "Subscription refunds are not reconciled.")} />}
            </article>
            <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
              <h2 className="text-sm font-semibold">{t("Conversion de devises", "Currency conversion")}</h2>
              {command.currency_conversion.status === "stored" ? <CommandMoney amounts={command.currency_conversion.amounts} locale={locale} /> : <CommandEmpty title={closed(command.currency_conversion.status)} body={t("Aucune conversion enregistrée. Les devises restent séparées.", "No conversion is stored. Currencies stay separate.")} />}
            </article>
          </section>
          <p className="text-xs text-slate-500">
            {t(
              `${count(command.active_subscriptions)} abonnements actifs commerciaux et ${count(command.active_trials)} essais actifs. Ce décompte n’est pas un MRR.`,
              `${count(command.active_subscriptions)} active commercial subscriptions and ${count(command.active_trials)} active trials. This count is not MRR.`,
            )}
          </p>
        </>
      )}
    </section>
  );
}

function cadLabel(amount: number, locale: string) {
  const formatted = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
  return `${formatted} CAD`;
}

function quotedOrNumber(
  amount: number | null,
  salesContact: boolean,
  locale: string,
  quoted: string,
) {
  if (typeof amount === "number") return compactNumber(amount, locale);
  return salesContact ? quoted : "—";
}

function CommercialCatalogPanel({
  catalog,
  loading,
  error,
  locale,
  t,
}: {
  catalog: CommercialCatalog | null;
  loading: boolean;
  error: string;
  locale: string;
  t: (french: string, english: string) => string;
}) {
  return (
    <section aria-label={t("Catalogue commercial", "Commercial catalog")} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="mb-2 inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-cyan-300">
            <CreditCard size={14} />
            {t("Catalogue canonique", "Canonical catalog")}
          </div>
          <h2 className="text-lg font-semibold">{t("Catalogue commercial", "Commercial catalog")}</h2>
          <p className="mt-2 max-w-3xl text-sm text-slate-500 dark:text-slate-400">
            {t(
              "Prix et crédits du catalogue en vigueur. Cette vue ne modifie ni les forfaits, ni les modules, ni les crédits.",
              "Prices and credits from the current catalog. This view does not change plans, modules, or credits.",
            )}
          </p>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300">
          <LockKeyhole size={14} />
          {t("Lecture seule", "Read only")}
        </div>
      </div>
      {loading && <p role="status" className="mt-4 text-sm text-slate-500">{t("Chargement du catalogue canonique…", "Loading the canonical catalog…")}</p>}
      {error && <p role="alert" className="mt-4 text-sm text-red-700 dark:text-red-300">{error}</p>}
      {catalog && (
        <div className="mt-5 space-y-5">
          <div className="overflow-x-auto">
            <table aria-label={t("Forfaits mensuels", "Monthly plans")} className="w-full min-w-[860px] text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
                <tr>
                  <th scope="col" className="px-3 py-2">{t("Offre", "Offer")}</th>
                  <th scope="col" className="px-3 py-2">{t("Prix mensuel", "Monthly price")}</th>
                  <th scope="col" className="px-3 py-2">{t("Crédits inclus / mois", "Included credits / month")}</th>
                  <th scope="col" className="px-3 py-2">{t("Modules maximum", "Maximum modules")}</th>
                  <th scope="col" className="px-3 py-2">{t("Utilisateurs", "Users")}</th>
                  <th scope="col" className="px-3 py-2">{t("Sites", "Sites")}</th>
                  <th scope="col" className="px-3 py-2">{t("Agents vocaux", "Voice agents")}</th>
                  <th scope="col" className="px-3 py-2">{t("Appels simultanés", "Concurrent calls")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                {catalog.plans.map((plan) => (
                  <tr key={plan.code}>
                    <th scope="row" className="px-3 py-3 font-semibold">{plan.name}<span className="mt-1 block font-mono text-[10px] font-normal text-slate-400">{plan.code}</span></th>
                    <td className="px-3 py-3 tabular-nums">{plan.monthly_price_cad == null ? (plan.requires_sales_contact ? t("Sur devis", "Custom quote") : "—") : cadLabel(plan.monthly_price_cad, locale)}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.included_monthly_credits, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.max_selectable_modules, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.max_users, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.max_sites, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.max_voice_agents, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                    <td className="px-3 py-3 tabular-nums">{quotedOrNumber(plan.max_concurrent_calls, plan.requires_sales_contact, locale, t("Contrat", "Contract"))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="overflow-x-auto">
            <table aria-label={t("Compléments de crédits", "Credit add-ons")} className="w-full min-w-[640px] text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
                <tr>
                  <th scope="col" className="px-3 py-2">{t("Code", "Code")}</th>
                  <th scope="col" className="px-3 py-2">{t("Type", "Type")}</th>
                  <th scope="col" className="px-3 py-2">{t("Crédits", "Credits")}</th>
                  <th scope="col" className="px-3 py-2">{t("Prix", "Price")}</th>
                  <th scope="col" className="px-3 py-2">{t("Offre associée", "Associated plan")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                {catalog.credit_add_ons.map((pack) => (
                  <tr key={pack.code}>
                    <th scope="row" className="px-3 py-3 font-mono text-xs font-semibold">{pack.code}</th>
                    <td className="px-3 py-3">
                      <span className="rounded-full bg-amber-50 px-2 py-1 text-[11px] font-semibold text-amber-800 dark:bg-amber-400/10 dark:text-amber-200">{t("Complément", "Add-on")}</span>
                      {pack.credits === 25000 && <span className="sr-only">{t("Ce pack n’est pas l’inclusion mensuelle Professional.", "This pack is not the Professional monthly inclusion.")}</span>}
                    </td>
                    <td className="px-3 py-3 tabular-nums">{compactNumber(pack.credits, locale)}</td>
                    <td className="px-3 py-3 tabular-nums">{cadLabel(pack.price_cad, locale)}</td>
                    <td className="px-3 py-3">{pack.plan_code}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-sm leading-6 text-slate-600 dark:text-slate-300">
            {t(
              "Le pack de 25 000 crédits (credits_25000 et professional_25000) est un complément. Il ne remplace pas les 20 000 crédits inclus chaque mois dans Professional.",
              "The 25,000-credit pack (credits_25000 and professional_25000) is an add-on. It does not replace the 20,000 credits included each month in Professional.",
            )}
          </p>
          {catalog.credit_add_on_aliases.map((alias) => (
            <p key={alias.code} className="text-xs text-slate-500">{alias.code} → {alias.canonical_code} · {t("Complément", "Add-on")}</p>
          ))}
        </div>
      )}
    </section>
  );
}

function companySortValue(company: Company, key: CompanySortKey): string | number {
  if (key === "ai_credits_used") return company.ai_credits_used;
  if (key === "created_at") return company.created_at ? Date.parse(company.created_at) : 0;
  if (key === "last_activity_at") return company.last_activity_at ? Date.parse(company.last_activity_at) : 0;
  if (key === "city") return company.city ?? "";
  if (key === "country") return company.country;
  return company.name;
}

function CompanyDirectory({
  companies,
  allCompanies,
  total,
  page,
  pageCount,
  pageSize,
  search,
  classificationFilter,
  statusFilter,
  countryFilter,
  planFilter,
  accountStatusFilter,
  countries,
  plans,
  accountStatuses,
  sortKey,
  sortAscending,
  updatingCompany,
  locale,
  catalog,
  catalogLoading,
  catalogError,
  onSearch,
  onClassificationFilter,
  onStatusFilter,
  onCountryFilter,
  onPlanFilter,
  onAccountStatusFilter,
  onSort,
  onReset,
  onPageChange,
  onClassificationChange,
  t,
}: {
  companies: Company[];
  allCompanies: Company[];
  total: number;
  page: number;
  pageCount: number;
  pageSize: number;
  search: string;
  classificationFilter: string;
  statusFilter: string;
  countryFilter: string;
  planFilter: string;
  accountStatusFilter: string;
  countries: string[];
  plans: string[];
  accountStatuses: string[];
  sortKey: CompanySortKey;
  sortAscending: boolean;
  updatingCompany: string;
  locale: string;
  catalog: CommercialCatalog | null;
  catalogLoading: boolean;
  catalogError: string;
  onSearch: (value: string) => void;
  onClassificationFilter: (value: string) => void;
  onStatusFilter: (value: string) => void;
  onCountryFilter: (value: string) => void;
  onPlanFilter: (value: string) => void;
  onAccountStatusFilter: (value: string) => void;
  onSort: (key: CompanySortKey) => void;
  onReset: () => void;
  onPageChange: (value: number) => void;
  onClassificationChange: (company: Company, value: Classification) => void;
  t: (french: string, english: string) => string;
}) {
  const number = (value: number) => compactNumber(value, locale);
  const date = (value: string | null | undefined) => value
    ? new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(value))
    : "—";
  const accountLabel = (value: string | undefined) => {
    if (!value) return "—";
    const labels: Record<string, string> = {
      active: t("Actif", "Active"),
      inactive: t("Inactif", "Inactive"),
      suspended: t("Suspendu", "Suspended"),
      archived: t("Archivé", "Archived"),
    };
    return labels[value] ?? value;
  };
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [pendingIds, setPendingIds] = useState<string[] | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [deletionNotice, setDeletionNotice] = useState("");
  const filteredIds = new Set(allCompanies.map((company) => company.id));
  const selected = selectedIds.filter((id) => filteredIds.has(id));
  const allFilteredSelected = allCompanies.length > 0 && allCompanies.every((company) => selected.includes(company.id));
  const pendingCompanies = allCompanies.filter((company) => pendingIds?.includes(company.id));
  const filters = [
    { label: t("Classification", "Classification"), value: classificationFilter, change: onClassificationFilter, options: [["all", t("Toutes", "All")], ["commercial", "Commercial"], ["test", "Test"], ["demo", "Démonstration"], ["to_verify", "À vérifier"]] },
    { label: t("Pays", "Country"), value: countryFilter, change: onCountryFilter, options: [["all", t("Tous les pays", "All countries")], ...countries.map((country) => [country, country])] },
    { label: t("Plan", "Plan"), value: planFilter, change: onPlanFilter, options: [["all", t("Tous les plans", "All plans")], ...plans.map((plan) => [plan, plan])] },
    { label: t("Facturation", "Billing"), value: statusFilter, change: onStatusFilter, options: [["all", t("Tous les états", "All states")], ...Object.entries(statusLabels).map(([key, label]) => [key, label])] },
    { label: t("Statut du compte", "Account status"), value: accountStatusFilter, change: onAccountStatusFilter, options: [["all", t("Tous les statuts de compte", "All account statuses")], ...accountStatuses.map((status) => [status, accountLabel(status)])] },
  ];
  const toggleCompany = (id: string) => {
    setSelectedIds((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  };
  const toggleFiltered = () => {
    setSelectedIds(allFilteredSelected ? [] : allCompanies.map((company) => company.id));
  };
  const askDeletion = (ids: string[]) => {
    setDeletionNotice("");
    setAcknowledged(false);
    setPendingIds(ids);
  };
  const sendDeletion = async () => {
    if (!pendingIds?.length || !acknowledged) return;
    setSubmitting(true);
    try {
      const response = await apiFetch("/api/v1/platform/companies/deletion-requests", {
        method: "POST",
        body: JSON.stringify({ company_ids: pendingIds, confirm: true }),
      });
      if (!response.ok) throw new Error("company_deletion_refused");
      setDeletionNotice(t("Réponse inattendue. Aucune entreprise n'a été retirée.", "Unexpected response. No company was removed."));
    } catch {
      setDeletionNotice(t("Suppression refusée. Aucune entreprise n'a été retirée.", "Deletion refused. No company was removed."));
    } finally {
      setSubmitting(false);
      setPendingIds(null);
      setAcknowledged(false);
    }
  };

  return (
    <>
      <section className="flex flex-col justify-between gap-4 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:flex-row sm:items-end sm:p-8">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-cyan-300"><Building2 size={14} />{t("Administration SaaS", "SaaS administration")}</div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Platform Management</h1>
          <h2 className="mt-2 text-base font-semibold">{t("Gestion des entreprises clientes", "Client company management")}</h2>
          <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">{t("Métadonnées de compte, abonnement et usage SaaS uniquement. Aucun contenu métier privé.", "Account, subscription and SaaS usage metadata only. No private business content.")}</p>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 dark:border-emerald-300/10 dark:bg-emerald-300/[0.05] dark:text-emerald-200"><LockKeyhole size={14} />{t("Accès métier interdit", "Business access denied")}</div>
      </section>

      <CommercialCatalogPanel catalog={catalog} loading={catalogLoading} error={catalogError} locale={locale} t={t} />

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard title={t("Total des entreprises", "Total companies")} value={number(total)} sub={t("Résultats selon les filtres", "Results matching filters")} icon={<Building2 size={18} />} tone="blue" />
        <MetricCard title={t("Commerciales", "Commercial")} value={number(companies.filter((company) => company.classification === "commercial").length)} sub={t("Dans cette page", "On this page")} icon={<Users size={18} />} tone="green" />
        <MetricCard title={t("À vérifier", "To verify")} value={number(companies.filter((company) => company.classification === "to_verify").length)} sub={t("Aucune classification par nom", "Never inferred from name")} icon={<AlertCircle size={18} />} tone="amber" />
        <MetricCard title={t("Allocation IA incluse — période", "Included AI allocation — period")} value={number(companies.reduce((sum, company) => sum + company.ai_credits_used, 0))} sub={t("Exclut la consommation financée par les packs", "Excludes usage funded by credit packs")} icon={<Sparkles size={18} />} tone="violet" />
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div><h2 className="font-semibold">{t("Filtres", "Filters")}</h2><p className="mt-1 text-xs text-slate-500">{t("Recherche et filtres appliqués localement aux métadonnées chargées.", "Search and filters applied locally to loaded metadata.")}</p></div>
          <button type="button" onClick={onReset} className="text-xs font-semibold text-blue-700 hover:underline dark:text-cyan-300">{t("Réinitialiser les filtres", "Reset filters")}</button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(220px,1.4fr)_repeat(5,minmax(120px,1fr))]">
          <label className="relative">
            <span className="sr-only">{t("Rechercher une entreprise", "Search company")}</span>
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input value={search} onChange={(event) => onSearch(event.target.value)} placeholder={t("Rechercher une entreprise…", "Search companies…")} className="h-11 w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 text-sm outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-500/10 dark:border-white/10 dark:bg-white/[0.03] dark:focus:border-cyan-400/50" />
          </label>
          {filters.map((filter) => (
            <label key={filter.label} className="relative">
              <span className="sr-only">{filter.label}</span>
              <select value={filter.value} onChange={(event) => filter.change(event.target.value)} className="h-11 w-full appearance-none rounded-xl border border-slate-200 bg-slate-50 px-3 pr-9 text-sm outline-none focus:border-blue-400 dark:border-white/10 dark:bg-[#0b192a] dark:focus:border-cyan-400/50">
                {filter.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <ChevronDown size={14} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-500" />
            </label>
          ))}
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4 dark:border-white/[0.07] sm:px-6">
          <div>
            <h2 className="font-semibold">{number(total)} {t("entreprises clientes", "client companies")}</h2>
            <p className="mt-1 text-xs text-slate-500">{t("Une catégorie « À vérifier » est attribuée par défaut jusqu’à validation explicite.", "“To verify” is the default until explicit review.")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" disabled={!selected.length || submitting} onClick={() => askDeletion(selected)} className="rounded-lg border border-red-200 px-3 py-2 text-xs font-semibold text-red-700 disabled:opacity-40 dark:border-red-300/20 dark:text-red-200">{t("Demander la suppression du groupe", "Request group deletion")} ({selected.length})</button>
            <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600 dark:bg-white/[0.05] dark:text-slate-300">{t("Page", "Page")} {page} / {pageCount}</span>
          </div>
        </div>
        {deletionNotice && <p role="alert" className="border-b border-red-200 bg-red-50 px-5 py-3 text-sm text-red-800 dark:border-red-300/20 dark:bg-red-400/10 dark:text-red-100">{deletionNotice}</p>}
        <div className="overflow-x-auto">
          <table aria-label={t("Entreprises clientes", "Client companies")} className="w-full min-w-[1480px] text-left text-sm">
            <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500 dark:bg-white/[0.025] dark:text-slate-400">
              <tr>
                <th scope="col" className="px-4 py-3">
                  <input type="checkbox" aria-label={t("Sélectionner les entreprises filtrées", "Select the filtered companies")} checked={allFilteredSelected} disabled={!allCompanies.length} onChange={toggleFiltered} />
                </th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("name")} className="flex items-center gap-1 font-bold">{t("Entreprise", "Company")}{sortKey === "name" && <span aria-label={sortAscending ? "A à Z" : "Z à A"}>{sortAscending ? "↑" : "↓"}</span>}</button></th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("country")} className="font-bold">{t("Pays", "Country")}{sortKey === "country" && (sortAscending ? " ↑" : " ↓")}</button></th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("city")} className="font-bold">{t("Ville", "City")}{sortKey === "city" && (sortAscending ? " ↑" : " ↓")}</button></th>
                <th scope="col" className="px-4 py-3">{t("Secteur", "Sector")}</th>
                <th scope="col" className="px-4 py-3">{t("Plan", "Plan")}</th>
                <th scope="col" className="px-4 py-3">{t("Statut", "Status")}</th>
                <th scope="col" className="px-4 py-3">{t("Facturation", "Billing")}</th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("created_at")} className="font-bold">{t("Inscription", "Signup")}{sortKey === "created_at" && (sortAscending ? " ↑" : " ↓")}</button></th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("last_activity_at")} className="font-bold">{t("Dernière activité", "Last activity")}{sortKey === "last_activity_at" && (sortAscending ? " ↑" : " ↓")}</button></th>
                <th scope="col" className="px-4 py-3"><button type="button" onClick={() => onSort("ai_credits_used")} className="font-bold">{t("Crédits IA", "AI credits")}{sortKey === "ai_credits_used" && (sortAscending ? " ↑" : " ↓")}</button></th>
                <th scope="col" className="px-4 py-3">{t("Modules activés", "Enabled modules")}</th>
                <th scope="col" className="px-4 py-3">{t("Classification", "Classification")}</th>
                <th scope="col" className="px-4 py-3">{t("Demande", "Request")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
              {companies.map((company) => {
                const modules = company.enabled_modules ?? [];
                return (
                <tr key={company.id} className="transition hover:bg-blue-50/40 dark:hover:bg-white/[0.02]">
                  <td className="px-4 py-4"><input type="checkbox" aria-label={`${t("Sélectionner", "Select")} ${company.name}`} checked={selected.includes(company.id)} onChange={() => toggleCompany(company.id)} /></td>
                  <td className="px-4 py-4"><div className="font-semibold">{company.name}</div><div className="mt-1 font-mono text-[10px] text-slate-400">{company.id.slice(0, 8)}</div></td>
                  <td className="px-4 py-4 text-slate-600 dark:text-slate-300">{company.country || "—"}</td>
                  <td className="px-4 py-4 text-slate-600 dark:text-slate-300">{company.city || "—"}</td>
                  <td className="px-4 py-4 text-slate-600 dark:text-slate-300">{isCompanySectorCode(company.sector_code) ? companySectorLabel(company.sector_code, locale) : company.sector || "—"}</td>
                  <td className="px-4 py-4"><span className="rounded-lg bg-blue-50 px-2 py-1 text-xs font-semibold text-blue-700 dark:bg-blue-400/10 dark:text-blue-200">{company.plan}</span></td>
                  <td className="px-4 py-4 text-slate-600 dark:text-slate-300">{accountLabel(company.account_status)}</td>
                  <td className="px-4 py-4"><StatusBadge status={company.billing_status} /></td>
                  <td className="px-4 py-4 text-xs text-slate-500">{date(company.created_at)}</td>
                  <td className="px-4 py-4 text-xs text-slate-500">{company.last_activity_at ? date(company.last_activity_at) : t("Non enregistrée", "Not recorded")}</td>
                  <td className="px-4 py-4 tabular-nums">{number(company.ai_credits_used)}</td>
                  <td className="px-4 py-4 text-xs text-slate-600 dark:text-slate-300">{modules.length ? modules.join(", ") : t("Aucun module enregistré", "No recorded module")}</td>
                  <td className="px-4 py-4">
                    <label>
                      <span className="sr-only">{t("Classification de", "Classification for")} {company.name}</span>
                      <select
                        disabled={updatingCompany === company.id}
                        value={company.classification}
                        onChange={(event) => void onClassificationChange(company, event.target.value as Classification)}
                        className="max-w-[150px] rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-semibold disabled:opacity-50 dark:border-white/10 dark:bg-[#0b192a]"
                      >
                        {(Object.keys(classificationLabels) as Classification[]).map((key) => <option key={key} value={key}>{classificationLabels[key]}</option>)}
                      </select>
                    </label>
                  </td>
                  <td className="px-4 py-4">
                    <button type="button" onClick={() => askDeletion([company.id])} className="rounded-lg border border-red-200 px-2 py-1.5 text-xs font-semibold text-red-700 dark:border-red-300/20 dark:text-red-200">{t("Demander la suppression de", "Request deletion of")} {company.name}</button>
                  </td>
                </tr>
                );
              })}
              {!companies.length && <tr><td colSpan={14} className="px-5 py-12 text-center text-sm text-slate-500">{t("Aucune entreprise ne correspond à ces filtres.", "No companies match these filters.")}</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-5 py-4 dark:border-white/[0.07] sm:px-6">
          <p className="text-xs text-slate-500">{total ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} ${t("sur", "of")} ${total}` : t("Aucun résultat", "No results")}</p>
          <div className="flex items-center gap-2">
            <button type="button" disabled={page <= 1} onClick={() => onPageChange(page - 1)} aria-label={t("Page précédente", "Previous page")} className="flex size-9 items-center justify-center rounded-lg border border-slate-200 disabled:opacity-40 dark:border-white/10"><ChevronLeft size={16} /></button>
            <span className="min-w-16 text-center text-xs tabular-nums">{page} / {pageCount}</span>
            <button type="button" disabled={page >= pageCount} onClick={() => onPageChange(page + 1)} aria-label={t("Page suivante", "Next page")} className="flex size-9 items-center justify-center rounded-lg border border-slate-200 disabled:opacity-40 dark:border-white/10"><ChevronRight size={16} /></button>
          </div>
        </div>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
          <div className="flex items-center gap-3"><div className="flex size-10 items-center justify-center rounded-xl bg-red-50 text-red-600 dark:bg-red-400/10 dark:text-red-300"><AlertCircle size={18} /></div><div><h2 className="font-semibold">{t("Actions destructives", "Destructive actions")}</h2><p className="text-xs text-slate-500">{t("La confirmation envoie une demande. Le serveur la refuse.", "Confirmation sends a request. The server refuses it.")}</p></div></div>
          <p className="mt-3 text-xs leading-5 text-slate-500">{t("Aucune entreprise n'est supprimée, archivée ou nettoyée depuis cet écran, même après confirmation.", "No company is deleted, archived or cleaned from this screen, even after confirmation.")}</p>
        </article>
        <article className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/[0.07] dark:bg-[#0b192a]">
          <div className="flex items-center gap-3"><div className="flex size-10 items-center justify-center rounded-xl bg-cyan-50 text-cyan-700 dark:bg-cyan-400/10 dark:text-cyan-200"><Database size={18} /></div><div><h2 className="font-semibold">{t("Portée des données", "Data scope")}</h2><p className="text-xs text-slate-500">{t("Inventaire administratif SaaS", "SaaS administrative inventory")}</p></div></div>
          <p className="mt-3 text-xs leading-5 text-slate-500">{t("Les courriels, documents, données comptables, journaux opérationnels métier et contenus IA des entreprises ne sont ni chargés ni exportés.", "Company emails, documents, accounting data, business-operation logs and AI content are neither loaded nor exported.")}</p>
        </article>
      </section>
      {pendingIds && (
        <div role="dialog" aria-modal="true" aria-labelledby="company-deletion-title" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4">
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-white/10 dark:bg-[#0b192a]">
            <h2 id="company-deletion-title" className="text-lg font-semibold">{t("Confirmer la demande de suppression", "Confirm the deletion request")}</h2>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{t("Cette confirmation n'autorise aucune suppression. Le serveur refuse la demande et les entreprises restent en place.", "This confirmation does not authorize deletion. The server refuses the request and the companies stay in place.")}</p>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
              {pendingCompanies.map((company) => <li key={company.id}>{company.name}</li>)}
            </ul>
            <label className="mt-4 flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />
              <span>{t("Je confirme l'envoi de cette demande de suppression", "I confirm sending this deletion request")}</span>
            </label>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => { setPendingIds(null); setAcknowledged(false); }} className="rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-white/10">{t("Annuler", "Cancel")}</button>
              <button type="button" disabled={!acknowledged || submitting} onClick={() => void sendDeletion()} className="rounded-lg bg-red-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{t("Envoyer la demande", "Send the request")}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function MetricCard({
  title,
  value,
  sub,
  icon,
  tone,
}: {
  title: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
  tone: "blue" | "cyan" | "green" | "violet" | "amber";
}) {
  const colors = {
    blue: "bg-blue-50 text-blue-600 dark:bg-blue-400/10 dark:text-blue-300",
    cyan: "bg-cyan-50 text-cyan-700 dark:bg-cyan-400/10 dark:text-cyan-200",
    green: "bg-emerald-50 text-emerald-700 dark:bg-emerald-400/10 dark:text-emerald-300",
    violet: "bg-violet-50 text-violet-700 dark:bg-violet-400/10 dark:text-violet-300",
    amber: "bg-amber-50 text-amber-700 dark:bg-amber-400/10 dark:text-amber-300",
  };
  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a]">
      <div className="mb-4 flex items-center justify-between">
        <span className="text-xs font-medium text-slate-500 dark:text-slate-400">{title}</span>
        <span className={`flex size-9 items-center justify-center rounded-xl ${colors[tone]}`}>{icon}</span>
      </div>
      <p className="break-words text-2xl font-bold tracking-tight sm:text-3xl">{value}</p>
      <p className="mt-2 flex items-center gap-1 text-[11px] text-slate-500 dark:text-slate-400"><span className="size-1.5 rounded-full bg-slate-400" />{sub}</p>
    </article>
  );
}

function SmallMetric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 dark:border-white/[0.06] dark:bg-white/[0.025]"><p className="text-[11px] text-slate-500">{label}</p><p className="mt-1 text-sm font-semibold">{value}</p></div>;
}

function EmptyState({ icon, title, body }: { icon: React.ReactNode; title: string; body: string }) {
  return <div className="flex min-h-40 flex-col items-center justify-center rounded-2xl border border-dashed border-slate-200 bg-slate-50/60 px-5 py-7 text-center dark:border-white/10 dark:bg-white/[0.015]"><div className="mb-3 flex size-11 items-center justify-center rounded-2xl bg-slate-100 text-slate-500 dark:bg-white/[0.05] dark:text-slate-400">{icon}</div><h3 className="text-sm font-semibold">{title}</h3><p className="mt-2 max-w-lg text-xs leading-5 text-slate-500 dark:text-slate-400">{body}</p></div>;
}

function CompanyFact({ label, value }: { label: string; value: string }) {
  return <div className="flex items-start justify-between gap-4 border-b border-slate-200 py-2 text-sm last:border-0 dark:border-white/10"><span className="text-slate-500">{label}</span><span className="text-right font-semibold">{value || "—"}</span></div>;
}

function HealthRow({ label, value, positive = false }: { label: string; value: string; positive?: boolean }) {
  return <div className="flex items-center justify-between border-t border-slate-100 py-3 text-xs dark:border-white/[0.05]"><span className="text-slate-500 dark:text-slate-400">{label}</span><span className={`font-semibold ${positive ? "text-emerald-700 dark:text-emerald-300" : "text-slate-500 dark:text-slate-400"}`}>{value}</span></div>;
}

function SourceCard({
  label,
  values,
  locale,
  negative = false,
  emptyLabel,
}: {
  label: string;
  values: CurrencyAmount[];
  locale: string;
  negative?: boolean;
  emptyLabel?: string;
}) {
  return <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-white/[0.06] dark:bg-white/[0.025]"><p className="text-[11px] text-slate-500">{label}</p>{values.length ? values.map((value) => <p key={value.currency} className={`mt-2 text-sm font-semibold tabular-nums ${negative ? "text-red-600 dark:text-red-300" : ""}`}>{negative ? "−" : ""}{amountLabel(value, locale)}</p>) : <p className="mt-2 text-xs font-medium text-slate-600 dark:text-slate-300">{emptyLabel ?? "—"}</p>}</div>;
}

function StatusBadge({ status }: { status: string }) {
  const positive = ["active", "trialing"].includes(status);
  const warning = ["past_due", "unpaid"].includes(status);
  const label = statusLabels[status] ?? status;
  const style = positive
    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-400/10 dark:text-emerald-300"
    : warning
      ? "bg-amber-50 text-amber-700 dark:bg-amber-400/10 dark:text-amber-300"
      : "bg-slate-100 text-slate-600 dark:bg-white/[0.06] dark:text-slate-300";
  return <span className={`whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-semibold ${style}`}>{label}</span>;
}
