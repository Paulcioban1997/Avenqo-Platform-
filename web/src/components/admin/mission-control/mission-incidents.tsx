"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle } from "lucide-react";
import type { CommercialCatalog, Overview } from "../platform-types";
import { planAllowances } from "./mission-model";
import { AlertsPanel, AvailabilityComponents, HealthPanel, IncidentList, type Translate } from "./mission-panels";
import type { PmcMetrics } from "./pmc-metrics";

/** Computed health checks and alerts only. There is no incident register, so none is simulated. */
export function MissionIncidents({ data, catalog, apiLatencyMs, metrics, locale, t }: {
  data: Overview;
  catalog: CommercialCatalog | null;
  apiLatencyMs: number | null;
  metrics: PmcMetrics;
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
        <HealthPanel data={data} apiLatencyMs={apiLatencyMs} now={now} metrics={metrics} locale={locale} t={t} />
        <AlertsPanel data={data} allowances={allowances} now={now} locale={locale} t={t} />
      </div>
      {metrics.incidents.state === "ready" || metrics.availability.state === "ready" ? (
        <section className="mc-panel" data-testid="mission-incident-register" aria-label={t("Historique des incidents", "Incident history")}>
          <header className="mc-panel-head"><h2>{t("Historique des incidents", "Incident history")}</h2></header>
          <AvailabilityComponents metrics={metrics} locale={locale} t={t} />
          {metrics.incidents.state === "ready" && metrics.incidents.data.incidents.length > 0 ? (
            <IncidentList metrics={metrics} locale={locale} now={now} t={t} />
          ) : metrics.availability.state === "ready" && metrics.availability.data.evaluated ? (
            <p className="mc-note">{t("Aucun incident enregistré sur la période mesurée.", "No incident recorded in the measured period.")}</p>
          ) : (
            <p className="mc-note">
              {t(
                "Aucun historique mesuré n’est disponible : l’historique d’incidents et le taux de disponibilité ne sont pas évalués et ne sont jamais simulés.",
                "No measured history is available: incident history and availability are not evaluated and are never simulated.",
              )}
            </p>
          )}
        </section>
      ) : (
        <p className="mc-banner">
          {t(
            "Aucun historique mesuré n’est disponible : l’historique d’incidents et le taux de disponibilité ne sont pas évalués et ne sont jamais simulés.",
            "No measured history is available: incident history and availability are not evaluated and are never simulated.",
          )}
        </p>
      )}
    </div>
  );
}
