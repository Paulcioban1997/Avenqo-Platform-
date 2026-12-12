"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Check, Palette } from "lucide-react";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { ALL_30_THEMES, DEFAULT_THEME, type ThemeDefinition } from "@/lib/themes/theme-catalog";
import { getThemeCatalogCopy } from "@/lib/themes/theme-catalog-copy";
import {
  hasPersonalTheme,
  previewPremiumTheme,
  restoreActiveTheme,
  setPersonalTheme,
  toPremiumColors,
} from "@/lib/themes/theme-runtime";
import type { Translate } from "./mission-panels";

type ModeFilter = "all" | "dark" | "light";
const COLUMNS = 3;

/**
 * Top bar theme picker. It drives the same personal theme preference as the settings page
 * (`/api/v1/theme-preferences`), so a choice made here persists across reloads and devices.
 */
export function MissionThemePicker({ locale, t, onOpenSettings }: {
  locale: string;
  t: Translate;
  onOpenSettings: () => void;
}) {
  const copy = useMemo(() => getThemeCatalogCopy(locale), [locale]);
  const [open, setOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string>(DEFAULT_THEME.id);
  const [filter, setFilter] = useState<ModeFilter>("all");
  const [status, setStatus] = useState<"idle" | "loading" | "saving" | "saved" | "error">("idle");
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const loaded = useRef(false);

  const themes = useMemo(
    () => ALL_30_THEMES.filter((theme) => filter === "all" || theme.mode === filter),
    [filter],
  );
  const selected = ALL_30_THEMES.find((theme) => theme.id === selectedId) ?? DEFAULT_THEME;

  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    restoreActiveTheme();
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open || loaded.current) return;
    loaded.current = true;
    let cancelled = false;
    setStatus("loading");
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/theme-preferences", { headers: getAuthHeaders() });
        if (cancelled) return;
        if (response.ok) {
          const data = (await response.json()) as { theme_id?: string };
          if (!cancelled && data.theme_id) setSelectedId(data.theme_id);
          setStatus("idle");
        } else {
          setStatus("error");
        }
      } catch {
        if (!cancelled) setStatus("error");
      }
    })();
    return () => {
      cancelled = true;
      loaded.current = false;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) close(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open, close]);

  useEffect(() => {
    if (!open) return;
    const index = Math.max(0, themes.findIndex((theme) => theme.id === selectedId));
    optionRefs.current[index]?.focus();
    // Focus the current theme once per opening; later filter changes keep the user's focus.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function choose(theme: ThemeDefinition) {
    const previous = selected;
    const hadPersonal = hasPersonalTheme();
    setSelectedId(theme.id);
    setPersonalTheme(toPremiumColors(theme));
    setStatus("saving");
    try {
      const response = await apiFetch("/api/v1/theme-preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ theme_id: theme.id }),
      });
      if (!response.ok) throw new Error("save_failed");
      setStatus("saved");
    } catch {
      setSelectedId(previous.id);
      setPersonalTheme(hadPersonal ? toPremiumColors(previous) : null);
      setStatus("error");
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
      return;
    }
    const current = optionRefs.current.findIndex((node) => node === document.activeElement);
    if (current < 0) return;
    const steps: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: COLUMNS, ArrowUp: -COLUMNS };
    let next = current;
    if (event.key in steps) next = Math.max(0, Math.min(themes.length - 1, current + steps[event.key]));
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = themes.length - 1;
    else return;
    event.preventDefault();
    optionRefs.current[next]?.focus();
  }

  const filters: Array<[ModeFilter, string]> = [["all", copy.all], ["dark", copy.dark], ["light", copy.light]];
  const live = status === "saving" ? copy.saving : status === "saved" ? copy.saved : status === "error" ? copy.saveFailed : status === "loading" ? copy.loading : "";

  return (
    <div className="mc-theme-picker" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="mc-iconbtn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`${t("Thèmes premium", "Premium themes")} · ${selected.name}`}
        data-testid="mission-theme-trigger"
        onClick={() => (open ? close(false) : setOpen(true))}
      >
        <Palette aria-hidden="true" />
      </button>
      {open && (
        <div
          className="mc-menu mc-theme-menu"
          role="dialog"
          aria-label={t("Choisir un thème premium", "Choose a premium theme")}
          data-testid="mission-theme-menu"
          onKeyDown={onKeyDown}
        >
          <div className="mc-theme-head">
            <p className="mc-alert-title">{t("Thèmes premium", "Premium themes")}</p>
            <div className="mc-scope" role="group" aria-label={t("Filtrer par mode", "Filter by mode")}>
              {filters.map(([value, label]) => (
                <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
              ))}
            </div>
          </div>
          <div className="mc-theme-grid" role="listbox" aria-label={copy.explorer}>
            {themes.map((theme, index) => {
              const active = theme.id === selectedId;
              return (
                <button
                  key={theme.id}
                  ref={(node) => { optionRefs.current[index] = node; }}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className="mc-theme-option"
                  data-active={active ? "true" : "false"}
                  data-testid={`mission-theme-${theme.id}`}
                  title={theme.description}
                  onMouseEnter={() => previewPremiumTheme(toPremiumColors(theme))}
                  onFocus={() => previewPremiumTheme(toPremiumColors(theme))}
                  onMouseLeave={restoreActiveTheme}
                  onClick={() => void choose(theme)}
                >
                  <span className="mc-theme-swatch" style={{ background: theme.preview_gradient }} aria-hidden="true">
                    {active && <Check size={14} />}
                  </span>
                  <span className="mc-theme-name">{theme.name}</span>
                  <span className="mc-theme-mode">{theme.mode === "dark" ? copy.dark : copy.light}</span>
                </button>
              );
            })}
          </div>
          <p className="mc-note" role="status" aria-live="polite" data-tone={status === "error" ? "bad" : undefined}>{live}</p>
          <button type="button" className="mc-ghost-btn" onClick={() => { close(false); onOpenSettings(); }}>
            {t("Tous les réglages de thème", "All theme settings")}
          </button>
        </div>
      )}
    </div>
  );
}
