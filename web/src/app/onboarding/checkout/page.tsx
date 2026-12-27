"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  Lock,
  CreditCard,
  ShieldCheck,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  AlertCircle,
  Sparkles,
} from "lucide-react";
import { OnboardingWizardLayout } from "@/components/onboarding/onboarding-wizard-layout";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getOnboardingCopy } from "@/lib/i18n/onboarding-multistep-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export default function OnboardingCheckoutPage() {
  const router = useRouter();
  const { locale } = useLocale();
  const copy = getOnboardingCopy(locale);
  const t = (french: string, english: string) => globalV3Text(locale, french, english);

  const [isLoading, setIsLoading] = useState(true);
  const [isRedirecting, setIsRedirecting] = useState(false);
  const [state, setState] = useState<any>(null);
  const [isSubscriptionVerified, setIsSubscriptionVerified] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const checkState = async () => {
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/onboarding/state", { headers });
      if (res.ok) {
        const data = await res.json();
        setState(data);
        const accessRes = await apiFetch("/api/v1/onboarding/workspace-access", { headers });
        if (accessRes.ok) {
          const access = await accessRes.json();
          setIsSubscriptionVerified(Boolean(access.stripe_confirmed));
        }
      }
    } catch (err) {
      console.error("Erreur de vérification statut:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    void checkState();
  }, []);

  const handleCreateStripeCheckout = async () => {
    setIsRedirecting(true);
    setErrorMessage(null);
    try {
      const planCode = state?.subscription?.selected_plan || "professional";
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/billing/checkout", {
        method: "POST",
        headers,
        body: JSON.stringify({ plan_code: planCode, interval: state?.subscription?.billing_cycle === "annual" ? "year" : "month" }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || t("Impossible de générer la session de paiement sécurisée.", "Unable to create the secure payment session."));
      }

      const data = await res.json();
      if (data.url) {
        // Redirection vers la page sécurisée Stripe Checkout
        window.location.href = data.url;
      } else {
        // En mode test sans URL directe, re-vérifier le statut
        await checkState();
      }
    } catch (err: any) {
      setErrorMessage(err.message || t("Erreur de connexion avec le service Stripe.", "Could not reach the Stripe service."));
      setIsRedirecting(false);
    }
  };

  const handleContinueToActivation = () => {
    router.push("/onboarding/complete");
  };

  if (isLoading || !state) {
    return (
      <div className="min-h-screen bg-[#060B13] flex items-center justify-center text-slate-400">
        {t("Vérification sécurisée du compte…", "Secure account check…")}
      </div>
    );
  }

  const selectedPlanCode = state.subscription?.selected_plan || "professional";
  const enterprise = selectedPlanCode === "enterprise";
  const planName = selectedPlanCode === "base" ? "Base" : selectedPlanCode === "enterprise" ? "Enterprise" : "Professional";
  const billingCycle = state.subscription?.billing_cycle === "annual" ? "annual" : "monthly";
  const cardFirstPending = state.subscription?.status === "pending_card";
  const plan = state.subscription?.plans?.find((item: { code: string }) => item.code === selectedPlanCode);
  const currency = String(state.subscription?.currency || "CAD").toUpperCase();
  const catalogAmount = billingCycle === "annual"
    ? (currency === "CAD" ? plan?.annual_price_cad : null)
    : currency === "CAD" ? plan?.monthly_price_cad : currency === "USD" ? plan?.monthly_price_usd : null;
  const planPrice = enterprise ? t("Sur devis", "Custom quote") : catalogAmount != null && Number.isFinite(Number(catalogAmount))
    ? new Intl.NumberFormat(locale.startsWith("fr") ? "fr-CA" : "en-CA", { style: "currency", currency, currencyDisplay: "code" }).format(Number(catalogAmount))
    : t("Confirmé dans Stripe", "Confirmed in Stripe");
  const checkoutAction = cardFirstPending
    ? t("Enregistrer ma carte et démarrer l’essai", "Save my card and start the trial")
    : t("Continuer vers Stripe", "Continue to Stripe");

  return (
    <OnboardingWizardLayout
      currentStepIndex={7}
      title={copy.checkout.title}
      subtitle={copy.checkout.subtitle}
      onNext={enterprise || isSubscriptionVerified ? handleContinueToActivation : () => void handleCreateStripeCheckout()}
      nextLabel={enterprise ? t("Continuer après validation du contrat", "Continue after contract validation") : isSubscriptionVerified ? t("Finaliser l'activation de l'espace", "Finish workspace activation") : checkoutAction}
      isSubmitting={isRedirecting}
    >
      <div className="max-w-2xl mx-auto space-y-6">
        {/* Order Summary Card */}
        <div className="p-6 rounded-2xl bg-[#0B132B]/80 border border-white/[0.08] space-y-5 shadow-xl">
          <div className="flex items-center justify-between border-b border-white/[0.08] pb-4">
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                {t("Abonnement sélectionné", "Selected subscription")}
              </span>
              <h3 className="text-xl font-bold text-white mt-0.5">Avenqo {planName}</h3>
            </div>
            <div className="text-right">
              <span className="text-2xl font-extrabold text-white">{planPrice}</span>
              <span className="text-xs text-slate-400 block">{billingCycle === "annual" ? t("par année", "per year") : t("par mois", "per month")}</span>
            </div>
          </div>

          <div className="space-y-2 text-xs text-slate-300">
            <div className="flex items-center justify-between">
              <span>{billingCycle === "annual" ? t("Sous-total annuel", "Yearly subtotal") : t("Sous-total mensuel", "Monthly subtotal")}</span>
              <span className="font-mono text-white">{planPrice}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Taxes applicables (TPS/TVQ ou selon juridiction)", "Applicable taxes (GST/QST or local jurisdiction)")}</span>
              <span>{t("Calculées au paiement", "Calculated at payment")}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Montant dû aujourd’hui", "Amount due today")}</span>
              <span>{cardFirstPending ? t("0,00 $ — Stripe Test", "0.00 — Stripe Test") : t("Confirmé dans Stripe", "Confirmed in Stripe")}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Premier prélèvement", "First charge")}</span>
              <span>{cardFirstPending ? t("Après 7 jours uniquement si vous confirmez", "After 7 days only if you confirm") : t("Date confirmée dans Stripe", "Date confirmed in Stripe")}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Renouvellement", "Renewal")}</span>
              <span>{cardFirstPending
                ? t("Désactivé par défaut ; confirmation requise", "Off by default; confirmation required")
                : t("Selon les conditions confirmées dans Stripe", "Subject to the terms confirmed in Stripe")}</span>
            </div>
          </div>

          {/* Status Badge */}
          <div className="pt-4 border-t border-white/[0.08] flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-300">{t("Statut de l'abonnement :", "Subscription status:")}</span>
            {isSubscriptionVerified ? (
              <span className="px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 text-xs font-bold flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                {t("Vérifié et actif", "Verified and active")}
              </span>
            ) : (
              <span className="px-3 py-1 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 text-xs font-bold">
                {cardFirstPending ? t("Carte requise — essai non commencé", "Card required — trial not started") : t("En attente de confirmation Stripe", "Awaiting Stripe confirmation")}
              </span>
            )}
          </div>
        </div>

        {/* Security and Stripe Guarantee Box */}
        <div className="p-5 rounded-2xl bg-[#0B132B]/50 border border-white/[0.06] flex items-start gap-3.5">
          <Lock className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
          <div className="text-xs text-slate-300 space-y-1">
            <span className="font-bold text-white block">{t("Paiement garanti et sécurisé par Stripe", "Payment guaranteed and secured by Stripe")}</span>
            <p className="leading-relaxed text-slate-400">
              {copy.checkout.secureStripeNotice} {t("Avenqo ne stocke aucun numéro de carte bancaire. L’accès dépend de la confirmation serveur de Stripe, non de la redirection.", "Avenqo does not store card numbers. Access depends on server-side Stripe confirmation, not the redirect.")}
            </p>
          </div>
        </div>

        {errorMessage && (
          <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs text-rose-300 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Action Button */}
        {enterprise && !isSubscriptionVerified && (
          <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-100">
            {t("Aucun prélèvement Enterprise n’est créé ici. Signez les accords SaaS, puis finalisez l’espace. La facturation attend le contrat.", "No Enterprise charge is created here. Sign the SaaS agreements, then finish the workspace. Billing waits for the contract.")}
            <a className="block mt-2 underline" href="/settings/contracts">{t("Ouvrir les contrats", "Open contracts")}</a>
          </div>
        )}

        {!enterprise && !isSubscriptionVerified && (
          <div className="text-center pt-2">
            <button
              type="button"
              onClick={() => void handleCreateStripeCheckout()}
              disabled={isRedirecting}
              className="w-full py-3.5 rounded-xl bg-gradient-to-r from-blue-600 to-[#0076FF] hover:opacity-95 text-sm font-bold text-white shadow-lg shadow-blue-500/25 transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
            >
              <CreditCard className="w-4 h-4" />
              <span>{isRedirecting ? t("Redirection vers Stripe Checkout…", "Redirecting to Stripe Checkout…") : checkoutAction}</span>
              <ExternalLink className="w-4 h-4" />
            </button>
            <p className="text-[11px] text-slate-500 mt-2">
              {cardFirstPending ? t("Votre essai commence uniquement après confirmation de Stripe. Ce parcours est en mode test, aucun prélèvement réel. Sans confirmation de poursuite dans la facturation, l’essai expire sans prélèvement.", "Your trial starts only after Stripe confirms. This flow is in test mode, with no real charge. Unless you confirm continuation in billing, the trial expires without a charge.") : copy.checkout.simulatedSuccessNotice}
            </p>
          </div>
        )}

        {isSubscriptionVerified && (
          <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 text-center flex items-center justify-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            <span>{t("Abonnement confirmé. Vous pouvez passer à l'activation finale.", "Subscription confirmed. You can continue to final activation.")}</span>
          </div>
        )}
      </div>
    </OnboardingWizardLayout>
  );
}
