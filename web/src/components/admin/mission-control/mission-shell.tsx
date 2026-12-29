"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Activity, Bell, ChevronDown, Languages, LogOut, Menu, RefreshCw, Search, ShieldCheck, Users2, Webhook } from "lucide-react";
import { MissionThemePicker } from "./mission-theme-picker";
import { RegionLanguageSelector } from "@/components/region-language-selector";
import { LOCALES } from "@/lib/i18n/locales";
import type { PlatformNotification } from "../platform-types";
import { Brand, SyncBadge, type SyncState } from "../platform-navigation";
import { CosmicBackdrop } from "./cosmic-backdrop";
import type { Translate } from "./mission-panels";
import type { AvailabilitySummary } from "./pmc-metrics";
import "./mission-control.css";

export function MissionFrame({ sidebar, drawer, header, footer, children }: {
  sidebar: ReactNode;
  drawer: ReactNode;
  header: ReactNode;
  footer: ReactNode;
  children: ReactNode;
}) {
  return (
    <main className="mc-root" data-testid="mission-root">
      <CosmicBackdrop />
      <div className="mc-frame">
        {sidebar}
        {drawer}
        <div className="mc-main">
          {header}
          {children}
        </div>
        {footer}
      </div>
    </main>
  );
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "A") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

const DAY = 86_400_000;

function commercialNotificationLabel(type: PlatformNotification["event_type"], t: Translate): string {
  switch (type) {
    case "company_registered": return t("Entreprise inscrite", "Company registered");
    case "trial_activated": return t("Essai activé", "Trial activated");
    case "trial_expired": return t("Essai terminé", "Trial expired");
    case "payment_succeeded": return t("Paiement réussi", "Payment succeeded");
    case "payment_failed": return t("Paiement échoué", "Payment failed");
    case "subscription_renewed": return t("Abonnement renouvelé", "Subscription renewed");
    case "subscription_cancelled": return t("Abonnement annulé", "Subscription cancelled");
    case "subscription_changed": return t("Abonnement modifié", "Subscription changed");
    default: return t("Abonnement créé", "Subscription created");
  }
}


