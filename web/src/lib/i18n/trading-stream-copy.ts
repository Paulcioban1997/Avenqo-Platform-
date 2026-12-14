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
