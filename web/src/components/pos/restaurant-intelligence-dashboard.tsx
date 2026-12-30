"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Coins,
  CreditCard,
  MapPin,
  Receipt,
  RefreshCw,
  Sparkles,
  Store,
  UploadCloud,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { formatReceiptMinor } from "@/lib/operational-money";

interface PosDashboardPayload {
  currency: string;
  currencies_present: string[];
  days: number;
  role_scoped_staff_id: string | null;
  source_status: "verified_pos_data" | "empty";
  kpis: {
    revenue_total_minor: number;
    gross_sales_minor: number;
    discounts_minor: number;
    refunds_minor: number;
    net_sales_minor: number;
    tips_minor: number;
    taxes_minor: number;
    transactions_count: number;
    average_check_minor: number | null;
    ingredient_cost_minor: number | null;
    gross_margin_pct: number | null;
    reconciled_count: number;
    unreconciled_count: number;
  };
  hourly_sales: Array<{ hour: number; net_sales_minor: number }>;
  by_location: Array<{
    location_id: string;
    name: string;
    city: string | null;
    country_code: string | null;
    timezone: string;
    transactions: number;
    net_sales_minor: number;
    tips_minor: number;
  }>;
  top_items: Array<{ name: string; qty: number; revenue_minor: number }>;
  recent_orders: Array<{
    id: string;
    external_order_id: string;
    table_label: string | null;
    channel: string;
    order_state: string;
    currency: string;
    total_minor: number;
    tip_minor: number;
    net_sales_minor: number;
    reconciled: boolean;
    commercial_sale_id: string | null;
    occurred_at: string;
    items_summary: string;
  }>;
  alerts: Array<{ severity: string; code: string; message: string }>;
}

/**
 * Tableau de bord Restaurant & POS (Cosmic Premium — données réelles uniquement).
 * Zéro chiffre fictif, séparation stricte par devise, filtrage serveur par rôle (Serveur = ses tables).
 */
