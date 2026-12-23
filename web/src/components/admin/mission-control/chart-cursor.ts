"use client";

import { useCallback, useState, type FocusEvent, type KeyboardEvent } from "react";

/**
 * Shared cursor for the Mission Control charts: the same index is driven by the pointer and
 * by the keyboard (arrows, Home, End, Escape), so every tooltip is reachable without a mouse.
 */
export function useChartCursor(count: number) {
  const [index, setIndex] = useState<number | null>(null);
  const clamp = useCallback((value: number) => Math.max(0, Math.min(count - 1, value)), [count]);

  const onKeyDown = useCallback((event: KeyboardEvent<HTMLElement>) => {
    if (count === 0) return;
    const current = index ?? count - 1;
    let next: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") next = clamp(index === null ? count - 1 : current + 1);
    else if (event.key === "ArrowLeft" || event.key === "ArrowDown") next = clamp(index === null ? count - 1 : current - 1);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = count - 1;
    else if (event.key === "Escape") {
      setIndex(null);
      return;
    }
    if (next === null) return;
    event.preventDefault();
    setIndex(next);
  }, [clamp, count, index]);

  const onFocus = useCallback((event: FocusEvent<HTMLElement>) => {
    if (event.target === event.currentTarget && count > 0) setIndex((value) => value ?? count - 1);
  }, [count]);

  const onBlur = useCallback((event: FocusEvent<HTMLElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIndex(null);
  }, []);

  return { index: index !== null && index < count ? index : null, setIndex, clamp, onKeyDown, onFocus, onBlur };
}
