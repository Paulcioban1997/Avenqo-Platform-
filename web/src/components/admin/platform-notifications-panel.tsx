"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  CheckCheck,
  CheckCircle2,
  ExternalLink,
  Mail,
  RefreshCw,
  Search,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";

interface NotificationRow {
  id: string;
  event_type: string;
  category?: string;
  priority?: string;
  environment_mode?: string;
  read_at?: string | null;
  email_delivery_status?: string;
  email_provider_message_id?: string | null;
  email_delivery_attempts?: number;
  email_last_error?: string | null;
  company_id?: string | null;
  company_name?: string | null;
  title?: string | null;
  summary?: string | null;
  status?: string | null;
  plan?: string | null;
  amount_cents?: number | null;
  currency?: string | null;
  signed_progress?: string | null;
  created_at: string;
}

interface StatsBucket {
  test: number;
  live: number;
}

interface NotificationStats {
  signups: StatsBucket;
  conversions: StatsBucket;
  cancellations: StatsBucket;
  payment_failures: StatsBucket;
  quotes: StatsBucket;
  support_questions: StatsBucket;
  contracts_signed: StatsBucket;
  deletion_requests: StatsBucket;
  email_failures: StatsBucket;
}

const PRIORITY_META: Record<string, { dot: string; labelFr: string; labelEn: string }> = {
  info: { dot: "bg-sky-500", labelFr: "Information", labelEn: "Information" },
  commercial: { dot: "bg-emerald-500", labelFr: "Commerciale", labelEn: "Commercial" },
  opportunity: { dot: "bg-violet-500", labelFr: "Opportunité commerciale", labelEn: "Sales opportunity" },
  action_required: { dot: "bg-amber-500", labelFr: "À traiter", labelEn: "Action required" },
  followup: { dot: "bg-orange-500", labelFr: "Suivi commercial", labelEn: "Follow-up" },
  urgent: { dot: "bg-rose-500", labelFr: "Urgente", labelEn: "Urgent" },
};

const CATEGORY_LABELS: Record<string, { fr: string; en: string }> = {
  all: { fr: "Toutes catégories", en: "All categories" },
  signup: { fr: "Inscriptions", en: "Signups" },
  trial: { fr: "Essais 7 jours", en: "7-day trials" },
  payment: { fr: "Paiements & crédits", en: "Payments & credits" },
  subscription: { fr: "Abonnements", en: "Subscriptions" },
  contract: { fr: "Contrats", en: "Contracts" },
  quote: { fr: "Devis Enterprise", en: "Enterprise quotes" },
  support: { fr: "Questions & contact", en: "Questions & contact" },
  deletion: { fr: "Suppressions", en: "Deletions" },
  email_delivery: { fr: "Livraison courriel", en: "Email delivery" },
};

