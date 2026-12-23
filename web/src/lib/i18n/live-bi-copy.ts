import type { LocaleCode } from "./types";

export interface LiveBiCopy {
  classicModeBtn: string;
  liveModeBtn: string;
  liveHeaderTitle: string;
  liveHeaderSubtitle: string;
  statusConnected: string;
  statusDelayed: string;
  statusDisconnected: string;
  statusError: string;
  statusIdle: string;
  sectorsLabel: string;
  multiSectorBtn: string;
  dataHubTitle: string;
  quickOpTitle: string;
  submitOpBtn: string;
  offlineQueueBadge: string;
  syncOfflineBtn: string;
  funnelTitle: string;
  eventsStreamTitle: string;
  alertsTitle: string;
  addAlertBtn: string;
  establishmentFilterAll: string;
  productFilterPlaceholder: string;
  noEventsYet: string;
  refreshBtn: string;
  refreshing: string;
  refreshedAt: string;
  lastSync: string;
  freshness: string;
  filtersTitle: string;
  compareHour: string;
  compareDay: string;
  compareWeek: string;
  compareMonth: string;
  windowToday: string;
  window7d: string;
  window30d: string;
  seriesTitle: string;
  dualAxisHint: string;
  hourlyTitle: string;
  distributionsTitle: string;
  byProduct: string;
  byEventType: string;
  bySite: string;
  byCategory: string;
  recommendationsTitle: string;
  setupAssistantTitle: string;
  setupAssistantSubtitle: string;
  setupStepConnectSoftware: string;
  setupStepPayment: string;
  setupStepApiWebhook: string;
  setupStepManual: string;
  setupStepConnector: string;
  emptyTitle: string;
  emptySubtitle: string;
  emptyConfigureCta: string;
  demoModeLabel: string;
  demoModeOn: string;
  demoModeOff: string;
  demoBanner: string;
  diagnosticsTitle: string;
  diagnosticsHint: string;
  sectorPrimary: string;
  sectorSecondary: string;
  deepLinksTitle: string;
  vsPrior: string;
  eventsCount: string;
  revenueLabel: string;
  openModule: string;
  categoryFilterAll: string;
  showHistoricalSources: string;
  neverLiveHistorical: string;
}

