import type { LocaleCode } from "./types";

export type LiveLabelKey =
  | "SaleCreated"
  | "PaymentAuthorized"
  | "PaymentReceived"
  | "PaymentSettled"
  | "PaymentRefunded"
  | "DeliveryCompleted"
  | "ShipmentDispatched"
  | "AppointmentBooked"
  | "AppointmentCompleted"
  | "InventoryUpdated"
  | "EmployeeShiftCompleted"
  | "InvoiceCreated"
  | "ExpenseRecorded"
  | "SubscriptionRenewed"
  | "CustomBusinessEvent"
  | "EventCancelled"
  | "EventCorrected"
  | "EventReconciled"
  | "historical_import"
  | "waiting_events"
  | "connected"
  | "delayed"
  | "stale"
  | "error"
  | "disconnected"
  | "idle"
  | "configured"
  | "LIVE"
  | "DEMO"
  | "out-of-order"
  | "file_import"
  | "connector_sync"
  | "direct_entry"
  | "webhook_api"
  | "no_live_source"
  | "no_real_ops"
  | "settlement_lag"
  | "high_refund_ratio"
  | "volume_drop_vs_prior"
  | "source_needs_attention"
  | "configured_alert";

export type LiveLabelMap = Record<LiveLabelKey, string>;

const FR_LABELS: LiveLabelMap = {
  "SaleCreated": "Vente enregistrée",
  "PaymentAuthorized": "Paiement autorisé",
  "PaymentReceived": "Paiement reçu",
  "PaymentSettled": "Encaissement confirmé",
  "PaymentRefunded": "Remboursement",
  "DeliveryCompleted": "Livraison terminée",
  "ShipmentDispatched": "Expédition envoyée",
  "AppointmentBooked": "Rendez-vous réservé",
  "AppointmentCompleted": "Rendez-vous terminé",
  "InventoryUpdated": "Inventaire mis à jour",
  "EmployeeShiftCompleted": "Quart terminé",
  "InvoiceCreated": "Facture émise",
  "ExpenseRecorded": "Dépense enregistrée",
  "SubscriptionRenewed": "Abonnement renouvelé",
  "CustomBusinessEvent": "Opération personnalisée",
  "EventCancelled": "Opération annulée",
  "EventCorrected": "Opération corrigée",
  "EventReconciled": "Opération réconciliée",
  "historical_import": "Import historique",
  "waiting_events": "En attente d'événements",
  "connected": "Connecté",
  "delayed": "Retardé",
  "stale": "Obsolète",
  "error": "Erreur",
  "disconnected": "Déconnecté",
  "idle": "En attente",
  "configured": "Configuré",
  "LIVE": "EN DIRECT",
  "DEMO": "DÉMO",
  "out-of-order": "Hors séquence",
  "file_import": "Import de fichier",
  "connector_sync": "Connecteur logiciel",
  "direct_entry": "Saisie manuelle",
  "webhook_api": "API / Webhook",
  "no_live_source": "Connectez une source live pour alimenter le tableau de bord.",
  "no_real_ops": "Aucune opération réelle reçue. Configurez un flux ou saisissez une opération.",
  "settlement_lag": "L'encaissement confirmé est nettement inférieur aux ventes observées.",
  "high_refund_ratio": "Le ratio de remboursements est élevé sur la fenêtre sélectionnée.",
  "volume_drop_vs_prior": "Le volume observé a baissé par rapport à la période précédente.",
  "source_needs_attention": "Une ou plusieurs sources live nécessitent une attention.",
  "configured_alert": "Une alerte configurée a été déclenchée.",
};

