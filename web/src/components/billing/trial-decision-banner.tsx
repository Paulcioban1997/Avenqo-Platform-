"use client";

import React, { useState } from "react";
import Link from "next/link";
import { CheckCircle2, CreditCard, Download, ShieldCheck, X, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";
import type { TrialLifecycleState } from "./trial-lifecycle-modals";

type ExtendedTrialState = TrialLifecycleState & {
  trial_pm_brand?: string | null;
  trial_pm_last4?: string | null;
  trial_pm_detached_at?: string | null;
  billing_cycle?: string | null;
};

export function TrialDecisionBanner({
  state,
  planCode,
  priceLabel,
  onChanged,
}: {
  state: ExtendedTrialState;
  planCode: string;
  priceLabel: string;
  onChanged?: () => void;
}) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [modalOpen, setModalOpen] = useState(false);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState<"confirm" | "decline" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (state.lifecycle_state !== "TRIAL_ACTIVE" && state.lifecycle_state !== "TRIAL_GRACE_PERIOD") {
    return null;
  }

  const hasSavedPm = Boolean(state.trial_pm_last4 && !state.trial_pm_detached_at);
  const pmSummary = hasSavedPm
    ? `${String(state.trial_pm_brand || "Carte").toUpperCase()} •••• ${state.trial_pm_last4}`
    : isFr
      ? "Redirection sécurisée vers Stripe Checkout lors de l'activation"
      : "Secure redirect to Stripe Checkout on activation";
  const cycleLabel =
    state.billing_cycle === "annual"
      ? isFr ? "Annuel" : "Annual"
      : isFr ? "Mensuel" : "Monthly";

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
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(typeof d.detail === "string" ? d.detail : "Erreur lors de l'activation.");
      }
      if (d.requires_checkout && d.checkout_url) {
        window.location.href = String(d.checkout_url);
        return;
      }
      setModalOpen(false);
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
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(typeof d.detail === "string" ? d.detail : "Erreur lors de la clôture.");
      }
      setModalOpen(false);
      setMessage(
        d.payment_method_detached
          ? isFr
            ? "Votre essai est clôturé sans prélèvement et votre moyen de paiement d'essai a été retiré automatiquement. Vos données demeurent exportables."
            : "Your trial is closed with zero charge and your trial payment method was automatically detached. Your data remains exportable."
          : isFr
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

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => {
            setError(null);
            setConsent(false);
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2.5 text-xs font-bold text-white shadow-md hover:brightness-110 disabled:opacity-60"
        >
          <CheckCircle2 className="w-4 h-4" />
          {isFr ? "Activer mon abonnement" : "Activate my subscription"}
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

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="trial-confirm-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-lg rounded-2xl border border-cyan-500/35 bg-[#091224] p-6 text-slate-100 shadow-2xl space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h4 id="trial-confirm-modal-title" className="text-lg font-bold text-white">
                  {isFr ? "Confirmer l'activation de l'abonnement" : "Confirm subscription activation"}
                </h4>
                <p className="mt-1 text-xs text-slate-400">
                  {isFr
                    ? "Aucun prélèvement n'est déclenché sans votre consentement explicite et vérification serveur Stripe."
                    : "No charge occurs without your explicit consent and server-side Stripe verification."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-white/10 hover:text-white"
                aria-label={isFr ? "Fermer" : "Close"}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4 space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-400">{isFr ? "Forfait" : "Plan"}</span>
                <span className="font-bold text-white">AVENQO {planCode.toUpperCase()}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">{isFr ? "Fréquence" : "Billing cycle"}</span>
                <span className="font-semibold text-white">{cycleLabel}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">{isFr ? "Montant (hors taxes)" : "Amount (excl. taxes)"}</span>
                <span className="font-bold text-cyan-300">{priceLabel}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">{isFr ? "Taxes applicables" : "Applicable taxes"}</span>
                <span className="text-slate-200">{isFr ? "TPS/TVQ ou selon juridiction" : "GST/QST or local jurisdiction"}</span>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-white/10">
                <span className="inline-flex items-center gap-1.5 text-slate-400">
                  <CreditCard className="w-3.5 h-3.5" />
                  {isFr ? "Moyen de paiement" : "Payment method"}
                </span>
                <span className="font-medium text-emerald-300">{pmSummary}</span>
              </div>
            </div>

            <label className="flex items-start gap-2.5 text-xs text-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                data-testid="trial-confirm-consent-checkbox"
                className="mt-0.5 rounded border-slate-600 accent-cyan-500"
              />
              <span>
                {isFr
                  ? `Je confirme explicitement vouloir activer mon abonnement ${planCode.toUpperCase()} (${priceLabel}, plus taxes applicables) et autorise la facturation récurrente après l'essai gratuit.`
                  : `I explicitly confirm that I want to activate my ${planCode.toUpperCase()} subscription (${priceLabel}, plus applicable taxes) and authorize recurring billing after the free trial.`}
              </span>
            </label>

            {error && <p className="text-xs font-medium text-rose-300">{error}</p>}

            <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-white/10"
              >
                {isFr ? "Annuler" : "Cancel"}
              </button>
              <button
                type="button"
                disabled={busy !== null || !consent}
                onClick={() => void handleConfirm()}
                data-testid="trial-confirm-modal-submit"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-4 py-2 text-xs font-bold text-white shadow-md hover:brightness-110 disabled:opacity-50"
              >
                <CheckCircle2 className="w-4 h-4" />
                {busy === "confirm"
                  ? isFr ? "Confirmation…" : "Confirming…"
                  : hasSavedPm
                    ? isFr ? "Confirmer et activer" : "Confirm and activate"
                    : isFr ? "Continuer vers Stripe" : "Continue to Stripe"}
              </button>
            </div>
          </div>
        </div>
      )}

      {message && <p className="text-xs font-medium text-emerald-300">{message}</p>}
      {error && !modalOpen && <p className="text-xs font-medium text-rose-300">{error}</p>}
    </section>
  );
}
