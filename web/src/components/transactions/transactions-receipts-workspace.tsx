"use client";

import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileCheck2,
  Printer,
  ReceiptText,
  Search,
  Send,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { formatReceiptMinor, operationalLocale, reconciliationRequiredLabel, summarizeReceiptPayments } from "@/lib/operational-money";
import { useOptionalSession } from "@/lib/session-context";
import { useLocale } from "@/lib/i18n/locale-context";
import { localizeSourceType, localizeStatus } from "@/lib/i18n/status-labels";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { serializeReceiptSelection } from "@/lib/receipt-selection-csv";

interface SalePayment {
  id: string;
  method: string;
  amount_minor: number;
  currency: string;
  payment_status: string;
  card_last4?: string | null;
  auth_code?: string | null;
  paid_at?: string | null;
}

interface SaleItem {
  name?: string;
  description?: string;
  quantity?: number;
  unit_price_minor?: number;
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
  proof_status?: "available" | "missing" | string;
  document_kind_default?: "invoice_client" | "order_summary" | string;
  shipping_location?: string | null;
  items: SaleItem[];
  taxes: Array<{ name?: string; amount_minor?: number }>;
  payments: SalePayment[];
  company_identity_snapshot: SaleIdentity;
  original_document_ref?: string | null;
  receipt_available?: boolean;
  occurred_at?: string | null;
}

interface Props {
  initialOrderRef?: string | null;
  initialMode?: "realtime" | "historical" | null;
  compact?: boolean;
}

type TxTypeFilter = "all" | "sale" | "refund" | "exchange";
type InspectorTab = "receipts" | "details" | "payments" | "history";