const FR_LIVE: LiveBiCopy = {
  classicModeBtn: "Classique",
  liveModeBtn: "Temps réel",
  liveHeaderTitle: "Données en temps réel",
  liveHeaderSubtitle: "Opérations live, fraîcheur et indicateurs sectoriels de votre entreprise.",
  statusConnected: "Connecté · Temps réel",
  statusDelayed: "Retardé (> 5 min)",
  statusDisconnected: "Déconnecté (reconnexion auto)",
  statusError: "En erreur",
  statusIdle: "En attente d'opérations réelles",
  sectorsLabel: "Secteurs",
  multiSectorBtn: "Secteurs actifs",
  dataHubTitle: "Sources live",
  quickOpTitle: "Saisie manuelle",
  submitOpBtn: "Enregistrer l'opération",
  offlineQueueBadge: "File hors ligne",
  syncOfflineBtn: "Synchroniser",
  funnelTitle: "Parcours financier (vente ≠ encaissement)",
  eventsStreamTitle: "Flux d'événements",
  alertsTitle: "Alertes",
  addAlertBtn: "+ Alerte",
  establishmentFilterAll: "Tous les sites",
  productFilterPlaceholder: "Produit / service…",
  noEventsYet: "Aucune opération réelle sur cette fenêtre.",
  refreshBtn: "Actualiser",
  refreshing: "Actualisation…",
  refreshedAt: "Actualisé à",
  lastSync: "Dernière sync",
  freshness: "Fraîcheur",
  filtersTitle: "Filtres",
  compareHour: "Heure",
  compareDay: "Jour",
  compareWeek: "Semaine",
  compareMonth: "Mois",
  windowToday: "Aujourd'hui",
  window7d: "7 jours",
  window30d: "30 jours",
  seriesTitle: "Évolution",
  dualAxisHint: "Revenus et opérations (double axe)",
  hourlyTitle: "Histogramme horaire",
  distributionsTitle: "Répartitions",
  byProduct: "Par produit / service",
  byEventType: "Par type d'événement",
  bySite: "Par site",
  byCategory: "Par catégorie",
  recommendationsTitle: "Alertes et recommandations",
  setupAssistantTitle: "Assistant de configuration",
  setupAssistantSubtitle: "Alimentez le tableau de bord avec des opérations réelles.",
  setupStepConnectSoftware: "Connecter un logiciel / boutique",
  setupStepPayment: "Système de paiement",
  setupStepApiWebhook: "API / webhook",
  setupStepManual: "Opération manuelle",
  setupStepConnector: "Connecteur compatible",
  emptyTitle: "Aucune opération live",
  emptySubtitle: "Configurez une source ou saisissez une opération. Un import historique n'est jamais présenté comme Live.",
  emptyConfigureCta: "Configurer les sources",
  demoModeLabel: "Mode démo",
  demoModeOn: "Démo activée",
  demoModeOff: "Démo désactivée",
  demoBanner: "Mode démo isolé : aucune écriture comptable, aucun impact sur les KPI réels.",
  diagnosticsTitle: "Diagnostics techniques",
  diagnosticsHint: "SSE, séquence et latence — section secondaire.",
  sectorPrimary: "Secteur principal",
  sectorSecondary: "Secteurs secondaires",
  deepLinksTitle: "Modules autorisés",
  vsPrior: "vs période préc.",
  eventsCount: "Événements",
  revenueLabel: "Revenus",
  openModule: "Ouvrir",
  categoryFilterAll: "Toutes catégories",
  showHistoricalSources: "Sources historiques (non Live)",
  neverLiveHistorical: "Import historique — jamais Live",
};

const EN_LIVE: LiveBiCopy = {
  classicModeBtn: "Classic",
  liveModeBtn: "Real-Time",
  liveHeaderTitle: "Real-Time Data",
  liveHeaderSubtitle: "Live operations, freshness, and your company's sector KPIs.",
  statusConnected: "Connected · Real-Time",
  statusDelayed: "Delayed (> 5m)",
  statusDisconnected: "Disconnected (auto-reconnect)",
  statusError: "Error",
  statusIdle: "Waiting for real operations",
  sectorsLabel: "Sectors",
  multiSectorBtn: "Active sectors",
  dataHubTitle: "Live sources",
  quickOpTitle: "Manual entry",
  submitOpBtn: "Record operation",
  offlineQueueBadge: "Offline queue",
  syncOfflineBtn: "Sync",
  funnelTitle: "Financial path (sale ≠ settled cash)",
  eventsStreamTitle: "Event feed",
  alertsTitle: "Alerts",
  addAlertBtn: "+ Alert",
  establishmentFilterAll: "All sites",
  productFilterPlaceholder: "Product / service…",
  noEventsYet: "No real operations in this window.",
  refreshBtn: "Refresh",
  refreshing: "Refreshing…",
  refreshedAt: "Refreshed at",
  lastSync: "Last sync",
  freshness: "Freshness",
  filtersTitle: "Filters",
  compareHour: "Hour",
  compareDay: "Day",
  compareWeek: "Week",
  compareMonth: "Month",
  windowToday: "Today",
  window7d: "7 days",
  window30d: "30 days",
  seriesTitle: "Trend",
  dualAxisHint: "Revenue and operations (dual axis)",
  hourlyTitle: "Hourly histogram",
  distributionsTitle: "Distributions",
  byProduct: "By product / service",
  byEventType: "By event type",
  bySite: "By site",
  byCategory: "By category",
  recommendationsTitle: "Alerts & recommendations",
  setupAssistantTitle: "Setup assistant",
  setupAssistantSubtitle: "Feed the dashboard with real operations.",
  setupStepConnectSoftware: "Connect software / shop",
  setupStepPayment: "Payment system",
  setupStepApiWebhook: "API / webhook",
  setupStepManual: "Manual operation",
  setupStepConnector: "Compatible connector",
  emptyTitle: "No live operations",
  emptySubtitle: "Configure a source or record an operation. A historical import is never shown as Live.",
  emptyConfigureCta: "Configure sources",
  demoModeLabel: "Demo mode",
  demoModeOn: "Demo on",
  demoModeOff: "Demo off",
  demoBanner: "Isolated demo mode: no accounting writes, no impact on real KPIs.",
  diagnosticsTitle: "Technical diagnostics",
  diagnosticsHint: "SSE, sequence and latency — secondary section.",
  sectorPrimary: "Primary sector",
  sectorSecondary: "Secondary sectors",
  deepLinksTitle: "Authorized modules",
  vsPrior: "vs prior",
  eventsCount: "Events",
  revenueLabel: "Revenue",
  openModule: "Open",
  categoryFilterAll: "All categories",
  showHistoricalSources: "Historical sources (not Live)",
  neverLiveHistorical: "Historical import — never Live",
};

