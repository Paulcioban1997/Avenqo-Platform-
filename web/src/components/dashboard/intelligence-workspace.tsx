"use client";

import { Activity, useEffect, useState } from "react";
import { useIntelligenceMode } from "@/lib/intelligence-mode-context";
import { ArrowRight, ChartNoAxesCombined, Globe2, Radio } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useSession } from "@/lib/session-context";
import { DashboardView } from "./dashboard-view";
import { LiveDashboardPanel } from "./live-dashboard-panel";
import { AccountingView } from "@/components/accounting/accounting-view";
import { BusinessGlobalIntelligence } from "@/components/global-intelligence/business-global-intelligence";

type Mode = "global" | "history" | "live";

export function IntelligenceWorkspace({ accounting = false }: { accounting?: boolean }) {
  const { identity } = useSession();
  // Changing company or employee must discard the previous workspace's state.
  return <Workspace key={`${identity?.company.id}:${identity?.user.id}`} companyId={identity?.company.id ?? ""} accounting={accounting} />;
}

function Workspace({ accounting, companyId }: { accounting: boolean; companyId: string }) {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const [mode, setMode] = useState<Mode | null>(accounting ? null : "global");
  const [visited, setVisited] = useState<Mode[]>(accounting ? [] : ["global"]);
  const shell = useIntelligenceMode();
  const setShellMode = shell?.setMode;
  useEffect(() => {
    setShellMode?.(mode);
    return () => setShellMode?.(null);
  }, [mode, setShellMode]);
  const select = (next: Mode) => {
    setVisited((previous) => previous.includes(next) ? previous : [...previous, next]);
    setMode(next);
  };
  const choices = (accounting ? ["history", "live"] : ["global", "history", "live"]) as Mode[];
  const labelFor = (choice: Mode) => dataModeLabel(locale, choice);
  const modesLabel = globalV3Text(locale, "Modes de données", "Data modes");
  return <section aria-label={modesLabel} data-company-id={companyId} className="w-full min-w-0 space-y-6 text-slate-900 dark:text-slate-100">
    <div className="sticky top-0 z-20 rounded-2xl border border-slate-200 bg-white/95 p-3 backdrop-blur dark:border-white/10 dark:bg-[#0B132B]/95">
      <div role="tablist" aria-label={modesLabel} title={modesLabel} className="flex flex-wrap gap-2">
        {choices.map((choice) => {
          const selected = mode === choice;
          const tone = choice === "history" ? "bg-blue-600 text-white" : choice === "live" ? "bg-emerald-700 text-white" : "bg-cyan-700 text-white";
          return <button
            key={choice}
            id={`data-mode-tab-${choice}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`data-mode-panel-${choice}`}
            title={labelFor(choice)}
            onClick={() => select(choice)}
            className={`rounded-xl px-4 py-2 text-sm font-semibold focus-visible:outline-2 ${selected ? tone : "border border-slate-300 text-slate-800 dark:border-white/20 dark:text-slate-100"}`}
          >
            {labelFor(choice)}
          </button>;
        })}
      </div>
    </div>
    {!mode && <div className="mx-auto w-full max-w-6xl py-6 sm:py-12">
      <p className="text-center text-sm font-bold tracking-widest text-blue-600 dark:text-blue-400">AVENQO · BUSINESS INTELLIGENCE</p>
      <h1 className="mt-4 text-center text-3xl font-extrabold sm:text-4xl">{fr ? "Choisissez votre mode de données" : "Choose your data mode"}</h1>
      <p className="mx-auto mt-3 max-w-2xl text-center text-slate-600 dark:text-slate-400">{fr ? "Analysez votre historique ou suivez les opérations de votre entreprise." : "Explore your history or follow your business operations."}</p>
      <div className="mt-8 grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {choices.map((choice) => <button key={choice} type="button" title={labelFor(choice)} onClick={() => select(choice)} className="group flex flex-col items-start rounded-3xl border border-slate-200 bg-white p-7 text-left shadow-sm transition hover:-translate-y-1 hover:shadow-lg focus-visible:outline-2 focus-visible:outline-blue-500 dark:border-white/10 dark:bg-[#111D3D] sm:p-10">
          {choice === "global" ? <Globe2 className="mb-8 h-14 w-14 text-cyan-500" /> : choice === "history" ? <ChartNoAxesCombined className="mb-8 h-14 w-14 text-blue-500" /> : <Radio className="mb-8 h-14 w-14 text-emerald-500" />}
          <h2 className="text-2xl font-bold">{labelFor(choice)}</h2>
          <p className="mb-8 mt-3 flex-1 text-slate-600 dark:text-slate-300">{choice === "global" ? globalV3Text(locale, "Sites de votre entreprise dont l’emplacement est déjà enregistré.", "Your company’s sites whose location is already stored.") : choice === "history" ? (fr ? "Documents importés, périodes, rapports et sources sélectionnées." : "Imported documents, periods, reports and selected sources.") : (fr ? "Événements autorisés, activité sectorielle et état des synchronisations." : "Authorized events, sector activity and synchronization status.")}</p>
          <span className={`flex w-full items-center justify-between rounded-xl px-5 py-3 font-bold text-white ${choice === "history" ? "bg-blue-600" : "bg-emerald-700"}`}>{fr ? "Accéder" : "Open"}<ArrowRight size={18} /></span>
        </button>)}
      </div>
    </div>}
    {/* Activity preserves each view's local filters while suspending effects/SSE when hidden. */}
    {visited.includes("history") && <Activity mode={mode === "history" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-history" aria-labelledby="data-mode-tab-history">
        {accounting ? <AccountingView /> : <DashboardView historicalOnly />}
      </div>
    </Activity>}
    {visited.includes("global") && <Activity mode={mode === "global" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-global" aria-labelledby="data-mode-tab-global">
        <BusinessGlobalIntelligence />
      </div>
    </Activity>}
    {visited.includes("live") && <Activity mode={mode === "live" ? "visible" : "hidden"}>
      <div role="tabpanel" id="data-mode-panel-live" aria-labelledby="data-mode-tab-live" className="w-full space-y-4">
        {accounting && <p className="rounded-xl border border-amber-300 p-4 text-sm dark:border-amber-800">{fr ? "Activité opérationnelle : les ventes et paiements ci-dessous ne remplacent pas les écritures validées du Grand Livre. Retrouvez la comptabilité et les documents fiscaux en mode historique." : "Operational activity: sales and payments below do not replace approved General Ledger entries. Accounting and tax documents are available in historical mode."}</p>}
        <LiveDashboardPanel locale={locale} />
      </div>
    </Activity>}
  </section>;
}
