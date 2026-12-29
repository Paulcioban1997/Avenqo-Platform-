"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Package, Plus, CheckCircle2, Truck, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { localizeModuleName } from "@/lib/i18n/status-labels";

type Overview = {
  suppliers_count: number;
  purchase_orders_count: number;
  purchase_orders_by_status: Record<string, number>;
  committed_spend_cents_by_currency: Record<string, number>;
  goods_receipts_count: number;
};

type Supplier = { id: string; code: string; name: string; email?: string | null; currency: string; payment_terms_days: number; lead_time_days: number; status: string };
type PO = { id: string; po_number: string; supplier_name?: string | null; status: string; currency: string; total_cents: number; expected_delivery_date?: string | null };

function fmtMoney(cents: number, currency: string) {
  return `${(cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

export default function ProcurementPage() {
  const { locale } = useLocale();
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [orders, setOrders] = useState<PO[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [supName, setSupName] = useState("");
  const [supEmail, setSupEmail] = useState("");
  const [supCurrency, setSupCurrency] = useState("CAD");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [ovR, supR, poR] = await Promise.all([
        apiFetch("/api/v1/procurement/overview", { cache: "no-store" }),
        apiFetch("/api/v1/procurement/suppliers", { cache: "no-store" }),
        apiFetch("/api/v1/procurement/purchase-orders", { cache: "no-store" }),
      ]);
      setOverview((await ovR.json()) as Overview);
      const s = (await supR.json()) as { suppliers?: Supplier[] };
      const p = (await poR.json()) as { purchase_orders?: PO[] };
      setSuppliers(Array.isArray(s.suppliers) ? s.suppliers : []);
      setOrders(Array.isArray(p.purchase_orders) ? p.purchase_orders : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Module Approvisionnement indisponible ou non activé.", "Procurement module unavailable or not enabled."));
    } finally {
      setLoading(false);
    }
  }, [locale]);

  useEffect(() => { void load(); }, [load]);

  const addSupplier = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supName.trim()) return;
    setSaving(true);
    setError("");
    try {
      await apiFetch("/api/v1/procurement/suppliers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: supName.trim(), email: supEmail.trim() || null, currency: supCurrency }),
      });
      setSupName(""); setSupEmail("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Échec de création du fournisseur.", "Failed to create supplier."));
    } finally {
      setSaving(false);
    }
  };

  const transitionPo = async (id: string, status: string) => {
    try {
      await apiFetch(`/api/v1/procurement/purchase-orders/${id}/transition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Transition impossible.", "Transition failed."));
    }
  };

  const receivePo = async (id: string) => {
    try {
      await apiFetch(`/api/v1/procurement/purchase-orders/${id}/receive`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ idempotency_key: `ui-${id}-${Date.now()}` }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Réception impossible.", "Goods receipt failed."));
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
              <Package className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">{localizeModuleName("procurement", locale)}</h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {t("Fournisseurs, bons de commande, approbations et réceptions marchandises.", "Suppliers, purchase orders, approvals, and goods receipts.")}
              </p>
            </div>
          </div>
          <button type="button" onClick={() => void load()} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-white/10 dark:hover:bg-white/5">
            <RefreshCw className="h-3.5 w-3.5" /> {t("Actualiser", "Refresh")}
          </button>
        </div>

        {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-200">{error}</div>}

        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Fournisseurs", "Suppliers")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.suppliers_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Bons de commande", "Purchase orders")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.purchase_orders_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Réceptions enregistrées", "Goods receipts")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.goods_receipts_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Engagements (par devise)", "Committed (by currency)")}</p>
            <p className="mt-1 text-sm font-semibold tabular-nums">
              {overview && Object.keys(overview.committed_spend_cents_by_currency).length > 0
                ? Object.entries(overview.committed_spend_cents_by_currency).map(([c, v]) => fmtMoney(v, c)).join(" · ")
                : t("Aucun engagement", "No commitments")}
            </p>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
          <h2 className="text-base font-semibold">{t("Ajouter un fournisseur", "Add supplier")}</h2>
          <form onSubmit={(e) => void addSupplier(e)} className="mt-3 grid gap-3 sm:grid-cols-4">
            <input value={supName} onChange={(e) => setSupName(e.target.value)} placeholder={t("Nom du fournisseur", "Supplier name")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" required />
            <input type="email" value={supEmail} onChange={(e) => setSupEmail(e.target.value)} placeholder={t("Courriel", "Email")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" />
            <input value={supCurrency} onChange={(e) => setSupCurrency(e.target.value.toUpperCase().slice(0, 3))} placeholder="CAD" className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" />
            <button type="submit" disabled={saving} className="inline-flex items-center justify-center gap-2 rounded-xl bg-cyan-600 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-50">
              <Plus className="h-4 w-4" /> {t("Ajouter", "Add")}
            </button>
          </form>
        </section>

        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
            <h2 className="text-base font-semibold">{t("Fournisseurs actifs", "Active suppliers")}</h2>
            {loading ? <p className="mt-3 text-sm text-slate-500">{t("Chargement…", "Loading…")}</p>
              : suppliers.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucun fournisseur enregistré pour cette entreprise.", "No suppliers recorded yet for this company.")}</p>
                : (
                  <div className="mt-3 overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead className="text-xs text-slate-500"><tr><th className="py-2">{t("Code", "Code")}</th><th className="py-2">{t("Nom", "Name")}</th><th className="py-2">{t("Devise", "Currency")}</th><th className="py-2">{t("Délai", "Lead time")}</th></tr></thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                        {suppliers.map((s) => (
                          <tr key={s.id}><td className="py-2 font-mono text-xs">{s.code}</td><td className="py-2 font-medium">{s.name}</td><td className="py-2">{s.currency}</td><td className="py-2">{s.lead_time_days} j</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
          </section>

          <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
            <h2 className="text-base font-semibold">{t("Bons de commande", "Purchase orders")}</h2>
            {loading ? <p className="mt-3 text-sm text-slate-500">{t("Chargement…", "Loading…")}</p>
              : orders.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucun bon de commande.", "No purchase orders yet.")}</p>
                : (
                  <div className="mt-3 space-y-2">
                    {orders.map((po) => (
                      <div key={po.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 p-3 dark:border-white/10">
                        <div>
                          <p className="text-sm font-semibold">{po.po_number} · {po.supplier_name ?? "—"}</p>
                          <p className="text-xs text-slate-500">{po.status} · {fmtMoney(po.total_cents, po.currency)}</p>
                        </div>
                        <div className="flex gap-1.5">
                          {po.status === "pending_approval" && (
                            <button type="button" onClick={() => void transitionPo(po.id, "approved")} className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white">
                              <CheckCircle2 className="h-3 w-3" /> {t("Approuver", "Approve")}
                            </button>
                          )}
                          {(po.status === "approved" || po.status === "ordered" || po.status === "partially_received") && (
                            <button type="button" onClick={() => void receivePo(po.id)} className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white">
                              <Truck className="h-3 w-3" /> {t("Réceptionner", "Receive")}
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
          </section>
        </div>
      </div>
    </AppShell>
  );
}