const EN_LABELS: LiveLabelMap = {
  "SaleCreated": "Sale recorded",
  "PaymentAuthorized": "Payment authorized",
  "PaymentReceived": "Payment received",
  "PaymentSettled": "Settlement confirmed",
  "PaymentRefunded": "Refund",
  "DeliveryCompleted": "Delivery completed",
  "ShipmentDispatched": "Shipment dispatched",
  "AppointmentBooked": "Appointment booked",
  "AppointmentCompleted": "Appointment completed",
  "InventoryUpdated": "Inventory updated",
  "EmployeeShiftCompleted": "Shift completed",
  "InvoiceCreated": "Invoice issued",
  "ExpenseRecorded": "Expense recorded",
  "SubscriptionRenewed": "Subscription renewed",
  "CustomBusinessEvent": "Custom operation",
  "EventCancelled": "Operation cancelled",
  "EventCorrected": "Operation corrected",
  "EventReconciled": "Operation reconciled",
  "historical_import": "Historical import",
  "waiting_events": "Waiting for events",
  "connected": "Connected",
  "delayed": "Delayed",
  "stale": "Stale",
  "error": "Error",
  "disconnected": "Disconnected",
  "idle": "Idle",
  "configured": "Configured",
  "LIVE": "LIVE",
  "DEMO": "DEMO",
  "out-of-order": "Out of order",
  "file_import": "File import",
  "connector_sync": "Software connector",
  "direct_entry": "Manual entry",
  "webhook_api": "API / Webhook",
  "no_live_source": "Connect a live source to feed this dashboard.",
  "no_real_ops": "No real operations received. Configure a feed or record an operation.",
  "settlement_lag": "Confirmed settlement is well below observed sales.",
  "high_refund_ratio": "Refund ratio is high for the selected window.",
  "volume_drop_vs_prior": "Observed volume dropped versus the prior period.",
  "source_needs_attention": "One or more live sources need attention.",
  "configured_alert": "A configured alert was triggered.",
};

function overlay(base: LiveLabelMap, partial: Partial<LiveLabelMap>): LiveLabelMap {
  return { ...base, ...partial };
}

