"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ChevronsLeft,
  ChevronsRight,
  CircleDollarSign,
  CreditCard,
  Crown,
  FileText,
  Globe2,
  LayoutDashboard,
  LogOut,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Wallet,
  X,
} from "lucide-react";
import { BrandMark } from "./mission-control/brand-mark";

export type PlatformView =
  | "mission"
  | "notifications"
  | "atlas"
  | "command"
  | "ceo"
  | "management"
  | "subscriptions"
  | "credits"
  | "billing"
  | "incidents"
  | "infrastructure"
  | "security"
  | "reports"
  | "settings";

export type SyncState = "loading" | "synced" | "error";

type Translate = (french: string, english: string) => string;

export type SystemTone = "ok" | "warn" | "bad" | "muted";

interface NavItem {
  view: PlatformView;
  label: string;
  icon: ReactNode;
}

export function platformNavItems(t: Translate): NavItem[] {
  return [
    { view: "mission", label: "Mission Control", icon: <LayoutDashboard aria-hidden="true" /> },
    { view: "notifications", label: t("Notifications", "Notifications"), icon: <Bell aria-hidden="true" /> },
    { view: "atlas", label: "Global Atlas", icon: <Globe2 aria-hidden="true" /> },
    { view: "command", label: "PMC Command", icon: <CircleDollarSign aria-hidden="true" /> },
    { view: "ceo", label: t("Commandement Avenqo", "Avenqo Command"), icon: <Crown aria-hidden="true" /> },
    { view: "subscriptions", label: t("Abonnements", "Subscriptions"), icon: <CreditCard aria-hidden="true" /> },
    { view: "management", label: t("Entreprises", "Companies"), icon: <Building2 aria-hidden="true" /> },
    { view: "billing", label: t("Facturation SaaS", "SaaS billing"), icon: <Wallet aria-hidden="true" /> },
    { view: "credits", label: t("Crédits IA", "AI credits"), icon: <Sparkles aria-hidden="true" /> },
    { view: "infrastructure", label: t("Infrastructure", "Infrastructure"), icon: <Server aria-hidden="true" /> },
    { view: "security", label: t("Sécurité et accès", "Security and access"), icon: <ShieldCheck aria-hidden="true" /> },
    { view: "incidents", label: t("Incidents et santé", "Incidents and health"), icon: <AlertTriangle aria-hidden="true" /> },
    { view: "reports", label: t("Rapports", "Reports"), icon: <BarChart3 aria-hidden="true" /> },
    { view: "settings", label: t("Paramètres PMC", "PMC settings"), icon: <Settings aria-hidden="true" /> },
  ];
}

function NavList({ items, view, onSelect }: { items: NavItem[]; view: PlatformView; onSelect: (view: PlatformView) => void }) {
  return (
    <>
      {items.map((item) => (
        <button
          key={item.view}
          type="button"
          title={item.label}
          aria-label={item.label}
          onClick={() => onSelect(item.view)}
          aria-current={view === item.view ? "page" : undefined}
          className="mc-nav-item"
        >
          {item.icon}
          <span className="mc-nav-label">{item.label}</span>
        </button>
      ))}
    </>
  );
}

export function Brand({ showTagline = true }: { showTagline?: boolean }) {
  return (
    <div className="mc-brand">
      <BrandMark />
      <div>
        <p className="mc-brand-word">AVENQO</p>
        {showTagline && <p className="mc-brand-tag">AI for a smarter tomorrow</p>}
      </div>
    </div>
  );
}

/** Status of the platform shown in the sidebar card. It mirrors the computed health checks, never a fixed claim. */
export function SystemCard({ tone, label, t }: { tone: SystemTone; label: string; t: Translate }) {
  return (
    <div className="mc-platform-card" data-testid="platform-system-card">
      <div className="mc-platform-head">
        <span className="mc-crown" aria-hidden="true"><Crown /></span>
        <div>
          <p className="mc-platform-title">AVENQO Platform</p>
          <p className="mc-platform-sub">PMC Solutions AI</p>
        </div>
      </div>
      <p className="mc-status-line" role="status" aria-label={t("État du système", "System status")}>
        <span className="mc-dot" data-tone={tone} aria-hidden="true" />
        {label}
      </p>
    </div>
  );
}