export function TransactionsReceiptsWorkspace({
  initialOrderRef = null,
  initialMode = null,
  compact = false,
}: Props) {
  const searchParams = useSearchParams();
  const session = useOptionalSession();
  const { locale } = useLocale();
  const fmtMoney = (minor: number, currency: string) => formatReceiptMinor(minor, currency, locale);
  const paramOrder = initialOrderRef ?? searchParams?.get("order") ?? searchParams?.get("invoice") ?? "";
  const paramModeRaw = initialMode ?? searchParams?.get("mode");
  const activeSourceType = session?.sourceContext?.source_type;
  const resolvedInitMode: "realtime" | "historical" =
    paramModeRaw === "historical"
      ? "historical"
      : paramModeRaw === "realtime"
        ? "realtime"
        : activeSourceType === "dataset"
          ? "historical"
          : "realtime";

  const [mode, setMode] = useState<"realtime" | "historical">(resolvedInitMode);
  const [txType, setTxType] = useState<TxTypeFilter>("all");
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("receipts");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [search, setSearch] = useState(paramOrder);
  const [pageFormat, setPageFormat] = useState<"thermal_58mm" | "thermal_80mm" | "a4" | "letter">("a4");
  const [documentLanguage, setDocumentLanguage] = useState<string>("fr");
  const [offset, setOffset] = useState(0);
  const pageSize = 25;
  const [total, setTotal] = useState(0);
  const [sales, setSales] = useState<CommercialSaleDTO[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusNote, setStatusNote] = useState("");
  const [loadError, setLoadError] = useState(false);

  const toggleChecked = (id: string) =>
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const exportSelectedCsv = () => {
    const targets = sales.filter((s) => checkedIds.includes(s.id));
    if (!targets.length) return;
    const blob = new Blob([serializeReceiptSelection(targets)], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `avenqo-receipts-selection-${targets.length}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    setStatusNote(`${targets.length} document(s) exporté(s) (CSV).`);
  };

  useEffect(() => {
    if (paramOrder) setSearch(paramOrder);
  }, [paramOrder]);

  useEffect(() => {
    if (paramModeRaw === "historical" || paramModeRaw === "realtime") {
      setMode(paramModeRaw);
    } else if (activeSourceType === "dataset") {
      setMode("historical");
    }
  }, [paramModeRaw, activeSourceType]);

  const loadSales = useCallback(async (signal: AbortSignal) => {
    setLoading(true);
    setLoadError(false);
    setSales([]);
    setTotal(0);
    setCheckedIds([]);
    try {
      const qs = new URLSearchParams({
        source_mode: mode,
        limit: String(pageSize),
        offset: String(offset),
      });
      if (txType !== "all") qs.set("tx_type", txType);
      if (sourceFilter !== "all") qs.set("source_provider", sourceFilter);
      if (search.trim()) qs.set("search", search.trim());
      const res = await apiFetch(`/api/v1/commercial-receipts/sales?${qs.toString()}`, { signal });
      if (!res.ok) throw new Error("fetch_failed");
      const data = (await res.json()) as {
        items?: CommercialSaleDTO[];
        total?: number;
        count?: number;
      };
      if (signal.aborted) return;
      const list = data.items ?? [];
      setSales(list);
      setTotal(typeof data.total === "number" ? data.total : list.length);
      setSelectedId((prev) => {
        if (prev && list.some((s) => s.id === prev)) return prev;
        if (paramOrder) {
          const hit = list.find(
            (s) =>
              s.invoice_number.toLowerCase() === paramOrder.toLowerCase() ||
              s.external_sale_id.toLowerCase() === paramOrder.toLowerCase(),
          );
          if (hit) return hit.id;
        }
        return list[0]?.id ?? null;
      });
    } catch {
      if (!signal.aborted) {
        setSales([]);
        setTotal(0);
        setLoadError(true);
      }
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [mode, txType, sourceFilter, search, offset, paramOrder]);

  useEffect(() => {
    const controller = new AbortController();
    void loadSales(controller.signal);
    return () => controller.abort();
  }, [loadSales]);

  const selected = sales.find((s) => s.id === selectedId) ?? null;
  const primaryPayment = selected?.payments[0] ?? null;
  const settlement = selected
    ? summarizeReceiptPayments(selected.total_minor, selected.refunded_minor, selected.currency, selected.payments)
    : null;

  const printIsolatedReceipt = async (
    kind: "invoice_client" | "invoice_merchant" | "payment_slip_client" | "both",
  ) => {
    if (!selected) return;
    setStatusNote("");
    const printHtmlInHiddenFrame = (html: string) => {
      const iframe = document.createElement("iframe");
      iframe.style.position = "fixed";
      iframe.style.right = "0";
      iframe.style.bottom = "0";
      iframe.style.width = "0";
      iframe.style.height = "0";
      iframe.style.border = "0";
      iframe.setAttribute("aria-hidden", "true");
      document.body.appendChild(iframe);
      const doc = iframe.contentDocument || iframe.contentWindow?.document;
      if (!doc || !iframe.contentWindow) {
        iframe.remove();
        return;
      }
      doc.open();
      doc.write(html);
      doc.close();
      const trigger = () => {
        try {
          iframe.contentWindow?.focus();
          iframe.contentWindow?.print();
        } finally {
          setTimeout(() => iframe.remove(), 1500);
        }
      };
      setTimeout(trigger, 250);
    };

    const escapeHtml = (v: unknown) =>
      String(v ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");

    const idn = selected.company_identity_snapshot || {};
    const merchantName = idn.trade_name || idn.legal_name || "";
    const locationLine = [idn.city, idn.province_state, idn.country].filter(Boolean).join(", ");
    const dateLabel = selected.occurred_at ? selected.occurred_at.slice(0, 16).replace("T", " ") : "";
    const widthCss =
      pageFormat === "thermal_58mm"
        ? "58mm"
        : pageFormat === "thermal_80mm"
          ? "80mm"
          : pageFormat === "letter"
            ? "8.5in"
            : "210mm";
    const copyKinds: Array<"invoice_client" | "invoice_merchant" | "payment_slip_client"> =
      kind === "both" ? ["invoice_client", "invoice_merchant"] : [kind];
    const isTest = selected.source_mode === "test" || selected.source_provider.toLowerCase().includes("test") || selected.source_provider.toLowerCase().includes("demo");

    const sections = copyKinds
      .map((ck) => {
        const copyLabel =
          ck === "invoice_merchant"
            ? "COPIE DÉTAILLANT"
            : ck === "payment_slip_client"
              ? "RELEVÉ DE TRANSACTION — CLIENT"
              : "COPIE CLIENT";
        const rowsHtml = (selected.items || [])
          .map(
            (it) =>
              `<div class="row"><span>${escapeHtml(it.name || it.description || "Article")} × ${escapeHtml(it.quantity ?? 1)}</span><span>${escapeHtml(fmtMoney(it.total_minor ?? ((it.unit_price_minor ?? 0) * (it.quantity ?? 1)), selected.currency))}</span></div>`,
          )
          .join("");
        const taxesHtml = (selected.taxes || [])
          .map(
            (txItem) =>
              `<div class="row"><span>${escapeHtml(txItem.name || "Taxe")}</span><span>${escapeHtml(fmtMoney(txItem.amount_minor ?? 0, selected.currency))}</span></div>`,
          )
          .join("");
        const payHtml = (selected.payments || [])
          .map(
            (p) =>
              `<div class="row"><span>${escapeHtml(p.method)}${p.card_last4 ? ` •••• ${escapeHtml(p.card_last4)}` : ""}</span><span>${escapeHtml(fmtMoney(p.amount_minor, p.currency))}</span></div>`,
          )
          .join("");
        return `
          <div class="sheet">
            <div class="center">
              ${idn.logo_data_url ? `<img src="${escapeHtml(idn.logo_data_url)}" style="max-height:42px;max-width:120px;margin:0 auto 6px;display:block;object-fit:contain;" />` : ""}
              <div class="merchant">${escapeHtml(merchantName)}</div>
              ${locationLine ? `<div class="muted">${escapeHtml(locationLine)}</div>` : ""}
            </div>
            <div class="sep center">
              <div class="bold">${ck === "payment_slip_client" ? "RELEVÉ DE TRANSACTION" : "REÇU DE VENTE / FACTURE"}</div>
              <div class="small">${escapeHtml(copyLabel)}</div>
              ${isTest ? `<div class="test-badge">EXEMPLE — TEST</div>` : ""}
            </div>
            <div class="row"><span>Transaction</span><span>${escapeHtml(selected.invoice_number)}</span></div>
            <div class="row"><span>Date</span><span>${escapeHtml(dateLabel)}</span></div>
            <div class="sep">${rowsHtml}</div>
            <div class="sep">
              <div class="row"><span>Sous-total</span><span>${escapeHtml(fmtMoney(selected.subtotal_minor, selected.currency))}</span></div>
              ${selected.discount_minor > 0 ? `<div class="row"><span>Remise</span><span>-${escapeHtml(fmtMoney(selected.discount_minor, selected.currency))}</span></div>` : ""}
              ${taxesHtml || `<div class="row"><span>Taxes</span><span>${escapeHtml(fmtMoney(selected.tax_total_minor, selected.currency))}</span></div>`}
              <div class="row total"><span>TOTAL ${escapeHtml(selected.currency)}</span><span>${escapeHtml(fmtMoney(selected.total_minor, selected.currency))}</span></div>
              ${selected.refunded_minor > 0 ? `<div class="row"><span>Remboursé</span><span>-${escapeHtml(fmtMoney(selected.refunded_minor, selected.currency))}</span></div>` : ""}
            </div>
            ${payHtml ? `<div class="sep">${payHtml}</div>` : ""}
            ${ck === "invoice_client" && idn.thank_you_message ? `<div class="center muted" style="margin-top:8px;">${escapeHtml(idn.thank_you_message)}</div>` : ""}
          </div>
        `;
      })
      .join('<div class="page-break"></div>');

    const html = `<!DOCTYPE html>
      <html>
        <head>
          <meta charset="utf-8" />
          <title>${escapeHtml(selected.invoice_number)}</title>
          <style>
            @page { size: ${widthCss} auto; margin: ${pageFormat.startsWith("thermal") ? "2mm" : "12mm"}; }
            * { box-sizing: border-box; }
            body { margin: 0; padding: 0; font-family: ${pageFormat.startsWith("thermal") ? "ui-monospace, Menlo, monospace" : "system-ui, -apple-system, sans-serif"}; font-size: ${pageFormat === "thermal_58mm" ? "10px" : "11.5px"}; color: #0f172a; background: #fff; }
            .sheet { width: ${pageFormat.startsWith("thermal") ? widthCss : "100%"}; margin: 0 auto; padding: ${pageFormat.startsWith("thermal") ? "4px" : "12px"}; }
            .center { text-align: center; }
            .merchant { font-weight: 800; font-size: 13px; text-transform: uppercase; }
            .muted { color: #475569; font-size: 10px; }
            .small { font-size: 10px; font-weight: 600; }
            .bold { font-weight: 800; }
            .sep { border-top: 1px dashed #94a3b8; margin: 7px 0; padding-top: 6px; }
            .row { display: flex; justify-content: space-between; gap: 8px; margin: 2px 0; }
            .total { font-weight: 800; font-size: 13px; margin-top: 4px; border-top: 1px solid #0f172a; padding-top: 4px; }
            .test-badge { display: inline-block; margin-top: 4px; padding: 1px 6px; border: 1px solid #475569; font-size: 9px; font-weight: 700; }
            .page-break { page-break-after: always; }
          </style>
        </head>
        <body>${sections}</body>
      </html>`;
    printHtmlInHiddenFrame(html);
  };

  const downloadPdf = async (kind: "invoice_client" | "invoice_merchant" | "payment_slip_client" | "order_summary") => {
    if (!selected) return;
    setStatusNote("");
    const effectiveKind = selected.document_kind_default === "order_summary" ? "order_summary" : kind;
    const qs = new URLSearchParams({ kind: effectiveKind, format: pageFormat, lang: documentLanguage });
    if (effectiveKind === "payment_slip_client" && primaryPayment) qs.set("payment_id", primaryPayment.id);
    const res = await apiFetch(`/api/v1/commercial-receipts/sales/${encodeURIComponent(selected.id)}/pdf?${qs.toString()}`);
    if (!res.ok) {
      setStatusNote("Impossible de générer le PDF pour cette transaction.");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selected.invoice_number}_${effectiveKind}_${pageFormat}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
    setStatusNote(
      effectiveKind === "order_summary"
        ? "Récapitulatif de commande importée généré (non fiscal, 0 crédit IA)."
        : "PDF en marque blanche généré et archivé dans Documents & Données (0 crédit IA).",
    );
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
        <p className="mb-1 text-center text-[10px] font-semibold text-slate-500 dark:text-slate-300">{globalV3Text(locale, "Copie générée par AVENQO", "AVENQO-generated copy")}</p>
        <div
          data-testid={`receipt-preview-${variant}`}
          className="flex-1 rounded-sm border border-slate-300 bg-[#fbfbf9] p-4 font-mono text-[11px] leading-relaxed text-slate-900 shadow-lg"
        >
          {/* Dynamic White-Label Merchant Header (ZERO platform branding) */}
          <div className="mb-3 flex flex-col items-center text-center">
            {idn.logo_data_url ? (
              <img src={idn.logo_data_url} alt={merchantName} className="mb-2 h-9 w-auto object-contain" />
            ) : (
              <div className="mb-1 text-lg font-extrabold tracking-tight">{merchantName.slice(0, 1)}</div>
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
                    <span className="truncate">
                      {item.name || item.description} × {item.quantity ?? 1}
                    </span>
                    <span>{fmtMoney(item.total_minor ?? 0, sale.currency)}</span>
                  </div>
                ))}
              </div>
              <div className="space-y-0.5 pt-1">
                <div className="flex justify-between">
                  <span>Sous-total</span>
                  <span>{fmtMoney(sale.subtotal_minor, sale.currency)}</span>
                </div>
                {sale.discount_minor > 0 && (
                  <div className="flex justify-between">
                    <span>Remise</span>
                    <span>-{fmtMoney(sale.discount_minor, sale.currency)}</span>
                  </div>
                )}
                {sale.shipping_minor > 0 && (
                  <div className="flex justify-between">
                    <span>Livraison</span>
                    <span>{fmtMoney(sale.shipping_minor, sale.currency)}</span>
                  </div>
                )}
                <div className="flex justify-between">
                  <span>Taxes</span>
                  <span>{fmtMoney(sale.tax_total_minor, sale.currency)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-400 pt-1 text-xs font-extrabold">
                  <span>TOTAL</span>
                  <span>{fmtMoney(sale.total_minor, sale.currency)}</span>
                </div>
                {sale.refunded_minor > 0 && (
                  <div className="flex justify-between text-rose-700">
                    <span>Remboursé</span>
                    <span>-{fmtMoney(sale.refunded_minor, sale.currency)}</span>
                  </div>
                )}
              </div>
              {sale.payments.length > 0 && (
                <div className="border-t border-dashed border-slate-300 pt-1.5">
                  {sale.payments.map((pay) => (
                    <div key={pay.id} className="flex justify-between">
                      <span className="capitalize">
                        {pay.method}
                        {pay.card_last4 ? ` ••••${pay.card_last4}` : ""}
                      </span>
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

          <div className="mt-4 flex h-6 items-stretch justify-center gap-[1.5px] opacity-85" aria-hidden="true">
            {Array.from({ length: 30 }).map((_, i) => (
              <span
                key={i}
                className={`bg-slate-900 ${i % 3 === 0 ? "w-[2px]" : i % 5 === 0 ? "w-[3px]" : "w-[1px]"}`}
              />
            ))}
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => void downloadPdf(variant)}
            className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 bg-cyan-500/15 px-2.5 py-1.5 text-[11px] font-bold text-cyan-800 hover:bg-cyan-500/25 dark:text-cyan-100"
          >
            <Download size={12} /> PDF
          </button>
          <button
            type="button"
            onClick={() => void printIsolatedReceipt(variant)}
            data-testid={`print-isolated-${variant}`}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-200"
          >
            <Printer size={12} /> Imprimer
          </button>
          <button
            type="button"
            onClick={() => void printIsolatedReceipt("both")}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-200"
          >
            <Printer size={12} /> Deux copies
          </button>
          {variant === "invoice_client" && (
            <button
              type="button"
              disabled={!sale.customer_email}
              onClick={() =>
                setStatusNote(
                  sale.customer_email
                    ? `Envoi préparé vers ${sale.customer_email}.`
                    : "Aucun courriel client associé.",
                )
              }
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 disabled:opacity-40 dark:border-white/15 dark:bg-white/5 dark:text-slate-200"
            >
              <Send size={12} /> Envoyer
            </button>
          )}
        </div>
      </div>
    );
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const currentPage = Math.floor(offset / pageSize) + 1;

  return (
    <div className={compact ? "space-y-4" : "mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6"}>
      {/* Header matching Maquette B */}
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-extrabold">
            <ReceiptText className="text-cyan-400" size={24} />
            Ventes &amp; Reçus
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Registre canonique en marque blanche — {total.toLocaleString(operationalLocale(locale))} transaction(s) (0 crédit IA consommé).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1 text-xs font-bold dark:border-white/15 dark:bg-[#081730]">
            <button
              type="button"
              data-testid="receipts-mode-historical"
              onClick={() => {
                setOffset(0);
                setMode("historical");
              }}
              className={`rounded-lg px-3 py-1.5 ${mode === "historical" ? "bg-cyan-500 text-white" : "text-slate-600 dark:text-slate-300"}`}
            >
              Historique
            </button>
            <button
              type="button"
              data-testid="receipts-mode-realtime"
              onClick={() => {
                setOffset(0);
                setMode("realtime");
              }}
              className={`rounded-lg px-3 py-1.5 ${mode === "realtime" ? "bg-cyan-500 text-white" : "text-slate-600 dark:text-slate-300"}`}
            >
              Temps réel
            </button>
          </div>
          <select
            aria-label="Source"
            value={sourceFilter}
            onChange={(e) => {
              setOffset(0);
              setSourceFilter(e.target.value);
            }}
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
          <select
            aria-label="Langue du PDF"
            value={documentLanguage}
            onChange={(e) => setDocumentLanguage(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-[#081730] dark:text-white"
          >
            <option value="fr">PDF : FR</option>
            <option value="en">PDF : EN</option>
            <option value="ro">PDF : RO</option>
            <option value="es">PDF : ES</option>
            <option value="de">PDF : DE</option>
            <option value="it">PDF : IT</option>
            <option value="pt">PDF : PT</option>
            <option value="ar">PDF : AR</option>
            <option value="ja">PDF : JA</option>
            <option value="zh">PDF : ZH</option>
          </select>
        </div>
      </header>

      {/* Maquette 3 & 4: Real-time POS/E-com KPI strip (strictly separated by currency) + Export */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="transactions-realtime-kpis">
        {(() => {
          const activeCur = sales[0]?.currency || "CAD";
          const curSales = sales.filter((s) => s.currency === activeCur);
          const grossMinor = curSales.reduce((acc, s) => acc + (s.subtotal_minor || 0), 0);
          const refMinor = curSales.reduce((acc, s) => acc + (s.refunded_minor || 0), 0);
          const netMinor = curSales.reduce((acc, s) => acc + Math.max(0, (s.total_minor || 0) - (s.refunded_minor || 0)), 0);
          return (
            <>
              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 dark:border-cyan-400/20 dark:bg-[#07152a]">
                <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Ventes brutes ({activeCur})</div>
                <div className="mt-1 text-xl font-extrabold tabular-nums">{fmtMoney(grossMinor, activeCur)}</div>
              </div>
              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 dark:border-rose-400/20 dark:bg-[#07152a]">
                <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Remboursements ({activeCur})</div>
                <div className="mt-1 text-xl font-extrabold tabular-nums text-rose-500 dark:text-rose-300">-{fmtMoney(refMinor, activeCur)}</div>
              </div>
              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 dark:border-emerald-400/20 dark:bg-[#07152a]">
                <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Ventes nettes ({activeCur})</div>
                <div className="mt-1 text-xl font-extrabold tabular-nums text-emerald-600 dark:text-emerald-300">{fmtMoney(netMinor, activeCur)}</div>
              </div>
              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 dark:border-violet-400/20 dark:bg-[#07152a]">
                <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Transactions</div>
                <div className="mt-1 flex items-center justify-between">
                  <span className="text-xl font-extrabold tabular-nums">{total}</span>
                  <a
                    href="/dashboard?mode=global"
                    className="rounded-lg bg-cyan-500/15 px-2 py-1 text-[10px] font-bold text-cyan-700 hover:bg-cyan-500/25 dark:text-cyan-200"
                  >
                    Globe 3D →
                  </a>
                </div>
              </div>
            </>
          );
        })()}
      </div>

      {/* Type filter pills + search */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 text-xs font-bold dark:border-white/10 dark:bg-[#081730]">
          {(
            [
              ["all", "Toutes"],
              ["sale", "Ventes"],
              ["refund", "Retours"],
              ["exchange", "Échanges"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => {
                setOffset(0);
                setTxType(key);
              }}
              className={`rounded-lg px-3 py-1.5 transition ${
                txType === key
                  ? "bg-[#0076FF] text-white"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/5"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="relative min-w-[240px] flex-1">
          <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Rechercher par n° facture, commande ou client…"
            className="w-full rounded-xl border border-slate-300 bg-white py-2 pe-3 ps-9 text-xs dark:border-white/15 dark:bg-[#081730] dark:text-white"
          />
        </div>
      </div>

      {loadError && (
        <div role="alert" className="rounded-xl border border-amber-400/30 bg-amber-500/10 p-3 text-sm">
          {globalV3Text(locale, "Impossible de charger les transactions.", "Unable to load transactions.")}
        </div>
      )}
      {statusNote && (
        <div className="rounded-xl border border-emerald-400/30 bg-emerald-500/10 px-4 py-2 text-xs font-semibold text-emerald-700 dark:text-emerald-200">
          {statusNote}
        </div>
      )}

      {/* Split Master-Detail Layout matching Maquette B */}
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
        <div className="grid gap-5 lg:grid-cols-[minmax(320px,38%)_1fr]">
          {/* Left Master List */}
          <aside className="flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-white/10 dark:bg-[#07152a]">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 text-xs font-bold dark:border-white/10">
              <span>Transactions ({total.toLocaleString(operationalLocale(locale))})</span>
              <div className="flex items-center gap-2">
                {checkedIds.length > 0 && (
                  <button
                    type="button"
                    data-testid="export-selected-receipts-btn"
                    onClick={exportSelectedCsv}
                    className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-2.5 py-1 text-[10px] font-bold text-[#04101f] hover:bg-cyan-400"
                  >
                    <Download size={11} /> Exporter la sélection ({checkedIds.length})
                  </button>
                )}
                <span className="font-mono text-[11px] text-slate-500">
                  Page {currentPage} / {totalPages}
                </span>
              </div>
            </div>
            <div className="max-h-[640px] divide-y divide-slate-100 overflow-y-auto dark:divide-white/5">
              {sales.map((s) => {
                const active = s.id === selected?.id;
                const isChecked = checkedIds.includes(s.id);
                return (
                  <div
                    key={s.id}
                    className={`flex w-full items-center gap-2 px-3 py-3 text-left text-xs transition ${
                      active
                        ? "bg-cyan-500/15 ring-1 ring-inset ring-cyan-400/40"
                        : "hover:bg-slate-50 dark:hover:bg-white/[0.03]"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={() => toggleChecked(s.id)}
                      aria-label={`Sélectionner ${s.invoice_number}`}
                      className="h-3.5 w-3.5 shrink-0 accent-cyan-500"
                    />
                    <button
                      type="button"
                      onClick={() => setSelectedId(s.id)}
                      className="flex min-w-0 flex-1 items-center justify-between gap-3 text-left"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-mono font-extrabold text-slate-900 dark:text-white">
                          {s.invoice_number}
                        </div>
                        <div className="truncate text-[11px] text-slate-500 dark:text-slate-400">
                          {s.customer_name || s.source_provider} · {s.occurred_at?.slice(0, 10) || "—"}
                        </div>
                      </div>
                      <div className="shrink-0 text-right">
                        <div className="font-mono font-bold tabular-nums text-slate-900 dark:text-white">
                          {fmtMoney(s.total_minor, s.currency)}
                        </div>
                        <span
                          className={`mt-0.5 inline-block rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            s.refunded_minor > 0
                              ? "bg-rose-500/15 text-rose-600 dark:text-rose-300"
                              : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          }`}
                        >
                          {localizeStatus(s.status, locale)}
                        </span>
                      </div>
                    </button>
                  </div>
                );
              })}
            </div>
            {totalPages > 1 && (
              <div className="flex items-center justify-between border-t border-slate-200 px-3 py-2 text-xs dark:border-white/10">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((v) => Math.max(0, v - pageSize))}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-semibold disabled:opacity-40 dark:border-white/15"
                >
                  <ChevronLeft size={13} /> Précédent
                </button>
                <button
                  type="button"
                  disabled={offset + pageSize >= total}
                  onClick={() => setOffset((v) => v + pageSize)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-semibold disabled:opacity-40 dark:border-white/15"
                >
                  Suivant <ChevronRight size={13} />
                </button>
              </div>
            )}
          </aside>

          {/* Right Inspector Panel */}
          {selected && (
            <section className="space-y-4 rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#07152a]">
              {/* Top KPI Strip: Montant total / Paiements reçus / Solde */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4 dark:border-white/10">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-lg font-extrabold">{selected.invoice_number}</span>
                    <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[10px] font-bold text-emerald-600 dark:text-emerald-300">
                      {localizeStatus(selected.status, locale)}
                    </span>
                    {selected.original_document_ref ? (
                      <span className="inline-flex items-center gap-1 rounded-full border border-cyan-400/30 px-2 py-0.5 text-[10px] text-cyan-700 dark:text-cyan-200">
                        <FileCheck2 size={11} /> {globalV3Text(locale, "Original référencé", "Original reference available")}
                      </span>
                    ) : (
                      <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-700 dark:text-amber-300">
                        Aucun reçu original joint
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                    {localizeSourceType(selected.source_provider, locale)} · {localizeSourceType(selected.channel, locale)} · {selected.occurred_at?.slice(0, 16).replace("T", " ")}
                    {selected.shipping_location ? ` · ${selected.shipping_location}` : ""}
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-3 text-right text-xs">
                  <div className="rounded-xl bg-slate-50 px-3 py-2 dark:bg-white/[0.04]">
                    <div className="text-[10px] text-slate-500">Montant total</div>
                    <div className="font-mono font-extrabold tabular-nums">
                      {fmtMoney(selected.total_minor, selected.currency)}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 px-3 py-2 dark:bg-white/[0.04]">
                    <div className="text-[10px] text-slate-500">Paiements reçus</div>
                    <div className="font-mono font-extrabold tabular-nums text-emerald-600 dark:text-emerald-400">
                      {settlement ? fmtMoney(settlement.received, selected.currency) : "—"}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 px-3 py-2 dark:bg-white/[0.04]">
                    <div className="text-[10px] text-slate-500">Solde</div>
                    <div className="font-mono font-extrabold tabular-nums">
                      {settlement ? fmtMoney(settlement.balance, selected.currency) : "—"}
                    </div>
                  </div>
                </div>
                {!settlement && <p className="text-xs text-amber-700 dark:text-amber-300" role="status">{reconciliationRequiredLabel(locale)}</p>}
              </div>

              {/* Sub-tabs matching Maquette B */}
              <div className="flex flex-wrap gap-1 border-b border-slate-200 pb-2 text-xs font-bold dark:border-white/10">
                {(
                  [
                    ["receipts", "Reçus"],
                    ["details", "Détails de la commande"],
                    ["payments", `Paiements (${selected.payments.length})`],
                    ["history", "Historique"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setInspectorTab(key)}
                    className={`rounded-lg px-3 py-1.5 transition ${
                      inspectorTab === key
                        ? "bg-cyan-500/20 text-cyan-700 dark:text-cyan-200"
                        : "text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-white/5"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {inspectorTab === "receipts" && (
                selected.document_kind_default === "order_summary" ? (
                  <div className="space-y-4">
                    <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs text-amber-800 dark:text-amber-200">
                      <strong>Récapitulatif de commande importée</strong> — Aucune facture fiscale ni preuve de paiement originale n&apos;est attachée à cette ligne importée. Avenqo ne fabrique jamais de fausse facture.
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={pageFormat}
                        onChange={(e) => setPageFormat(e.target.value as "thermal_58mm" | "thermal_80mm" | "a4" | "letter")}
                        className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold dark:border-white/15 dark:bg-[#081730] dark:text-white"
                      >
                        <option value="a4">A4</option>
                        <option value="letter">Lettre US</option>
                        <option value="thermal_80mm">Thermique 80 mm</option>
                        <option value="thermal_58mm">Thermique 58 mm</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => void downloadPdf("order_summary")}
                        className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white"
                      >
                        <Download size={14} /> Télécharger le récapitulatif PDF (0 crédit IA)
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="grid gap-4 xl:grid-cols-3 md:grid-cols-2">
                    {renderPaperReceipt(selected, "invoice_client")}
                    {renderPaperReceipt(selected, "invoice_merchant")}
                    {renderPaperReceipt(selected, "payment_slip_client")}
                  </div>
                )
              )}

              {inspectorTab === "details" && (
                <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-white/10">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] uppercase text-slate-500 dark:bg-white/5">
                      <tr>
                        <th className="p-3">Article</th>
                        <th className="p-3 text-right">Qté</th>
                        <th className="p-3 text-right">Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-white/5">
                      {selected.items.length === 0 ? (
                        <tr>
                          <td colSpan={3} className="p-6 text-center text-slate-500">
                            Aucune ligne d&apos;article transmise par la source.
                          </td>
                        </tr>
                      ) : (
                        selected.items.map((item, idx) => (
                          <tr key={idx}>
                            <td className="p-3 font-semibold">{item.name || item.description}</td>
                            <td className="p-3 text-right tabular-nums">{item.quantity ?? 1}</td>
                            <td className="p-3 text-right font-mono tabular-nums">
                              {fmtMoney(item.total_minor ?? 0, selected.currency)}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              )}

              {inspectorTab === "payments" && (
                <div className="space-y-2 text-xs">
                  {selected.payments.length === 0 ? (
                    <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-slate-500 dark:border-white/15">
                      Aucun paiement associé à cette vente.
                    </p>
                  ) : (
                    selected.payments.map((p) => (
                      <div
                        key={p.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 p-3 dark:border-white/10"
                      >
                        <div>
                          <div className="font-bold capitalize">
                            {p.method}
                            {p.card_last4 ? ` •••• ${p.card_last4}` : ""}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {p.paid_at?.slice(0, 16).replace("T", " ") || "—"}
                            {p.auth_code ? ` · Autor.: ${p.auth_code}` : ""}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="font-mono font-extrabold">
                            {fmtMoney(p.amount_minor, p.currency)}
                          </div>
                          <span className="text-[10px] font-semibold uppercase text-emerald-600 dark:text-emerald-300">
                            {p.payment_status}
                          </span>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}

              {inspectorTab === "history" && (
                <ol className="space-y-2 text-xs">
                  <li className="rounded-xl bg-slate-50 p-3 dark:bg-white/[0.04]">
                    <strong>Émission :</strong> {selected.occurred_at?.slice(0, 16).replace("T", " ") || "—"} · Source{" "}
                    {selected.source_provider} ({selected.external_sale_id})
                  </li>
                  {selected.payments.map((p) => (
                    <li key={p.id} className="rounded-xl bg-slate-50 p-3 dark:bg-white/[0.04]">
                      <strong>Paiement {p.payment_status} :</strong> {fmtMoney(p.amount_minor, p.currency)} ({p.method})
                    </li>
                  ))}
                  {selected.refunded_minor > 0 && (
                    <li className="rounded-xl bg-rose-500/10 p-3 text-rose-700 dark:text-rose-200">
                      <strong>Remboursement enregistré :</strong> {fmtMoney(selected.refunded_minor, selected.currency)}
                    </li>
                  )}
                </ol>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}

