"use client";

import React, { useEffect, useState } from "react";
import { Check, Loader2, Shield, Sparkles, X } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import type { MyBusinessWorkspacePayload } from "./my-business-sector-tab";

interface SectorOption {
  sector_code: string;
  label_fr: string;
  label_en: string;
  subtitle_fr: string;
  subtitle_en: string;
  tabs: Array<{ id: string; label_fr: string; label_en: string }>;
}

export function MyBusinessSectorConfigModal({
  open,
  currentSectorCode,
  onClose,
  onApplied,
}: {
  open: boolean;
  currentSectorCode: string;
  onClose: () => void;
  onApplied: (workspace: MyBusinessWorkspacePayload) => void;
}) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [sectors, setSectors] = useState<SectorOption[]>([]);
  const [selectedCode, setSelectedCode] = useState(currentSectorCode);
  const [customText, setCustomText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aiMessage, setAiMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setSelectedCode(currentSectorCode);
    setError(null);
    setAiMessage(null);
    void apiFetch("/api/v1/my-business/sectors")
      .then(async (res) => {
        if (!res.ok) return;
        const body = await res.json();
        if (Array.isArray(body?.sectors)) setSectors(body.sectors);
      })
      .catch(() => {});
  }, [open, currentSectorCode]);

  if (!open) return null;

  const applyCatalogSector = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/my-business/sector-profile", {
        method: "PUT",
        body: JSON.stringify({ sector_code: selectedCode }),
      });
      if (!res.ok) throw new Error(isFr ? "Impossible de mettre à jour le secteur." : "Could not update sector.");
      const updated = (await res.json()) as MyBusinessWorkspacePayload;
      onApplied(updated);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : (isFr ? "Erreur inattendue." : "Unexpected error."));
    } finally {
      setBusy(false);
    }
  };

  const generateCustom = async () => {
    if (customText.trim().length < 4) {
      setError(isFr ? "Décrivez votre activité (au moins 4 caractères)." : "Describe your business (at least 4 characters).");
      return;
    }
    setBusy(true);
    setError(null);
    setAiMessage(null);
    try {
      const res = await apiFetch("/api/v1/my-business/sector-profile/generate", {
        method: "POST",
        body: JSON.stringify({
          sector_description: customText.trim(),
          locale: isFr ? "fr" : "en",
          persist: true,
        }),
      });
      if (!res.ok) throw new Error(isFr ? "Génération IA temporairement indisponible." : "AI generation temporarily unavailable.");
      const result = await res.json();
      if (result?.workspace) {
        onApplied(result.workspace as MyBusinessWorkspacePayload);
      }
      setAiMessage(
        isFr
          ? `Configuration persistée (${result.ai_credits_consumed ?? 0} crédit IA utilisé · 0 crédit aux prochaines ouvertures).`
          : `Configuration persisted (${result.ai_credits_consumed ?? 0} AI credits used · 0 credits on future reloads).`,
      );
      setTimeout(() => onClose(), 800);
    } catch (err) {
      setError(err instanceof Error ? err.message : (isFr ? "Erreur lors de la génération." : "Generation error."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={isFr ? "Configurer mon secteur" : "Configure my sector"}
      data-testid="my-business-config-modal"
    >
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-cyan-400/25 bg-white p-6 shadow-2xl dark:bg-[#081730]">
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 pb-4 dark:border-white/[0.08]">
          <div>
            <h2 className="text-lg font-extrabold text-slate-900 dark:text-white">
              {isFr ? "Adapter « Mon activité » à mon secteur" : "Adapt \"My Business\" to my sector"}
            </h2>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {isFr
                ? "Vos données et sources existantes sont conservées. Aucune permission sensible n'est accordée automatiquement."
                : "Your existing data and sources are preserved. No sensitive permissions are ever granted automatically."}
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-white/[0.06]" aria-label={isFr ? "Fermer" : "Close"}>
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 space-y-5">
          {/* Canonical Catalog Switch (0 AI credits) */}
          <div className="space-y-2.5">
            <label className="block text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-cyan-200">
              {isFr ? "1. Choisir un secteur reconnu (0 crédit IA)" : "1. Choose a standard sector (0 AI credits)"}
            </label>
            <div className="grid max-h-56 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
              {sectors.map((s) => {
                const active = selectedCode === s.sector_code;
                return (
                  <button
                    key={s.sector_code}
                    type="button"
                    onClick={() => setSelectedCode(s.sector_code)}
                    className={`flex items-start justify-between gap-2 rounded-xl border p-3 text-left text-xs transition cursor-pointer ${
                      active
                        ? "border-cyan-500 bg-cyan-50 dark:border-cyan-400 dark:bg-cyan-500/15"
                        : "border-slate-200 hover:border-cyan-300 dark:border-white/[0.08] dark:hover:border-cyan-400/40"
                    }`}
                  >
                    <div>
                      <div className="font-bold text-slate-900 dark:text-white">
                        {isFr ? s.label_fr : s.label_en}
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                        {s.tabs.map((t) => (isFr ? t.label_fr : t.label_en)).slice(0, 4).join(" · ")}
                      </div>
                    </div>
                    {active && <Check className="h-4 w-4 shrink-0 text-cyan-500" />}
                  </button>
                );
              })}
            </div>
            <button
              type="button"
              onClick={applyCatalogSector}
              disabled={busy}
              className="inline-flex items-center gap-2 rounded-xl bg-[#0076FF] px-4 py-2 text-xs font-bold text-white transition hover:bg-blue-600 disabled:opacity-60 cursor-pointer"
            >
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
              {isFr ? "Appliquer ce secteur (0 crédit IA)" : "Apply this sector (0 AI credits)"}
            </button>
          </div>

          {/* Custom Free-Text Sector via AvenqoAIGateway */}
          <div className="space-y-2.5 border-t border-slate-200 pt-5 dark:border-white/[0.08]">
            <label htmlFor="custom-sector-input" className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-cyan-200">
              <Sparkles className="h-3.5 w-3.5 text-cyan-500" />
              {isFr ? "2. Ou décrire une activité sur mesure (IA validée serveur)" : "2. Or describe a custom activity (server-validated AI)"}
            </label>
            <textarea
              id="custom-sector-input"
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              rows={3}
              placeholder={
                isFr
                  ? "Ex. : Atelier de réparation de montres suisses de collection, élevage apicole biologique, studio de drone cinématographique..."
                  : "Ex: Vintage Swiss watch repair atelier, organic beekeeping farm, cinema drone studio..."
              }
              className="w-full rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-cyan-500 focus:outline-none dark:border-white/[0.12] dark:bg-[#0B1730] dark:text-white"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                <Shield className="h-3.5 w-3.5" />
                {isFr
                  ? "Validation anti-hallucination · Persisté pour 0 crédit aux chargements suivants"
                  : "Anti-hallucination validator · Persisted for 0 credits on future loads"}
              </span>
              <button
                type="button"
                onClick={generateCustom}
                disabled={busy}
                className="inline-flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-bold text-[#0076FF] transition hover:bg-cyan-500/25 disabled:opacity-60 dark:text-cyan-200 cursor-pointer"
              >
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                {isFr ? "Générer et appliquer" : "Generate & apply"}
              </button>
            </div>
          </div>

          {error && (
            <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-xs font-semibold text-rose-700 dark:border-rose-500/40 dark:bg-rose-950/30 dark:text-rose-200">
              {error}
            </div>
          )}
          {aiMessage && (
            <div role="status" className="rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-xs font-semibold text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-950/30 dark:text-emerald-200">
              {aiMessage}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
