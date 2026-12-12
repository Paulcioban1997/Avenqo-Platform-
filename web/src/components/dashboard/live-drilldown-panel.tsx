"use client";

import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { getAuthHeaders } from "@/lib/api-headers";
import { fillTemplate, type LiveOpsCopy } from "@/lib/i18n/live-ops-copy";
import { liveEventLabel } from "@/lib/i18n/live-labels";

export interface LiveDrilldownRequest {
  dimension: "hour" | "day" | "product" | "event_type" | "site" | "category";
  value: string;
  label: string;
}

interface DrilldownEvent {
  id: string;
  event_type: string;
  product_or_service?: string | null;
  amount?: number | null;
  currency: string;
  occurred_at: string;
}

interface DrilldownResponse {
  total_events: number;
  revenue: number;
  currency: string;
  by_event_type: Array<{ key: string; value: number }>;
  events: DrilldownEvent[];
  truncated: boolean;
}

export function LiveDrilldownPanel({
  request,
  scopeQuery,
  ops,
  locale,
  onClose,
}: {
  request: LiveDrilldownRequest;
  scopeQuery: string;
  ops: LiveOpsCopy;
  locale: string;
  onClose: () => void;
}) {
  const [state, setState] = useState<{ key: string; data: DrilldownResponse | null; error: string | null }>({
    key: "",
    data: null,
    error: null,
  });
  const key = `${request.dimension}|${request.value}|${scopeQuery}`;

  useEffect(() => {
    const ctrl = new AbortController();
    const params = new URLSearchParams(scopeQuery);
    params.set("dimension", request.dimension);
    params.set("value", request.value);
    fetch(`/api/v1/live/drilldown?${params.toString()}`, { headers: getAuthHeaders(), cache: "no-store", signal: ctrl.signal })
      .then(async (resp) => {
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({}));
          throw new Error(err.detail || `HTTP ${resp.status}`);
        }
        return (await resp.json()) as DrilldownResponse;
      })
      .then((data) => setState({ key, data, error: null }))
      .catch((err) => {
        if (ctrl.signal.aborted) return;
        setState({ key, data: null, error: err instanceof Error ? err.message : "Error" });
      });
    return () => ctrl.abort();
  }, [key, request.dimension, request.value, scopeQuery]);

  const loading = state.key !== key;
  const data = loading ? null : state.data;

  return (
    <section
      data-testid="live-drilldown"
      aria-label={ops.drillTitle}
      className="space-y-3 rounded-2xl border border-[#0076FF]/30 bg-white p-4 sm:p-5 dark:bg-[#0B132B]"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{ops.drillTitle}</h3>
          <p className="truncate text-xs font-semibold text-[#0076FF]">{request.label}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={ops.close}
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 dark:border-white/10"
        >
          <X size={14} aria-hidden />
        </button>
      </div>
      {loading && <p className="text-xs text-slate-500">{ops.drillLoading}</p>}
      {!loading && state.error && <p className="text-xs font-semibold text-rose-600">{state.error}</p>}
      {data && data.events.length === 0 && <p className="text-xs text-slate-500">{ops.drillEmpty}</p>}
      {data && data.events.length > 0 && (
        <>
          <p className="text-xs font-semibold text-slate-700 dark:text-slate-200">
            {data.total_events.toLocaleString(locale)} · {data.revenue.toLocaleString(locale)} {data.currency}
          </p>
          <ul className="max-h-64 space-y-1.5 overflow-y-auto text-xs">
            {data.events.map((ev) => (
              <li
                key={ev.id}
                className="flex flex-col gap-0.5 rounded-xl bg-slate-50 p-2.5 sm:flex-row sm:items-center sm:justify-between dark:bg-[#111D3D]"
              >
                <span className="min-w-0">
                  <span className="font-bold text-slate-900 dark:text-white">{liveEventLabel(ev.event_type, locale)}</span>{" "}
                  <span className="text-slate-500">{ev.product_or_service || ""}</span>
                </span>
                <span className="flex items-center gap-3 font-mono text-[11px]">
                  {ev.amount != null && (
                    <span className="font-bold">
                      {ev.amount} {ev.currency}
                    </span>
                  )}
                  <time dateTime={ev.occurred_at} className="text-slate-500">
                    {new Date(ev.occurred_at).toLocaleString(locale)}
                  </time>
                </span>
              </li>
            ))}
          </ul>
          {data.truncated && (
            <p className="text-[11px] text-slate-500">{fillTemplate(ops.drillMore, { n: data.events.length })}</p>
          )}
        </>
      )}
    </section>
  );
}
