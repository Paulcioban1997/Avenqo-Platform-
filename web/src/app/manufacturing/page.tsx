"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Factory, Plus, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { localizeModuleName } from "@/lib/i18n/status-labels";

type Overview = {
  boms_count: number;
  work_orders_count: number;
  work_orders_by_status: Record<string, number>;
  total_produced: number;
  total_scrapped: number;
  quality_checks_by_result: Record<string, number>;
};

type Bom = { id: string; code: string; product_name: string; sku: string; version: number; status: string; estimated_component_cost_cents: number };
type WorkOrder = { id: string; wo_number: string; product_name?: string | null; status: string; quantity_planned: number; quantity_produced: number; quantity_scrapped: number };

export default function ManufacturingPage() {
  const { locale } = useLocale();
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [boms, setBoms] = useState<Bom[]>([]);
  const [orders, setOrders] = useState<WorkOrder[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [productName, setProductName] = useState("");
  const [sku, setSku] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [ovR, bomR, woR] = await Promise.all([
        apiFetch("/api/v1/manufacturing/overview", { cache: "no-store" }),
        apiFetch("/api/v1/manufacturing/boms", { cache: "no-store" }),
        apiFetch("/api/v1/manufacturing/work-orders", { cache: "no-store" }),
      ]);
      setOverview((await ovR.json()) as Overview);
      const b = (await bomR.json()) as { boms?: Bom[] };
      const w = (await woR.json()) as { work_orders?: WorkOrder[] };
      setBoms(Array.isArray(b.boms) ? b.boms : []);
      setOrders(Array.isArray(w.work_orders) ? w.work_orders : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Module Fabrication indisponible ou non activé.", "Manufacturing module unavailable or not enabled."));
    } finally {
      setLoading(false);
    }
  }, [locale]);

  useEffect(() => { void load(); }, [load]);

  const createBom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!productName.trim()) return;
    setSaving(true); setError("");
    try {
      await apiFetch("/api/v1/manufacturing/boms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product_name: productName.trim(), sku: sku.trim() || undefined }),
      });
      setProductName(""); setSku("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Échec de création de la nomenclature.", "Failed to create BOM."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-500/15 text-amber-400">
              <Factory className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">{localizeModuleName("manufacturing", locale)}</h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {t("Nomenclatures (BOM), ordres de fabrication, suivi de production et validation qualité humaine.", "Bills of materials, work orders, production tracking, and mandatory human quality checks.")}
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
            <p className="text-xs text-slate-500">{t("Nomenclatures (BOM)", "BOMs")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.boms_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Ordres de fabrication", "Work orders")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.work_orders_count : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Quantité produite", "Produced qty")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.total_produced : "—"}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/10 dark:bg-slate-900/60">
            <p className="text-xs text-slate-500">{t("Rebuts", "Scrapped qty")}</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{overview ? overview.total_scrapped : "—"}</p>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
          <h2 className="text-base font-semibold">{t("Nouvelle nomenclature (BOM)", "New bill of materials")}</h2>
          <form onSubmit={(e) => void createBom(e)} className="mt-3 grid gap-3 sm:grid-cols-3">
            <input value={productName} onChange={(e) => setProductName(e.target.value)} placeholder={t("Produit fini", "Finished product")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" required />
            <input value={sku} onChange={(e) => setSku(e.target.value)} placeholder="SKU" className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-sm dark:border-white/15" />
            <button type="submit" disabled={saving} className="inline-flex items-center justify-center gap-2 rounded-xl bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-50">
              <Plus className="h-4 w-4" /> {t("Créer BOM", "Create BOM")}
            </button>
          </form>
        </section>

        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
            <h2 className="text-base font-semibold">{t("Nomenclatures actives", "Active BOMs")}</h2>
            {loading ? <p className="mt-3 text-sm text-slate-500">{t("Chargement…", "Loading…")}</p>
              : boms.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucune nomenclature enregistrée.", "No BOMs recorded yet.")}</p>
                : (
                  <div className="mt-3 space-y-2">
                    {boms.map((b) => (
                      <div key={b.id} className="rounded-xl border border-slate-100 p-3 dark:border-white/10">
                        <p className="text-sm font-semibold">{b.product_name} <span className="font-mono text-xs text-slate-500">({b.code} v{b.version})</span></p>
                        <p className="text-xs text-slate-500">SKU: {b.sku} · {t("Coût composants", "Component cost")}: {(b.estimated_component_cost_cents / 100).toFixed(2)}</p>
                      </div>
                    ))}
                  </div>
                )}
          </section>

          <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
            <h2 className="text-base font-semibold">{t("Ordres de fabrication", "Work orders")}</h2>
            {loading ? <p className="mt-3 text-sm text-slate-500">{t("Chargement…", "Loading…")}</p>
              : orders.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucun ordre de fabrication.", "No work orders yet.")}</p>
                : (
                  <div className="mt-3 space-y-2">
                    {orders.map((w) => (
                      <div key={w.id} className="rounded-xl border border-slate-100 p-3 dark:border-white/10">
                        <p className="text-sm font-semibold">{w.wo_number} · {w.product_name ?? "—"}</p>
                        <p className="text-xs text-slate-500">{w.status} · {w.quantity_produced}/{w.quantity_planned} ({t("rebuts", "scrap")}: {w.quantity_scrapped})</p>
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
