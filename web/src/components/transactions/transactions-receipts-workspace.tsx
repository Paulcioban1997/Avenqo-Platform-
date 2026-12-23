"use client";

import { useCallback, useEffect, useState } from "react";
import { Download, Printer, ReceiptText, Search, Send, FileCheck2 } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

interface SalePayment {
  id: string;
  method: string;
  amount_minor: number;
  currency: string;
  payment_status: string;
  card_last4?: string | null;
  auth_code?: string | null;
}

interface SaleItem {
  name?: string;
  description?: string;
  quantity?: number;
  total_minor?: number;
}

interface SaleIdentity {
  legal_name?: string;
  trade_name?: string;
  logo_data_url?: string | null;
  city?: string;
  province_state?: string;
  country?: string;
  thank_you_message?: string;
}

export interface CommercialSaleDTO {
  id: string;
  source_provider: string;
  external_sale_id: string;
  invoice_number: string;
  source_mode: string;
  channel: string;
  establishment_name?: string | null;
  cashier_register?: string | null;
  customer_name?: string | null;
  customer_email?: string | null;
  currency: string;
  subtotal_minor: number;
  discount_minor: number;
  shipping_minor: number;
  tax_total_minor: number;
  tip_minor: number;
  total_minor: number;
  refunded_minor: number;
  status: string;
  items: SaleItem[];
  taxes: Array<{ name?: string; amount_minor?: number }>;
  payments: SalePayment[];
  company_identity_snapshot: SaleIdentity;
  original_document_ref?: string | null;
  occurred_at?: string | null;
}

function fmtMoney(minor: number, currency: string): string {
  const cur = (currency || "").toUpperCase();
  const isZero = ["JPY", "KRW", "VND", "CLP", "ISK"].includes(cur);
  const val = isZero ? minor : minor / 100;
  return `${val.toLocaleString("fr-CA", {
    minimumFractionDigits: isZero ? 0 : 2,
    maximumFractionDigits: isZero ? 0 : 2,
  })} ${cur}`;
}

