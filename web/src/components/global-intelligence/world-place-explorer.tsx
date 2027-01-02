"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Globe2, MapPin, Search } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { normalizePlaceText, parseWorldPlace, validCoordinates, worldCountryGroups, type WorldPlace } from "@/lib/world-explorer";

type OperationPlace = WorldPlace & { id: string };

export function WorldPlaceExplorer({ locale, places, onSelect, onSelectOperation }: {
  locale: string;
  places: OperationPlace[];
  onSelect: (place: WorldPlace) => void;
  onSelectOperation: (id: string) => void;
}) {
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [query, setQuery] = useState("");
  const [country, setCountry] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [results, setResults] = useState<WorldPlace[]>([]);
  const [pending, setPending] = useState(false);
  const [status, setStatus] = useState<"idle" | "empty" | "unavailable" | "invalid">("idle");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const countries = useMemo(() => worldCountryGroups(locale), [locale]);
  const wanted = normalizePlaceText(query);
  const matched = wanted ? places.filter(p => normalizePlaceText([p.name,p.city,p.region,p.country].filter(Boolean).join(" ")).includes(wanted) &&
    (!country || p.country_code === country)).slice(0, 20) : [];
  const resetSearch = () => { request.current?.abort(); request.current = null; setPending(false); setResults([]); setStatus("idle"); };
  const search = async () => {
    if (query.trim().length < 2 || pending) return;
    resetSearch();
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    try {
      const response = await apiFetch("/api/v1/global-intelligence/places/search", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: query.trim(), country_code: country || null }),
        signal: controller.signal, cache: "no-store" });
      if (!response.ok) throw Error("world_search_unavailable");
      const payload = await response.json() as {places?: unknown[]};
      const valid = Array.isArray(payload.places) ? payload.places.map(parseWorldPlace).filter((x): x is WorldPlace => x !== null) : [];
      if (controller.signal.aborted) return;
      setResults(valid);
      setStatus(valid.length ? "idle" : "empty");
    } catch {
      if (!controller.signal.aborted) setStatus("unavailable");
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  };
  const navigateCoordinates = () => {
    if (!latitude.trim() || !longitude.trim() || !validCoordinates(Number(latitude), Number(longitude))) {
      setStatus("invalid"); return;
    }
    setStatus("idle");
    onSelect({ name: `${latitude}, ${longitude}`, latitude: Number(latitude), longitude: Number(longitude),
      country: "", source: "manual_coordinates", precision: "coordinates" });
  };
  return (
    <section data-testid="world-place-explorer" className="space-y-3 rounded-2xl border border-cyan-400/25 bg-[#07152a] p-4 text-slate-100">
      <h2 className="flex items-center gap-2 text-sm font-bold"><Globe2 size={17} className="text-cyan-300"/>{t("Explorer le monde", "Explore the world")}</h2>
      <form className="flex flex-wrap gap-2" onSubmit={e => { e.preventDefault(); void search(); }}>
        <input aria-label={t("Ville ou adresse publique", "City or public address")} value={query} maxLength={200}
          onChange={e => { resetSearch(); setQuery(e.target.value); }} placeholder={t("Ville ou adresse publique", "City or public address")}
          className="min-w-0 flex-1 rounded-lg border border-cyan-400/25 bg-[#030b18] px-3 py-2 text-xs"/>
        <select aria-label={t("Pays de recherche", "Search country")} value={country} onChange={e => { resetSearch(); setCountry(e.target.value); }}
          className="max-w-full rounded-lg border border-cyan-400/25 bg-[#030b18] px-2 py-2 text-xs">
          <option value="">{t("Tous les pays", "All countries")}</option>
          {countries.map(group => <optgroup key={group.key} label={group.label}>{group.options.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</optgroup>)}
        </select>
        <button type="submit" disabled={pending || query.trim().length < 2}
          className="inline-flex items-center gap-1 rounded-lg bg-cyan-600 px-3 py-2 text-xs font-bold disabled:opacity-50">
          <Search size={14}/>{pending ? t("Recherche…", "Searching…") : t("Recherche mondiale", "Worldwide search")}
        </button>
      </form>
      <p className="text-[11px] text-slate-400">{t("Recherche explicite auprès du fournisseur configuré. N'envoyez pas d'adresse confidentielle.", "Explicit search with the configured provider. Do not enter confidential addresses.")}</p>
      {matched.length > 0 && <div><p className="mb-1 text-xs font-semibold text-cyan-200">{t("Activités autorisées", "Authorized activities")}</p><ul className="max-h-40 overflow-auto">
        {matched.map(p => <li key={p.id}><button type="button" onClick={() => onSelectOperation(p.id)} className="w-full rounded p-2 text-start text-xs hover:bg-cyan-500/15"><MapPin size={12} className="inline"/> {[p.name,p.region,p.country].filter(Boolean).join(" · ")}</button></li>)}
      </ul></div>}
      {results.length > 0 && <div><p className="mb-1 text-xs font-semibold text-cyan-200">{t("Résultats cartographiques — hors activités", "Map results — not business activity")}</p><ul className="max-h-48 overflow-auto">
        {results.map((p,i) => <li key={`${p.latitude}:${p.longitude}:${i}`}><button type="button" onClick={() => onSelect(p)} className="w-full rounded p-2 text-start text-xs hover:bg-cyan-500/15"><MapPin size={12} className="inline"/> {p.name}</button></li>)}
      </ul></div>}
      {status === "unavailable" && <p role="status" className="text-xs text-amber-200">{t("Fournisseur mondial non disponible. Les activités autorisées et la navigation par coordonnées restent accessibles.", "Worldwide provider unavailable. Authorized activities and coordinate navigation remain available.")}</p>}
      {status === "empty" && <p role="status" className="text-xs text-slate-300">{t("Aucun résultat vérifié.", "No verified results.")}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <input aria-label={t("Latitude", "Latitude")} inputMode="decimal" value={latitude} onChange={e => setLatitude(e.target.value)} placeholder="-90 … 90" className="w-28 rounded-lg border border-cyan-400/25 bg-[#030b18] px-2 py-2 text-xs"/>
        <input aria-label={t("Longitude", "Longitude")} inputMode="decimal" value={longitude} onChange={e => setLongitude(e.target.value)} placeholder="-180 … 180" className="w-28 rounded-lg border border-cyan-400/25 bg-[#030b18] px-2 py-2 text-xs"/>
        <button type="button" onClick={navigateCoordinates} className="rounded-lg border border-cyan-400/50 px-3 py-2 text-xs font-semibold">{t("Aller aux coordonnées", "Go to coordinates")}</button>
      </div>
      {status === "invalid" && <p role="alert" className="text-xs text-amber-200">{t("Coordonnées invalides.", "Invalid coordinates.")}</p>}
    </section>
  );
}

