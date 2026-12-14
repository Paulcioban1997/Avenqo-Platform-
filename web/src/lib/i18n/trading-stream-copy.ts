import type { LocaleCode } from "./types";
import { completeLocaleMap } from "./complete-locale-map";

export interface TradingStreamCopy {
  stateLive: string;
  stateDelayed: string;
  stateStale: string;
  stateUnavailable: string;
  stateDegraded: string;
  sourceLabel: string;
  lastUpdateLabel: string;
  regionRestricted: string;
  fallbackFrom: string;
  lastSnapshot: string;
  breakerOpen: string;
  noTimestamp: string;
  portfolioNoPositions: string;
  portfolioNoPositionsHint: string;
  fxRateLabel: string;
  fxRateUnavailable: string;
  integrityLabel: string;
  integrityValue: string;
  opportunitiesHint: string;
  opportunitiesEmpty: string;
  opportunitiesRanking: string;
}

export type TradingStreamState = "LIVE" | "DELAYED" | "STALE" | "UNAVAILABLE" | "DEGRADED";

/** Missing locales fall back through completeLocaleMap (language prefix, then French family, then English). */
export const TRADING_STREAM_COPY: Record<LocaleCode, TradingStreamCopy> = completeLocaleMap({
  fr: {
    stateLive: "En direct",
    stateDelayed: "Différé",
    stateStale: "Périmé",
    stateUnavailable: "Indisponible",
    stateDegraded: "Dégradé",
    sourceLabel: "Source",
    lastUpdateLabel: "Dernière mise à jour",
    regionRestricted: "Fournisseur non autorisé dans cette région",
    fallbackFrom: "Source de secours (principale indisponible)",
    lastSnapshot: "Dernière cotation reçue, non temps réel",
    breakerOpen: "Reconnexion suspendue",
    noTimestamp: "aucune donnée reçue",
    portfolioNoPositions: "Aucune position simulée enregistrée",
    portfolioNoPositionsHint: "Aucune valeur de portefeuille n'est affichée tant qu'aucune position réelle n'est enregistrée.",
    fxRateLabel: "Taux de conversion",
    fxRateUnavailable: "Taux indisponible",
    integrityLabel: "Règle d'intégrité",
    integrityValue: "Aucun faux ordre passé",
    opportunitiesHint: "Cliquez pour afficher",
    opportunitiesEmpty: "Aucune cotation reçue : classement indisponible",
    opportunitiesRanking: "Classées par variation 24 h des cotations reçues (aucune recommandation)",
  },
  en: {
    stateLive: "Live",
    stateDelayed: "Delayed",
    stateStale: "Stale",
    stateUnavailable: "Unavailable",
    stateDegraded: "Degraded",
    sourceLabel: "Source",
    lastUpdateLabel: "Last update",
    regionRestricted: "Provider not available in this region",
    fallbackFrom: "Fallback source (primary unavailable)",
    lastSnapshot: "Last received quote, not real time",
    breakerOpen: "Reconnection paused",
    noTimestamp: "no data received",
    portfolioNoPositions: "No simulated position recorded",
    portfolioNoPositionsHint: "No portfolio value is shown until a real position is recorded.",
    fxRateLabel: "Conversion rate",
    fxRateUnavailable: "Rate unavailable",
    integrityLabel: "Integrity rule",
    integrityValue: "No fake order placed",
    opportunitiesHint: "Click to display",
    opportunitiesEmpty: "No quote received: ranking unavailable",
    opportunitiesRanking: "Ranked by 24h change of received quotes (not a recommendation)",
  },
  es: {
    stateLive: "En vivo",
    stateDelayed: "Diferido",
    stateStale: "Obsoleto",
    stateUnavailable: "No disponible",
    stateDegraded: "Degradado",
    sourceLabel: "Fuente",
    lastUpdateLabel: "Última actualización",
    regionRestricted: "Proveedor no disponible en esta región",
    fallbackFrom: "Fuente de respaldo (principal no disponible)",
    lastSnapshot: "Última cotización recibida, no en tiempo real",
    breakerOpen: "Reconexión en pausa",
    noTimestamp: "sin datos recibidos",
    portfolioNoPositions: "Ninguna posición simulada registrada",
    portfolioNoPositionsHint: "No se muestra ningún valor de cartera hasta que se registre una posición real.",
    fxRateLabel: "Tasa de conversión",
    fxRateUnavailable: "Tasa no disponible",
    integrityLabel: "Regla de integridad",
    integrityValue: "Ninguna orden falsa enviada",
    opportunitiesHint: "Haga clic para mostrar",
    opportunitiesEmpty: "Ninguna cotización recibida: clasificación no disponible",
    opportunitiesRanking: "Ordenadas por variación de 24 h de las cotizaciones recibidas (no es una recomendación)",
  },
  ro: {
    stateLive: "În direct",
    stateDelayed: "Întârziat",
    stateStale: "Expirat",
    stateUnavailable: "Indisponibil",
    stateDegraded: "Degradat",
    sourceLabel: "Sursă",
    lastUpdateLabel: "Ultima actualizare",
    regionRestricted: "Furnizor indisponibil în această regiune",
    fallbackFrom: "Sursă de rezervă (principala indisponibilă)",
    lastSnapshot: "Ultima cotație primită, nu în timp real",
    breakerOpen: "Reconectare suspendată",
    noTimestamp: "nicio dată primită",
    portfolioNoPositions: "Nicio poziție simulată înregistrată",
    portfolioNoPositionsHint: "Nu se afișează nicio valoare de portofoliu până la înregistrarea unei poziții reale.",
    fxRateLabel: "Curs de conversie",
    fxRateUnavailable: "Curs indisponibil",
    integrityLabel: "Regulă de integritate",
    integrityValue: "Niciun ordin fals plasat",
    opportunitiesHint: "Faceți clic pentru afișare",
    opportunitiesEmpty: "Nicio cotație primită: clasament indisponibil",
    opportunitiesRanking: "Ordonate după variația pe 24 h a cotațiilor primite (nu este o recomandare)",
  },
  ar: {
    stateLive: "مباشر",
    stateDelayed: "متأخر",
    stateStale: "قديم",
    stateUnavailable: "غير متاح",
    stateDegraded: "أداء متدهور",
    sourceLabel: "المصدر",
    lastUpdateLabel: "آخر تحديث",
    regionRestricted: "المزود غير متاح في هذه المنطقة",
    fallbackFrom: "مصدر بديل (المصدر الأساسي غير متاح)",
    lastSnapshot: "آخر سعر مستلم، ليس في الوقت الفعلي",
    breakerOpen: "إعادة الاتصال متوقفة مؤقتًا",
    noTimestamp: "لم تُستلم أي بيانات",
    portfolioNoPositions: "لا توجد مراكز محاكاة مسجلة",
    portfolioNoPositionsHint: "لا تُعرض أي قيمة للمحفظة قبل تسجيل مركز حقيقي.",
    fxRateLabel: "سعر التحويل",
    fxRateUnavailable: "سعر التحويل غير متاح",
    integrityLabel: "قاعدة النزاهة",
    integrityValue: "لم يتم تنفيذ أي أمر وهمي",
    opportunitiesHint: "انقر للعرض",
    opportunitiesEmpty: "لم تُستلم أي أسعار: الترتيب غير متاح",
    opportunitiesRanking: "مرتبة حسب تغير 24 ساعة للأسعار المستلمة (ليست توصية)",
  },
});

const STATES: readonly TradingStreamState[] = ["LIVE", "DELAYED", "STALE", "UNAVAILABLE", "DEGRADED"];

export function normalizeStreamState(value: unknown): TradingStreamState {
  const upper = typeof value === "string" ? value.toUpperCase() : "";
  return (STATES as readonly string[]).includes(upper) ? (upper as TradingStreamState) : "UNAVAILABLE";
}

export function streamStateLabel(copy: TradingStreamCopy, state: unknown): string {
  switch (normalizeStreamState(state)) {
    case "LIVE":
      return copy.stateLive;
    case "DELAYED":
      return copy.stateDelayed;
    case "STALE":
      return copy.stateStale;
    case "DEGRADED":
      return copy.stateDegraded;
    default:
      return copy.stateUnavailable;
  }
}

/** Provider health from /trading/status. Older backends only send `connected`. */
export function providerStateFromHealth(health?: { state?: string; connected?: boolean }): TradingStreamState {
  if (!health) return "UNAVAILABLE";
  if (health.state) return normalizeStreamState(health.state);
  return health.connected ? "LIVE" : "UNAVAILABLE";
}