const DELIVERY_BADGE: Record<string, { cls: string; labelFr: string; labelEn: string }> = {
  delivered: { cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300", labelFr: "Livré", labelEn: "Delivered" },
  email_accepted: { cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300", labelFr: "Accepté Resend", labelEn: "Resend accepted" },
  sent: { cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300", labelFr: "Envoyé", labelEn: "Sent" },
  sandbox_internal_capture: { cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300", labelFr: "Capture Sandbox", labelEn: "Sandbox capture" },
  bounced: { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", labelFr: "Rejeté", labelEn: "Bounced" },
  complained: { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", labelFr: "Plainte", labelEn: "Complained" },
  failed: { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", labelFr: "Échec envoi", labelEn: "Send failed" },
  partial_failure: { cls: "bg-orange-500/15 text-orange-700 dark:text-orange-300", labelFr: "Échec partiel", labelEn: "Partial failure" },
  recorded_only: { cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300", labelFr: "Journalisé", labelEn: "Recorded" },
  pending: { cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300", labelFr: "En attente", labelEn: "Pending" },
};

export function PlatformNotificationsPanel({
  locale,
  t,
  onOpenCompany,
  onUnreadCountChange,
}: {
  locale: string;
  t: (fr: string, en: string) => string;
  onOpenCompany: (companyId: string, tab?: "contracts") => void;
  onUnreadCountChange?: (count: number) => void;
}) {
  const [items, setItems] = useState<NotificationRow[]>([]);
  const [stats, setStats] = useState<NotificationStats | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [category, setCategory] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "unread" | "read">("all");
  const [envMode, setEnvMode] = useState<"all" | "test" | "live">("all");
  const [query, setQuery] = useState("");
  const [dateFrom, setDateFrom] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      params.set("limit", "150");
      if (category !== "all") params.set("category", category);
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (envMode !== "all") params.set("env_mode", envMode);
      if (dateFrom) params.set("date_from", `${dateFrom}T00:00:00Z`);

      const res = await apiFetch(`/api/v1/platform/notifications?${params.toString()}`, {
        headers: getAuthHeaders(),
        cache: "no-store",
      });
      if (!res.ok) throw new Error(t("Impossible de charger le centre de notifications.", "Unable to load notification center."));
      const data = await res.json();
      setItems(Array.isArray(data.notifications) ? data.notifications : []);
      setStats(data.stats || null);
      const nextUnread = Number(data.unread_count || 0);
      setUnreadCount(nextUnread);
      onUnreadCountChange?.(nextUnread);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Erreur de chargement.", "Loading error."));
    } finally {
      setLoading(false);
    }
  }, [category, statusFilter, envMode, dateFrom, onUnreadCountChange, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const markRead = async (id: string) => {
    const res = await apiFetch(`/api/v1/platform/notifications/${id}/read`, {
      method: "POST",
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
      setUnreadCount((c) => {
        const next = Math.max(0, c - 1);
        onUnreadCountChange?.(next);
        return next;
      });
    }
  };

  const markAllRead = async () => {
    const res = await apiFetch("/api/v1/platform/notifications/read-all", {
      method: "POST",
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      const nowIso = new Date().toISOString();
      setItems((prev) => prev.map((n) => (n.read_at ? n : { ...n, read_at: nowIso })));
      setUnreadCount(0);
      onUnreadCountChange?.(0);
    }
  };

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((n) => {
      const hay = [n.company_name, n.title, n.summary, n.event_type, n.plan, n.email_provider_message_id]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(needle);
    });
  }, [items, query]);

  const bucketVal = (b?: StatsBucket) => {
    if (!b) return 0;
    if (envMode === "live") return b.live;
    if (envMode === "test") return b.test;
    return b.live + b.test;
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-xl font-extrabold text-slate-900 dark:text-white">
            <Bell size={20} className="text-cyan-500" />
            {t("Centre de notifications commerciales", "Commercial Notification Center")}
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {t(
              "Alertes persistées et expédiées à paulmircea15@gmail.com (+ copie info@avenqo.ca). Séparation stricte TEST / LIVE.",
              "Persisted alerts dispatched to paulmircea15@gmail.com (+ info@avenqo.ca copy). Strict TEST / LIVE separation.",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={unreadCount === 0}
            onClick={() => void markAllRead()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-200"
          >
            <CheckCheck size={14} /> {t("Tout marquer comme lu", "Mark all read")}
          </button>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#0076FF] px-3 py-2 text-xs font-bold text-white hover:bg-blue-600"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> {t("Actualiser", "Refresh")}
          </button>
        </div>
      </div>

      {/* KPI cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{t("Non lues", "Unread")}</p>
          <p className="mt-1 text-2xl font-extrabold text-sky-600 dark:text-cyan-300">{unreadCount}</p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{t("Inscriptions", "Signups")}</p>
          <p className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">{bucketVal(stats?.signups)}</p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{t("Conversions payantes", "Paid conversions")}</p>
          <p className="mt-1 text-2xl font-extrabold text-emerald-600 dark:text-emerald-400">{bucketVal(stats?.conversions)}</p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{t("Résiliations", "Cancellations")}</p>
          <p className="mt-1 text-2xl font-extrabold text-amber-600 dark:text-amber-400">{bucketVal(stats?.cancellations)}</p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{t("Paiements échoués", "Payment failures")}</p>
          <p className="mt-1 text-2xl font-extrabold text-rose-600 dark:text-rose-400">{bucketVal(stats?.payment_failures)}</p>
        </div>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200/80 bg-white p-3.5 md:grid-cols-5 dark:border-white/10 dark:bg-[#0B132B]">
        <div className="relative md:col-span-2">
          <Search size={14} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("Rechercher une entreprise ou un événement…", "Search company or event…")}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pe-3 ps-9 text-xs font-medium text-slate-900 dark:border-white/10 dark:bg-white/[0.04] dark:text-white"
          />
        </div>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-900 dark:border-white/10 dark:bg-white/[0.04] dark:text-white"
        >
          {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
            <option key={k} value={k}>{t(v.fr, v.en)}</option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "all" | "unread" | "read")}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-900 dark:border-white/10 dark:bg-white/[0.04] dark:text-white"
        >
          <option value="all">{t("Toutes (lues & non lues)", "All (read & unread)")}</option>
          <option value="unread">{t("Non lues uniquement", "Unread only")}</option>
          <option value="read">{t("Lues uniquement", "Read only")}</option>
        </select>
        <div className="flex gap-2">
          <select
            value={envMode}
            onChange={(e) => setEnvMode(e.target.value as "all" | "test" | "live")}
            className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs font-semibold text-slate-900 dark:border-white/10 dark:bg-white/[0.04] dark:text-white"
          >
            <option value="all">TEST + LIVE</option>
            <option value="test">TEST</option>
            <option value="live">LIVE</option>
          </select>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            aria-label={t("Date de début", "Start date")}
            className="w-32 rounded-xl border border-slate-200 bg-slate-50 px-2 py-2 text-[11px] font-medium text-slate-900 dark:border-white/10 dark:bg-white/[0.04] dark:text-white"
          />
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200">
          {error}
        </p>
      )}

      {/* List */}
      <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white dark:border-white/10 dark:bg-[#0B132B]">
        {filtered.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-500">
            {loading ? t("Chargement…", "Loading…") : t("Aucune notification ne correspond à ces filtres.", "No notifications match these filters.")}
          </p>
        ) : (
          <div className="divide-y divide-slate-200/70 dark:divide-white/[0.06]">
            {filtered.map((n) => {
              const prio = PRIORITY_META[n.priority || "info"] || PRIORITY_META.info;
              const deliv = DELIVERY_BADGE[n.email_delivery_status || "recorded_only"] || DELIVERY_BADGE.recorded_only;
              const isUnread = !n.read_at;
              const amount =
                typeof n.amount_cents === "number" && n.currency
                  ? `${(n.amount_cents / 100).toFixed(2)} ${n.currency.toUpperCase()}`
                  : null;
              return (
                <div
                  key={n.id}
                  className={`flex flex-wrap items-start justify-between gap-4 p-4 transition ${
                    isUnread ? "bg-sky-50/40 dark:bg-cyan-500/[0.04]" : ""
                  }`}
                >
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${prio.dot}`} title={t(prio.labelFr, prio.labelEn)} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-bold text-slate-900 dark:text-white">
                          {n.title || n.event_type}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                            n.environment_mode === "live"
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                          }`}
                        >
                          {n.environment_mode === "live" ? "LIVE" : "TEST"}
                        </span>
                        <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${deliv.cls}`}>
                          <Mail size={10} /> {t(deliv.labelFr, deliv.labelEn)}
                        </span>
                        {n.signed_progress && (
                          <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-[10px] font-bold text-indigo-700 dark:text-indigo-300">
                            {n.signed_progress}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                        {n.summary || `${n.company_name || "AVENQO"} · ${n.plan || "—"}`}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                        <span>{new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(n.created_at))}</span>
                        {n.company_name && <span className="font-semibold text-slate-700 dark:text-slate-200">{n.company_name}</span>}
                        {amount && <span className="font-bold text-emerald-700 dark:text-emerald-300">{amount}</span>}
                        <span className="text-[10px] uppercase">{t(prio.labelFr, prio.labelEn)}</span>
                        {n.email_provider_message_id && (
                          <span className="font-mono text-[10px] opacity-70">Resend: {n.email_provider_message_id.slice(0, 12)}…</span>
                        )}
                      </div>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {n.company_id && (
                      <button
                        type="button"
                        onClick={() => onOpenCompany(n.company_id!, n.category === "contract" ? "contracts" : undefined)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] font-bold text-slate-700 hover:bg-slate-50 dark:border-white/10 dark:text-slate-200 dark:hover:bg-white/5"
                      >
                        <ExternalLink size={12} /> {t("Ouvrir le dossier", "Open dossier")}
                      </button>
                    )}
                    {isUnread && (
                      <button
                        type="button"
                        onClick={() => void markRead(n.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1.5 text-[11px] font-bold text-sky-700 hover:bg-sky-500/20 dark:text-sky-300"
                      >
                        <CheckCircle2 size={12} /> {t("Lu", "Read")}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
