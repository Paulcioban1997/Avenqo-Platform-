"use client";

import React, { useState } from "react";
import Link from "next/link";
import { CheckCircle2, Download, ShieldCheck, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";
import type { TrialLifecycleState } from "./trial-lifecycle-modals";

export function TrialDecisionBanner({
  state,
  planCode,
  priceLabel,
  onChanged,
}: {
  state: TrialLifecycleState;
  planCode: string;
  priceLabel: string;
  onChanged?: () => void;
}) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState<"confirm" | "decline" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (state.lifecycle_state !== "TRIAL_ACTIVE" && state.lifecycle_state !== "TRIAL_GRACE_PERIOD") {
    return null;
  }

  const handleConfirm = async () => {
    if (!consent) {
      setError(
        isFr
          ? "Veuillez cocher la case de consentement explicite avant d'activer l'abonnement."
          : "Please check the explicit consent box before activating the subscription.",
      );
      return;
    }
    setBusy("confirm");
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch("/api/v1/billing/trial/confirm-activation", {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          consent_confirmed: true,
          idempotency_key: `confirm-${state.company_id}-${planCode}-${state.trial_ends_at || "now"}`,
        }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(typeof d.detail === "string" ? d.detail : "Erreur lors de l'activation.");
      }
      setMessage(
        isFr
          ? "Votre choix est enregistré. Votre abonnement continuera après la période d'essai selon votre autorisation."
          : "Your choice is recorded. Your subscription will continue after the trial as authorized.",
      );
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur inconnue.");
    } finally {
      setBusy(null);
    }
  };

  const handleDecline = async () => {
    setBusy("decline");
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch("/api/v1/billing/trial/decline", {
        method: "POST",
        headers: getAuthHeaders(),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(typeof d.detail === "string" ? d.detail : "Erreur lors de la clôture.");
      }
      setMessage(
        isFr
          ? "Votre essai est clôturé sans aucun prélèvement. Vos données demeurent exportables."
          : "Your trial is closed with zero charge. Your data remains exportable.",
      );
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur inconnue.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <section
      data-testid="trial-decision-banner"
      className="rounded-2xl border border-cyan-500/30 bg-gradient-to-br from-[#071327] via-[#0B1733] to-[#0D1128] p-5 space-y-4 shadow-lg"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
            <ShieldCheck className="w-4 h-4" />
            {isFr ? "Aucun prélèvement automatique à la fin de l'essai" : "No automatic charge at trial end"}
          </div>
          <h3 className="text-base font-bold text-white">
            {isFr
              ? `Décision pour votre forfait ${planCode.toUpperCase()} — ${priceLabel}`
              : `Decision for your ${planCode.toUpperCase()} plan — ${priceLabel}`}
          </h3>
          <p className="text-xs text-slate-300 max-w-2xl">
            {isFr
              ? "Taxes applicables calculées au moment de la facturation. Sans confirmation explicite de votre part, aucun montant ne sera prélevé à l'expiration de vos 7 jours gratuits."
              : "Applicable taxes calculated at billing time. Without your explicit confirmation, nothing will be charged when your 7 free days expire."}
          </p>
        </div>
        <Link
          href="/data"
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-white/10"
        >
          <Download className="w-3.5 h-3.5" />
          {isFr ? "Exporter mes données" : "Export my data"}
        </Link>
      </div>

      <label className="flex items-start gap-2.5 text-xs text-slate-200 cursor-pointer">
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => setConsent(e.target.checked)}
          className="mt-0.5 rounded border-slate-600"
        />
        <span>
          {isFr
            ? `Je confirme explicitement vouloir poursuivre avec le forfait ${planCode} (${priceLabel}, plus taxes applicables) après mon essai gratuit.`
            : `I explicitly confirm that I want to continue with the ${planCode} plan (${priceLabel}, plus applicable taxes) after my free trial.`}
        </span>
      </label>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void handleConfirm()}
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2.5 text-xs font-bold text-white shadow-md hover:brightness-110 disabled:opacity-60"
        >
          <CheckCircle2 className="w-4 h-4" />
          {busy === "confirm"
            ? isFr ? "Confirmation…" : "Confirming…"
            : isFr ? "Activer mon abonnement" : "Activate my subscription"}
        </button>
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void handleDecline()}
          className="inline-flex items-center gap-2 rounded-xl border border-rose-400/40 bg-rose-500/10 px-4 py-2.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/20 disabled:opacity-60"
        >
          <XCircle className="w-4 h-4" />
          {busy === "decline"
            ? isFr ? "Clôture…" : "Closing…"
            : isFr ? "Ne pas poursuivre mon abonnement" : "Do not continue my subscription"}
        </button>
      </div>

      {message && <p className="text-xs font-medium text-emerald-300">{message}</p>}
      {error && <p className="text-xs font-medium text-rose-300">{error}</p>}
    </section>
  );
}