export function RestaurantIntelligenceDashboard() {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [days, setDays] = useState(30);
  const [currency, setCurrency] = useState<string>("");
  const [data, setData] = useState<PosDashboardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [reconciling, setReconciling] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ days: String(days) });
      if (currency) qs.set("currency", currency);
      const res = await apiFetch(`/api/v1/pos/dashboard?${qs.toString()}`);
      if (res.ok) {
        setData(await res.json());
      }
    } finally {
      setLoading(false);
    }
  }, [days, currency]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleReconcile = async () => {
    setReconciling(true);
    setNote(null);
    try {
      const res = await apiFetch("/api/v1/pos/reconcile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      if (res.ok) {
        const out = await res.json();
        setNote(
          isFr
            ? `${out.reconciled_orders} commande(s) rapprochée(s) vers Transactions & Reçus.`
            : `${out.reconciled_orders} order(s) reconciled to Transactions & Receipts.`,
        );
        await load();
      }
    } finally {
      setReconciling(false);
    }
  };

  const activeCurrency = data?.currency || "CAD";
  const fmt = (minor: number | null | undefined) =>
    minor == null ? "—" : formatReceiptMinor(minor, activeCurrency, locale);
  const maxHourly = Math.max(1, ...(data?.hourly_sales ?? []).map((h) => h.net_sales_minor));

  return (
    <section
      data-testid="restaurant-intelligence-dashboard"
      className="space-y-5 rounded-3xl border border-cyan-400/20 bg-gradient-to-br from-[#07152a] via-[#061224] to-[#040c18] p-5 text-slate-100 shadow-2xl"
    >
      {/* Header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <Store size={20} className="text-cyan-400" />
            <h2 className="text-lg font-extrabold tracking-tight">
              {isFr ? "AVENQO — Restaurant & POS Intelligence" : "AVENQO — Restaurant & POS Intelligence"}
            </h2>
            <span className="rounded-full border border-cyan-400/35 bg-cyan-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-cyan-200">
              {data?.source_status === "verified_pos_data"
                ? (isFr ? "Données POS réelles" : "Live POS data")
                : (isFr ? "En attente de POS" : "Awaiting POS")}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            {isFr
              ? "Synchronisation lecture seule (Square POS MVP 1 / import CSV-Excel-JSON) · aucun remplacement de caisse."
              : "Read-only sync (Square POS MVP 1 / CSV-Excel-JSON import) · never replaces your register."}
            {data?.role_scoped_staff_id && (
              <span className="ms-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                {isFr ? `Périmètre employé : ${data.role_scoped_staff_id}` : `Staff scope: ${data.role_scoped_staff_id}`}
              </span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {(data?.currencies_present ?? []).length > 1 && (
            <select
              aria-label={isFr ? "Devise" : "Currency"}
              value={activeCurrency}
              onChange={(e) => setCurrency(e.target.value)}
              className="rounded-xl border border-white/15 bg-[#0c1d38] px-3 py-1.5 font-semibold text-white"
            >
              {data!.currencies_present.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          )}
          <select
            aria-label={isFr ? "Période" : "Period"}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-white/15 bg-[#0c1d38] px-3 py-1.5 font-semibold text-white"
          >
            <option value={1}>{isFr ? "Aujourd'hui" : "Today"}</option>
            <option value={7}>{isFr ? "7 jours" : "7 days"}</option>
            <option value={30}>{isFr ? "30 jours" : "30 days"}</option>
            <option value={90}>{isFr ? "90 jours" : "90 days"}</option>
          </select>
          <button
            type="button"
            onClick={() => void handleReconcile()}
            disabled={reconciling || !data?.kpis.unreconciled_count}
            className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 px-3 py-1.5 font-bold text-[#04101f] transition hover:bg-cyan-400 disabled:opacity-40"
          >
            <CheckCircle2 size={14} />
            {isFr ? "Rapprocher comptabilité" : "Reconcile finance"}
          </button>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-1.5 font-semibold hover:bg-white/10"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </header>

      {note && (
        <div className="rounded-xl border border-emerald-400/30 bg-emerald-500/10 px-3.5 py-2 text-xs font-semibold text-emerald-200">
          {note}
        </div>
      )}

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard label={isFr ? "Chiffre d'affaires" : "Revenue"} value={fmt(data?.kpis.revenue_total_minor)} icon={<Coins size={15} />} sub={`${activeCurrency} · ${isFr ? "TTC + pourboires" : "incl. tax & tips"}`} />
        <KpiCard label={isFr ? "Ventes nettes" : "Net sales"} value={fmt(data?.kpis.net_sales_minor)} icon={<BarChart3 size={15} />} sub={`${isFr ? "Brut" : "Gross"}: ${fmt(data?.kpis.gross_sales_minor)}`} />
        <KpiCard label={isFr ? "Transactions" : "Transactions"} value={String(data?.kpis.transactions_count ?? 0)} icon={<CreditCard size={15} />} sub={`${isFr ? "Facture moy." : "Avg check"}: ${fmt(data?.kpis.average_check_minor)}`} />
        <KpiCard label={isFr ? "Pourboires" : "Tips"} value={fmt(data?.kpis.tips_minor)} icon={<Sparkles size={15} />} sub={`${isFr ? "Taxes" : "Taxes"}: ${fmt(data?.kpis.taxes_minor)}`} />
      </div>

      {/* Secondary KPI strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <MiniStat label={isFr ? "Remboursements" : "Refunds"} value={fmt(data?.kpis.refunds_minor)} tone="rose" />
        <MiniStat label={isFr ? "Coût ingrédients" : "Ingredient cost"} value={fmt(data?.kpis.ingredient_cost_minor)} />
        <MiniStat
          label={isFr ? "Marge brute" : "Gross margin"}
          value={data?.kpis.gross_margin_pct != null ? `${data.kpis.gross_margin_pct} %` : "—"}
          tone="emerald"
        />
        <MiniStat
          label={isFr ? "Rapprochées" : "Reconciled"}
          value={`${data?.kpis.reconciled_count ?? 0} / ${data?.kpis.transactions_count ?? 0}`}
        />
      </div>

      {/* Hourly sales chart + Top items / Locations */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-2xl border border-white/10 bg-[#040d1b]/80 p-4 lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-bold">{isFr ? "Ventes par heure" : "Sales by hour"}</h3>
            <span className="text-[11px] text-slate-400">{activeCurrency}</span>
          </div>
          <div className="flex h-44 items-end gap-1 pt-2">
            {(data?.hourly_sales ?? []).map((bucket) => {
              const pct = Math.max(bucket.net_sales_minor > 0 ? 6 : 2, Math.round((bucket.net_sales_minor / maxHourly) * 100));
              return (
                <div key={bucket.hour} className="group flex flex-1 flex-col items-center gap-1">
                  <div
                    title={`${bucket.hour}h : ${fmt(bucket.net_sales_minor)}`}
                    style={{ height: `${pct}%` }}
                    className={`w-full rounded-t-md transition ${
                      bucket.net_sales_minor > 0
                        ? "bg-gradient-to-t from-[#0b56d0] to-[#38bdf8] group-hover:from-cyan-500 group-hover:to-cyan-200"
                        : "bg-white/5"
                    }`}
                  />
                  {bucket.hour % 3 === 0 && (
                    <span className="text-[9px] text-slate-500">{bucket.hour}h</span>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-3 rounded-2xl border border-white/10 bg-[#040d1b]/80 p-4">
          <h3 className="text-sm font-bold">{isFr ? "Établissements" : "Locations"}</h3>
          {(data?.by_location ?? []).length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-6 text-center text-xs text-slate-400">
              <UploadCloud size={22} className="text-cyan-400/70" />
              <p>{isFr ? "Connectez Square POS ou importez un fichier CSV/Excel/JSON." : "Connect Square POS or import a CSV/Excel/JSON export."}</p>
              <Link href="/connections" className="rounded-lg bg-cyan-500/20 px-3 py-1 font-bold text-cyan-200 hover:bg-cyan-500/30">
                {isFr ? "Configurer POS" : "Configure POS"}
              </Link>
            </div>
          ) : (
            <ul className="space-y-2 text-xs">
              {data!.by_location.map((loc) => (
                <li key={loc.location_id} className="flex items-center justify-between rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{loc.name}</p>
                    <p className="flex items-center gap-1 text-[10px] text-slate-400">
                      <MapPin size={10} /> {[loc.city, loc.country_code].filter(Boolean).join(", ") || loc.timezone} · {loc.transactions} tx
                    </p>
                  </div>
                  <span className="font-bold text-cyan-200">{fmt(loc.net_sales_minor)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Recent orders + AI Alerts */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="overflow-x-auto rounded-2xl border border-white/10 bg-[#040d1b]/80 p-4 lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-bold">{isFr ? "Dernières transactions POS" : "Recent POS transactions"}</h3>
            <Link href="/transactions" className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:underline">
              <Receipt size={13} /> {isFr ? "Transactions & Reçus" : "Transactions & Receipts"}
            </Link>
          </div>
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-white/10 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2">{isFr ? "Table / Réf." : "Table / Ref"}</th>
                <th className="py-2">{isFr ? "Articles" : "Items"}</th>
                <th className="py-2">{isFr ? "Total" : "Total"}</th>
                <th className="py-2">{isFr ? "Statut" : "Status"}</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recent_orders ?? []).length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-slate-500">
                    {isFr ? "Aucune commande POS enregistrée." : "No POS orders recorded."}
                  </td>
                </tr>
              ) : (
                data!.recent_orders.slice(0, 8).map((o) => (
                  <tr key={o.id} className="border-b border-white/5 hover:bg-white/[0.03]">
                    <td className="py-2 font-semibold">{o.table_label || o.external_order_id}</td>
                    <td className="max-w-[200px] truncate py-2 text-slate-400">{o.items_summary || "—"}</td>
                    <td className="py-2 font-bold">{fmt(o.total_minor)}</td>
                    <td className="py-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        o.reconciled
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-amber-500/20 text-amber-200"
                      }`}>
                        {o.reconciled ? (isFr ? "Rapprochée" : "Reconciled") : (isFr ? "En attente" : "Pending")}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="space-y-3 rounded-2xl border border-cyan-400/20 bg-cyan-500/5 p-4">
          <div className="flex items-center gap-2 text-sm font-bold text-cyan-200">
            <Sparkles size={16} />
            {isFr ? "Alertes intelligentes" : "Smart alerts"}
          </div>
          {(data?.alerts ?? []).map((a) => (
            <div key={a.code} className="flex items-start gap-2 rounded-xl border border-white/10 bg-[#040d1b]/80 p-3 text-xs">
              <AlertTriangle size={14} className={a.severity === "warning" ? "mt-0.5 shrink-0 text-amber-400" : "mt-0.5 shrink-0 text-cyan-400"} />
              <p className="text-slate-200">{a.message}</p>
            </div>
          ))}
          {(data?.top_items ?? []).length > 0 && (
            <div className="pt-2">
              <p className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                {isFr ? "Produits les plus vendus" : "Top selling items"}
              </p>
              <ul className="space-y-1 text-xs">
                {data!.top_items.slice(0, 4).map((it) => (
                  <li key={it.name} className="flex justify-between">
                    <span className="truncate text-slate-300">{it.name} ({it.qty})</span>
                    <span className="font-semibold text-cyan-200">{fmt(it.revenue_minor)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function KpiCard({ label, value, sub, icon }: { label: string; value: string; sub: string; icon: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-[#040d1b]/90 p-3.5">
      <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
        <span>{label}</span>
        <span className="text-cyan-400">{icon}</span>
      </div>
      <div className="mt-1.5 text-xl font-extrabold tracking-tight text-white">{value}</div>
      <div className="mt-0.5 text-[10px] text-slate-500">{sub}</div>
    </div>
  );
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone?: "rose" | "emerald" }) {
  const cls = tone === "rose" ? "text-rose-300" : tone === "emerald" ? "text-emerald-300" : "text-slate-100";
  return (
    <div className="rounded-xl border border-white/10 bg-white/[0.02] px-3 py-2">
      <div className="text-[10px] text-slate-400">{label}</div>
      <div className={`text-sm font-bold ${cls}`}>{value}</div>
    </div>
  );
}
