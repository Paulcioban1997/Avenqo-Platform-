"use client";

import { Activity, Suspense, useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "next/navigation";
import { isDataMode, useIntelligenceMode, type DataMode } from "@/lib/intelligence-mode-context";
import { ArrowRight, ChartNoAxesCombined, Globe2, Info, Radio } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useSession } from "@/lib/session-context";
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

export function IntelligenceWorkspace({ accounting = false }: { accounting?: boolean }) {
  const { identity } = useSession();
  const scope = `${identity?.company.id}:${identity?.user.id}`;
  const [firstScope] = useState(scope);
  // Changing company or employee must discard the previous workspace's state, including a mode deep link.
  return <Suspense fallback={null}><Workspace key={scope} companyId={identity?.company.id ?? ""} accounting={accounting} ignoreLocation={firstScope !== scope} /></Suspense>;
}

function clearModeFromLocation() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("mode")) return;
  url.searchParams.delete("mode");
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

function Workspace({ accounting, companyId, ignoreLocation }: { accounting: boolean; companyId: string; ignoreLocation: boolean }) {
  const { locale } = useLocale();
  const t = useCallback((french: string, english: string) => globalV3Text(locale, french, english), [locale]);
  const choices = (accounting ? ["history", "live"] : ["global", "live", "history"]) as Mode[];
  const allowed = useCallback((value: unknown): value is Mode => isDataMode(value) && (!accounting || value !== "global"), [accounting]);
  const searchParams = useSearchParams();
  const requested = ignoreLocation ? null : searchParams?.get("mode") ?? null;
  const [mode, setMode] = useState<Mode | null>(() => allowed(requested) ? requested : accounting ? null : "global");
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
  const snapshotNotice = t("Un fichier importé est un instantané, pas un flux en temps réel.", "An imported file is a snapshot, not a real-time feed.");

  return <section aria-label={modesLabel} data-company-id={companyId} className="w-full min-w-0 space-y-5 text-slate-900 sm:space-y-6 dark:text-slate-100">
    <div data-testid="data-mode-bar" className="sticky top-[var(--app-header-h,0px)] z-20 -mx-1 rounded-2xl border border-slate-200 bg-white/95 p-1.5 shadow-sm backdrop-blur sm:mx-0 sm:p-2 dark:border-white/10 dark:bg-[#0B132B]/95">
      <div role="tablist" aria-label={modesLabel} className={`grid gap-1.5 ${choices.length === 3 ? "grid-cols-3" : "grid-cols-2"} sm:flex sm:flex-wrap`}>
        {choices.map((choice, index) => {
          const selected = mode === choice;
          const Icon = MODE_ICON[choice];
          return <button
            key={choice}
            ref={(element) => { tabRefs.current[choice] = element; }}
            id={`data-mode-tab-${choice}`}
            type="button"
            role="tab"
            data-mode={choice}
            aria-selected={selected}
            aria-controls={`data-mode-panel-${choice}`}
            tabIndex={selected || (!mode && index === 0) ? 0 : -1}
            onClick={() => select(choice)}
            onKeyDown={(event) => onTabKeyDown(event, index)}
            className={`flex min-h-11 min-w-0 flex-col items-center justify-center gap-1 rounded-xl px-2 py-1.5 text-center text-xs font-semibold leading-tight transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-500 sm:flex-row sm:gap-2 sm:px-4 sm:py-2 sm:text-sm ${selected ? MODE_TONE[choice] : "border border-slate-300 text-slate-800 hover:bg-slate-100 dark:border-white/20 dark:text-slate-100 dark:hover:bg-white/10"}`}
          >
            <Icon aria-hidden className="h-4 w-4 shrink-0" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{labelFor(choice)}</span>
          </button>;
        })}
      </div>
    </div>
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
        <p className="flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-900 dark:border-blue-400/20 dark:bg-blue-400/10 dark:text-blue-100">
          <Info aria-hidden className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{snapshotNotice}</span>
        </p>
        {accounting ? <AccountingView /> : <DashboardView historicalOnly />}
      </div>
    </Activity>}
    {visited.includes("global") && <Activity mode={mode === "global" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-global" aria-labelledby="data-mode-tab-global">
        <BusinessGlobalIntelligence onOpenMode={select} />
      </div>
    </Activity>}
    {visited.includes("live") && <Activity mode={mode === "live" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-live" aria-labelledby="data-mode-tab-live" className="w-full space-y-4">
        {accounting && <p className="rounded-xl border border-amber-300 p-4 text-sm dark:border-amber-800">{t("Activité opérationnelle : les ventes et paiements ci-dessous ne remplacent pas les écritures validées du Grand Livre. Retrouvez la comptabilité et les documents fiscaux en mode historique.", "Operational activity: sales and payments below do not replace approved General Ledger entries. Accounting and tax documents are available in historical mode.")}</p>}
        <LiveDashboardPanel locale={locale} otherModes={choices.filter((choice) => choice !== "live").map((choice) => ({ id: choice, label: labelFor(choice) }))} onOpenMode={(next) => select(next as Mode)} />
      </div>
    </Activity>}
  </section>;
}
