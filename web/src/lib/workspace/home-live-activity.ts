// Only backend-authorized operational records, never historical imports or simulations.
export interface HomeLiveEvent {
  id: string;
  event_type: string;
  product_or_service?: string | null;
  occurred_at: string;
  source_mode: string;
  provenance: string;
}
export interface HomeLiveSnapshot {
  company_id: string;
  actor_user_id: string;
  live_status: string;
  last_sync_at: string | null;
  recent_events: HomeLiveEvent[];
}
const supported = new Set(["direct_entry", "webhook_api", "connector_sync"]);
export function readHomeLiveSnapshot(raw: unknown, companyId: string, userId: string): HomeLiveSnapshot | null {
  if (!raw || typeof raw !== "object") return null;
  const data = raw as Partial<HomeLiveSnapshot>;
  if (!companyId || !userId || data.company_id !== companyId || data.actor_user_id !== userId || !Array.isArray(data.recent_events)) return null;
  const seen = new Set<string>();
  const recent_events = data.recent_events.filter(event => {
    if (!event || typeof event.id !== "string" || typeof event.event_type !== "string" || typeof event.occurred_at !== "string" ||
      !Number.isFinite(Date.parse(event.occurred_at)) || !supported.has(event.source_mode) || typeof event.provenance !== "string") return false;
    const provenance = event.provenance.toLowerCase();
    if (provenance.includes("historical_import") || provenance.startsWith("dataset:") ||
      provenance.includes("live_demo") || provenance.includes("demo_simulation") || seen.has(event.id)) return false;
    seen.add(event.id);
    return true;
  }).sort((a, b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at)).slice(0, 10);
  return { company_id: companyId, actor_user_id: userId, recent_events,
    live_status: typeof data.live_status === "string" ? data.live_status : "UNKNOWN",
    last_sync_at: typeof data.last_sync_at === "string" && Number.isFinite(Date.parse(data.last_sync_at)) ? data.last_sync_at : null };
}