export function TransactionsReceiptsWorkspace() {
  const [mode, setMode] = useState<"realtime" | "historical">("realtime");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [pageFormat, setPageFormat] = useState<"thermal_58mm" | "thermal_80mm" | "a4">("thermal_80mm");
  const [sales, setSales] = useState<CommercialSaleDTO[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [statusNote, setStatusNote] = useState("");

  const loadSales = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ source_mode: mode, limit: "50" });
      if (sourceFilter !== "all") qs.set("source_provider", sourceFilter);
      if (search.trim()) qs.set("search", search.trim());
      const res = await apiFetch(`/api/v1/commercial-receipts/sales?${qs.toString()}`);
      if (!res.ok) throw new Error("fetch_failed");
      const data = (await res.json()) as { items?: CommercialSaleDTO[] };
      const list = data.items ?? [];
      setSales(list);
      setSelectedId((prev) => (prev && list.some((s) => s.id === prev) ? prev : (list[0]?.id ?? null)));
    } catch {
      setSales([]);
    } finally {
      setLoading(false);
    }
  }, [mode, sourceFilter, search]);

  useEffect(() => {
    void loadSales();
  }, [loadSales]);

  const selected = sales.find((s) => s.id === selectedId) ?? null;
  const primaryPayment = selected?.payments[0] ?? null;

  const downloadPdf = async (kind: "invoice_client" | "invoice_merchant" | "payment_slip_client") => {
    if (!selected) return;
    setStatusNote("");
    const qs = new URLSearchParams({ kind, format: pageFormat });
    if (kind === "payment_slip_client" && primaryPayment) qs.set("payment_id", primaryPayment.id);
    const res = await apiFetch(`/api/v1/commercial-receipts/sales/${selected.id}/pdf?${qs.toString()}`);
    if (!res.ok) {
      setStatusNote("Impossible de générer le PDF pour cette transaction.");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selected.invoice_number}_${kind}_${pageFormat}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
    setStatusNote("PDF en marque blanche généré (0 crédit IA consommé).");
  };

  const renderPaperReceipt = (
    sale: CommercialSaleDTO,
    variant: "invoice_client" | "invoice_merchant" | "payment_slip_client",
  ) => {
    const idn = sale.company_identity_snapshot || {};
    const merchantName = idn.trade_name || idn.legal_name || "";
    const locationLine = [idn.city, idn.province_state, idn.country].filter(Boolean).join(", ");
    const dateLabel = sale.occurred_at ? sale.occurred_at.slice(0, 16).replace("T", " ") : "";

    return (
      <div className="flex flex-col">
        <div
          data-testid={`receipt-preview-${variant}`}
          className="flex-1 rounded-sm border border-slate-300 bg-[#fbfbf9] p-5 font-mono text-[11px] leading-relaxed text-slate-900 shadow-lg"
        >
          {/* Dynamic White-Label Merchant Header (ZERO platform branding) */}
          <div className="mb-3 flex flex-col items-center text-center">
            {idn.logo_data_url ? (
              <img src={idn.logo_data_url} alt={merchantName} className="mb-2 h-10 w-auto object-contain" />
            ) : (
              <div className="mb-1 text-xl font-extrabold tracking-tight">{merchantName.slice(0, 1)}</div>
            )}
            <p className="text-xs font-extrabold uppercase tracking-wide">{merchantName}</p>
            {locationLine && <p className="text-[10px] text-slate-600">{locationLine}</p>}
          </div>

          <div className="my-2 border-y border-dashed border-slate-400 py-1.5 text-center">
            <p className="text-xs font-extrabold">
              {variant === "payment_slip_client" ? "RELEVÉ DE TRANSACTION" : "FACTURE"}
            </p>
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-700">
              {variant === "invoice_merchant" ? "COPIE DÉTAILLANT" : "COPIE CLIENT"}
            </p>
          </div>

          {variant === "payment_slip_client" ? (
            primaryPayment ? (
              <div className="space-y-1.5 py-2 text-center">
                <p className="text-xs font-extrabold uppercase">{primaryPayment.method}</p>
                <div className="flex justify-between">
                  <span>Montant</span>
                  <span className="font-bold">{fmtMoney(primaryPayment.amount_minor, primaryPayment.currency)}</span>
                </div>
                <p className="pt-2 text-sm font-extrabold uppercase tracking-wider">
                  {primaryPayment.payment_status === "received" ? "APPROUVÉ" : primaryPayment.payment_status}
                </p>
                {primaryPayment.card_last4 && <p className="text-[10px]">•••• {primaryPayment.card_last4}</p>}
                {primaryPayment.auth_code && <p className="text-[10px]">Autor.: {primaryPayment.auth_code}</p>}
              </div>
            ) : (
              <p className="py-6 text-center text-[10px] text-slate-500">Aucun relevé de paiement joint.</p>
            )
          ) : (
            <div className="space-y-1.5">
              <div className="flex justify-between text-[10px]">
                <span>{sale.invoice_number}</span>
                <span>{dateLabel}</span>
              </div>
              <div className="border-b border-dashed border-slate-300 pb-1.5">
                {sale.items.map((item, idx) => (
                  <div key={idx} className="flex justify-between gap-2">
                    <span className="truncate">{item.name || item.description} × {item.quantity ?? 1}</span>
                    <span>{fmtMoney(item.total_minor ?? 0, sale.currency)}</span>
                  </div>
                ))}
              </div>
              <div className="space-y-0.5 pt-1">
                <div className="flex justify-between"><span>Sous-total</span><span>{fmtMoney(sale.subtotal_minor, sale.currency)}</span></div>
                {sale.discount_minor > 0 && <div className="flex justify-between"><span>Remise</span><span>-{fmtMoney(sale.discount_minor, sale.currency)}</span></div>}
                {sale.shipping_minor > 0 && <div className="flex justify-between"><span>Livraison</span><span>{fmtMoney(sale.shipping_minor, sale.currency)}</span></div>}
                <div className="flex justify-between"><span>Taxes</span><span>{fmtMoney(sale.tax_total_minor, sale.currency)}</span></div>
                <div className="flex justify-between border-t border-slate-400 pt-1 text-xs font-extrabold">
                  <span>TOTAL</span>
                  <span>{fmtMoney(sale.total_minor, sale.currency)}</span>
                </div>
                {sale.refunded_minor > 0 && (
                  <div className="flex justify-between text-rose-700"><span>Remboursé</span><span>-{fmtMoney(sale.refunded_minor, sale.currency)}</span></div>
                )}
              </div>
              {sale.payments.length > 0 && (
                <div className="border-t border-dashed border-slate-300 pt-1.5">
                  {sale.payments.map((pay) => (
                    <div key={pay.id} className="flex justify-between">
                      <span className="capitalize">{pay.method}{pay.card_last4 ? ` ••••${pay.card_last4}` : ""}</span>
                      <span>{fmtMoney(pay.amount_minor, pay.currency)}</span>
                    </div>
                  ))}
                </div>
              )}
              {variant === "invoice_merchant" && (
                <div className="border-t border-dashed border-slate-300 pt-1.5 text-[10px] text-slate-600">
                  {sale.cashier_register && <p>{sale.cashier_register}</p>}
                  {sale.establishment_name && <p>{sale.establishment_name}</p>}
                  <p>Réf. {sale.external_sale_id}</p>
                </div>
              )}
              {variant === "invoice_client" && idn.thank_you_message && (
                <p className="pt-2 text-center text-[10px] italic text-slate-700">{idn.thank_you_message}</p>
              )}
            </div>
          )}

          {/* Visual barcode strip */}
          <div className="mt-4 flex h-7 items-stretch justify-center gap-[1.5px] opacity-85" aria-hidden="true">
            {Array.from({ length: 34 }).map((_, i) => (
              <span key={i} className={`bg-slate-900 ${i % 3 === 0 ? "w-[2px]" : i % 5 === 0 ? "w-[3px]" : "w-[1px]"}`} />
            ))}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void downloadPdf(variant)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/35 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-bold text-cyan-800 hover:bg-cyan-500/25 dark:text-cyan-100"
          >
            <Download size={13} /> Télécharger PDF
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-200"
          >
            <Printer size={13} /> Imprimer
          </button>
          {variant === "invoice_client" && (
            <button
              type="button"
              disabled={!sale.customer_email}
              onClick={() => setStatusNote(sale.customer_email ? `Envoi préparé vers ${sale.customer_email}.` : "Aucun courriel client associé.")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-700 disabled:opacity-40 dark:border-white/15 dark:bg-white/5 dark:text-slate-200"
            >
              <Send size={13} /> Envoyer au client
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold">
            <ReceiptText className="text-cyan-400" size={24} />
            Transactions &amp; Reçus
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Consultez et téléchargez les factures et relevés de vos ventes en marque blanche (0 crédit IA consommé).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1 text-xs font-bold dark:border-white/15 dark:bg-[#081730]">
            <button
              type="button"
              data-testid="receipts-mode-historical"
              onClick={() => setMode("historical")}
              className={`rounded-lg px-3 py-1.5 ${mode === "historical" ? "bg-cyan-500 text-white" : "text-slate-600 dark:text-slate-300"}`}
            >
              Historique
            </button>
            <button
              type="button"
              data-testid="receipts-mode-realtime"
              onClick={() => setMode("realtime")}
              className={`rounded-lg px-3 py-1.5 ${mode === "realtime" ? "bg-cyan-500 text-white" : "text-slate-600 dark:text-slate-300"}`}
            >
              Temps réel
            </button>
          </div>
          <select
            aria-label="Source"
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-[#081730] dark:text-white"
          >
            <option value="all">Toutes les sources</option>
            <option value="pos">Caisse magasin</option>
            <option value="shopify">Shopify</option>
            <option value="woocommerce">WooCommerce</option>
          </select>
          <select
            aria-label="Format PDF"
            value={pageFormat}
            onChange={(e) => setPageFormat(e.target.value as "thermal_58mm" | "thermal_80mm" | "a4")}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-[#081730] dark:text-white"
          >
            <option value="thermal_58mm">Thermique 58 mm</option>
            <option value="thermal_80mm">Thermique 80 mm</option>
            <option value="a4">Facture A4</option>
          </select>
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Rechercher par n° facture, référence ou client…"
            className="w-full rounded-xl border border-slate-300 bg-white py-2 pe-3 ps-9 text-xs dark:border-white/15 dark:bg-[#081730] dark:text-white"
          />
        </div>
        {statusNote && (
          <span className="rounded-xl border border-emerald-400/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-200">
            {statusNote}
          </span>
        )}
      </div>

      {loading ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-xs text-slate-500 dark:border-white/10 dark:bg-[#081730]">
          Chargement des transactions…
        </div>
      ) : sales.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-cyan-400/30 bg-white p-10 text-center dark:bg-[#081730]">
          <ReceiptText size={28} className="mx-auto mb-2 text-cyan-400/70" />
          <p className="text-sm font-bold">
            {mode === "realtime"
              ? "Aucune transaction temps réel reçue pour le moment."
              : "Aucune transaction historique détaillée disponible pour cette source."}
          </p>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Aucun faux reçu n&apos;est généré lorsque la source ne contient pas de pièces justificatives détaillées.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Selector pills if multiple transactions */}
          {sales.length > 1 && (
            <div className="flex gap-2 overflow-x-auto pb-1">
              {sales.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedId(s.id)}
                  className={`shrink-0 rounded-xl border px-3 py-1.5 text-xs font-bold ${
                    s.id === selected?.id
                      ? "border-cyan-400 bg-cyan-500/20 text-cyan-700 dark:text-cyan-100"
                      : "border-slate-200 bg-white dark:border-white/10 dark:bg-[#081730]"
                  }`}
                >
                  {s.invoice_number} · {fmtMoney(s.total_minor, s.currency)}
                </button>
              ))}
            </div>
          )}

          {selected && (
            <>
              {/* Transaction summary bar matching founder mockup */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cyan-400/25 bg-[#07152a] px-5 py-3 text-xs text-white">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-mono text-sm font-extrabold">{selected.invoice_number}</span>
                  <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[10px] font-bold text-emerald-300">
                    {selected.status}
                  </span>
                  <span className="opacity-75">{selected.channel}</span>
                  <span className="opacity-75">{selected.occurred_at?.slice(0, 16).replace("T", " ")}</span>
                  {selected.original_document_ref && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-cyan-400/30 px-2 py-0.5 text-[10px] text-cyan-200">
                      <FileCheck2 size={11} /> Original disponible
                    </span>
                  )}
                </div>
                <span className="font-mono text-base font-extrabold tabular-nums">
                  {fmtMoney(selected.total_minor, selected.currency)}
                </span>
              </div>

              {/* 3 Side-by-Side White-Label Document Previews */}
              <div className="grid gap-5 lg:grid-cols-3">
                {renderPaperReceipt(selected, "invoice_client")}
                {renderPaperReceipt(selected, "invoice_merchant")}
                {renderPaperReceipt(selected, "payment_slip_client")}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
