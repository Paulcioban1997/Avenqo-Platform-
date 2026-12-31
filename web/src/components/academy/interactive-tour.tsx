"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, CheckCircle2, GraduationCap, X } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";

type TourStep = { target: string; title_fr: string; title_en: string; body_fr: string; body_en?: string };

export function InteractiveAcademyTour({
  roleKey = "owner",
  onClose,
}: {
  roleKey?: string;
  onClose?: () => void;
}) {
  const { locale } = useLocale();
  const isEn = locale.startsWith("en");
  const [title, setTitle] = useState("");
  const [steps, setSteps] = useState<TourStep[]>([]);
  const [idx, setIdx] = useState(0);
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    void fetch(`/api/v1/academy/tours/${encodeURIComponent(roleKey)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.steps) {
          setTitle(isEn ? d.title_en : d.title_fr);
          setSteps(d.steps);
        }
      })
      .catch(() => {});
  }, [roleKey, isEn]);

  const persist = async (stepIndex: number, completed: boolean) => {
    try {
      await apiFetch("/api/v1/academy/progress", {
        method: "PUT",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ guide_slug: `tour:${roleKey}`, tour_step: stepIndex, completed }),
      });
    } catch {
      // Never block workspace usage if progress save fails.
    }
  };

  if (!visible || steps.length === 0) return null;
  const current = steps[idx];
  const pct = Math.round(((idx + 1) / steps.length) * 100);

  return (
    <aside
      data-testid="interactive-academy-tour"
      className="fixed bottom-4 left-4 z-40 w-[calc(100vw-2rem)] max-w-sm rounded-2xl border border-cyan-400/35 bg-[#081329]/95 p-4 text-slate-100 shadow-2xl backdrop-blur-xl space-y-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-bold text-cyan-300">
          <GraduationCap className="w-4 h-4" />
          {title || (isEn ? "Guided Tour" : "Visite guidée")}
        </div>
        <button
          type="button"
          onClick={() => {
            void persist(idx, false);
            setVisible(false);
            onClose?.();
          }}
          aria-label={isEn ? "Skip tour" : "Passer la formation"}
          className="text-slate-400 hover:text-white"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
      <div className="space-y-1">
        <div className="flex justify-between text-[10px] text-slate-400">
          <span>{isEn ? `Step ${idx + 1} of ${steps.length}` : `Étape ${idx + 1} sur ${steps.length}`}</span>
          <span>{pct} %</span>
        </div>
        <div className="h-1.5 rounded-full bg-white/10 overflow-hidden">
          <div className="h-full bg-gradient-to-r from-cyan-400 to-indigo-500 transition-all" style={{ width: `${pct}%` }} />
        </div>
      </div>
      <div>
        <div className="text-sm font-bold text-white">{isEn ? current.title_en : current.title_fr}</div>
        <p className="text-xs text-slate-300 mt-1">{isEn ? current.body_en || current.body_fr : current.body_fr}</p>
        <Link href={current.target} className="inline-block mt-1.5 text-[11px] font-semibold text-cyan-300 underline">
          {isEn ? "Open this page →" : "Ouvrir cette page →"}
        </Link>
      </div>
      <div className="flex items-center justify-between gap-2 pt-1">
        <button
          type="button"
          disabled={idx === 0}
          onClick={() => {
            const next = Math.max(0, idx - 1);
            setIdx(next);
            void persist(next, false);
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-2.5 py-1.5 text-xs disabled:opacity-40"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> {isEn ? "Prev" : "Précédent"}
        </button>
        {idx < steps.length - 1 ? (
          <button
            type="button"
            onClick={() => {
              const next = idx + 1;
              setIdx(next);
              void persist(next, false);
            }}
            className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-bold text-slate-950"
          >
            {isEn ? "Next" : "Suivant"} <ArrowRight className="w-3.5 h-3.5" />
          </button>
        ) : (
          <button
            type="button"
            onClick={() => {
              void persist(idx, true);
              setVisible(false);
              onClose?.();
            }}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950"
          >
            <CheckCircle2 className="w-3.5 h-3.5" /> {isEn ? "Finish" : "Terminer"}
          </button>
        )}
      </div>
    </aside>
  );
}
