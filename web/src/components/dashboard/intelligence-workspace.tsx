"use client";

import { Activity, Suspense, useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "next/navigation";
import { isDataMode, useIntelligenceMode, type DataMode } from "@/lib/intelligence-mode-context";
import { ArrowRight, ChartNoAxesCombined, Globe2, Info, Radio } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useSession } from "@/lib/session-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { premiumCopy } from "@/components/premium/premium-copy";
import { DashboardView } from "./dashboard-view";
import { LiveDashboardPanel } from "./live-dashboard-panel";
import { AccountingView } from "@/components/accounting/accounting-view";
import { BusinessGlobalIntelligence } from "@/components/global-intelligence/business-global-intelligence";

type Mode = DataMode;

const MODE_ICON = { global: Globe2, history: ChartNoAxesCombined, live: Radio } as const;
const MODE_TONE = {
  global: "bg-cyan-700 text-white",
  history: "bg-blue-600 text-white",
  live: "bg-emerald-700 text-white",
} as const;

function greetingKey(date: Date): "greetingMorning" | "greetingAfternoon" | "greetingEvening" {
  const hour = date.getHours();
  return hour < 12 ? "greetingMorning" : hour < 18 ? "greetingAfternoon" : "greetingEvening";
}

export function IntelligenceWorkspace({ accounting = false }: { accounting?: boolean }) {
  const { identity, activeDataSources } = useSession();
  const scope = `${identity?.company.id}:${identity?.user.id}`;
  const [firstScope] = useState(scope);
  // Changing company or employee must discard the previous workspace's state, including a mode deep link.
  return <Suspense fallback={null}><Workspace key={scope} companyId={identity?.company.id ?? ""} firstName={identity?.user.first_name ?? ""} hasSources={(activeDataSources?.length ?? 0) > 0} accounting={accounting} ignoreLocation={firstScope !== scope} /></Suspense>;
}

function clearModeFromLocation() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("mode")) return;
  url.searchParams.delete("mode");
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

