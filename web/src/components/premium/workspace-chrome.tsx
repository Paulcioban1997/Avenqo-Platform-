"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Bell, ChevronDown, Crown, LogOut, Plug, CreditCard, Settings, ShieldCheck, Globe2, Network, Plug2, ChevronRight } from "lucide-react";
import { premiumCopy } from "./premium-copy";
import type { WorkspaceNotification } from "./workspace-signals";

function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!open) return undefined;
    const onPointer = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, close]);
  return ref;
}

export function SidebarCredits({
  locale,
  remaining,
  limit,
  monthlyAllocation,
  monthlyRemaining,
  purchasedRemaining = 0,
  planName,
  title,
  loadingLabel,
  error,
  onRetry,
  retryLabel,
  canOpenBilling,
}: {
  locale: string;
  remaining: number | null;
  limit: number | null;
  monthlyAllocation?: number | null;
  monthlyRemaining?: number | null;
  purchasedRemaining?: number;
  planName: string;
  title: string;
  loadingLabel: string;
  error?: string;
  onRetry: () => void;
  retryLabel: string;
  canOpenBilling: boolean;
}) {
  const copy = premiumCopy(locale);
  const isFr = locale.startsWith("fr");
  const baseLimit = monthlyAllocation !== undefined && monthlyAllocation !== null && monthlyAllocation > 0 ? monthlyAllocation : limit;
  const baseRemaining = monthlyRemaining !== undefined && monthlyRemaining !== null ? monthlyRemaining : remaining;
  const known = baseRemaining !== null && baseLimit !== null && baseLimit > 0;
  const ratio = known ? Math.min(1, Math.max(0, (baseRemaining as number) / (baseLimit as number))) : 0;
  const percent = baseRemaining === baseLimit ? 100 : baseRemaining === 0 ? 0 : Math.min(99.99, Math.floor(ratio * 10000) / 100);
  const format = new Intl.NumberFormat(locale);
  const radius = 21;
  const circumference = 2 * Math.PI * radius;
  const low = known && ratio <= 0.1;
  return (
    <div
      data-testid="sidebar-credits"
      className="pw-card flex items-center gap-2.5 border border-cyan-500/40 bg-white/95 p-2.5 shadow-sm dark:border-cyan-400/45 dark:bg-[#0B1B36]"
    >
      <div className="relative size-14 shrink-0">
        <svg viewBox="0 0 52 52" className="size-full -rotate-90" aria-hidden="true">
          <defs>
            <linearGradient id="avenqoCreditsGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#0076FF" />
              <stop offset="100%" stopColor="#00E5FF" />
            </linearGradient>
          </defs>
          <circle
            cx="26"
            cy="26"
            r={radius}
            fill="none"
            stroke="currentColor"
            className="text-slate-300 dark:text-cyan-950/90"
            strokeWidth="6"
          />
          {known && (
            <circle
              cx="26"
              cy="26"
              r={radius}
              fill="none"
              stroke={low ? "#F59E0B" : "url(#avenqoCreditsGrad)"}
              strokeWidth="6"
              strokeLinecap="round"
              strokeDasharray={`${circumference * ratio} ${circumference}`}
              style={{ filter: low ? "drop-shadow(0 0 5px #F59E0B)" : "drop-shadow(0 0 6px #00D4FF)" }}
            />
          )}
        </svg>
        <span className="absolute inset-0 flex items-center justify-center text-[11px] font-extrabold tabular-nums text-slate-900 dark:text-white">
          {known ? `${percent}%` : "—"}
        </span>
      </div>
      <div className="min-w-0 flex-1 text-[11px] leading-tight">
        <p className="truncate text-[12px] font-extrabold text-slate-900 dark:text-white">{title}</p>
        {error ? (
          <p className="mt-0.5 text-amber-600 dark:text-amber-300">
            <span>{error}</span>{" "}
            <button type="button" onClick={onRetry} className="font-bold underline">{retryLabel}</button>
          </p>
        ) : known ? (
          <p className="mt-0.5 font-bold tabular-nums text-slate-700 dark:text-cyan-100">{copy.creditsOf(format.format(baseRemaining as number), format.format(baseLimit as number))}</p>
        ) : (
          <p className="mt-0.5 text-slate-600 dark:text-slate-300">{loadingLabel}</p>
        )}
        {purchasedRemaining > 0 && (
          <p data-testid="sidebar-extra-credits" className="mt-0.5 font-bold tabular-nums text-emerald-600 dark:text-emerald-300">
            {isFr ? `+${format.format(purchasedRemaining)} crédits suppl.` : `+${format.format(purchasedRemaining)} extra credits`}
          </p>
        )}
        {planName && <p className="mt-0.5 truncate font-medium text-slate-600 dark:text-slate-300">{copy.planLabel(planName)}</p>}
        {canOpenBilling && (
          <Link href="/billing" className="mt-1 inline-flex items-center gap-0.5 rounded-md bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-bold text-[#0066E0] hover:bg-cyan-500/25 dark:bg-cyan-400/20 dark:text-[#4DE8FF]">
            {copy.creditsViewDetails}<ChevronRight className="size-3 rtl:rotate-180" aria-hidden="true" />
          </Link>
        )}
      </div>
    </div>
  );
}

