"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Brain } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

type AIAnalysisMode = "classic" | "on_demand" | "proactive";

interface AIAnalysisProfile {
  mode: AIAnalysisMode;
  automatic_analysis: boolean;
  manual_analysis: boolean;
  can_edit: boolean;
}

const MODES: AIAnalysisMode[] = ["classic", "on_demand", "proactive"];

function copy(locale: string) {
  const fr = locale.startsWith("fr");
  return {
    title: fr ? "Analyse IA" : "AI analysis",
    subtitle: fr
      ? "Les nouvelles entreprises restent en mode classique. L’analyse automatique des connecteurs ne démarre que si vous choisissez le mode proactif."
      : "New companies stay in classic mode. Automatic connector analysis starts only if you choose proactive mode.",
    classic: fr ? "Classique" : "Classic",
    classicHelp: fr
      ? "Consultation des données. IA Central reste disponible lorsque vous posez une question. Aucune analyse automatique."
      : "View data. IA Central stays available when you ask a question. No automatic analysis.",
    onDemand: fr ? "À la demande" : "On demand",
    onDemandHelp: fr
      ? "Aucune analyse automatique. Vous lancez l’évaluation des jeux connecteurs quand vous le décidez."
      : "No automatic analysis. You start connector dataset evaluation when you decide.",
    proactive: fr ? "Proactif" : "Proactive",
    proactiveHelp: fr
      ? "Les jeux connecteurs dus sont évalués automatiquement après synchronisation."
      : "Due connector datasets are evaluated automatically after synchronization.",
    save: fr ? "Enregistrer le mode" : "Save mode",
    run: fr ? "Analyser maintenant" : "Analyze now",
    saved: fr ? "Mode enregistré." : "Mode saved.",
    ran: fr ? "Évaluation demandée." : "Evaluation requested.",
    error: fr ? "Impossible d’enregistrer ce mode." : "Could not save this mode.",
    adminOnly: fr ? "Seul un propriétaire ou un administrateur peut modifier ce mode." : "Only an owner or admin can change this mode.",
  };
}

export function CompanyAiAnalysisSettings() {
  const { locale } = useLocale();
  const text = copy(locale);
  const [profile, setProfile] = useState<AIAnalysisProfile | null>(null);
  const [mode, setMode] = useState<AIAnalysisMode>("classic");
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "ran" | "error">("idle");

  const apply = useCallback((next: AIAnalysisProfile) => {
    setProfile(next);
    setMode(next.mode);
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch("/api/v1/company/ai-analysis")
      .then((response) => (response.ok ? response.json() : null))
      .then((body: AIAnalysisProfile | null) => {
        if (active && body) apply(body);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [apply]);

  const save = async () => {
    setStatus("saving");
    try {
      const response = await apiFetch("/api/v1/company/ai-analysis", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      if (!response.ok) throw new Error(String(response.status));
      apply(await response.json());
      setStatus("saved");
    } catch {
      setStatus("error");
    }
  };

  const runNow = async () => {
    setStatus("saving");
    try {
      const response = await apiFetch("/api/v1/company/ai-analysis/evaluate", { method: "POST" });
      if (!response.ok) throw new Error(String(response.status));
      setStatus("ran");
    } catch {
      setStatus("error");
    }
  };

  if (!profile) return null;
  const labels: Record<AIAnalysisMode, { title: string; help: string }> = {
    classic: { title: text.classic, help: text.classicHelp },
    on_demand: { title: text.onDemand, help: text.onDemandHelp },
    proactive: { title: text.proactive, help: text.proactiveHelp },
  };

  return (
    <section
      aria-labelledby="company-ai-analysis-title"
      className="bg-white dark:bg-[#0B132B]/80 rounded-2xl p-6 border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-5"
    >
      <div className="flex items-center gap-2">
        <Brain className="w-4 h-4 text-[#0076FF]" />
        <h2 id="company-ai-analysis-title" className="text-base font-bold text-slate-900 dark:text-white">{text.title}</h2>
      </div>
      <p className="text-xs text-slate-500 dark:text-slate-400">{text.subtitle}</p>
      {!profile.can_edit && <p className="text-xs text-slate-500 dark:text-slate-400">{text.adminOnly}</p>}
      <fieldset className="space-y-3" disabled={!profile.can_edit}>
        <legend className="sr-only">{text.title}</legend>
        {MODES.map((item) => (
          <label key={item} className="flex items-start gap-3 rounded-xl border border-slate-200 dark:border-white/[0.08] p-3">
            <input
              type="radio"
              name="ai-analysis-mode"
              value={item}
              checked={mode === item}
              onChange={() => {
                setMode(item);
                setStatus("idle");
              }}
              className="mt-1"
            />
            <span>
              <span className="block text-sm font-semibold text-slate-900 dark:text-white">{labels[item].title}</span>
              <span className="block text-xs text-slate-500 dark:text-slate-400 mt-1">{labels[item].help}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {profile.can_edit && (
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => void save()}
            className="rounded-xl bg-[#0076FF] px-4 py-2 text-sm font-semibold text-white"
          >
            {text.save}
          </button>
          {profile.manual_analysis && (
            <button
              type="button"
              onClick={() => void runNow()}
              className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-800 dark:text-white"
            >
              {text.run}
            </button>
          )}
        </div>
      )}
      {status === "saved" && <p className="text-xs text-emerald-600">{text.saved}</p>}
      {status === "ran" && <p className="text-xs text-emerald-600">{text.ran}</p>}
      {status === "error" && <p className="text-xs text-red-600">{text.error}</p>}
    </section>
  );
}
