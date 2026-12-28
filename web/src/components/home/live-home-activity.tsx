"use client";

import { useEffect, useState } from "react";
import { Activity, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { liveEventLabel, liveStatusLabel } from "@/lib/i18n/live-labels";
import { readHomeLiveSnapshot, type HomeLiveSnapshot } from "@/lib/workspace/home-live-activity";

export function LiveHomeActivity({ companyId, userId, allowed }: { companyId?: string; userId?: string; allowed: boolean }) {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const [snapshot, setSnapshot] = useState<HomeLiveSnapshot | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setSnapshot(null);
    setCheckedAt(null);
    setFailed(false);
    if (!allowed || !companyId || !userId) return;
    const poll = async () => {
      try {
        const response = await apiFetch("/api/v1/live/dashboard?window_days=1", { cache: "no-store" });
        const next = response.ok ? readHomeLiveSnapshot(await response.json(), companyId, userId) : null;
        if (!active) return;
        setSnapshot(next);
        setFailed(!next);
        setCheckedAt(next ? new Date().toISOString() : null);
      } catch {
        if (active) { setSnapshot(null); setFailed(true); setCheckedAt(null); }
      } finally {
        if (active) timer = setTimeout(poll, 30_000);
      }
    };
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [allowed, companyId, userId]);
  if (!allowed || !companyId || !userId) return null;
  const data = snapshot?.company_id === companyId && snapshot.actor_user_id === userId ? snapshot : null;
  const dateLabel = (value: string) => new Date(value).toLocaleString(locale);
  return (
    <section data-testid="home-live-activity" className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-white/10 dark:bg-[#081730]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-bold"><Activity className="size-5 text-cyan-500" />{fr ? "Activité opérationnelle récente" : "Recent operational activity"}</h2>
        <span className="flex items-center gap-1 text-xs text-slate-500"><RefreshCw className="size-3" />{fr ? "Actualisation toutes les 30 s" : "Refresh every 30 s"}</span>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500" role="status">
        {data ? <><span>{liveStatusLabel(data.live_status, locale)}</span>{checkedAt && <span>{fr ? "Consulté :" : "Checked:"} {dateLabel(checkedAt)}</span>}{data.last_sync_at && <span>{fr ? "Source synchronisée :" : "Source synced:"} {dateLabel(data.last_sync_at)}</span>}</> : failed ? (fr ? "Activité indisponible — réessai automatique." : "Activity unavailable — automatic retry.") : (fr ? "Chargement de l’activité…" : "Loading activity…")}
      </div>
      {data && (data.recent_events.length ? <ul className="mt-3 divide-y divide-slate-200 dark:divide-white/10">{data.recent_events.map(event => (
        <li key={event.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2 text-sm">
          <div><span className="font-semibold">{liveEventLabel(event.event_type, locale)}</span>{typeof event.product_or_service === "string" && event.product_or_service && <p className="text-xs text-slate-500">{event.product_or_service}</p>}</div>
          <time dateTime={event.occurred_at} className="text-xs text-slate-500">{dateLabel(event.occurred_at)}</time>
        </li>
      ))}</ul> : <p className="mt-3 text-sm text-slate-500">{fr ? "Aucun événement opérationnel disponible sur cette période." : "No operational events available for this period."}</p>)}
    </section>
  );
}