/** Tablet shows an icon rail; desktop shows the full sidebar unless the owner collapses it. */
export function PlatformSidebar({
  view,
  collapsed,
  onSelect,
  onToggleCollapsed,
  systemTone,
  systemLabel,
  t,
}: {
  view: PlatformView;
  collapsed: boolean;
  onSelect: (view: PlatformView) => void;
  onToggleCollapsed: () => void;
  systemTone: SystemTone;
  systemLabel: string;
  t: Translate;
}) {
  return (
    <aside
      data-testid="platform-sidebar"
      data-collapsed={collapsed ? "true" : "false"}
      aria-label={t("Barre latérale Super Admin", "Super Admin sidebar")}
      className="mc-sidebar"
    >
      <Brand />
      <p className="mc-role-pill">PMC · Super Admin</p>
      <nav aria-label={t("Navigation plateforme", "Platform navigation")} className="mc-nav">
        <NavList items={platformNavItems(t)} view={view} onSelect={onSelect} />
      </nav>
      <div className="mc-sidebar-spacer" />
      <SystemCard tone={systemTone} label={systemLabel} t={t} />
      <button
        type="button"
        onClick={onToggleCollapsed}
        aria-expanded={!collapsed}
        aria-controls="platform-sidebar-labels"
        aria-label={collapsed ? t("Déplier la navigation", "Expand navigation") : t("Replier la navigation", "Collapse navigation")}
        className="mc-ghost-btn mc-collapse"
      >
        {collapsed ? <ChevronsRight size={16} aria-hidden="true" /> : <ChevronsLeft size={16} aria-hidden="true" />}
        <span id="platform-sidebar-labels">{collapsed ? t("Déplier", "Expand") : t("Replier", "Collapse")}</span>
      </button>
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
    <div className="mc-drawer" role="dialog" aria-modal="true" aria-label={t("Menu Super Admin", "Super Admin menu")} aria-describedby={titleId}>
      <button type="button" aria-label={t("Fermer le menu", "Close menu")} onClick={onClose} className="mc-drawer-scrim" tabIndex={-1} />
      <div ref={panelRef} className="mc-drawer-panel">
        <div className="mc-drawer-head">
          <Brand />
          <button ref={closeRef} type="button" onClick={onClose} aria-label={t("Fermer le menu", "Close menu")} className="mc-iconbtn">
            <X aria-hidden="true" />
          </button>
        </div>
        <p id={titleId} className="mc-note">{t("Toutes les sections admin, libellés complets", "Every admin section with full labels")}</p>
        <nav aria-label={t("Navigation mobile", "Mobile navigation")} className="mc-nav">
          <NavList items={platformNavItems(t)} view={view} onSelect={(next) => { onSelect(next); onClose(); }} />
        </nav>
        {extra && <div className="mc-drawer-extra">{extra}</div>}
        <button type="button" onClick={onLogout} className="mc-nav-item">
          <LogOut aria-hidden="true" />
          <span className="mc-nav-label">{t("Déconnexion", "Sign out")}</span>
        </button>
        <p className="mc-note mc-drawer-note">
          <FileText size={14} aria-hidden="true" />
          {t("Métadonnées SaaS uniquement. Aucun accès aux données métier des clients.", "SaaS metadata only. No access to customer business data.")}
        </p>
      </div>
    </div>
  );
}

/** Claims synchronization only after the overview payload actually loaded. */
export function SyncBadge({ state, updatedAt, t }: { state: SyncState; updatedAt: string; t: Translate }) {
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
      className="mc-sync"
    >
      <span className="mc-dot" data-tone={state === "synced" ? "ok" : state === "loading" ? "muted" : "bad"} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