export function MissionTopbar({
  search,
  onSearch,
  onSearchSubmit,
  syncState,
  updatedAt,
  notifications,
  notificationError,
  onOpenNotification,
  onRefresh,
  loading,
  onOpenMenu,
  menuOpen,
  profileName,
  profileRole,
  onLogout,
  themeControl,
  onOpenSettings,
  t,
  locale,
}: {
  search: string;
  onSearch: (value: string) => void;
  onSearchSubmit: () => void;
  syncState: SyncState;
  updatedAt: string;
  notifications: PlatformNotification[];
  notificationError: string;
  onOpenNotification: (notification: PlatformNotification) => void;
  onRefresh: () => void;
  loading: boolean;
  onOpenMenu: () => void;
  menuOpen: boolean;
  profileName: string;
  profileRole: string;
  onLogout: () => void;
  themeControl: ReactNode;
  onOpenSettings: () => void;
  t: Translate;
  locale: string;
}) {
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [clock, setClock] = useState(() => Date.now());
  const searchRef = useRef<HTMLInputElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 60_000);
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchRef.current?.focus();
      }
      if (event.key === "Escape") {
        setNotificationsOpen(false);
        setProfileOpen(false);
      }
    };
    const onPointer = (event: PointerEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setNotificationsOpen(false);
        setProfileOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, []);

  const recent = notifications.filter((notification) => clock - Date.parse(notification.created_at) < DAY).length;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSearchSubmit();
  };
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short" });

  return (
    <header className="mc-topbar" ref={popoverRef}>
      <button type="button" className="mc-menu-btn" onClick={onOpenMenu} aria-label={t("Ouvrir le menu", "Open menu")} aria-expanded={menuOpen}>
        <Menu size={20} aria-hidden="true" />
      </button>
      <span className="mc-brand-mobile"><Brand showTagline={false} /></span>
      <form className="mc-search" role="search" onSubmit={submit}>
        <Search aria-hidden="true" />
        <input
          ref={searchRef}
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          aria-label={t("Rechercher dans le PMC", "Search the PMC")}
          placeholder={t("Rechercher une entreprise, un plan, un module…", "Search a company, plan or module…")}
        />
        <span className="mc-kbd" aria-hidden="true">Ctrl K</span>
      </form>
      <div className="mc-topbar-right">
        <span className="mc-hide-md"><SyncBadge state={syncState} updatedAt={updatedAt} t={t} /></span>
        <span className="mc-region-slot mc-hide-sm"><RegionLanguageSelector appearance="app" /></span>
        <span className="mc-theme-slot">{themeControl}</span>
        <MissionThemePicker locale={locale} t={t} onOpenSettings={onOpenSettings} />
        <div style={{ position: "relative" }}>
          <button
            type="button"
            className="mc-iconbtn"
            onClick={() => { setNotificationsOpen((open) => !open); setProfileOpen(false); }}
            aria-label={t("Historique des notifications", "Notification history")}
            aria-expanded={notificationsOpen}
          >
            <Bell aria-hidden="true" />
            {recent > 0 && <span className="mc-badge" aria-label={`${recent} ${t("nouveaux en 24 h", "new in 24 h")}`}>{recent > 9 ? "9+" : recent}</span>}
          </button>
          {notificationsOpen && (
            <div className="mc-menu" role="region" aria-label={t("Événements commerciaux récents", "Recent commercial events")}>
              <p className="mc-alert-title" style={{ padding: "0.3em 0.5em" }}>{t("Événements commerciaux récents", "Recent commercial events")}</p>
              {notificationError && <p role="alert" className="mc-note" style={{ color: "var(--mc-red)", padding: "0 0.5em 0.5em" }}>{notificationError}</p>}
              <div style={{ maxHeight: "20em", overflowY: "auto" }}>
                {notifications.length === 0 ? (
                  <p className="mc-note" style={{ padding: "0.6em" }}>{t("Aucune notification persistée.", "No persisted notification.")}</p>
                ) : notifications.map((notification) => (
                  <button
                    key={notification.id}
                    type="button"
                    className="mc-menu-item"
                    onClick={() => { setNotificationsOpen(false); onOpenNotification(notification); }}
                  >
                    <span className="mc-alert-title" style={{ display: "block" }}>{notification.company_name} · {commercialNotificationLabel(notification.event_type, t)}</span>
                    <span className="mc-alert-sub">{notification.livemode === false ? "[TEST] · " : ""}{notification.amount_cents != null && notification.currency ? `${(notification.amount_cents / 100).toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${notification.currency} · ` : ""}{notification.plan ?? "—"} · {notification.status ?? "—"} · {dateFormat.format(new Date(notification.created_at))}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        <button type="button" className="mc-iconbtn mc-hide-sm" disabled={loading} onClick={onRefresh} aria-label={t("Actualiser les données", "Refresh data")}>
          <RefreshCw aria-hidden="true" className={loading ? "animate-spin" : ""} />
        </button>
        <div style={{ position: "relative" }}>
          <button type="button" className="mc-profile" onClick={() => { setProfileOpen((open) => !open); setNotificationsOpen(false); }} aria-haspopup="menu" aria-expanded={profileOpen} aria-label={profileName}>
            <span className="mc-avatar" aria-hidden="true">{initials(profileName)}</span>
            <span className="mc-profile-text">
              <span className="mc-profile-name" style={{ display: "block" }}>{profileName}</span>
              <span className="mc-profile-role" style={{ display: "block" }}>{profileRole}</span>
            </span>
            <ChevronDown size={14} aria-hidden="true" className="mc-hide-md" />
          </button>
          {profileOpen && (
            <div className="mc-menu" role="menu" style={{ width: "min(15em, calc(100vw - 2em))" }}>
              <button type="button" role="menuitem" className="mc-menu-item" onClick={() => { setProfileOpen(false); onLogout(); }}>
                <LogOut size={16} aria-hidden="true" style={{ display: "inline", marginRight: "0.5em", verticalAlign: "-0.2em" }} />
                {t("Déconnexion", "Sign out")}
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}


export function MissionFooter({ updatedAt, security, availability, locale, t }: {
  updatedAt: string;
  security: { passed: number; total: number } | null;
  availability: AvailabilitySummary | null;
  locale: string;
  t: Translate;
}) {
  const percent = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
  return (
    <footer className="mc-footer" data-testid="mission-footer">
      <Brand showTagline={false} />
      <ul className="mc-foot-list">
        <li className="mc-foot-item">
          <Languages aria-hidden="true" />
          <div><b>{LOCALES.length} {t("langues", "languages")}</b><span>{t("Plateforme multilingue", "Multilingual platform")}</span></div>
        </li>
        <li className="mc-foot-item" data-testid="footer-security">
          <ShieldCheck aria-hidden="true" />
          <div>
            <b>{t("Contrôles de sécurité", "Security checks")}</b>
            <span>{security ? `${security.passed}/${security.total} ${t("vérifiés", "verified")}` : t("Non évalué", "Not evaluated")}</span>
          </div>
        </li>
        <li className="mc-foot-item">
          <Users2 aria-hidden="true" />
          <div><b>{t("Multi-tenant", "Multi-tenant")}</b><span>{t("Isolation par entreprise", "Per-company isolation")}</span></div>
        </li>
        <li className="mc-foot-item">
          <Webhook aria-hidden="true" />
          <div><b>{t("API et webhooks", "API and webhooks")}</b><span>{t("Intégrations commerce", "Commerce integrations")}</span></div>
        </li>
        <li className="mc-foot-item" data-testid="footer-availability">
          <Activity aria-hidden="true" />
          <div>
            <b>{t("Disponibilité", "Availability")}</b>
            <span>
              {availability?.percent == null
                ? t("Non évalué", "Not evaluated")
                : availability.partial && availability.coveragePercent !== null
                  ? `${percent.format(availability.percent)} % · ${t("Couverture", "Coverage")} ${percent.format(availability.coveragePercent)} %`
                  : `${percent.format(availability.percent)} % (${availability.windowDays} ${t("jours", "days")})`}
            </span>
          </div>
        </li>
      </ul>
      {updatedAt && <span className="mc-foot-sync">{t("Synchronisé", "Synced")} · {updatedAt}</span>}
    </footer>
  );
}
