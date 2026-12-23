"use client";

import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from "react";

/** Only UI preferences, scoped to company + user + view. Never business records. */
export function useWorkspacePreference<T extends string | number>(
  key: string | null, fallback: T, accepts: (value: unknown) => value is T,
): [T, Dispatch<SetStateAction<T>>] {
  const [entry, setEntry] = useState<{ key: string | null; value: T }>({ key: null, value: fallback });
  useEffect(() => {
    let value = fallback;
    try {
      const stored: unknown = key ? JSON.parse(localStorage.getItem(key) || "null") : null;
      if (accepts(stored)) value = stored;
    } catch { /* Storage may be disabled; filters still work in memory. */ }
    // Activity reconnects effects on resume. Retained state is authoritative
    // for the same scope, including when storage writes have failed.
    setEntry(previous => previous.key === key ? previous : { key, value });
  }, [key, fallback, accepts]);
  const setValue = useCallback<Dispatch<SetStateAction<T>>>((next) => {
    setEntry(previous => {
      const current = previous.key === key ? previous.value : fallback;
      const value = typeof next === "function" ? next(current) : next;
      try { if (key) localStorage.setItem(key, JSON.stringify(value)); } catch { /* In-memory fallback. */ }
      return { key, value };
    });
  }, [key, fallback]);
  return [entry.key === key ? entry.value : fallback, setValue];
}

export const isPreferenceString = (value: unknown): value is string => typeof value === "string" && value.length <= 500;
export const isLiveWindow = (value: unknown): value is number => typeof value === "number" && [1, 7, 30, 90].includes(value);
