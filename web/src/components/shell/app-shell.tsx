"use client";

import React, { useState, useEffect, useCallback, useRef, useSyncExternalStore } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  ShoppingBag,
  Network,
  ReceiptText,
  Megaphone,
  Mic2,
  FileScan,
  MessagesSquare,
  Zap,
  LineChart,
  Plug,
  Database,
  Settings,
  Sparkles,
  Search,
  ChevronDown,
  Building2,
  CreditCard,
  Menu,
  X,
  Check,
  ShieldAlert,
  Users,
  Gem,
  ChevronRight,
  Compass,
  HardDrive,
  Home,
  Package,
  FolderKanban,
  Factory,
  ShieldCheck,
} from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";
import { usePersistedPremiumTheme } from "@/lib/themes/use-persisted-premium-theme";
import { RegionLanguageSelector } from "@/components/region-language-selector";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text, officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import { localizeModuleName } from "@/lib/i18n/status-labels";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { CommandPalette } from "./command-palette";
import { AvenqoCopilot } from "./avenqo-copilot";
import { TrialLifecycleOverlays } from "@/components/billing/trial-lifecycle-modals";
import "@/components/premium/premium-workspace.css";
import { AssistantPanel } from "@/components/premium/assistant-panel";
import { EnterpriseCta, NotificationBell, ProfileMenu, SidebarCredits, WorkspaceFooter } from "@/components/premium/workspace-chrome";
import { premiumCopy } from "@/components/premium/premium-copy";
import { buildNotifications, useSyncHistory, useTaxAlerts } from "@/components/premium/workspace-signals";
import { useSession, type OrganizationItem } from "@/lib/session-context";
import { GlobalSourceSelector } from "./global-source-selector";
import { apiFetch } from "@/lib/api-request";
import { RequestFailure } from "@/components/ui/request-failure";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { getWorkspaceChrome } from "@/lib/i18n/workspace-chrome-copy";
import { WorkspaceReadinessGate } from "@/components/shell/workspace-readiness-gate";
import { occupationTitleFromStored } from "@/lib/workspace/company-responsibilities";
import { orderWorkspaceNavigation, workspacePriorities } from "@/lib/workspace/adaptive-navigation";
import { IntelligenceModeProvider, dataModeHref, useIntelligenceMode, type DataMode } from "@/lib/intelligence-mode-context";
import { PlatformConsole } from "@/components/admin/platform-console";

export interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const session = useSession();
  if (session.loading && !session.identity) return null;
  if (session.identity?.user.is_platform_admin) return <PlatformConsole />;
  return <IntelligenceModeProvider><AppShellContent>{children}</AppShellContent></IntelligenceModeProvider>;
}

