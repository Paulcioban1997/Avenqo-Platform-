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
}

const FR_LIVE: LiveBiCopy = {
  classicModeBtn: "Classique",
  liveModeBtn: "Mode Live",
  liveHeaderTitle: "Moteur d'Intelligence Temps Réel",
  liveHeaderSubtitle: "Actualisation événementielle SSE (< 2 s), séparation stricte vente / facture / encaissement confirmé et multi-secteurs.",
  statusConnected: "Connecté · Temps réel",
  statusDelayed: "Retardé (> 5 min)",
  statusDisconnected: "Déconnecté (Reconnexion auto)",
  statusError: "En erreur (File d'incidents)",
  statusIdle: "En attente d'opérations réelles (non Live)",
  sectorsLabel: "Secteurs actifs",
  multiSectorBtn: "Configurer multi-secteurs",
  dataHubTitle: "AVENQO Live Data Hub (4 modes hybrides)",
  quickOpTitle: "Saisie opérationnelle directe (Employé / Terrain)",
  submitOpBtn: "Enregistrer l'opération Live",
  offlineQueueBadge: "En file hors ligne",
  syncOfflineBtn: "Synchroniser (idempotent)",
  funnelTitle: "Chaîne de vérité financière (Vente ≠ Encaisse)",
  eventsStreamTitle: "Flux d'opérations en direct",
  alertsTitle: "Alertes configurables",
  addAlertBtn: "+ Alerte",
  establishmentFilterAll: "Tous les établissements",
  productFilterPlaceholder: "Filtrer par produit / prestation…",
  noEventsYet: "Aucune opération réelle enregistrée sur cette fenêtre.",
};

const EN_LIVE: LiveBiCopy = {
  classicModeBtn: "Classic",
  liveModeBtn: "Live Mode",
  liveHeaderTitle: "Real-Time Business Intelligence Engine",
  liveHeaderSubtitle: "SSE event streaming (< 2s latency), strict Sale / Invoice / Confirmed Settlement separation & multi-industry KPIs.",
  statusConnected: "Connected · Real-Time",
  statusDelayed: "Delayed (> 5m)",
  statusDisconnected: "Disconnected (Auto-reconnecting)",
  statusError: "Error (Dead-letter queue)",
  statusIdle: "Waiting for real operations (not Live)",
  sectorsLabel: "Active Industries",
  multiSectorBtn: "Configure Multi-Sector",
  dataHubTitle: "AVENQO Live Data Hub (4 Hybrid Modes)",
  quickOpTitle: "Direct Operational Entry (Staff / Field)",
  submitOpBtn: "Record Live Operation",
  offlineQueueBadge: "Offline queued",
  syncOfflineBtn: "Sync Idempotently",
  funnelTitle: "Financial Truth Pipeline (Sale ≠ Settled Cash)",
  eventsStreamTitle: "Real-Time Event Stream",
  alertsTitle: "Configurable Alerts",
  addAlertBtn: "+ Alert",
  establishmentFilterAll: "All establishments",
  productFilterPlaceholder: "Filter by product / service…",
  noEventsYet: "No real operations recorded in this window.",
};

function makeLiveCopy(base: LiveBiCopy, overrides: Partial<LiveBiCopy>): LiveBiCopy {
  return { ...base, ...overrides };
}

