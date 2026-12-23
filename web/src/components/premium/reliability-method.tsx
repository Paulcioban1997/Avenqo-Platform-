"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { CircleHelp } from "lucide-react";
import { reasonText, type QualityScoreEntry } from "@/components/connections/data-quality-explainer";
import { qualityCopyFor, type QualityCopy, type QualityCopyKey } from "@/lib/i18n/quality-copy";
import type { PremiumCopy } from "./premium-copy";
import type { QualityView } from "./use-dashboard-extras";

const percent = (value: number | null | undefined, intlLocale: string) =>
  typeof value === "number" && Number.isFinite(value) ? `${Math.round(value).toLocaleString(intlLocale)} %` : null;

function scoreName(key: string, copy: PremiumCopy, quality: QualityCopy): string {
  if (key === "quality") return copy.reliabilityScore;
  return quality[`score.${key}` as QualityCopyKey] ?? key;
}

function ScoreSection({
  entryKey,
  entry,
  copy,
  quality,
  locale,
  intlLocale,
}: {
  entryKey: string;
  entry: QualityScoreEntry | null;
  copy: PremiumCopy;
  quality: QualityCopy;
  locale: string;
  intlLocale: string;
}) {
  const value = entry?.applicable ? percent(entry.value === null || entry.value === undefined ? null : entry.value > 1 ? entry.value : entry.value * 100, intlLocale) : null;
  return (
    <li className="rounded-xl border border-(--pw-border-soft) bg-(--pw-chip) p-2.5" data-testid={`reliability-score-${entryKey}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[13px] font-bold text-(--pw-text)">{scoreName(entryKey, copy, quality)}</span>
        <span className="text-[13px] font-extrabold tabular-nums text-(--pw-text)">{value ?? <span className="text-xs font-semibold text-(--pw-muted)">{copy.qualityNotApplicable}</span>}</span>
      </div>
      <p className="mt-0.5 text-xs font-semibold text-(--pw-accent)">{entry?.affects_headline ? quality.counts : quality.informational}</p>
      <p className="mt-1 text-xs leading-relaxed text-(--pw-muted)">{quality[`desc.${entryKey}` as QualityCopyKey]}</p>
      {entry && entry.components.length > 0 && (
        <ul className="mt-1.5 grid grid-cols-1 gap-x-3 gap-y-0.5 text-xs sm:grid-cols-2">
          {entry.components.map((component) => (
            <li key={component.code} className="flex items-baseline justify-between gap-2 text-(--pw-muted)">
              <span className="min-w-0 truncate">{quality[`component.${component.code}` as QualityCopyKey] ?? component.code}</span>
              <span className="shrink-0 font-semibold tabular-nums text-(--pw-text)">{percent(component.value > 1 ? component.value : component.value * 100, intlLocale)}</span>
            </li>
          ))}
        </ul>
      )}
      {entry && entry.reasons.length > 0 && (
        <ul className="mt-1.5 list-disc space-y-0.5 ps-4 text-xs leading-relaxed text-(--pw-muted)">
          {entry.reasons.map((reason, index) => <li key={`${reason.code}-${index}`}>{reasonText(reason, quality, locale)}</li>)}
        </ul>
      )}
    </li>
  );
}

const PANEL_WIDTH_REM = 26;

interface PanelPlacement {
  root: HTMLElement;
  style: React.CSSProperties;
}

/** The panel is portalled into .pw-root (which carries the theme tokens) so no card or stacking context can paint over it. */
function placePanel(button: HTMLElement): PanelPlacement | null {
  const root = button.closest<HTMLElement>(".pw-root");
  if (!root) return null;
  const rect = button.getBoundingClientRect();
  const viewport = { width: window.innerWidth, height: window.innerHeight };
  const gutter = 8;
  const width = Math.min(PANEL_WIDTH_REM * 16, viewport.width - gutter * 2);
  const rtl = getComputedStyle(button).direction === "rtl";
  const preferredLeft = rtl ? rect.left : rect.right - width;
  const left = Math.max(gutter, Math.min(preferredLeft, viewport.width - width - gutter));
  const bottomNav = parseFloat(getComputedStyle(root).getPropertyValue("--app-bottom-nav-h")) || 0;
  const top = viewport.width < 640 ? Math.max(gutter, viewport.height * 0.12) : Math.min(rect.bottom + gutter, viewport.height - 300);
  return { root, style: { position: "fixed", left, top, width, maxHeight: Math.max(240, viewport.height - top - bottomNav - gutter) } };
}

/** Explains the reliability score from the sub-scores the data-quality service already returned (nothing is recomputed in the browser). */
export function ReliabilityMethod({ copy, view, locale, intlLocale }: { copy: PremiumCopy; view: QualityView; locale: string; intlLocale: string }) {
  const [placement, setPlacement] = useState<PanelPlacement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const panelId = useId();
  const quality = qualityCopyFor(locale);
  const open = placement !== null;
  const engine = view.method.engineVersion ? copy.reliabilityMethodEngine.replace("{version}", view.method.engineVersion) : null;

  useEffect(() => {
    if (!open) return undefined;
    const close = () => setPlacement(null);
    const onPointer = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!panelRef.current?.contains(target) && !buttonRef.current?.contains(target)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        close();
        buttonRef.current?.focus();
      }
    };
    const reposition = () => {
      if (buttonRef.current) setPlacement(placePanel(buttonRef.current));
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [open]);

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setPlacement((current) => (current || !buttonRef.current ? null : placePanel(buttonRef.current)))}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls={open ? panelId : undefined}
        aria-label={quality.details}
        title={quality.details}
        data-testid="reliability-method-toggle"
        className="pw-link flex size-7 items-center justify-center rounded-lg focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
      >
        <CircleHelp size={15} aria-hidden="true" />
      </button>
      {placement && createPortal(
        <div
          ref={panelRef}
          id={panelId}
          role="dialog"
          aria-label={quality.details}
          data-testid="reliability-method"
          style={placement.style}
          className="z-[70] overflow-y-auto rounded-2xl border border-(--pw-border) bg-(--pw-card-solid) p-3.5 text-start text-(--pw-text) shadow-2xl"
        >
          <h3 className="mb-2 text-sm font-bold text-(--pw-text)">{quality.details}</h3>
          <p className="text-xs leading-relaxed text-(--pw-muted)">{copy.reliabilityMethodIntro}</p>
          {view.method.recomputeRecommended && (
            <p role="note" className="mt-2 rounded-lg border border-(--pw-warning) px-2 py-1.5 text-xs leading-relaxed text-(--pw-text)">{quality.outdated}</p>
          )}
          <ul className="mt-2.5 space-y-2">
            {view.method.entries.map(({ key, entry }) => (
              <ScoreSection key={key} entryKey={key} entry={entry} copy={copy} quality={quality} locale={locale} intlLocale={intlLocale} />
            ))}
          </ul>
          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-(--pw-muted)">
            {engine && <span data-testid="reliability-engine">{engine}</span>}
            <Link href="/connections" className="pw-link font-semibold">{copy.qualityDetails}</Link>
          </div>
        </div>,
        placement.root,
      )}
    </>
  );
}
