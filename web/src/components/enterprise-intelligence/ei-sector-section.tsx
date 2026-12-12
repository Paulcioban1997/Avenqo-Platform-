"use client";

import Link from "next/link";
import { useState } from "react";
import { Check, Compass, Info, Radio, X } from "lucide-react";
import { DisplayAmount } from "@/components/common/display-amount";
import { kpiLabel, moduleDisplayName } from "@/components/settings/company-sector-settings";
import { apiFetch } from "@/lib/api-request";
import { declaredSectors, sectorName } from "@/lib/enterprise-intelligence/model";
import type { EnterpriseIntelligenceData, LiveKpi } from "@/lib/enterprise-intelligence/types";
import { useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { companySectorLabel } from "@/lib/sectors/company-sectors";
import { EiCard, EiChip, EiEmpty, EiNotice, EiPlate, EiSkeleton } from "./cosmic-primitives";

function KpiValue({ kpi, locale, fallbackCurrency }: { kpi: LiveKpi; locale: string; fallbackCurrency?: string }) {
  const currency = kpi.currency ?? (kpi.unit === "currency" ? fallbackCurrency : null);
  if (currency) return <DisplayAmount amount={kpi.value} currency={currency} locale={locale} />;
  const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(kpi.value);
  return <>{kpi.unit === "percent" ? `${number}%` : number}</>;
}

export function SectorSection({ data }: { data: EnterpriseIntelligenceData }) {
  const { locale, c, shared } = useEiCopy();
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const resource = data.sector;
  const profile = resource.data;
  const live = data.live.data;
  const currency = data.sales.data?.currency ?? live?.currency;
  const liveByKey = new Map((live?.kpis ?? []).map((kpi) => [kpi.key, kpi]));

  const decide = async (id: string, action: "accept" | "dismiss") => {
    setBusy(id);
    setFailed(false);
    try {
      const response = await apiFetch(`/api/v1/company/sector-profile/suggestions/${encodeURIComponent(id)}/${action}`, { method: "POST" });
      if (!response.ok) throw new Error(String(response.status));
      data.reload();
    } catch {
      setFailed(true);
    } finally {
      setBusy(null);
    }
  };

  if (resource.state === "loading") {
    return (
      <div className="ei-grid-overview">
        <EiCard>
          <EiSkeleton style={{ height: 220 }} />
        </EiCard>
        <EiCard>
          <EiSkeleton style={{ height: 220 }} />
        </EiCard>
      </div>
    );
  }
  if (resource.state === "forbidden") {
    return (
      <EiCard title={c.tabSector}>
        <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />
      </EiCard>
    );
  }
  if (resource.state !== "ready" || !profile) {
    return (
      <EiCard title={c.tabSector}>
        <EiNotice kind="error" message={c.unavailable} retryLabel={shared.retry} onRetry={data.reload} />
      </EiCard>
    );
  }

  const sectors = declaredSectors(profile);

  return (
    <div className="flex flex-col gap-4" data-testid="ei-sector">
      <div className="ei-grid-overview">
        <EiCard
          title={
            <span className="inline-flex items-center gap-2">
              <Compass className="h-4 w-4" style={{ color: "var(--ei-accent)" }} aria-hidden="true" />
              {c.declaredSectors}
            </span>
          }
          action={
            <Link href="/settings" className="ei-link no-underline">
              {shared.sector}
            </Link>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            {sectors.map((entry, index) => (
              <EiChip key={`${entry.code}-${index}`} tone={index === 0 ? "blue" : undefined}>
                {index === 0 ? `${c.primarySector} · ` : ""}
                {sectorName(entry, locale)}
              </EiChip>
            ))}
            {profile.needs_confirmation ? <EiChip tone="amber">{c.sectorToConfirm}</EiChip> : null}
          </div>

          <h4 className="ei-card-title mt-5 mb-2">{c.sectorIndicators.replace("{n}", String(profile.suggested_kpis.length))}</h4>
          {profile.suggested_kpis.length ? (
            <ul className="m-0 grid list-none gap-2.5 p-0" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(11rem, 1fr))" }} data-testid="ei-sector-kpis">
              {profile.suggested_kpis.map((definition) => {
                const measured = liveByKey.get(definition.key);
                return (
                  <li key={definition.key} className="ei-row" style={{ flexDirection: "column", gap: "0.25rem" }}>
                    <span className="text-xs ei-muted">{kpiLabel(definition, locale)}</span>
                    <span className="text-lg font-bold">{measured ? <KpiValue kpi={measured} locale={locale} fallbackCurrency={currency} /> : "—"}</span>
                    {measured && typeof measured.delta_percent === "number" ? (
                      <span className={`text-xs ${measured.delta_percent >= 0 ? "ei-delta-up" : "ei-delta-down"}`}>
                        {measured.delta_percent > 0 ? "+" : ""}
                        {new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(measured.delta_percent)}%
                      </span>
                    ) : !measured ? (
                      <span className="text-[11px] ei-muted">{c.noLiveSignals}</span>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : (
            <EiEmpty compactSize title={shared.insufficient} />
          )}

          <p className="m-0 mt-4 flex items-start gap-2 text-xs ei-muted" style={{ lineHeight: 1.5 }} data-testid="ei-benchmark-note">
            <Info className="mt-0.5 h-3.5 w-3.5 flex-none" aria-hidden="true" />
            {c.benchmarkNote}
          </p>
        </EiCard>

        <div className="flex min-w-0 flex-col gap-4">
          <EiCard title={c.suggestedSectors} data-testid="ei-sector-suggestions">
            {profile.suggestions.length ? (
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {profile.suggestions.map((suggestion) => (
                  <li key={suggestion.id} className="ei-row" style={{ alignItems: "center", flexWrap: "wrap" }}>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-semibold">{companySectorLabel(suggestion.code, locale)}</div>
                      <div className="text-[11px] ei-muted">
                        {c.confidence}: {Math.round(Math.min(1, Math.max(0, suggestion.confidence)) * 100)}%
                        {suggestion.sources[0]?.name ? ` · ${suggestion.sources.map((source) => source.name).filter(Boolean).join(", ")}` : ""}
                      </div>
                    </div>
                    {profile.can_edit ? (
                      <div className="flex gap-2">
                        <button type="button" className="ei-btn" data-variant="primary" disabled={busy === suggestion.id} onClick={() => void decide(suggestion.id, "accept")}>
                          <Check className="h-3.5 w-3.5" aria-hidden="true" />
                          {c.accept}
                        </button>
                        <button type="button" className="ei-btn" disabled={busy === suggestion.id} onClick={() => void decide(suggestion.id, "dismiss")}>
                          <X className="h-3.5 w-3.5" aria-hidden="true" />
                          {c.dismiss}
                        </button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EiEmpty compactSize title={shared.insufficient} />
            )}
            {failed ? (
              <p role="alert" className="m-0 mt-2 text-xs" style={{ color: "var(--ei-rose)" }}>
                {c.unavailable}
              </p>
            ) : null}
          </EiCard>

          <EiCard title={c.recommendedModules}>
            <div className="flex flex-wrap gap-2">
              {profile.recommended_modules.map((key) => (
                <EiChip key={key} tone="blue">
                  {moduleDisplayName(key)}
                </EiChip>
              ))}
            </div>
          </EiCard>
        </div>
      </div>

      <EiCard
        title={
          <span className="inline-flex items-center gap-2">
            <EiPlate icon={Radio} tone="teal" />
            {c.liveSignals}
          </span>
        }
        data-testid="ei-live-signals"
      >
        {data.live.state === "forbidden" ? (
          <EiNotice kind="forbidden" message={c.forbidden} retryLabel={shared.retry} />
        ) : live && live.kpis.length > 0 ? (
          <ul className="m-0 grid list-none gap-2.5 p-0" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(11rem, 1fr))" }}>
            {live.kpis.map((kpi) => (
              <li key={kpi.key} className="ei-row" style={{ flexDirection: "column", gap: "0.25rem" }}>
                <span className="text-xs ei-muted">{kpiLabel(kpi, locale)}</span>
                <span className="text-lg font-bold">
                  <KpiValue kpi={kpi} locale={locale} fallbackCurrency={currency} />
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <EiEmpty compactSize title={c.noLiveSignals} />
        )}
      </EiCard>
    </div>
  );
}
