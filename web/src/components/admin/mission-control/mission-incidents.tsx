"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle } from "lucide-react";
import type { CommercialCatalog, Overview } from "../platform-types";
import { planAllowances } from "./mission-model";
import { AlertsPanel, HealthPanel, type Translate } from "./mission-panels";

/** Computed health checks and alerts only. There is no incident register, so none is simulated. */
export function MissionIncidents({ data, catalog, apiLatencyMs, locale, t }: {
  data: Overview;
  catalog: CommercialCatalog | null;
  apiLatencyMs: number | null;
  locale: string;
  t: Translate;
}) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const allowances = useMemo(() => planAllowances(catalog?.plans), [catalog]);
  return (
    <div className="mc-view" data-testid="mission-incidents">
      <div className="mc-title">
        <AlertTriangle aria-hidden="true" style={{ color: "#ff5470" }} />
        <div>
          <h1>{t("Incidents et santé", "Incidents and health")}</h1>
          <p>{t("Contrôles calculés à partir des données réelles de la plateforme", "Checks computed from real platform data")}</p>
        </div>
      </div>
      <div className="mc-row mc-row-b" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(20em, 1fr))" }}>
        <HealthPanel data={data} apiLatencyMs={apiLatencyMs} now={now} t={t} />
        <AlertsPanel data={data} allowances={allowances} now={now} locale={locale} t={t} />
      </div>
      <p className="mc-banner">
        {t(
          "Aucun registre d’incidents n’est connecté : l’historique d’incidents, les maintenances planifiées et le taux de disponibilité ne sont pas évalués et ne sont jamais simulés.",
          "No incident register is connected: incident history, planned maintenance and uptime are not evaluated and are never simulated.",
        )}
      </p>
    </div>
  );
}