function AppShellContent({ children }: AppShellProps) {
  const pathname = usePathname();
  const intelligence = useIntelligenceMode();
  const activeMode = intelligence?.mode ?? null;
  const showHistoricalSource = !["/dashboard", "/accounting"].includes(pathname) || activeMode === "history";
  const { locale } = useLocale();
  const t = getAppTranslations(locale);
  const activeModeLabel = activeMode ? dataModeLabel(locale, activeMode) : null;
  const headerModeLabel = activeMode === "live" || activeMode === "global" ? activeModeLabel : null;
  const dataModeLinks = (href: string): { mode: DataMode; href: string; label: string; current: boolean }[] => {
    const onRoute = pathname === href || pathname.startsWith(`${href}/`);
    const modes: DataMode[] | null = href === "/dashboard" && onRoute ? ["global", "live", "history"]
      : href === "/accounting" && onRoute ? ["live", "history"]
        : null;
    if (!modes) return [];
    const base = href as "/dashboard" | "/accounting";
    return modes.map((mode) => ({
      mode,
      href: dataModeHref(base, mode),
      label: dataModeLabel(locale, mode),
      current: onRoute && activeMode === mode,
    }));
  };
  const hrLabel = globalV3Text(locale, "Ressources humaines", "Human Resources");
  const modeBadge = (label: string) => (
    <span title={label} className="block truncate text-sm font-semibold text-emerald-600 dark:text-emerald-400">{label}</span>
  );
  const chrome = getWorkspaceChrome(locale).copy;

  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isCommandPaletteOpen, setIsCommandPaletteOpen] = useState(false);
  const [isCopilotOpen, setIsCopilotOpen] = useState(false);
  const session = useSession();
  const currentUser = session.identity?.user ?? null;
  const activeTenant = session.identity?.company.name ?? "";
  const companyId = session.identity?.company.id ?? "";
  const userId = currentUser?.id ?? "";
  const profileScope = JSON.stringify([companyId, userId, currentUser?.job_title, currentUser?.permissions, locale]);
  const [profileNavigation, setProfileNavigation] = useState<{scope: string; priorities: string[]} | null>(null);
  useEffect(() => {
    if (!companyId || !userId) return;
    let cancelled = false;
    void apiFetch("/api/v1/workforce/my-workspace").then(async response => {
      if (!response.ok) return;
      const payload: unknown = await response.json();
      if (!cancelled) setProfileNavigation({scope: profileScope, priorities: workspacePriorities(payload, companyId, userId)});
    }).catch(() => { /* Existing authorized navigation remains available. */ });
    return () => { cancelled = true; };
  }, [companyId, userId, profileScope]);
  const priorities = profileNavigation?.scope === profileScope ? profileNavigation.priorities : [];

  const organizations = session.identity?.organizations ?? [];
  const catalog = getApplicationCatalog(locale);
  const [isTenantMenuOpen, setIsTenantMenuOpen] = useState(false);

  const headerRef = useRef<HTMLDivElement>(null);
  const bottomNavRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const root = document.documentElement;
    const update = () => {
      root.style.setProperty("--app-header-h", `${headerRef.current?.offsetHeight ?? 0}px`);
      const nav = bottomNavRef.current;
      const navVisible = Boolean(nav) && window.getComputedStyle(nav as HTMLElement).display !== "none";
      root.style.setProperty("--app-bottom-nav-h", `${navVisible ? nav?.offsetHeight ?? 0 : 0}px`);
    };
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    if (headerRef.current) observer?.observe(headerRef.current);
    if (bottomNavRef.current) observer?.observe(bottomNavRef.current);
    window.addEventListener("resize", update);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", update);
      root.style.removeProperty("--app-header-h");
      root.style.removeProperty("--app-bottom-nav-h");
    };
  }, []);

  const aiCreditsRemaining = session.credits.remaining;
  const aiCreditsLimit = session.credits.limit;

  // Fail closed immediately on a change of employee, tenant or permissions.
  type EntitlementSnapshot = { scope: string; status: "loading" | "success" | "error"; keys: string[] | null };
  const [entitlements, setEntitlements] = useState<EntitlementSnapshot | null>(null);
  const entitlementRequest = useRef(0);
  const scopedEntitlements = entitlements?.scope === profileScope ? entitlements : null;
  const activeModuleKeys = scopedEntitlements?.keys ?? null;
  const entitlementsStatus = scopedEntitlements?.status ?? "loading";
  const [tenantBrand, setTenantBrand] = useState<{
    company_logo_url?: string;
    company_emblem_url?: string;
    logo_placement?: string;
    primary_color?: string;
    secondary_color?: string;
    accent_color?: string;
    mode?: string;
  } | null>(null);

  const loadModuleEntitlements = useCallback(async () => {
    const request = ++entitlementRequest.current;
    if (!companyId || !userId) return;
    const publish = (status: EntitlementSnapshot["status"], keys: string[] | null = null) => {
      if (request === entitlementRequest.current) setEntitlements({ scope: profileScope, status, keys });
    };
    publish("loading");
    try {
      const response = await apiFetch("/api/v1/modules/entitlements");
      if (response.ok) {
        const data = await response.json();
        if (Array.isArray(data?.active_modules) && data.active_modules.every((key: unknown) => typeof key === "string")) {
          publish("success", data.active_modules);
          return;
        }
      }
      publish("error");
    } catch {
      publish("error");
    }
  }, [companyId, userId, profileScope]);

  usePersistedPremiumTheme({
    includeCompanyBranding: true,
    onBrand: (brand) => setTenantBrand(brand as NonNullable<typeof tenantBrand>),
  });

  useEffect(() => {
    void loadModuleEntitlements();
    const handleSourceChanged = () => {
      void loadModuleEntitlements();
    };
    window.addEventListener("avenqo:sources-changed", handleSourceChanged);
    return () => {
      ++entitlementRequest.current;
      window.removeEventListener("avenqo:sources-changed", handleSourceChanged);
    };
  }, [loadModuleEntitlements]);

  const handleSwitchTenant = async (org: OrganizationItem) => {
    try {
      const res = await apiFetch("/api/v1/auth/switch-tenant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company_id: org.id }),
      });
      if (res.ok) {
        const channel = new BroadcastChannel("avenqo-session");
        channel.postMessage("tenant-changed");
        channel.close();
        setIsTenantMenuOpen(false);
        window.location.reload();
      }
    } catch {}
  };

  const handleSignOut = async () => {
    try {
      await fetch("/api/auth/logout", { method: "POST", headers: { "X-Requested-With": "avenqo-web" }, signal: AbortSignal.timeout(15_000) });
    } catch {}
    if (typeof BroadcastChannel !== "undefined") {
      const channel = new BroadcastChannel("avenqo-session");
      channel.postMessage("session-ended");
      channel.close();
    }
    localStorage.removeItem("avenqo_token");
    localStorage.removeItem("avenqo_access_token");
    localStorage.removeItem("avenqo_refresh_token");
    window.location.href = "/login?session_expired=1";
  };

  // Navigation modules with dynamic entitlement filtering
  type NavItem = {
    href: string;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    moduleKey?: string;
    badge?: string;
    permissions?: string[];
  };
  const granted = currentUser?.permissions;
  const allows = (permissions?: string[]) => Boolean(granted && (!permissions || permissions.some((permission) => granted.includes(permission))));
  const showCopilot = allows(["ai:use"]);

  const allMainModules: NavItem[] = [
    { href: "/home", label: globalV3Text(locale, "Accueil", "Home"), icon: Home },
    { href: "/dashboard", label: t.navigation.dashboard, icon: LayoutDashboard, permissions: ["data:read"] },
    { href: "/enterprise-intelligence", label: officialSpaceLabel(locale, "enterprise"), icon: Gem, permissions: ["data:read", "retail:read"] },
    { href: "/retail", label: localizeModuleName("retail", locale), icon: ShoppingBag, moduleKey: "retail", permissions: ["retail:read"] },
    { href: "/crm", label: localizeModuleName("crm", locale), icon: Network, moduleKey: "crm", permissions: ["crm:appointments:read", "crm:clients:read"] },
    { href: "/accounting", label: localizeModuleName("accounting", locale), icon: ReceiptText, moduleKey: "accounting", permissions: ["accounting:read"] },
    { href: "/procurement", label: localizeModuleName("procurement", locale), icon: Package, moduleKey: "procurement", permissions: ["procurement:read"] },
    { href: "/projects", label: localizeModuleName("projects", locale), icon: FolderKanban, moduleKey: "projects", permissions: ["projects:read"] },
    { href: "/manufacturing", label: localizeModuleName("manufacturing", locale), icon: Factory, moduleKey: "manufacturing", permissions: ["manufacturing:read"] },
  ];

  const filterByEntitlements = (item: NavItem) => {
    if (item.permissions && !allows(item.permissions)) return false;
    if (!item.moduleKey) return true;
    // 2. Strict backend authorization: only show if backend explicitly returned this module key
    if (entitlementsStatus === "success" && activeModuleKeys) {
      return activeModuleKeys.includes(item.moduleKey);
    }
    // 3. During loading or upon network/server error: do NOT arbitrarily expose unentitled modules
    return false;
  };

  const mainModules = orderWorkspaceNavigation(allMainModules.filter(filterByEntitlements), priorities);

  const allAiModules: NavItem[] = [
    { href: "/marketing", label: t.navigation.marketingAi, icon: Megaphone, moduleKey: "marketing", permissions: ["marketing:read"] },
    { href: "/voice", label: localizeModuleName("voice", locale), icon: Mic2, moduleKey: "voice", permissions: ["modules:manage"] },
    { href: "/hr", label: hrLabel, icon: Users, moduleKey: "hr", permissions: ["data:read"] },
    { href: "/ocr", label: t.navigation.ocrAi, icon: FileScan, moduleKey: "ocr", permissions: ["ai:use"] },
    { href: "/legal", label: chrome.legal, icon: FileScan, moduleKey: "legal", permissions: ["ai:use"] },
    { href: "/chatbots", label: t.navigation.chatbotsAi, icon: MessagesSquare, moduleKey: "chatbots", permissions: ["ai:use"] },
    { href: "/automations", label: t.navigation.automations, icon: Zap, moduleKey: "workflow", permissions: ["ai:use", "modules:manage"] },
    { href: "/trading", label: globalV3Text(locale, "Trading", "Trading"), icon: LineChart, moduleKey: "trading", permissions: ["trading:read"] },
  ];

  const aiModules = orderWorkspaceNavigation(allAiModules.filter(filterByEntitlements), priorities);

  const platformModules = orderWorkspaceNavigation([
    { href: "/my-day", label: globalV3Text(locale, "Ma journée", "My Day"), icon: Compass },
    { href: "/documents-storage", label: globalV3Text(locale, "Documents & Données", "Documents & Data"), icon: HardDrive },
    { href: "/workspace/modules", label: chrome.modules, icon: Sparkles, permissions: ["modules:manage"] },
    { href: "/agents", label: globalV3Text(locale, "Agents autonomes", "Autonomous agents"), icon: ShieldCheck, permissions: ["ai:use"] },
    { href: "/connections", label: t.navigation.connections, icon: Plug, permissions: ["data:manage"] },
    { href: "/employees", label: t.navigation.team, icon: Users },
    { href: "/billing", label: t.navigation.billing, icon: CreditCard, permissions: ["billing:manage"] },
    { href: "/credits", label: locale.startsWith("fr") ? "Utilisation des crédits IA" : "AI credit usage", icon: CreditCard },
    { href: "/settings/contracts", label: chrome.contracts, icon: FileScan, permissions: ["billing:manage"] },
    { href: "/security", label: chrome.security, icon: ShieldAlert, permissions: ["company:manage"] },
  ].filter((item) => !item.permissions || allows(item.permissions)), priorities);

  // Global Ctrl+K / Cmd+K listener
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setIsCommandPaletteOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const placement = tenantBrand?.logo_placement === "header" || tenantBrand?.logo_placement === "sidebar"
    ? tenantBrand.logo_placement
    : "both";
  const brandMark = tenantBrand?.company_logo_url || tenantBrand?.company_emblem_url || "";
  const showHeaderLogo = Boolean(brandMark) && (placement === "header" || placement === "both");
  const showSidebarLogo = Boolean(brandMark) && (placement === "sidebar" || placement === "both");
  const openSearch = () => setIsCommandPaletteOpen(true);
  const copy = premiumCopy(locale);
  const activeCompanyId = session.identity?.company.id ?? "";
  const isXl = useMediaQuery("(min-width: 1280px)");
  const assistantPrefKey = currentUser ? `avenqo:assistant-panel:${activeCompanyId}:${currentUser.id}` : null;
  const assistantCollapsed = useSyncExternalStore(
    subscribeAssistantPref,
    () => {
      if (!assistantPrefKey) return false;
      try {
        const stored = window.localStorage.getItem(assistantPrefKey);
        if (stored === "closed") return true;
        if (stored === "open") return false;
        // On Global Intelligence, keep the AI dock retracted by default so the 3D Globe commands the viewport.
        return pathname === "/dashboard" && activeMode === "global";
      } catch {
        return pathname === "/dashboard" && activeMode === "global";
      }
    },
    () => false,
  );
  const setAssistantPanel = (collapsed: boolean) => {
    if (!assistantPrefKey) return;
    try {
      window.localStorage.setItem(assistantPrefKey, collapsed ? "closed" : "open");
    } catch {
      /* The panel preference is best-effort. */
    }
    window.dispatchEvent(new Event(ASSISTANT_PREF_EVENT));
  };
  const panelRoute = pathname === "/dashboard";
  const showAssistantPanel = showCopilot && panelRoute && isXl && !assistantCollapsed;
  const onAssistantButton = () => {
    if (showCopilot && panelRoute && isXl) setAssistantPanel(!assistantCollapsed);
    else setIsCopilotOpen(true);
  };

  const canSyncHistory = allows(["data:read", "data:manage"]);
  const hasAccountingModule = entitlementsStatus === "success" && Array.isArray(activeModuleKeys) && activeModuleKeys.includes("accounting");
  const canTaxAlerts = allows(["accounting:read", "accounting:write"]) && hasAccountingModule && !currentUser?.is_platform_admin;
  const syncHistory = useSyncHistory(canSyncHistory, session.sourceRevision);
  const taxAlerts = useTaxAlerts(canTaxAlerts, session.sourceRevision);
  const notifications = buildNotifications({ remaining: aiCreditsRemaining, limit: aiCreditsLimit }, syncHistory, null, taxAlerts);
  const planCode = (session.identity?.company as { subscription_plan?: string } | undefined)?.subscription_plan ?? "";
  const planName = planCode ? planCode.charAt(0).toUpperCase() + planCode.slice(1) : "";
  const isEnterprise = planCode.toLowerCase() === "enterprise";
  const canAdmin = allows(["company:manage"]);
  const displayName = currentUser ? `${currentUser.first_name} ${currentUser.last_name}`.trim() : chrome.userFallback;
  const initials = currentUser
    ? `${(currentUser.first_name || "")[0] || ""}${(currentUser.last_name || "")[0] || ""}`.toUpperCase() || "U"
    : "U";
  const closeSidebar = () => setIsSidebarOpen(false);

  const searchField = (testId: string) => (
    <button
      type="button"
      data-testid={testId}
      onClick={openSearch}
      className="flex h-9 w-full min-w-0 items-center gap-2 rounded-xl border border-(--pw-border) bg-[color-mix(in_srgb,var(--pw-surface)_75%,transparent)] px-3 text-xs text-(--pw-muted) transition-colors hover:text-(--pw-text) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
    >
      <Search className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate text-start">{copy.searchPlaceholder}</span>
      <kbd className="hidden shrink-0 rounded-md border border-(--pw-border) px-1.5 py-0.5 font-mono text-[11px] text-(--pw-muted) xl:inline">
        {t.shell.commandPaletteShortcut}
      </kbd>
    </button>
  );

  const navLinkClass = "pw-nav-link";
  const renderNavGroup = (items: NavItem[], withModes: boolean, label?: string) => (
    <nav className="space-y-0.5" aria-label={label}>
      {items.map((item) => {
        const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        const modeLinks = withModes ? dataModeLinks(item.href) : [];
        return (
          <React.Fragment key={item.href}>
            <Link
              href={item.href}
              aria-current={isActive && !modeLinks.some((link) => link.current) ? "page" : undefined}
              onClick={() => {
                closeSidebar();
                if (item.href === "/voice") setIsCopilotOpen(false);
                if (item.href === "/dashboard") window.dispatchEvent(new Event("avenqo:dashboard-nav-reset"));
              }}
              className={navLinkClass}
            >
              <Icon className="size-4 shrink-0" aria-hidden="true" />
              <span className="block min-w-0 truncate">{item.label}</span>
            </Link>
            {modeLinks.length > 0 && (
              <ul data-testid={`data-mode-links-${item.href.slice(1)}`} aria-label={`${item.label} · ${copy.dataModesAria}`} className="ms-4 space-y-0.5 border-s border-(--pw-border-soft) ps-2">
                {modeLinks.map((link) => (
                  <li key={link.mode}>
                    <Link
                      href={link.href}
                      data-mode={link.mode}
                      aria-current={link.current ? "page" : undefined}
                      onClick={closeSidebar}
                      className={`flex min-h-7 items-center gap-2 rounded-lg px-2 py-1 text-[12px] font-semibold leading-tight transition-colors ${link.current ? "bg-(--pw-chip) text-(--pw-accent)" : "text-(--pw-muted) hover:bg-(--pw-chip) hover:text-(--pw-text)"}`}
                    >
                      <span aria-hidden className={`size-1.5 shrink-0 rounded-full ${link.mode === "live" ? "bg-(--pw-positive)" : link.mode === "history" ? "bg-(--pw-primary)" : "bg-(--pw-accent)"}`} />
                      <span className="min-w-0 [overflow-wrap:anywhere]">{link.label}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </React.Fragment>
        );
      })}
    </nav>
  );

  return (
    <div className="pw-root pw-backdrop relative flex min-h-dvh text-(--pw-text) font-sans transition-colors duration-200">
      {/* Left sidebar: full height on desktop, drawer under the top bar on mobile */}
      <div
        id="app-sidebar"
        data-testid="app-sidebar"
        className={`pw-sidebar fixed bottom-[var(--app-bottom-nav-h,0px)] start-0 top-[var(--app-header-h,0px)] z-30 flex w-[min(100vw,17rem)] flex-col transition-transform duration-200 lg:sticky lg:bottom-auto lg:top-0 lg:z-20 lg:h-dvh lg:w-[11.75rem] lg:shrink-0 lg:self-start lg:translate-x-0 lg:rtl:translate-x-0 min-[1500px]:w-[13.2rem] ${
          isSidebarOpen ? "translate-x-0" : "-translate-x-full rtl:translate-x-full"
        }`}
      >
        <div className="px-3.5 pb-2 pt-3.5">
          <Link
            href="/dashboard"
            onClick={() => {
              closeSidebar();
              window.dispatchEvent(new Event("avenqo:dashboard-nav-reset"));
            }}
            className="flex items-center gap-2.5"
          >
            {showSidebarLogo ? (
              <img src={brandMark} alt={activeTenant || t.brand.name} className="size-8 rounded-lg border border-(--pw-border-soft) object-contain" />
            ) : (
              <Image src="/brand/avenqo-icon.png" alt="Avenqo" width={32} height={32} className="rounded-lg object-contain shadow-[0_0_18px_-4px_var(--pw-primary)]" />
            )}
            <span className="min-w-0 leading-none">
              <span className="block max-w-32 truncate text-[17px] font-extrabold uppercase tracking-[0.12em] text-(--pw-text)">{showSidebarLogo ? activeTenant : t.brand.name}</span>
              <span className="mt-1 block text-[10px] font-semibold uppercase tracking-[0.16em] text-(--pw-muted)">
                {showSidebarLogo ? `${chrome.whiteLabel} · Business Workspace` : copy.brandTagline}
              </span>
            </span>
          </Link>
        </div>

        <div className="pw-scroll min-h-0 flex-1 space-y-1.5 overflow-y-auto px-2.5 py-1.5">
          {entitlementsStatus === "error" && (
            <div className="mx-0.5 mb-1 flex items-center justify-between rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[12px] text-amber-300">
              <span>{chrome.modulesOutOfSync}</span>
              <button onClick={() => void loadModuleEntitlements()} className="font-bold underline">{chrome.retry}</button>
            </div>
          )}
          <h2 className="sr-only">{t.shell.mainOperations}</h2>
          {renderNavGroup(mainModules, true, t.shell.mainOperations)}
          {aiModules.length > 0 && (
            <>
              <h2 className="sr-only">{t.shell.artificialIntelligence}</h2>
              {renderNavGroup(aiModules, false, t.shell.artificialIntelligence)}
            </>
          )}
          <h2 className="sr-only">{t.shell.platformData}</h2>
          <div className="mx-2 border-t border-(--pw-border-soft)" aria-hidden="true" />
          {renderNavGroup(platformModules, false, t.shell.platformData)}
        </div>

        <div className="space-y-2 border-t border-(--pw-border-soft) p-2.5">
          {canAdmin && (
            <Link
              href="/settings"
              onClick={closeSidebar}
              data-testid="sidebar-settings-link"
              className="flex h-9 items-center justify-between rounded-xl border border-cyan-500/45 bg-cyan-500/10 px-2.5 text-[12px] font-bold text-slate-900 shadow-xs transition hover:border-cyan-400 hover:bg-cyan-500/20 dark:border-cyan-400/50 dark:bg-cyan-500/15 dark:text-white dark:hover:bg-cyan-500/25"
            >
              <span className="flex items-center gap-2">
                <Settings className="size-4 text-[#0076FF] dark:text-[#00D4FF]" aria-hidden="true" />
                {copy.adminSpace}
              </span>
              <ChevronRight className="size-4 text-[#0076FF] dark:text-[#00D4FF] rtl:rotate-180" aria-hidden="true" />
            </Link>
          )}
          <SidebarCredits
            locale={locale}
            remaining={aiCreditsRemaining}
            limit={aiCreditsLimit}
            monthlyAllocation={session.credits.monthlyAllocation}
            monthlyRemaining={session.credits.monthlyRemaining}
            purchasedRemaining={session.credits.purchasedRemaining}
            planName={planName}
            title={t.shell.aiCredits}
            loadingLabel={catalog.company.connectionsLoading}
            error={session.creditError ? session.creditError.publicMessage ?? catalog.auth.genericError : undefined}
            onRetry={() => { void session.reload(); }}
            retryLabel={t.common.retry}
            canOpenBilling={allows(["billing:manage"])}
          />
          {!isEnterprise && <EnterpriseCta locale={locale} onNavigate={closeSidebar} />}
        </div>
      </div>

      {isSidebarOpen && (
        <div className="fixed inset-0 z-20 bg-black/55 backdrop-blur-xs lg:hidden" onClick={closeSidebar} />
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar */}
        <div ref={headerRef} role="banner" data-testid="app-header" className="pw-topbar sticky top-0 z-40 w-full min-w-0">
          <div className="flex w-full min-w-0 items-center gap-2 px-2 py-2 sm:px-4 lg:px-5">
            <button
              onClick={() => setIsSidebarOpen((prev) => !prev)}
              aria-label={isSidebarOpen ? t.shell.collapseSidebar : t.shell.expandSidebar}
              aria-expanded={isSidebarOpen}
              aria-controls="app-sidebar"
              className="flex size-8 shrink-0 items-center justify-center rounded-lg text-(--pw-muted) hover:text-(--pw-text) lg:hidden"
            >
              {isSidebarOpen ? <X size={20} /> : <Menu size={20} />}
            </button>
            <Link href="/dashboard" onClick={() => window.dispatchEvent(new Event("avenqo:dashboard-nav-reset"))} className="flex shrink-0 items-center lg:hidden" aria-label={t.brand.name}>
              {showHeaderLogo ? (
                <img src={brandMark} alt={activeTenant || t.brand.name} className="size-7 rounded-lg object-contain" />
              ) : (
                <Image src="/brand/avenqo-icon.png" alt="Avenqo" width={28} height={28} className="rounded-lg object-contain" />
              )}
            </Link>

            <div data-testid="header-search-desktop" className="hidden min-w-0 flex-1 md:block md:max-w-md">
              {searchField("header-search-field")}
            </div>

            {organizations.length > 1 ? (
              <div className="relative min-w-0">
                <button
                  onClick={() => setIsTenantMenuOpen((prev) => !prev)}
                  aria-expanded={isTenantMenuOpen}
                  className="pw-pill min-w-0"
                >
                  <Building2 className="size-3.5 shrink-0 text-(--pw-accent)" aria-hidden="true" />
                  <span className="max-w-[6rem] truncate sm:max-w-[9rem] xl:max-w-[12rem]" title={activeTenant}>{activeTenant}</span>
                  <ChevronDown className="size-3 text-(--pw-muted)" aria-hidden="true" />
                </button>
                {isTenantMenuOpen && (
                  <div className="absolute start-0 z-50 mt-2 w-[min(16rem,calc(100vw-1rem))] rounded-xl border border-(--pw-border) bg-(--pw-card-solid) p-1.5 text-xs shadow-2xl" onMouseLeave={() => setIsTenantMenuOpen(false)}>
                    <div className="px-2.5 py-1.5 text-[11px] font-bold uppercase tracking-wider text-(--pw-muted)">{t.shell.switchTenant}</div>
                    {organizations.map((org) => {
                      const isSelected = org.name === activeTenant;
                      return (
                        <button
                          key={org.id}
                          onClick={() => handleSwitchTenant(org)}
                          className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-start transition-colors ${isSelected ? "bg-(--pw-chip) font-semibold text-(--pw-accent)" : "text-(--pw-text) hover:bg-(--pw-chip)"}`}
                        >
                          <div className="min-w-0 truncate">
                            <div className="truncate font-medium">{org.name}</div>
                            {org.role && <div className="text-[11px] text-(--pw-muted)">{org.role}</div>}
                          </div>
                          {isSelected && <Check className="ms-2 size-3.5 shrink-0" />}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : null}

            <div data-testid="header-dataset-desktop" className="hidden min-w-0 md:block md:max-w-[9rem] lg:max-w-[12rem] xl:max-w-[16rem]">
              {showHistoricalSource ? <GlobalSourceSelector /> : headerModeLabel ? modeBadge(headerModeLabel) : null}
            </div>

            <div className="ms-auto flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                data-testid="header-search-mobile"
                onClick={openSearch}
                aria-label={t.shell.quickSearch}
                className="flex size-8 items-center justify-center rounded-lg border border-(--pw-border) text-(--pw-muted) md:hidden"
              >
                <Search size={16} />
              </button>
              <RegionLanguageSelector appearance="app" />
              <ThemeToggle />
              <NotificationBell locale={locale} label={t.shell.notifications} markAllRead={t.shell.markAllRead} notifications={notifications} />
              {showCopilot && (
                <button
                  type="button"
                  aria-label={t.shell.copilotButton}
                  aria-expanded={showAssistantPanel || isCopilotOpen}
                  aria-controls={showAssistantPanel ? "assistant-dock" : "avenqo-central-dialog"}
                  onClick={onAssistantButton}
                  className="flex h-8 items-center gap-1.5 rounded-lg bg-(--pw-primary) px-2.5 text-xs font-semibold text-white shadow-[0_0_16px_-4px_var(--pw-primary)] focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
                >
                  <Sparkles className="size-3.5 text-white" aria-hidden="true" />
                  <span className="hidden min-w-0 truncate 2xl:inline">{t.shell.copilotButton}</span>
                </button>
              )}
              <ProfileMenu
                locale={locale}
                name={displayName}
                initials={initials}
                canSettings={canAdmin}
                settingsLabel={t.navigation.settings}
                signOutLabel={t.shell.signOut}
                onSignOut={handleSignOut}
              />
            </div>
          </div>
          {allows(["data:read", "data:manage", "retail:read"]) && (
            <div data-testid="header-dataset-mobile" className="min-w-0 px-2 pb-2 sm:px-4 md:hidden">
              {showHistoricalSource ? <GlobalSourceSelector wide /> : headerModeLabel ? modeBadge(headerModeLabel) : null}
            </div>
          )}
          <div data-testid="header-search-tablet" className="hidden" aria-hidden="true" />
        </div>

        <div data-testid="app-body" className="flex min-w-0 flex-1 gap-3 overflow-x-clip px-2 pt-3 sm:px-4 lg:px-5">
          <main data-testid="app-main" className="min-w-0 flex-1 pb-[calc(var(--app-bottom-nav-h,0px)+1rem)] focus:outline-none">
            {session.error ? <RequestFailure error={session.error} retry={() => { void session.reload(); }} />
              : session.identity ? <>
                {session.sourceError && <RequestFailure error={session.sourceError} retry={() => { void session.reload(); }} />}
                <WorkspaceReadinessGate>{children}</WorkspaceReadinessGate>
              </> : <div role="status">{catalog.company.connectionsLoading}</div>}
          </main>
          {showAssistantPanel && (
            <div id="assistant-dock" data-testid="assistant-dock" className={`w-[14.5rem] shrink-0 min-[1500px]:w-[16rem] sticky top-[calc(var(--app-header-h,0px)+0.75rem)] hidden h-[calc(100dvh-var(--app-header-h,0px)-1.5rem)] self-start xl:block`}>
              <AssistantPanel
                locale={locale}
                firstName={currentUser?.first_name ?? ""}
                activeRoute={pathname}
                errorText={t.copilot.errorPrompt}
                onOpenFull={() => setIsCopilotOpen(true)}
                onCollapse={() => setAssistantPanel(true)}
              />
            </div>
          )}
        </div>

        <WorkspaceFooter locale={locale} canSecurity={allows(["company:manage"])} />
        <TrialLifecycleOverlays enabled={Boolean(currentUser?.id && !currentUser?.is_platform_admin)} />
        <div aria-hidden="true" className="h-[var(--app-bottom-nav-h,0px)] md:hidden" />
      </div>

      {/* Mobile Bottom Navigation Bar (< 768px) */}
      <nav
        ref={bottomNavRef}
        data-testid="mobile-bottom-nav"
        aria-label={copy.mobileNavAria}
        className="md:hidden fixed bottom-0 inset-x-0 z-30 grid auto-cols-fr grid-flow-col items-stretch gap-0.5 border-t border-(--pw-border) bg-[color-mix(in_srgb,var(--pw-canvas)_92%,transparent)] px-1 pb-[max(0.25rem,env(safe-area-inset-bottom))] pt-1 backdrop-blur-md"
      >
        <BottomNavLink href="/home" active={pathname === "/home"} icon={<Home size={18} />} label={globalV3Text(locale, "Accueil", "Home")} />
        {allows(["data:read"]) && (
          <BottomNavLink
            href="/dashboard"
            active={pathname === "/dashboard"}
            icon={<LayoutDashboard size={18} />}
            label={t.navigation.dashboard}
            onClick={() => window.dispatchEvent(new Event("avenqo:dashboard-nav-reset"))}
          />
        )}
        {allows(["data:read", "retail:read"]) ? (
          <BottomNavLink href="/enterprise-intelligence" active={pathname.startsWith("/enterprise-intelligence")} icon={<Gem size={18} />} label={officialSpaceLabel(locale, "enterprise")} />
        ) : null}
        {allows(["data:read"]) ? (
          <BottomNavLink href="/documents-storage" active={pathname.startsWith("/documents-storage") || pathname.startsWith("/data")} icon={<Database size={18} />} label={globalV3Text(locale, "Documents", "Documents")} />
        ) : null}
        {showCopilot && (
          <button
            type="button"
            onClick={() => setIsCopilotOpen(true)}
            aria-haspopup="dialog"
            className={`${BOTTOM_NAV_ITEM} text-(--pw-accent)`}
          >
            <span aria-hidden className="rounded-full bg-(--pw-chip) p-1">
              <Sparkles size={16} />
            </span>
            <span className={BOTTOM_NAV_LABEL}>{t.shell.copilotButton}</span>
          </button>
        )}
        {allows(["data:manage"]) && (
          <BottomNavLink href="/connections" active={pathname.startsWith("/connections")} icon={<Plug size={18} />} label={globalV3Text(locale, "Réseaux", "Links")} />
        )}
        <button
          type="button"
          onClick={() => setIsSidebarOpen(true)}
          aria-expanded={isSidebarOpen}
          aria-controls="app-sidebar"
          className={`${BOTTOM_NAV_ITEM} text-(--pw-muted)`}
        >
          <Menu aria-hidden size={18} />
          <span className={BOTTOM_NAV_LABEL}>{t.shell.workspace}</span>
        </button>
      </nav>

      {/* Global Command Palette */}
      <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
        authorizedModuleKeys={entitlementsStatus === "success" ? activeModuleKeys : null}
        grantedPermissions={granted ?? null}
        t={t}
        onTriggerAction={(actionId) => {
          if (actionId === "open-copilot" && showCopilot) setIsCopilotOpen(true);
        }}
      />

      {/* Avenqo Copilot Assistant Drawer */}
      <AvenqoCopilot
        isOpen={isCopilotOpen}
        onClose={() => setIsCopilotOpen(false)}
        activeRoute={pathname}
        tenantName={activeTenant}
        t={t}
      />
    </div>
  );
}

const ASSISTANT_PREF_EVENT = "avenqo:assistant-pref";
function subscribeAssistantPref(callback: () => void) {
  window.addEventListener(ASSISTANT_PREF_EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(ASSISTANT_PREF_EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}

function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const list = window.matchMedia(query);
    const update = () => setMatches(list.matches);
    update();
    list.addEventListener("change", update);
    return () => list.removeEventListener("change", update);
  }, [query]);
  return matches;
}

const BOTTOM_NAV_ITEM = "flex min-h-12 min-w-0 flex-col items-center justify-start gap-0.5 rounded-lg px-0.5 py-1 text-[11px] font-semibold leading-tight focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0076FF]";
const BOTTOM_NAV_LABEL = "line-clamp-2 w-full text-center [overflow-wrap:anywhere] hyphens-auto";

function BottomNavLink({ href, active, icon, label, onClick }: {
  href: string;
  active: boolean;
  icon: React.ReactNode;
  label: string;
  onClick?: () => void;
}) {
  return (
    <Link
      href={href}
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      className={`${BOTTOM_NAV_ITEM} ${active ? "text-[#0076FF] dark:text-[#00D4FF]" : "text-slate-500 dark:text-[#94A3B8]"}`}
    >
      <span aria-hidden className="p-1">{icon}</span>
      <span className={BOTTOM_NAV_LABEL}>{label}</span>
    </Link>
  );
}