export function EnterpriseCta({ locale, onNavigate }: { locale: string; onNavigate?: () => void }) {
  const copy = premiumCopy(locale);
  return (
    <Link href="/contact" onClick={onNavigate} data-testid="enterprise-cta" className="pw-cta group flex items-center gap-2.5 rounded-xl p-2.5 text-(--pw-text)">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-[color-mix(in_srgb,var(--pw-warning)_22%,transparent)] text-(--pw-warning)">
        <Crown className="size-4" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1 leading-tight">
        <span className="block text-[12px] font-bold">{copy.enterpriseCtaTitle}</span>
        <span className="mt-0.5 block text-[11px] text-(--pw-muted)">{copy.enterpriseCtaBody}</span>
      </span>
      <ChevronRight className="size-4 shrink-0 text-(--pw-accent) transition-transform group-hover:translate-x-0.5 rtl:rotate-180" aria-hidden="true" />
    </Link>
  );
}

export function NotificationBell({
  locale,
  label,
  markAllRead,
  notifications,
}: {
  locale: string;
  label: string;
  markAllRead: string;
  notifications: WorkspaceNotification[];
}) {
  const copy = premiumCopy(locale);
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState<string[]>([]);
  const ref = useDismiss(open, () => setOpen(false));
  const unread = notifications.filter((item) => !seen.includes(item.id));
  const textFor = (item: WorkspaceNotification) => {
    if (item.kind === "credits") return item.id === "credits-empty" ? copy.notificationCreditsEmpty : copy.notificationCreditsLow;
    if (item.kind === "storage") return locale.startsWith("fr") ? `Stockage élevé (${item.detail ?? "—"})` : `Storage usage high (${item.detail ?? "—"})`;
    if (item.kind === "tax") return item.detail || (locale.startsWith("fr") ? "Profil fiscal à compléter" : "Tax profile incomplete");
    if (item.kind === "accounting") return item.detail || (locale.startsWith("fr") ? "Écriture comptable à vérifier" : "Accounting entry to review");
    return copy.notificationSync(item.provider || "—");
  };
  const hrefFor = (item: WorkspaceNotification) => item.href || (item.kind === "credits" ? "/billing" : item.kind === "storage" ? "/documents-storage" : item.kind === "tax" ? "/accounting?tab=tax" : item.kind === "accounting" ? "/accounting" : "/connections");
  const actionLabelFor = (item: WorkspaceNotification) => {
    if (item.kind === "credits") return copy.notificationsGoBilling;
    if (item.kind === "storage") return locale.startsWith("fr") ? "Ouvrir Documents & Stockage" : "Open Documents & Storage";
    if (item.kind === "tax") return locale.startsWith("fr") ? "Compléter le profil fiscal" : "Complete tax profile";
    if (item.kind === "accounting") return locale.startsWith("fr") ? "Ouvrir la comptabilité" : "Open accounting";
    return copy.notificationsGoConnections;
  };
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-label={label}
        aria-expanded={open}
        aria-haspopup="menu"
        className="relative flex size-8 items-center justify-center rounded-lg border border-(--pw-border) text-(--pw-muted) hover:text-(--pw-text) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
      >
        <Bell className="size-4" aria-hidden="true" />
        {unread.length > 0 && (
          <span className="absolute -end-1 -top-1 flex size-4 items-center justify-center rounded-full bg-(--pw-negative) text-[11px] font-bold text-white">{unread.length}</span>
        )}
      </button>
      {open && (
        <div role="menu" className="absolute end-0 z-50 mt-2 w-[min(20rem,calc(100vw-1rem))] rounded-xl border border-(--pw-border) bg-(--pw-card-solid) p-3 text-xs shadow-2xl">
          <div className="mb-2 flex items-center justify-between border-b border-(--pw-border-soft) pb-2">
            <span className="font-bold text-(--pw-text)">{label}</span>
            {unread.length > 0 && (
              <button type="button" onClick={() => setSeen(notifications.map((item) => item.id))} className="text-[11px] font-semibold text-(--pw-accent) hover:underline">{markAllRead}</button>
            )}
          </div>
          {notifications.length === 0 ? (
            <p className="py-3 text-center text-(--pw-muted)">{copy.notificationsEmpty}</p>
          ) : (
            <ul className="space-y-1.5">
              {notifications.map((item) => (
                <li key={item.id}>
                  <Link
                    role="menuitem"
                    href={hrefFor(item)}
                    onClick={() => setOpen(false)}
                    className="flex items-start gap-2 rounded-lg p-2 hover:bg-(--pw-chip)"
                  >
                    {item.kind === "credits" ? <CreditCard className="mt-0.5 size-3.5 shrink-0 text-(--pw-warning)" aria-hidden="true" /> : <Plug className="mt-0.5 size-3.5 shrink-0 text-(--pw-warning)" aria-hidden="true" />}
                    <span className="min-w-0">
                      <span className="block font-semibold text-(--pw-text)">{textFor(item)}</span>
                      <span className="block text-[11px] text-(--pw-accent)">{actionLabelFor(item)}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function ProfileMenu({
  locale,
  name,
  subtitle,
  initials,
  canSettings,
  settingsLabel,
  signOutLabel,
  onSignOut,
}: {
  locale: string;
  name: string;
  subtitle: string;
  initials: string;
  canSettings: boolean;
  settingsLabel: string;
  signOutLabel: string;
  onSignOut: () => void;
}) {
  const copy = premiumCopy(locale);
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-label={copy.profileMenu}
        aria-expanded={open}
        aria-haspopup="menu"
        data-testid="profile-menu-button"
        className="flex h-8 items-center gap-2 rounded-lg ps-0.5 pe-1.5 hover:bg-(--pw-chip) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
      >
        <span className="flex size-8 items-center justify-center rounded-full bg-[linear-gradient(135deg,var(--pw-primary),var(--pw-violet))] text-[12px] font-bold text-white">{initials}</span>
        <span className="hidden min-w-0 text-start leading-tight xl:block">
          <span className="block max-w-28 truncate text-[12px] font-bold text-(--pw-text)">{name}</span>
          <span className="block max-w-28 truncate text-[11px] text-(--pw-muted)">{subtitle}</span>
        </span>
        <ChevronDown className="hidden size-3 text-(--pw-muted) xl:block" aria-hidden="true" />
      </button>
      {open && (
        <div role="menu" className="absolute end-0 z-50 mt-2 w-56 rounded-xl border border-(--pw-border) bg-(--pw-card-solid) p-1.5 text-xs shadow-2xl">
          <div className="border-b border-(--pw-border-soft) px-2.5 pb-2 pt-1.5">
            <p className="truncate font-bold text-(--pw-text)">{name}</p>
            <p className="truncate text-[11px] text-(--pw-muted)">{subtitle}</p>
          </div>
          {canSettings && (
            <Link role="menuitem" href="/settings" onClick={() => setOpen(false)} className="mt-1 flex items-center gap-2 rounded-lg px-2.5 py-2 font-semibold text-(--pw-text) hover:bg-(--pw-chip)">
              <Settings className="size-3.5 text-(--pw-muted)" aria-hidden="true" />{settingsLabel}
            </Link>
          )}
          <button role="menuitem" type="button" onClick={onSignOut} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-start font-semibold text-(--pw-negative) hover:bg-[color-mix(in_srgb,var(--pw-negative)_12%,transparent)]">
            <LogOut className="size-3.5" aria-hidden="true" />{signOutLabel}
          </button>
        </div>
      )}
    </div>
  );
}

export function WorkspaceFooter({ locale, canSecurity }: { locale: string; canSecurity: boolean }) {
  const copy = premiumCopy(locale);
  const items = [
    { Icon: Globe2, title: copy.footerLanguages, sub: copy.footerLanguagesSub, href: null as string | null },
    { Icon: ShieldCheck, title: copy.footerSecurity, sub: copy.footerSecuritySub, href: canSecurity ? "/security" : null },
    { Icon: Network, title: copy.footerTenant, sub: copy.footerTenantSub, href: null },
    { Icon: Plug2, title: copy.footerConnectors, sub: copy.footerConnectorsSub, href: "/connections" },
  ];
  return (
    <div role="contentinfo" data-testid="workspace-footer" className="mt-auto shrink-0 border-t border-(--pw-border-soft) px-3 py-2.5 sm:px-5 lg:px-6">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <ul className="flex min-w-0 flex-1 flex-wrap items-center gap-x-5 gap-y-2">
          {items.map(({ Icon, title, sub, href }) => {
            const body = (
              <>
                <Icon className="size-5 shrink-0 text-(--pw-muted)" aria-hidden="true" strokeWidth={1.5} />
                <span className="leading-tight">
                  <span className="block text-[12px] font-bold uppercase tracking-wide text-(--pw-text)">{title}</span>
                  <span className="block text-[11px] text-(--pw-muted)">{sub}</span>
                </span>
              </>
            );
            return (
              <li key={title}>
                {href ? <Link href={href} className="flex items-center gap-2 hover:opacity-90">{body}</Link> : <div className="flex items-center gap-2">{body}</div>}
              </li>
            );
          })}
        </ul>
        <p className="hidden max-w-60 text-end text-[11px] leading-snug text-(--pw-muted) lg:block">{copy.footerTagline}</p>
      </div>
    </div>
  );
}
