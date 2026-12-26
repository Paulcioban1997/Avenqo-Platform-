"use client";

import Link from "next/link";
import { Activity, Clock, History, Radio } from "lucide-react";
import { meanConfidencePercent, recommendationBucket } from "@/lib/enterprise-intelligence/model";
import type { EnterpriseIntelligenceData, ForecastHorizon } from "@/lib/enterprise-intelligence/types";
import { useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { EiCard, EiGauge, EiSkeleton } from "./cosmic-primitives";
import { EiSummaryTiles } from "./enterprise-intelligence-summary";
import { BreakdownSection } from "./ei-breakdown-section";
import { ForecastSection } from "./ei-forecast-section";
import { AnomaliesSection, RecommendationsSection } from "./ei-lists-section";

function ConfidenceCard({ data }: { data: EnterpriseIntelligenceData }) {
  const { locale, c, shared } = useEiCopy();
  const items = data.recommendations.data?.recommendations ?? [];
  const percent = meanConfidencePercent(items);
  const counts = { high: 0, medium: 0, low: 0 };
  items.forEach((item) => {
    counts[recommendationBucket(item)] += 1;
  });
  const total = items.length;
  const freshness = data.sales.data?.data_freshness;
  const updated = freshness?.last_updated_at ? new Date(freshness.last_updated_at) : null;
  const updatedText = updated && !Number.isNaN(updated.getTime()) ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(updated) : null;
  const rows = [
    { id: "high", label: c.priorityHigh, value: counts.high, color: "var(--ei-amber)" },
    { id: "medium", label: c.priorityMedium, value: counts.medium, color: "var(--ei-accent)" },
    { id: "low", label: c.priorityLow, value: counts.low, color: "var(--ei-green)" },
  ];
  return (
    <EiCard title={locale.startsWith("fr") ? "Priorités & provenance des données" : "Priorities & data provenance"} data-testid="ei-confidence-card">
      {data.recommendations.state === "loading" ? (
        <EiSkeleton style={{ height: 140 }} />
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs" style={{ borderColor: "var(--ei-line-soft)" }}>
            <span className="ei-muted">
              {locale.startsWith("fr") ? "Méthode d'analyse" : "Analysis method"}
            </span>
            <span className="font-semibold" style={{ color: "var(--ei-accent)" }}>
              {locale.startsWith("fr") ? "Règles déterministes · Données autorisées" : "Deterministic rules · Authorized data"}
            </span>
          </div>
          <ul className="m-0 flex min-w-[10rem] flex-1 list-none flex-col gap-2.5 p-0">
            {rows.map((row) => (
              <li key={row.id} className="text-xs">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="ei-muted">
                    {shared.priority}: {row.label}
                  </span>
                  <span className="font-semibold">{row.value}</span>
                </div>
                <div style={{ height: 6, borderRadius: 4, background: "color-mix(in srgb, var(--ei-text) 10%, transparent)" }} aria-hidden="true">
                  <div style={{ height: "100%", width: `${total ? (row.value / total) * 100 : 0}%`, borderRadius: 4, background: row.color, boxShadow: `0 0 10px ${row.color}` }} />
                </div>
              </li>
            ))}
          </ul>
          {percent !== null && percent < 100 ? (
            <p className="m-0 text-[11px] ei-muted">
              {locale.startsWith("fr")
                ? `Indice moyen des règles déclenchées : ${percent} % (${total} recommandation(s)).`
                : `Average triggered-rule indicator: ${percent}% (${total} recommendation(s)).`}
            </p>
          ) : null}
        </div>
      )}
      {updatedText ? (
        <div className="mt-3 flex flex-wrap items-center gap-2" data-testid="ei-freshness">
          <Clock className="h-3.5 w-3.5 ei-muted" aria-hidden="true" />
          <span className="text-[11px] ei-muted">{updatedText}</span>
        </div>
      ) : null}
    </EiCard>
  );
}

function DataModesCard({ data }: { data: EnterpriseIntelligenceData }) {
  const { c, shared } = useEiCopy();
  const live = data.live.data;
  const modes = [
    { id: "global", label: shared.modeGlobal, icon: Activity },
    { id: "live", label: shared.modeLive, icon: Radio },
    { id: "history", label: shared.modeHistory, icon: History },
  ];
  return (
    <EiCard title={shared.dataModes} subtitle={c.modesNote} data-testid="ei-data-modes">
      <div className="flex flex-wrap gap-2">
        {modes.map(({ id, label, icon: Icon }) => (
          <Link key={id} href={`/dashboard?mode=${id}`} className="ei-btn no-underline">
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
            {label}
          </Link>
        ))}
      </div>
      {live?.is_live === true && live.triggered_alerts.length > 0 ? (
        <div className="mt-3">
          <div className="mb-1 text-xs font-semibold">{c.triggeredAlerts}</div>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {live.triggered_alerts.slice(0, 3).map((alert) => (
              <li key={alert.id} className="ei-row" data-tone="amber" style={{ padding: "0.45rem 0.6rem" }}>
                <span className="text-xs font-medium" style={{ overflowWrap: "anywhere" }}>
                  {alert.name ?? alert.metric_key ?? alert.id}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </EiCard>
  );
}

export function OverviewSection({ data, horizon, onHorizon }: { data: EnterpriseIntelligenceData; horizon: ForecastHorizon; onHorizon: (horizon: ForecastHorizon) => void }) {
  return (
    <div className="flex flex-col gap-4" data-testid="ei-overview">
      <EiSummaryTiles data={data} />
      <div className="ei-grid-overview">
        <ForecastSection data={data} horizon={horizon} onHorizon={onHorizon} full={false} />
        <ConfidenceCard data={data} />
      </div>
      <BreakdownSection data={data} />
      <div className="ei-grid-two">
        <AnomaliesSection data={data} full={false} limit={3} />
        <RecommendationsSection data={data} full={false} limit={3} />
      </div>
      <DataModesCard data={data} />
    </div>
  );
}