function Workspace({ accounting, companyId, firstName, hasSources, ignoreLocation }: { accounting: boolean; companyId: string; firstName: string; hasSources: boolean; ignoreLocation: boolean }) {
  const premium = premiumCopy(useLocale().locale);
  const [subtitleSlot, setSubtitleSlot] = useState<HTMLElement | null>(null);
  const [controlsSlot, setControlsSlot] = useState<HTMLElement | null>(null);
  const { locale } = useLocale();
  const t = useCallback((french: string, english: string) => globalV3Text(locale, french, english), [locale]);
  const choices = (accounting ? ["history", "live"] : ["global", "live", "history"]) as Mode[];
  const allowed = useCallback((value: unknown): value is Mode => isDataMode(value) && (!accounting || value !== "global"), [accounting]);
  const searchParams = useSearchParams();
  const rawRequested = ignoreLocation ? null : searchParams?.get("mode") ?? null;
  const normalizedRequested =
    rawRequested === "historical"
      ? "history"
      : rawRequested === "realtime"
        ? "live"
        : rawRequested;
  const hasDeepLink = Boolean(
    !ignoreLocation &&
      accounting &&
      (searchParams?.get("tab") || searchParams?.get("order") || searchParams?.get("invoice") ||
        (typeof window !== "undefined" &&
          (window.location.hash === "#transactions-receipts" || window.location.hash === "#ocr-documents"))),
  );
  const tabParam = ignoreLocation ? "" : (searchParams?.get("tab") || "").toLowerCase();
  const inferredAccountingMode: Mode | null =
    hasDeepLink ? (tabParam === "realtime" ? "live" : "history") : null;
  const requested = allowed(normalizedRequested) ? normalizedRequested : inferredAccountingMode;
  const [mode, setMode] = useState<Mode | null>(() => allowed(requested) ? requested : hasSources ? "history" : accounting ? "history" : "global");
  const [visited, setVisited] = useState<Mode[]>(() => (mode ? [mode] : []));
  const [seenRequest, setSeenRequest] = useState(requested);
  if (requested !== seenRequest) {
    // A mode link (sidebar, back/forward) changed the URL while this workspace stayed mounted.
    setSeenRequest(requested);
    if (allowed(requested)) {
      setMode(requested);
      setVisited((previous) => previous.includes(requested) ? previous : [...previous, requested]);
    }
  }
  const tabRefs = useRef<Partial<Record<Mode, HTMLButtonElement | null>>>({});
  const shell = useIntelligenceMode();
  const setShellMode = shell?.setMode;
  useEffect(() => {
    setShellMode?.(mode);
    return () => setShellMode?.(null);
  }, [mode, setShellMode]);

  const show = useCallback((next: Mode) => {
    setVisited((previous) => previous.includes(next) ? previous : [...previous, next]);
    setMode(next);
  }, []);
  const select = useCallback((next: Mode) => {
    show(next);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("mode", next);
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
    }
  }, [show]);

  useEffect(() => {
    if (ignoreLocation) clearModeFromLocation();
  }, [ignoreLocation]);

  const labelFor = (choice: Mode) => dataModeLabel(locale, choice);
  const modesLabel = t("Modes de données", "Data modes");
  const focusTab = (choice: Mode) => {
    select(choice);
    tabRefs.current[choice]?.focus();
  };
  const onTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
    const forward = rtl ? "ArrowLeft" : "ArrowRight";
    const backward = rtl ? "ArrowRight" : "ArrowLeft";
    let target: number | null = null;
    if (event.key === forward) target = (index + 1) % choices.length;
    else if (event.key === backward) target = (index - 1 + choices.length) % choices.length;
    else if (event.key === "Home") target = 0;
    else if (event.key === "End") target = choices.length - 1;
    if (target === null) return;
    event.preventDefault();
    focusTab(choices[target]);
  };
  const descriptionFor = (choice: Mode) => choice === "global"
    ? t("Sites de votre entreprise dont l’emplacement est déjà enregistré.", "Your company’s sites whose location is already stored.")
    : choice === "history"
      ? t("Documents importés, périodes, rapports et sources sélectionnées.", "Imported documents, periods, reports and selected sources.")
      : t("Événements autorisés, activité sectorielle et état des synchronisations.", "Authorized events, sector activity and synchronization status.");
  const snapshotNotice = premium.snapshotNotice;

  const modeTabs = <div role="tablist" aria-label={modesLabel} className="pw-segment max-w-full">
    {choices.map((choice, index) => {
      const selected = mode === choice;
      const Icon = MODE_ICON[choice];
      const dimTag =
        choice === "global"
          ? t("Portée", "Scope")
          : choice === "live"
            ? t("Opérationnel", "Operational")
            : t("Analytique", "Analytical");
      return <button
        key={choice}
        ref={(element) => { tabRefs.current[choice] = element; }}
        id={`data-mode-tab-${choice}`}
        type="button"
        role="tab"
        data-mode={choice}
        aria-selected={selected}
        aria-controls={`data-mode-panel-${choice}`}
        data-dimension={dimTag}
        title={descriptionFor(choice)}
        tabIndex={selected || (!mode && index === 0) ? 0 : -1}
        onClick={() => select(choice)}
        onKeyDown={(event) => onTabKeyDown(event, index)}
        className="focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--pw-accent)"
      >
        <Icon aria-hidden className="size-3.5 shrink-0" />
        <span className="min-w-0 [overflow-wrap:anywhere]">{labelFor(choice)}</span>
      </button>;
    })}
  </div>;
  const greetingText = getAppTranslations(locale).dashboard[greetingKey(new Date())];
  const slotsReady = mode === "history" && !accounting ? { subtitle: subtitleSlot, controls: controlsSlot } : undefined;

  const isCompactGlobal = !accounting && mode === "global";

  return <section aria-label={modesLabel} data-company-id={companyId} className="w-full min-w-0 space-y-2.5 text-(--pw-text)">
    <div data-testid="data-mode-bar" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      {!accounting && !isCompactGlobal && <div className="min-w-0 basis-80 max-w-md shrink">
        <h1 className="text-xl font-extrabold tracking-tight text-(--pw-text) sm:text-2xl">{premium.greeting(firstName, greetingText)}</h1>
        <p className="mt-0.5 text-xs text-(--pw-muted)">{premium.greetingSub}</p>
      </div>}
      <div className={`flex min-w-0 flex-1 flex-wrap items-center gap-2 ${isCompactGlobal ? "justify-between" : "basis-[28rem] justify-end"}`}>
        {modeTabs}
        <div ref={setControlsSlot} className="min-w-0 max-w-full empty:hidden" />
      </div>
    </div>
    {!accounting && !isCompactGlobal && <div className="pw-source-line flex min-w-0 flex-wrap items-center gap-x-4 gap-y-0.5 empty:hidden">
      <p ref={setSubtitleSlot} className="text-[12px] text-(--pw-muted) empty:hidden" />
      <p className="text-[11px] font-medium text-(--pw-muted)">
        {t("Portée : Données globales · Temporalité : Temps réel & Historique", "Scope: Global data · Temporality: Real-time & Historical")}
      </p>
      {mode === "history" && <p className="flex items-center gap-1.5 text-[12px] text-(--pw-muted)">
        <Info aria-hidden className="size-3 shrink-0 text-(--pw-accent)" />
        <span>{snapshotNotice}</span>
      </p>}
    </div>}
    {accounting && mode === "history" && <p className="flex items-center gap-1.5 text-[12px] text-(--pw-muted)">
      <Info aria-hidden className="size-3 shrink-0 text-(--pw-accent)" />
      <span>{snapshotNotice}</span>
    </p>}
    {!mode && <div className="mx-auto w-full max-w-6xl py-4 sm:py-10">
      <p className="text-center text-xs font-bold tracking-widest text-blue-600 sm:text-sm dark:text-blue-400">AVENQO · BUSINESS INTELLIGENCE</p>
      <h1 className="mt-3 text-center text-2xl font-extrabold sm:mt-4 sm:text-4xl">{t("Choisissez votre mode de données", "Choose your data mode")}</h1>
      <p className="mx-auto mt-3 max-w-2xl text-center text-sm text-slate-600 sm:text-base dark:text-slate-400">{t("Analysez votre historique ou suivez les opérations de votre entreprise.", "Explore your history or follow your business operations.")}</p>
      <div className="mt-6 grid gap-4 sm:mt-8 sm:gap-6 md:grid-cols-2 xl:grid-cols-3">
        {choices.map((choice) => {
          const Icon = MODE_ICON[choice];
          return <button key={choice} type="button" onClick={() => select(choice)} className="group flex flex-col items-start rounded-3xl border border-slate-200 bg-white p-5 text-start shadow-sm transition hover:-translate-y-1 hover:shadow-lg focus-visible:outline-2 focus-visible:outline-blue-500 sm:p-10 dark:border-white/10 dark:bg-[#111D3D]">
            <Icon aria-hidden className={`mb-5 h-10 w-10 sm:mb-8 sm:h-14 sm:w-14 ${choice === "global" ? "text-cyan-500" : choice === "history" ? "text-blue-500" : "text-emerald-500"}`} />
            <h2 className="text-xl font-bold sm:text-2xl">{labelFor(choice)}</h2>
            <p className="mb-6 mt-3 flex-1 text-sm text-slate-600 sm:mb-8 sm:text-base dark:text-slate-300">{descriptionFor(choice)}</p>
            {choice === "history" && <p className="mb-4 text-xs text-slate-500 dark:text-slate-400">{snapshotNotice}</p>}
            <span className={`flex w-full items-center justify-between rounded-xl px-5 py-3 font-bold text-white ${MODE_TONE[choice]}`}>{t("Ouvrir ce mode", "Open this mode")}<ArrowRight aria-hidden size={18} className="rtl:rotate-180" /></span>
          </button>;
        })}
      </div>
    </div>}
    {/* Activity preserves each view's local filters while suspending effects/SSE when hidden. */}
    {visited.includes("history") && <Activity mode={mode === "history" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-history" aria-labelledby="data-mode-tab-history" className="w-full space-y-4">
        {accounting ? <AccountingView /> : <DashboardView historicalOnly headerSlots={slotsReady} />}
      </div>
    </Activity>}
    {visited.includes("global") && <Activity mode={mode === "global" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-global" aria-labelledby="data-mode-tab-global">
        <BusinessGlobalIntelligence onOpenMode={select} />
      </div>
    </Activity>}
    {visited.includes("live") && <Activity mode={mode === "live" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-live" aria-labelledby="data-mode-tab-live" className="w-full space-y-4">
        {accounting ? (
          <>
            <p className="rounded-xl border border-amber-300/60 bg-amber-50/60 px-4 py-3 text-xs text-amber-900 dark:border-amber-800/60 dark:bg-amber-950/25 dark:text-amber-100">
              {t("Activité opérationnelle : les ventes et paiements ci-dessous ne remplacent pas les écritures validées du Grand Livre. Retrouvez la comptabilité et les documents fiscaux en mode historique.", "Operational activity: sales and payments below do not replace approved General Ledger entries. Accounting and tax documents are available in historical mode.")}
            </p>
            <AccountingView initialTab="realtime" />
          </>
        ) : (
          <LiveDashboardPanel locale={locale} otherModes={choices.filter((choice) => choice !== "live").map((choice) => ({ id: choice, label: labelFor(choice) }))} onOpenMode={(next) => select(next as Mode)} />
        )}
      </div>
    </Activity>}
  </section>;
}
