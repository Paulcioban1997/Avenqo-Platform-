"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api-request";

export type SignalState = "ok" | "degraded" | "down" | "unknown";

export interface SystemStatusRow {
  id: "api" | "database" | "storage" | "migrations" | "ai" | "sync";
  state: SignalState;
}

export interface SystemStatus {
  loading: boolean;
  rows: SystemStatusRow[];
  overall: SignalState;
}

interface ReadyPayload {
  status?: string;
  database?: string;
  artifact_storage?: string;
  migrations?: string;
  ai_providers?: Record<string, string>;
}

interface SyncHistoryItem {
  id?: string;
  connection_id?: string;
  provider?: string;
  status?: string;
  timestamp?: string | null;
  records_synced?: number;
  records_failed?: number;
  message?: string;
}

const FAILED_SYNC = /fail|error|stalled|revoked|reauth/i;

function worst(states: SignalState[]): SignalState {
  if (states.includes("down")) return "down";
  if (states.includes("degraded")) return "degraded";
  if (states.every((state) => state === "unknown")) return "unknown";
  return "ok";
}

/** Platform and workspace health from the public health endpoints and the tenant's own connector history. */
export function useSystemStatus(enabled: boolean, syncHistory: SyncHistoryItem[] | null): SystemStatus {
  const [health, setHealth] = useState<{ api: SignalState; ready: ReadyPayload | null } | null>(null);

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    void (async () => {
      let api: SignalState = "unknown";
      let ready: ReadyPayload | null = null;
      try {
        const response = await apiFetch("/api/v1/health");
        api = response.ok ? "ok" : "down";
      } catch {
        api = "down";
      }
      try {
        const response = await apiFetch("/api/v1/ready");
        if (response.ok || response.status === 503) ready = (await response.json()) as ReadyPayload;
      } catch {
        ready = null;
      }
      if (!cancelled) setHealth({ api, ready });
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled]);

  return useMemo(() => {
    if (!health) return { loading: true, rows: [], overall: "unknown" as SignalState };
    const ready = health.ready;
    const providers = Object.values(ready?.ai_providers ?? {});
    const ai: SignalState = providers.length === 0
      ? "unknown"
      : providers.every((value) => value === "healthy") ? "ok"
        : providers.some((value) => value === "healthy" || value === "degraded" || value === "rate_limited") ? "degraded" : "down";
    const sync: SignalState = syncHistory === null ? "unknown"
      : syncHistory.length === 0 ? "unknown"
        : syncHistory.some((item) => FAILED_SYNC.test(item.status ?? "")) ? "degraded" : "ok";
    const rows: SystemStatusRow[] = [
      { id: "api", state: health.api },
      { id: "database", state: !ready ? "unknown" : ready.database === "ok" ? "ok" : "down" },
      { id: "storage", state: !ready ? "unknown" : ready.artifact_storage === "ok" ? "ok" : "degraded" },
      { id: "migrations", state: !ready ? "unknown" : ready.migrations === "ok" ? "ok" : ready.migrations === "unverified" ? "unknown" : "degraded" },
      { id: "ai", state: ai },
      { id: "sync", state: sync },
    ];
    return { loading: false, rows, overall: worst(rows.map((row) => row.state)) };
  }, [health, syncHistory]);
}

/** Tenant connector sync history (permission-gated server side, company scoped by the JWT). */
export function useSyncHistory(enabled: boolean, revision: unknown): SyncHistoryItem[] | null {
  const [items, setItems] = useState<SyncHistoryItem[] | null>(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/connectors/sync/history?limit=10");
        if (!response.ok) {
          if (!cancelled) setItems(null);
          return;
        }
        const body = await response.json();
        if (!cancelled) setItems(Array.isArray(body) ? body : null);
      } catch {
        if (!cancelled) setItems(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, revision]);
  return items;
}

export interface WorkspaceNotification {
  id: string;
  kind: "credits" | "sync" | "storage" | "tax" | "accounting";
  tone: "warning" | "danger";
  provider?: string;
  detail?: string;
  href?: string;
}

/** Fetch missing fiscal profile count for the topbar Notification Bell (0 AI credits). */
export function useTaxAlerts(enabled: boolean, revision: unknown): { missingCount: number } | null {
  const [alert, setAlert] = useState<{ missingCount: number } | null>(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    void (async () => {
      try {
        const res = await apiFetch("/api/v1/tax/overview");
        if (res.status === 403 || !res.ok) {
          if (!cancelled) setAlert(null);
          return;
        }
        const body = (await res.json()) as { kpis?: { missing_information?: number } };
        const missing = Number(body?.kpis?.missing_information ?? 0);
        if (!cancelled) setAlert({ missingCount: missing });
      } catch {
        if (!cancelled) setAlert(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, revision]);
  return alert;
}

export function buildNotifications(
  credits: { remaining: number | null; limit: number | null },
  syncHistory: SyncHistoryItem[] | null,
  storage?: { usedPercent?: number | null } | null,
  taxAlerts?: { missingCount: number } | null,
): WorkspaceNotification[] {
  const out: WorkspaceNotification[] = [];
  if (taxAlerts && taxAlerts.missingCount > 0) {
    out.push({
      id: "tax-missing-profile",
      kind: "tax",
      tone: "warning",
      detail: `${taxAlerts.missingCount} information(s) fiscale(s) manquante(s)`,
      href: "/accounting?tab=tax",
    });
  }
  if (credits.limit && credits.limit > 0 && credits.remaining !== null) {
    const ratio = credits.remaining / credits.limit;
    if (ratio <= 0) out.push({ id: "credits-empty", kind: "credits", tone: "danger", href: "/billing" });
    else if (ratio <= 0.1) out.push({ id: "credits-low", kind: "credits", tone: "warning", href: "/billing" });
  }
  if (storage?.usedPercent !== undefined && storage.usedPercent !== null && storage.usedPercent >= 80) {
    out.push({
      id: "storage-high",
      kind: "storage",
      tone: storage.usedPercent >= 95 ? "danger" : "warning",
      detail: `${storage.usedPercent.toFixed(1)} %`,
      href: "/documents-storage",
    });
  }
  for (const item of syncHistory ?? []) {
    if (FAILED_SYNC.test(item.status ?? "") || (item.records_failed ?? 0) > 0) {
      out.push({ id: `sync-${item.connection_id ?? item.id}`, kind: "sync", tone: "warning", provider: item.provider, detail: item.message, href: "/connections" });
    }
  }
  return out;
}

export type { SyncHistoryItem };
