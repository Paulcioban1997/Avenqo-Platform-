"use client";

import { useEffect, useState } from "react";
import { getAuthHeaders } from "@/lib/api-headers";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useLocale } from "@/lib/i18n/locale-context";
import { useSession } from "@/lib/session-context";

export function LiveDataModeLink({ placement }: { placement: "settings" | "connections" }) {
  const { locale } = useLocale();
  const label = dataModeLabel(locale, "live");
  const text = placement === "settings"
    ? `${globalV3Text(locale, "Configurer les secteurs et indicateurs", "Configure sectors and indicators")} — ${label}`
    : `${label} — ${globalV3Text(locale, "secteurs, indicateurs et configuration", "sectors, indicators and configuration")}`;
  return <a className="block p-4 underline" href="/settings/live" title={label}>{text}</a>;
}

type Kpi = { key: string; label_fr: string; label_en: string; [key: string]: unknown };
type Sector = { sector_code: string; name_fr: string; custom_name?: string; kpi_definitions: Kpi[] };

export function LiveSectorSettings() {
  const { identity } = useSession();
  if (!identity?.company?.id || !identity?.user?.id) return null;
  return <CompanySectorSettings key={`${identity.company.id}:${identity.user.id}`} />;
}

function CompanySectorSettings() {
  const { locale } = useLocale();
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  const liveLabel = dataModeLabel(locale, "live");
  const [catalog, setCatalog] = useState<Sector[]>([]);
  const [selected, setSelected] = useState<Record<string, Sector>>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/api/v1/live/sectors", { headers: getAuthHeaders(), signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error(t("Configuration indisponible : vérifiez vos permissions et votre abonnement.", "Configuration unavailable: check your permissions and subscription."));
        const data = await response.json();
        setCatalog(data.catalog);
        setSelected(Object.fromEntries(data.company_sectors.map((sector: Sector) => [sector.sector_code, sector])));
      }).catch(error => { if (!controller.signal.aborted) setMessage(String(error.message)); });
    return () => controller.abort();
  }, [locale]);
  async function save() {
    setBusy(true);
    try {
      const response = await fetch("/api/v1/live/sectors", { method: "PUT", headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ sectors: Object.values(selected).map((sector, index) => ({ sector_code: sector.sector_code,
          custom_name: sector.custom_name, is_primary: index === 0, kpi_config: sector.kpi_definitions })) }) });
      if (!response.ok) throw new Error(t("Enregistrement refusé. Vérifiez vos permissions.", "Save refused. Check your permissions."));
      setMessage(t("Secteurs et indicateurs enregistrés pour votre entreprise.", "Sectors and indicators saved for your company."));
    } catch (error) { setMessage(error instanceof Error ? error.message : t("Enregistrement impossible.", "Save failed.")); }
    finally { setBusy(false); }
  }
  return <section id="live-sectors" className="rounded-xl border p-5 space-y-4">
    <h2 className="text-lg font-bold" title={liveLabel}>{t("Configuration", "Configuration")} — {liveLabel}</h2>
    <p>{t("Sélectionnez vos secteurs. Les indicateurs et événements proposés suivent vos activités réelles. Vous pourrez modifier cette sélection ultérieurement.", "Select your sectors. Suggested indicators and events follow your real activities. You can change this selection later.")}</p>
    {catalog.map(sector => <div key={sector.sector_code} className="border rounded-lg p-3">
      <label><input type="checkbox" checked={Boolean(selected[sector.sector_code])} onChange={event => setSelected(previous => {
        const next = { ...previous }; if (event.target.checked) next[sector.sector_code] = sector; else delete next[sector.sector_code]; return next;
      })} /> {locale.startsWith("fr") ? sector.name_fr : (sector as Sector & { name_en?: string }).name_en || sector.name_fr}</label>
      {selected[sector.sector_code] && <div className="pl-5 space-y-2">
        {sector.sector_code === "custom" && <input aria-label={t("Nom du secteur personnalisé", "Custom sector name")} placeholder={t("Votre secteur", "Your sector")} value={selected[sector.sector_code].custom_name || ""} onChange={event => setSelected(previous => ({ ...previous, [sector.sector_code]: { ...previous[sector.sector_code], custom_name: event.target.value } }))} />}
        {selected[sector.sector_code].kpi_definitions.map((kpi, index) => <label key={kpi.key} className="block">{kpi.key} <input aria-label={`${t("Libellé", "Label")} ${kpi.key}`} value={locale.startsWith("fr") ? kpi.label_fr : kpi.label_en} onChange={event => setSelected(previous => ({ ...previous,
          [sector.sector_code]: { ...previous[sector.sector_code], kpi_definitions: previous[sector.sector_code].kpi_definitions.map((item, i) => i === index ? { ...item, ...(locale.startsWith("fr") ? { label_fr: event.target.value } : { label_en: event.target.value }) } : item) } }))} /></label>)}
      </div>}
    </div>)}
    <button type="button" disabled={busy || !Object.keys(selected).length} onClick={() => void save()} className="rounded-lg bg-blue-600 text-white px-4 py-2">{t("Enregistrer les secteurs", "Save sectors")}</button>
    <p role="status">{message}</p>
    <a className="underline" href="/dashboard" title={liveLabel}>{t("Ouvrir le Dashboard et sélectionner", "Open the Dashboard and select")} {liveLabel}</a>
  </section>;
}