export const LIVE_BI_COPY: Record<LocaleCode, LiveBiCopy> = {
  fr: FR_LIVE,
  "fr-FR": FR_LIVE,
  en: EN_LIVE,
  "en-GB": EN_LIVE,
  es: makeLiveCopy(EN_LIVE, { classicModeBtn: "Clásico", liveModeBtn: "Modo en vivo", liveHeaderTitle: "Motor de Inteligencia en Tiempo Real", quickOpTitle: "Registro operativo directo" }),
  pt: makeLiveCopy(EN_LIVE, { classicModeBtn: "Clássico", liveModeBtn: "Modo ao Vivo", liveHeaderTitle: "Motor de Inteligência em Tempo Real" }),
  ro: makeLiveCopy(EN_LIVE, { classicModeBtn: "Clasic", liveModeBtn: "Mod Live", liveHeaderTitle: "Motor de Inteligență în Timp Real" }),
  de: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klassisch", liveModeBtn: "Live-Modus", liveHeaderTitle: "Echtzeit-Business-Intelligence-Engine" }),
  it: makeLiveCopy(EN_LIVE, { classicModeBtn: "Classico", liveModeBtn: "Modalità Live", liveHeaderTitle: "Motore di Intelligence in Tempo Reale" }),
  nl: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klassiek", liveModeBtn: "Live-modus", liveHeaderTitle: "Real-Time Business Intelligence Engine" }),
  pl: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasyczny", liveModeBtn: "Tryb Live", liveHeaderTitle: "Silnik Analityki Czasu Rzeczywistego" }),
  cs: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasický", liveModeBtn: "Živý režim" }),
  sv: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klassisk", liveModeBtn: "Live-läge" }),
  el: makeLiveCopy(EN_LIVE, { classicModeBtn: "Κλασικό", liveModeBtn: "Ζωντανή λειτουργία" }),
  ru: makeLiveCopy(EN_LIVE, { classicModeBtn: "Классический", liveModeBtn: "Живой режим" }),
  uk: makeLiveCopy(EN_LIVE, { classicModeBtn: "Класичний", liveModeBtn: "Режим Live" }),
  tr: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasik", liveModeBtn: "Canlı Mod" }),
  ar: makeLiveCopy(EN_LIVE, { classicModeBtn: "كلاسيكي", liveModeBtn: "الوضع المباشر" }),
  "ar-EG": makeLiveCopy(EN_LIVE, { classicModeBtn: "كلاسيكي", liveModeBtn: "الوضع المباشر" }),
  he: makeLiveCopy(EN_LIVE, { classicModeBtn: "קלאסי", liveModeBtn: "מצב חי" }),
  fa: makeLiveCopy(EN_LIVE, { classicModeBtn: "کلاسیک", liveModeBtn: "حالت زنده" }),
  zh: makeLiveCopy(EN_LIVE, { classicModeBtn: "经典视图", liveModeBtn: "实时模式" }),
  ja: makeLiveCopy(EN_LIVE, { classicModeBtn: "クラシック", liveModeBtn: "リアルタイムモード" }),
  ko: makeLiveCopy(EN_LIVE, { classicModeBtn: "클래식", liveModeBtn: "실시간 모드" }),
  hi: makeLiveCopy(EN_LIVE, { classicModeBtn: "क्लासिक", liveModeBtn: "लाइव मोड" }),
  bn: makeLiveCopy(EN_LIVE, { classicModeBtn: "ক্লাসিক", liveModeBtn: "লাইভ মোড" }),
  ur: makeLiveCopy(EN_LIVE, { classicModeBtn: "کلاسک", liveModeBtn: "لائیو موڈ" }),
  ta: makeLiveCopy(EN_LIVE, { liveModeBtn: "நேரலை பயன்முறை" }),
  pa: makeLiveCopy(EN_LIVE, { liveModeBtn: "ਲਾਈਵ ਮੋਡ" }),
  ne: makeLiveCopy(EN_LIVE, { liveModeBtn: "लाइभ मोड" }),
  vi: makeLiveCopy(EN_LIVE, { classicModeBtn: "Cổ điển", liveModeBtn: "Chế độ trực tiếp" }),
  th: makeLiveCopy(EN_LIVE, { classicModeBtn: "คลาสสิก", liveModeBtn: "โหมดเรียลไทม์" }),
  id: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasik", liveModeBtn: "Mode Langsung" }),
  ms: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasik", liveModeBtn: "Mod Langsung" }),
  tl: makeLiveCopy(EN_LIVE, { classicModeBtn: "Klasiko", liveModeBtn: "Live Mode" }),
  my: makeLiveCopy(EN_LIVE, { liveModeBtn: "တိုက်ရိုက်မုဒ်" }),
  km: makeLiveCopy(EN_LIVE, { liveModeBtn: "របៀបផ្ទាល់" }),
  mn: makeLiveCopy(EN_LIVE, { liveModeBtn: "Шууд горим" }),
  ka: makeLiveCopy(EN_LIVE, { liveModeBtn: "პირდაპირი რეჟიმი" }),
  hy: makeLiveCopy(EN_LIVE, { liveModeBtn: "Ուղիղ ռեժիմ" }),
  sw: makeLiveCopy(EN_LIVE, { liveModeBtn: "Hali ya Moja kwa Moja" }),
  am: makeLiveCopy(EN_LIVE, { liveModeBtn: "ቀጥታ ሁነታ" }),
  af: makeLiveCopy(EN_LIVE, { liveModeBtn: "Regstreekse Modus" }),
  ha: makeLiveCopy(EN_LIVE, { liveModeBtn: "Yanayin Kai Tsaye" }),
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