export const LIVE_LABELS: Record<LocaleCode, LiveLabelMap> = {
  "fr": FR_LABELS,
  "fr-FR": FR_LABELS,
  "en": EN_LABELS,
  "en-GB": EN_LABELS,
  "es": overlay(EN_LABELS, { SaleCreated: "Venta registrada", DeliveryCompleted: "Entrega completada", PaymentSettled: "Cobro confirmado", historical_import: "Importación histórica", LIVE: "EN VIVO", DEMO: "DEMO", webhook_api: "API / Webhook", direct_entry: "Entrada manual", connector_sync: "Conector de software", file_import: "Importación de archivo" }),
  "pt": overlay(EN_LABELS, { SaleCreated: "Venda registada", DeliveryCompleted: "Entrega concluída", PaymentSettled: "Liquidação confirmada", historical_import: "Importação histórica" }),
  "ro": overlay(EN_LABELS, { SaleCreated: "Vânzare înregistrată", DeliveryCompleted: "Livrare finalizată", PaymentSettled: "Încasare confirmată", historical_import: "Import istoric" }),
  "de": overlay(EN_LABELS, { SaleCreated: "Verkauf erfasst", DeliveryCompleted: "Lieferung abgeschlossen", PaymentSettled: "Zahlung bestätigt", historical_import: "Historischer Import", LIVE: "LIVE", DEMO: "DEMO" }),
  "it": overlay(EN_LABELS, { SaleCreated: "Vendita registrata", DeliveryCompleted: "Consegna completata", PaymentSettled: "Incasso confermato" }),
  "nl": overlay(EN_LABELS, { SaleCreated: "Verkoop geregistreerd", DeliveryCompleted: "Levering voltooid" }),
  "pl": overlay(EN_LABELS, { SaleCreated: "Sprzedaż zarejestrowana", DeliveryCompleted: "Dostawa zakończona" }),
  "cs": overlay(EN_LABELS, { SaleCreated: "Prodej zaznamenán" }),
  "sv": overlay(EN_LABELS, { SaleCreated: "Försäljning registrerad", LIVE: "LIVE" }),
  "el": overlay(EN_LABELS, { SaleCreated: "Πώληση καταχωρήθηκε" }),
  "ru": overlay(EN_LABELS, { SaleCreated: "Продажа зарегистрирована", DeliveryCompleted: "Доставка завершена", LIVE: "В ЭФИРЕ" }),
  "uk": overlay(EN_LABELS, { SaleCreated: "Продаж зареєстровано", LIVE: "НАЖИВО" }),
  "tr": overlay(EN_LABELS, { SaleCreated: "Satış kaydedildi", LIVE: "CANLI" }),
  "ar": overlay(EN_LABELS, { SaleCreated: "بيع مسجّل", DeliveryCompleted: "اكتملت التوصيلة", LIVE: "مباشر", DEMO: "تجريبي", historical_import: "استيراد تاريخي" }),
  "ar-EG": overlay(EN_LABELS, { SaleCreated: "بيع مسجّل", DeliveryCompleted: "اكتملت التوصيلة", LIVE: "مباشر" }),
  "he": overlay(EN_LABELS, { SaleCreated: "מכירה נרשמה", LIVE: "חי", DEMO: "הדגמה", historical_import: "ייבוא היסטורי" }),
  "fa": overlay(EN_LABELS, { SaleCreated: "فروش ثبت شد", LIVE: "زنده", DEMO: "نمایشی" }),
  "zh": overlay(EN_LABELS, { SaleCreated: "已记录销售", DeliveryCompleted: "配送完成", LIVE: "实时", DEMO: "演示", historical_import: "历史导入" }),
  "ja": overlay(EN_LABELS, { SaleCreated: "売上記録", DeliveryCompleted: "配送完了", LIVE: "ライブ", DEMO: "デモ" }),
  "ko": overlay(EN_LABELS, { SaleCreated: "판매 기록", DeliveryCompleted: "배송 완료", LIVE: "실시간" }),
  "hi": overlay(EN_LABELS, { SaleCreated: "बिक्री दर्ज", LIVE: "लाइव" }),
  "bn": EN_LABELS,
  "ur": overlay(EN_LABELS, { SaleCreated: "فروخت درج", LIVE: "لائیو" }),
  "ta": EN_LABELS,
  "pa": EN_LABELS,
  "ne": EN_LABELS,
  "vi": overlay(EN_LABELS, { SaleCreated: "Đã ghi bán hàng", LIVE: "TRỰC TIẾP" }),
  "th": overlay(EN_LABELS, { SaleCreated: "บันทึกการขายแล้ว", LIVE: "สด" }),
  "id": overlay(EN_LABELS, { SaleCreated: "Penjualan dicatat", LIVE: "LANGSUNG" }),
  "ms": EN_LABELS,
  "tl": EN_LABELS,
  "my": EN_LABELS,
  "km": EN_LABELS,
  "mn": EN_LABELS,
  "ka": EN_LABELS,
  "hy": EN_LABELS,
  "sw": EN_LABELS,
  "am": EN_LABELS,
  "af": EN_LABELS,
  "ha": EN_LABELS,
};

export function getLiveLabels(locale: LocaleCode | string): LiveLabelMap {
  if (locale in LIVE_LABELS) return LIVE_LABELS[locale as LocaleCode];
  if (String(locale).toLowerCase().startsWith("fr")) return FR_LABELS;
  return EN_LABELS;
}

export function liveEventLabel(eventType: string, locale: LocaleCode | string): string {
  const labels = getLiveLabels(locale);
  return (labels as Record<string, string>)[eventType] || eventType;
}

export function liveStatusLabel(status: string, locale: LocaleCode | string): string {
  const labels = getLiveLabels(locale);
  return (labels as Record<string, string>)[status] || status;
}

export function liveModeLabel(mode: string, locale: LocaleCode | string): string {
  const labels = getLiveLabels(locale);
  return (labels as Record<string, string>)[mode] || mode;
}

export function liveRecommendationLabel(code: string, locale: LocaleCode | string): string {
  const labels = getLiveLabels(locale);
  return (labels as Record<string, string>)[code] || code;
}

