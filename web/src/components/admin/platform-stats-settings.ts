import type { StatisticsViewKey } from "./platform-types";

export interface StatisticsPreferences {
  view: StatisticsViewKey;
  months: 3 | 6 | 12;
}

export const STATISTICS_PREFERENCES_KEY = "avenqo.platform.statistics.preferences.v1";
export const DEFAULT_STATISTICS_PREFERENCES: StatisticsPreferences = { view: "commercial", months: 12 };

const VIEWS: StatisticsViewKey[] = ["commercial", "test", "consolidated"];
const WINDOWS = [3, 6, 12] as const;

export function parseStatisticsPreferences(raw: string | null): StatisticsPreferences {
  if (!raw) return DEFAULT_STATISTICS_PREFERENCES;
  try {
    const value = JSON.parse(raw) as Partial<StatisticsPreferences>;
    const view = VIEWS.find((candidate) => candidate === value.view) ?? DEFAULT_STATISTICS_PREFERENCES.view;
    const months = WINDOWS.find((candidate) => candidate === value.months) ?? DEFAULT_STATISTICS_PREFERENCES.months;
    return { view, months };
  } catch {
    return DEFAULT_STATISTICS_PREFERENCES;
  }
}

export function loadStatisticsPreferences(): StatisticsPreferences {
  if (typeof window === "undefined") return DEFAULT_STATISTICS_PREFERENCES;
  try {
    return parseStatisticsPreferences(window.localStorage.getItem(STATISTICS_PREFERENCES_KEY));
  } catch {
    return DEFAULT_STATISTICS_PREFERENCES;
  }
}

export function saveStatisticsPreferences(preferences: StatisticsPreferences): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STATISTICS_PREFERENCES_KEY, JSON.stringify(preferences));
    window.dispatchEvent(new Event("avenqo:statistics-preferences"));
  } catch {
    // Storage can be unavailable (private mode); the preference is cosmetic only.
  }
}
