"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import {
  AlertTriangle,
  BarChart3,
  Building2,
  ChevronsLeft,
  ChevronsRight,
  CircleDollarSign,
  CreditCard,
  FileText,
  Globe2,
  LifeBuoy,
  LockKeyhole,
  LogOut,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Wallet,
  X,
} from "lucide-react";

export type PlatformView =
  | "mission"
  | "command"
  | "management"
  | "subscriptions"
  | "credits"
  | "billing"
  | "support"
  | "incidents"
  | "infrastructure"
  | "security"
  | "reports"
  | "settings";

export type SyncState = "loading" | "synced" | "error";

type Translate = (french: string, english: string) => string;

interface NavItem {
  view: PlatformView;
  label: string;
  icon: ReactNode;
}

interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export function platformNavGroups(t: Translate): NavGroup[] {
  return [
    {
      id: "owner",
      label: "Owner Console",
      items: [
        { view: "mission", label: "Global Mission Control", icon: <Globe2 size={18} aria-hidden="true" /> },
        { view: "command", label: "PMC Command", icon: <CircleDollarSign size={18} aria-hidden="true" /> },
      ],
    },
    {
      id: "admin",
      label: "Platform Admin",
      items: [
        { view: "management", label: "Platform Management", icon: <Building2 size={18} aria-hidden="true" /> },
        { view: "subscriptions", label: t("Abonnements", "Subscriptions"), icon: <CreditCard size={18} aria-hidden="true" /> },
        { view: "credits", label: t("Crédits IA", "AI credits"), icon: <Sparkles size={18} aria-hidden="true" /> },
        { view: "billing", label: t("Facturation et paiements", "Billing and payments"), icon: <Wallet size={18} aria-hidden="true" /> },
      ],
    },
    {
      id: "ops",
      label: t("Opérations", "Operations"),
      items: [
        { view: "support", label: t("Support", "Support"), icon: <LifeBuoy size={18} aria-hidden="true" /> },
        { view: "incidents", label: t("Incidents", "Incidents"), icon: <AlertTriangle size={18} aria-hidden="true" /> },
        { view: "infrastructure", label: t("Infrastructure", "Infrastructure"), icon: <Server size={18} aria-hidden="true" /> },
        { view: "security", label: t("Sécurité", "Security"), icon: <ShieldCheck size={18} aria-hidden="true" /> },
        { view: "reports", label: t("Rapports", "Reports"), icon: <BarChart3 size={18} aria-hidden="true" /> },
        { view: "settings", label: t("Paramètres admin", "Admin settings"), icon: <Settings size={18} aria-hidden="true" /> },
      ],
    },
  ];
}

function NavList({
  groups,
  view,
  onSelect,
  labelClass,
  groupLabelClass,
  itemClass,
  collapsed,
}: {
  groups: NavGroup[];
  view: PlatformView;
  onSelect: (view: PlatformView) => void;
  labelClass: string;
  groupLabelClass: string;
  itemClass: string;
  collapsed?: boolean;
}) {
  return (
    <>
      {groups.map((group) => (
        <div key={group.id} role="group" aria-label={group.label} className="space-y-1">
          <p className={`px-3 pb-1 pt-3 text-[11px] font-bold uppercase tracking-[0.16em] text-slate-400 ${groupLabelClass}`}>{group.label}</p>
          {group.items.map((item) => {
            const active = view === item.view;
            return (
              <button
                key={item.view}
                type="button"
                title={item.label}
                aria-label={item.label}
                onClick={() => onSelect(item.view)}
                aria-current={active ? "page" : undefined}
                data-collapsed={collapsed ? "true" : "false"}
                className={`flex min-h-11 w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition ${itemClass} ${
                  active
                    ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-cyan-200"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-white/[0.04]"
                }`}
              >
                <span className="shrink-0" aria-hidden="true">{item.icon}</span>
                <span className={labelClass}>{item.label}</span>
              </button>
            );
          })}
        </div>
      ))}
    </>
  );
}

function Brand({ compactClass = "" }: { compactClass?: string }) {
  return (
    <div className="flex items-center gap-3 px-2">
      <div className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 to-blue-600 text-white shadow-lg shadow-blue-950/30" aria-hidden="true">
        <ShieldCheck size={23} />
      </div>
      <div className={compactClass}>
        <p className="text-sm font-bold tracking-tight">AVENQO</p>
        <p className="text-xs text-slate-500 dark:text-slate-400">Super Admin</p>
      </div>
    </div>
  );
}