function makeLiveCopy(base: LiveBiCopy, overrides: Partial<LiveBiCopy>): LiveBiCopy {
  return { ...base, ...overrides };
}

export const LIVE_BI_COPY: Record<LocaleCode, LiveBiCopy> = {
  fr: FR_LIVE,
  "fr-FR": FR_LIVE,
  en: EN_LIVE,
  "en-GB": EN_LIVE,
  es: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Clásico",
    liveModeBtn: "Tiempo real",
    liveHeaderTitle: "Datos en tiempo real",
    liveHeaderSubtitle: "Operaciones en vivo, frescura e indicadores sectoriales de su empresa.",
    quickOpTitle: "Entrada manual",
    submitOpBtn: "Registrar operación",
    emptyTitle: "Sin operaciones en vivo",
    setupAssistantTitle: "Asistente de configuración",
    demoModeLabel: "Modo demo",
    demoBanner: "Modo demo aislado: sin asientos contables ni impacto en KPI reales.",
    diagnosticsTitle: "Diagnósticos técnicos",
    refreshBtn: "Actualizar",
  }),
  pt: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Clássico",
    liveModeBtn: "Tempo real",
    liveHeaderTitle: "Dados em tempo real",
    setupAssistantTitle: "Assistente de configuração",
    demoModeLabel: "Modo demo",
    refreshBtn: "Atualizar",
  }),
  ro: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Clasic",
    liveModeBtn: "Timp real",
    liveHeaderTitle: "Date în timp real",
    setupAssistantTitle: "Asistent de configurare",
    demoModeLabel: "Mod demo",
  }),
  de: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Klassisch",
    liveModeBtn: "Echtzeit",
    liveHeaderTitle: "Echtzeitdaten",
    liveHeaderSubtitle: "Live-Operationen, Aktualität und Branchen-KPIs Ihres Unternehmens.",
    setupAssistantTitle: "Einrichtungsassistent",
    demoModeLabel: "Demo-Modus",
    demoBanner: "Isolierter Demo-Modus: keine Buchungen, kein Einfluss auf echte KPIs.",
    diagnosticsTitle: "Technische Diagnose",
    refreshBtn: "Aktualisieren",
    emptyTitle: "Keine Live-Operationen",
  }),
  it: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Classico",
    liveModeBtn: "Tempo reale",
    liveHeaderTitle: "Dati in tempo reale",
    setupAssistantTitle: "Assistente di configurazione",
    demoModeLabel: "Modalità demo",
  }),
  nl: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Klassiek",
    liveModeBtn: "Realtime",
    liveHeaderTitle: "Realtime gegevens",
    setupAssistantTitle: "Installatie-assistent",
    demoModeLabel: "Demomodus",
  }),
  pl: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Klasyczny",
    liveModeBtn: "Czas rzeczywisty",
    liveHeaderTitle: "Dane w czasie rzeczywistym",
    setupAssistantTitle: "Asystent konfiguracji",
    demoModeLabel: "Tryb demo",
  }),
  cs: makeLiveCopy(EN_LIVE, { liveModeBtn: "Živě", liveHeaderTitle: "Data v reálném čase", demoModeLabel: "Demo režim" }),
  sv: makeLiveCopy(EN_LIVE, { liveModeBtn: "Realtid", liveHeaderTitle: "Realtidsdata", demoModeLabel: "Demoläge" }),
  el: makeLiveCopy(EN_LIVE, { liveModeBtn: "Ζωντανά", liveHeaderTitle: "Δεδομένα πραγματικού χρόνου" }),
  ru: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "Классический",
    liveModeBtn: "Реальное время",
    liveHeaderTitle: "Данные в реальном времени",
    setupAssistantTitle: "Мастер настройки",
    demoModeLabel: "Демо-режим",
    refreshBtn: "Обновить",
  }),
  uk: makeLiveCopy(EN_LIVE, { liveModeBtn: "Реальний час", liveHeaderTitle: "Дані в реальному часі", demoModeLabel: "Демо-режим" }),
  tr: makeLiveCopy(EN_LIVE, { liveModeBtn: "Gerçek zamanlı", liveHeaderTitle: "Gerçek zamanlı veriler", demoModeLabel: "Demo modu" }),
  ar: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "كلاسيكي",
    liveModeBtn: "الوقت الفعلي",
    liveHeaderTitle: "بيانات الوقت الفعلي",
    setupAssistantTitle: "مساعد الإعداد",
    demoModeLabel: "وضع تجريبي",
    demoBanner: "وضع تجريبي معزول: بلا قيود محاسبية وبلا تأثير على مؤشرات الأداء الحقيقية.",
    diagnosticsTitle: "تشخيصات تقنية",
    refreshBtn: "تحديث",
    emptyTitle: "لا عمليات مباشرة",
  }),
  "ar-EG": makeLiveCopy(EN_LIVE, {
    classicModeBtn: "كلاسيكي",
    liveModeBtn: "الوقت الفعلي",
    liveHeaderTitle: "بيانات الوقت الفعلي",
    demoModeLabel: "وضع تجريبي",
  }),
  he: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "קלאסי",
    liveModeBtn: "זמן אמת",
    liveHeaderTitle: "נתונים בזמן אמת",
    setupAssistantTitle: "אשף הגדרה",
    demoModeLabel: "מצב הדגמה",
    refreshBtn: "רענון",
  }),
  fa: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "کلاسیک",
    liveModeBtn: "زمان واقعی",
    liveHeaderTitle: "داده‌های زمان واقعی",
    demoModeLabel: "حالت نمایشی",
  }),
  zh: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "经典视图",
    liveModeBtn: "实时",
    liveHeaderTitle: "实时数据",
    setupAssistantTitle: "配置助手",
    demoModeLabel: "演示模式",
    refreshBtn: "刷新",
    emptyTitle: "暂无实时业务",
  }),
  ja: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "クラシック",
    liveModeBtn: "リアルタイム",
    liveHeaderTitle: "リアルタイムデータ",
    setupAssistantTitle: "セットアップアシスタント",
    demoModeLabel: "デモモード",
    refreshBtn: "更新",
  }),
  ko: makeLiveCopy(EN_LIVE, {
    classicModeBtn: "클래식",
    liveModeBtn: "실시간",
    liveHeaderTitle: "실시간 데이터",
    demoModeLabel: "데모 모드",
    refreshBtn: "새로고침",
  }),
  hi: makeLiveCopy(EN_LIVE, { liveModeBtn: "रीयल-टाइम", liveHeaderTitle: "रीयल-टाइम डेटा", demoModeLabel: "डेमो मोड" }),
  bn: makeLiveCopy(EN_LIVE, { liveModeBtn: "রিয়েল-টাইম", liveHeaderTitle: "রিয়েল-টাইম ডেটা" }),
  ur: makeLiveCopy(EN_LIVE, { liveModeBtn: "ریئل ٹائم", liveHeaderTitle: "ریئل ٹائم ڈیٹا", demoModeLabel: "ڈیمو موڈ" }),
  ta: makeLiveCopy(EN_LIVE, { liveModeBtn: "நேரலை", liveHeaderTitle: "நேரலை தரவு" }),
  pa: makeLiveCopy(EN_LIVE, { liveModeBtn: "ਰੀਅਲ-ਟਾਈਮ", liveHeaderTitle: "ਰੀਅਲ-ਟਾਈਮ ਡਾਟਾ" }),
  ne: makeLiveCopy(EN_LIVE, { liveModeBtn: "रियल-टाइम", liveHeaderTitle: "रियल-टाइम डेटा" }),
  vi: makeLiveCopy(EN_LIVE, { classicModeBtn: "Cổ điển", liveModeBtn: "Thời gian thực", liveHeaderTitle: "Dữ liệu thời gian thực", demoModeLabel: "Chế độ demo" }),
  th: makeLiveCopy(EN_LIVE, { classicModeBtn: "คลาสสิก", liveModeBtn: "เรียลไทม์", liveHeaderTitle: "ข้อมูลเรียลไทม์", demoModeLabel: "โหมดสาธิต" }),
  id: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasik", liveModeBtn: "Waktu nyata", liveHeaderTitle: "Data waktu nyata", demoModeLabel: "Mode demo" }),
  ms: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasik", liveModeBtn: "Masa nyata", liveHeaderTitle: "Data masa nyata", demoModeLabel: "Mod demo" }),
  tl: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasiko", liveModeBtn: "Real-time", liveHeaderTitle: "Real-time na datos" }),
  my: makeLiveCopy(EN_LIVE, { liveModeBtn: "အချိန်နှင့်တပြေးညီ", liveHeaderTitle: "အချိန်နှင့်တပြေးညီ ဒေတာ" }),
  km: makeLiveCopy(EN_LIVE, { liveModeBtn: "ពេលវេលាជាក់ស្តែង", liveHeaderTitle: "ទិន្នន័យពេលវេលាជាក់ស្តែង" }),
  mn: makeLiveCopy(EN_LIVE, { liveModeBtn: "Бодит цаг", liveHeaderTitle: "Бодит цагийн өгөгдөл" }),
  ka: makeLiveCopy(EN_LIVE, { liveModeBtn: "რეალურ დროში", liveHeaderTitle: "რეალური დროის მონაცემები" }),
  hy: makeLiveCopy(EN_LIVE, { liveModeBtn: "Իրական ժամանակ", liveHeaderTitle: "Իրական ժամանակի տվյալներ" }),
  sw: makeLiveCopy(EN_LIVE, { liveModeBtn: "Wakati halisi", liveHeaderTitle: "Data za wakati halisi" }),
  am: makeLiveCopy(EN_LIVE, { liveModeBtn: "የቀጥታ ጊዜ", liveHeaderTitle: "የቀጥታ ጊዜ ውሂብ" }),
  af: makeLiveCopy(EN_LIVE, { liveModeBtn: "Intyds", liveHeaderTitle: "Intydse data", demoModeLabel: "Demomodus" }),
  ha: makeLiveCopy(EN_LIVE, { liveModeBtn: "Lokaci-na-gaske", liveHeaderTitle: "Bayanan lokaci-na-gaske" }),
};

export function getLiveBiCopy(locale: LocaleCode | string): LiveBiCopy {
  if (locale in LIVE_BI_COPY) {
    return LIVE_BI_COPY[locale as LocaleCode];
  }
  if (locale.toLowerCase().startsWith("fr")) {
    return FR_LIVE;
  }
  return EN_LIVE;
}