/** Tablet shows an icon rail; desktop shows the full sidebar unless the owner collapses it. */
export function PlatformSidebar({
  view,
  collapsed,
  onSelect,
  onToggleCollapsed,
  t,
}: {
  view: PlatformView;
  collapsed: boolean;
  onSelect: (view: PlatformView) => void;
  onToggleCollapsed: () => void;
  t: Translate;
}) {
  const hideOnCompact = collapsed ? "sr-only" : "md:sr-only lg:not-sr-only";
  return (
    <aside
      data-testid="platform-sidebar"
      data-collapsed={collapsed ? "true" : "false"}
      aria-label={t("Barre latérale Super Admin", "Super Admin sidebar")}
      className={`sticky top-0 hidden h-screen shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white px-3 py-5 dark:border-white/[0.07] dark:bg-[#091525] md:flex md:w-[84px] ${
        collapsed ? "lg:w-[84px]" : "lg:w-[272px]"
      }`}
    >
      <Brand compactClass={hideOnCompact} />
      <nav aria-label={t("Navigation plateforme", "Platform navigation")} className="mt-5 space-y-1">
        <NavList
          groups={platformNavGroups(t)}
          view={view}
          onSelect={onSelect}
          labelClass={`truncate ${hideOnCompact}`}
          groupLabelClass={collapsed ? "sr-only" : "md:sr-only lg:not-sr-only"}
          itemClass={collapsed ? "justify-center" : "md:justify-center lg:justify-start"}
          collapsed={collapsed}
        />
      </nav>
      <div className="mt-auto space-y-3 pt-5">
        <div className={`rounded-2xl border border-emerald-200 bg-emerald-50 p-4 dark:border-emerald-400/15 dark:bg-emerald-400/[0.06] ${collapsed ? "hidden" : "hidden lg:block"}`}>
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
            <LockKeyhole size={15} aria-hidden="true" />
            {t("Périmètre sécurisé", "Protected scope")}
          </div>
          <p className="text-xs leading-5 text-emerald-900/70 dark:text-slate-400">
            {t("Métadonnées SaaS uniquement. Aucun accès aux données métier des clients.", "SaaS metadata only. No access to customer business data.")}
          </p>
        </div>
        <button
          type="button"
          onClick={onToggleCollapsed}
          aria-expanded={!collapsed}
          aria-controls="platform-sidebar-labels"
          aria-label={collapsed ? t("Déplier la navigation", "Expand navigation") : t("Replier la navigation", "Collapse navigation")}
          className="hidden min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:border-blue-300 hover:text-blue-600 dark:border-white/10 dark:text-slate-300 lg:flex"
        >
          {collapsed ? <ChevronsRight size={16} aria-hidden="true" /> : <ChevronsLeft size={16} aria-hidden="true" />}
          <span className={collapsed ? "sr-only" : ""} id="platform-sidebar-labels">{t("Replier", "Collapse")}</span>
        </button>
      </div>
    </aside>
  );
}

/** Phone drawer: full labels for every admin section, closed by selection, Escape or backdrop. */
export function MobileNavDrawer({
  open,
  view,
  onSelect,
  onClose,
  onLogout,
  extra,
  t,
}: {
  extra?: ReactNode;
  open: boolean;
  view: PlatformView;
  onSelect: (view: PlatformView) => void;
  onClose: () => void;
  onLogout: () => void;
  t: Translate;
}) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    previouslyFocused.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const focusable = panelRef.current.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      previouslyFocused.current?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 md:hidden"
      role="dialog"
      aria-modal="true"
      aria-label={t("Menu Super Admin", "Super Admin menu")}
      aria-describedby={titleId}
    >
      <button type="button" aria-label={t("Fermer le menu", "Close menu")} onClick={onClose} className="absolute inset-0 bg-slate-950/60" tabIndex={-1} />
      <div
        ref={panelRef}
        className="relative flex h-full w-[min(20rem,88vw)] flex-col overflow-y-auto border-r border-white/10 bg-white px-3 py-5 shadow-2xl dark:bg-[#091525]"
      >
        <div className="flex items-center justify-between gap-3">
          <Brand />
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label={t("Fermer le menu", "Close menu")}
            className="flex size-11 items-center justify-center rounded-xl border border-slate-200 text-slate-600 dark:border-white/10 dark:text-slate-300"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <p id={titleId} className="mt-3 px-2 text-xs text-slate-500 dark:text-slate-400">
          {t("Toutes les sections admin, libellés complets", "Every admin section with full labels")}
        </p>
        <nav aria-label={t("Navigation mobile", "Mobile navigation")} className="mt-2 space-y-1">
          <NavList
            groups={platformNavGroups(t)}
            view={view}
            onSelect={(next) => { onSelect(next); onClose(); }}
            labelClass=""
            groupLabelClass=""
            itemClass=""
          />
        </nav>
        {extra && <div className="mt-6 flex items-center gap-3 px-3 text-sm text-slate-600 dark:text-slate-300">{extra}</div>}
        <button
          type="button"
          onClick={onLogout}
          className="mt-4 flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium text-slate-600 hover:bg-red-50 hover:text-red-600 dark:text-slate-300 dark:hover:bg-red-400/10"
        >
          <LogOut size={18} aria-hidden="true" />
          {t("Déconnexion", "Sign out")}
        </button>
        <p className="mt-4 flex items-start gap-2 px-3 text-xs leading-5 text-slate-500">
          <FileText size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          {t("Métadonnées SaaS uniquement. Aucun accès aux données métier des clients.", "SaaS metadata only. No access to customer business data.")}
        </p>
      </div>
    </div>
  );
}

/** Claims synchronization only after the overview payload actually loaded. */
export function SyncBadge({ state, updatedAt, t }: { state: SyncState; updatedAt: string; t: Translate }) {
  const styles: Record<SyncState, string> = {
    synced: "border-emerald-300/70 bg-emerald-50 text-emerald-700 dark:border-emerald-400/20 dark:bg-emerald-400/[0.07] dark:text-emerald-300",
    loading: "border-slate-300/70 bg-slate-50 text-slate-600 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-300",
    error: "border-red-300/70 bg-red-50 text-red-700 dark:border-red-400/25 dark:bg-red-400/[0.08] dark:text-red-200",
  };
  const dot: Record<SyncState, string> = {
    synced: "bg-emerald-500",
    loading: "animate-pulse bg-slate-400",
    error: "bg-red-500",
  };
  const label = state === "synced"
    ? t("Synchronisé", "Synced")
    : state === "loading"
      ? t("Synchronisation…", "Syncing…")
      : t("Non synchronisé", "Not synced");
  return (
    <div
      aria-live="polite"
      data-testid="platform-sync-state"
      data-sync-state={state}
      title={state === "synced" ? updatedAt : undefined}
      className={`flex items-center gap-2 whitespace-nowrap rounded-full border px-2.5 py-1.5 text-xs font-semibold ${styles[state]}`}
    >
      <span className={`size-2 shrink-0 rounded-full ${dot[state]}`} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
