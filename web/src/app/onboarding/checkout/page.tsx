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
import { CHECKOUT_CONSENT_LABELS, CHECKOUT_CONSENT_REVISION, EMPTY_CHECKOUT_CONSENTS, REQUIRED_CHECKOUT_CONSENTS, OPTIONAL_CHECKOUT_CONSENTS } from "@/lib/i18n/checkout-consents-copy";
import { trialConsentCopy } from "@/lib/i18n/trial-consent-copy";
import { getOnboardingCopy } from "@/lib/i18n/onboarding-multistep-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { signupPaymentStepCopy } from "@/lib/i18n/signup-payment-step-copy";
import { signupProgress } from "@/lib/i18n/signup-visible-copy";

export default function OnboardingCheckoutPage() {
  const router = useRouter();
  const { locale } = useLocale();
  const trialConsent = trialConsentCopy(locale);
  const paymentStep = signupPaymentStepCopy(locale);
  const copy = getOnboardingCopy(locale);
  const t = (french: string, english: string) => globalV3Text(locale, french, english);

  const [consents, setConsents] = useState({ ...EMPTY_CHECKOUT_CONSENTS });
  const labels = CHECKOUT_CONSENT_LABELS[locale];
  const allConsentsAccepted = Boolean(labels) && REQUIRED_CHECKOUT_CONSENTS.every(key => consents[key]);
  // Consent applies to the language and text presented, not a prior page load.
  useEffect(() => setConsents({ ...EMPTY_CHECKOUT_CONSENTS }), [locale]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRedirecting, setIsRedirecting] = useState(false);
  const [state, setState] = useState<any>(null);
  const [isSubscriptionVerified, setIsSubscriptionVerified] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [eligibleMethods, setEligibleMethods] = useState<Array<{ code: string; label: string; device_note?: string }>>([]);
  const [isSkippingCard, setIsSkippingCard] = useState(false);
  const [paymentMethod, setPaymentMethod] = useState<{ brand: string; last4: string } | null>(null);
  const [stateUnavailable, setStateUnavailable] = useState(false);

  const checkState = async () => {
    setStateUnavailable(false);
    setIsLoading(true);
    try {
      const headers = getAuthHeaders();
      const [res, pmRes] = await Promise.all([
        apiFetch("/api/v1/onboarding/state", { headers }),
        apiFetch("/api/v1/billing/payment-methods/eligibility", { headers }).catch(() => null),
      ]);
      if (pmRes && pmRes.ok) {
        const pmData = await pmRes.json();
        setEligibleMethods(Array.isArray(pmData.eligible_methods) ? pmData.eligible_methods : []);
      }
      if (!res.ok) { setStateUnavailable(true); return; }
      if (res.ok) {
        const data = await res.json();
        setState(data);
        const [accessRes, billingRes] = await Promise.all([
          apiFetch("/api/v1/onboarding/workspace-access", { headers }),
          apiFetch("/api/v1/billing/subscription", { headers }).catch(() => null),
        ]);
        if (billingRes?.ok) {
          const billing = await billingRes.json();
          const method = billing.payment_method;
          setPaymentMethod(method && typeof method.brand === "string" && /^\d{4}$/.test(method.last4) ? { brand: method.brand, last4: method.last4 } : null);
        } else setPaymentMethod(null);
        if (!accessRes.ok) { setStateUnavailable(true); return; }
        const access = await accessRes.json();
        setIsSubscriptionVerified(Boolean(access.stripe_confirmed));
      }
    } catch (err) {
      setStateUnavailable(true);
    } finally {
      setIsLoading(false);
    }
  };

  const handleStartWithoutCard = async () => {
    if (state?.subscription?.status === "pending_card" && !allConsentsAccepted) return;
    setIsSkippingCard(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch("/api/v1/billing/trial/start-without-card", {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          interval: state?.subscription?.billing_cycle === "annual" ? "year" : "month",
          consents: { revision: CHECKOUT_CONSENT_REVISION, ...consents },
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || t("Impossible de démarrer l'essai sans carte.", "Unable to start the trial without a card."));
      }
      router.push("/onboarding/complete");
    } catch (err: any) {
      setErrorMessage(err.message || t("Erreur lors du démarrage de l'essai.", "Error starting trial."));
      setIsSkippingCard(false);
    }
  };

  useEffect(() => {
    void checkState();
  }, []);

  const handleCreateStripeCheckout = async () => {
    if (state?.subscription?.status === "pending_card" && !allConsentsAccepted) return;
    setIsRedirecting(true);
    setErrorMessage(null);
    try {
      const planCode = state?.subscription?.selected_plan || "professional";
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/billing/checkout", {
        method: "POST",
        headers,
        body: JSON.stringify({
          plan_code: planCode, interval: state?.subscription?.billing_cycle === "annual" ? "year" : "month",
          ...(state?.subscription?.status === "pending_card"
            ? { consents: { revision: CHECKOUT_CONSENT_REVISION, ...consents } } : {}),
        }),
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
        setIsRedirecting(false);
      }
    } catch (err: any) {
      setErrorMessage(err.message || t("Erreur de connexion avec le service Stripe.", "Could not reach the Stripe service."));
      setIsRedirecting(false);
    }
  };

  const handleContinueToActivation = () => {
    router.push("/onboarding/complete");
  };

  if (stateUnavailable && !isLoading) {
    return (
      <main className="min-h-screen bg-[#060B13] flex flex-col gap-4 items-center justify-center text-slate-300" role="alert">
        <p>{t("Impossible de vérifier le statut du compte.", "Unable to verify account status.")}</p>
        <button type="button" className="rounded-xl border border-white/20 px-4 py-2" onClick={() => void checkState()}>
          {t("Réessayer", "Retry")}
        </button>
      </main>
    );
  }
  if (isLoading || !state) {
    return (
      <div className="min-h-screen bg-[#060B13] flex items-center justify-center text-slate-400">
        {t("Vérification sécurisée du compte…", "Secure account check…")}
      </div>
    );
  }

  const selectedPlanCode = state.subscription?.selected_plan || "professional";
  const enterpriseContract = selectedPlanCode === "enterprise" && state.subscription?.plans?.some((item: { code: string; requires_sales_contact?: boolean }) => item.code === selectedPlanCode && item.requires_sales_contact);
  const planName = selectedPlanCode === "base" ? "Base" : selectedPlanCode === "enterprise" ? "Enterprise" : "Professional";
  const billingCycle = state.subscription?.billing_cycle === "annual" ? "annual" : "monthly";
  const cardFirstPending = state.subscription?.status === "pending_card";
  const plan = state.subscription?.plans?.find((item: { code: string }) => item.code === selectedPlanCode);
  const currency = String(state.subscription?.currency || "CAD").toUpperCase();
  const catalogAmount = billingCycle === "annual"
    ? (currency === "CAD" ? plan?.annual_price_cad : null)
    : currency === "CAD" ? plan?.monthly_price_cad : currency === "USD" ? plan?.monthly_price_usd : null;
  const planPrice = enterpriseContract ? t("Sur devis", "Custom quote") : catalogAmount != null && Number.isFinite(Number(catalogAmount))
    ? new Intl.NumberFormat(locale, { style: "currency", currency, currencyDisplay: "code" }).format(Number(catalogAmount))
    : t("Confirmé dans Stripe", "Confirmed in Stripe");
  const checkoutAction = cardFirstPending
    ? t("Enregistrer ma carte et démarrer l’essai", "Save my card and start the trial")
    : t("Continuer vers Stripe", "Continue to Stripe");

  return (
    <OnboardingWizardLayout
      currentStepIndex={7}
      title={paymentStep.title}
      subtitle={copy.checkout.subtitle}
      onNext={enterpriseContract || isSubscriptionVerified ? handleContinueToActivation : () => void handleCreateStripeCheckout()}
      nextLabel={enterpriseContract ? t("Continuer après validation du contrat", "Continue after contract validation") : isSubscriptionVerified ? t("Finaliser l'activation de l'espace", "Finish workspace activation") : checkoutAction}
      isNextDisabled={cardFirstPending && !isSubscriptionVerified && !allConsentsAccepted}
      isSubmitting={isRedirecting}
    >
      <div className="max-w-2xl mx-auto space-y-6">
        <p className="text-sm font-semibold text-cyan-200" data-testid="commercial-payment-step">{signupProgress(locale, 10, 10, paymentStep.title)}</p>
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
              <span className="font-semibold text-emerald-300">{cardFirstPending ? new Intl.NumberFormat(locale, { style: "currency", currency, currencyDisplay: "code" }).format(0) : t("Confirmé dans Stripe", "Confirmed in Stripe")}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Premier prélèvement", "First charge")}</span>
              <span>{cardFirstPending ? trialConsent.firstCharge : t("Date confirmée dans Stripe", "Date confirmed in Stripe")}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>{t("Renouvellement", "Renewal")}</span>
              <span>{cardFirstPending
                ? trialConsent.renewal
                : t("Selon les conditions confirmées dans Stripe", "Subject to the terms confirmed in Stripe")}</span>
            </div>
          </div>

          {eligibleMethods.length > 0 && (
            <div className="pt-3 border-t border-white/[0.08]" data-testid="eligible-payment-methods">
              <p className="text-[11px] font-semibold text-slate-300 mb-2">
                {t("Moyens de paiement vérifiés compatibles SetupIntent et facturation récurrente :", "Verified payment methods compatible with SetupIntent and recurring billing:")}
              </p>
              <div className="flex flex-wrap gap-2">
                {eligibleMethods.map((m) => (
                  <span
                    key={m.code}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-200"
                    title={m.device_note || undefined}
                  >
                    <CreditCard className="w-3 h-3" />
                    {m.label}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="pt-4 border-t border-white/[0.08] flex items-center justify-between gap-2" data-testid="payment-method-status">
            <span className="text-xs font-semibold text-slate-300">{paymentStep.title}</span>
            <span className="text-xs font-semibold text-cyan-200" role="status">
              {paymentMethod ? `${paymentMethod.brand} •••• ${paymentMethod.last4}` : isSubscriptionVerified ? t("Vérification requise", "Verification required") : paymentStep.notConfigured}
            </span>
          </div>
          {/* Status Badge */}
          <div className="pt-4 border-t border-white/[0.08] flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-300">{t("Statut de l'abonnement :", "Subscription status:")}</span>
            {isSubscriptionVerified ? (
              <span className="px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 text-xs font-bold flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                {t("Confirmation Stripe reçue", "Stripe confirmation received")}
              </span>
            ) : (
              <span className="px-3 py-1 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 text-xs font-bold">
                {cardFirstPending ? t("Configuration facultative — 0,00 $ aujourd'hui", "Optional setup — $0.00 today") : t("En attente de confirmation Stripe", "Awaiting Stripe confirmation")}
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

        {cardFirstPending && !isSubscriptionVerified && labels && (
          <fieldset className="space-y-4 rounded-2xl border border-white/10 bg-[#0B132B]/80 p-5 text-slate-200">
            {REQUIRED_CHECKOUT_CONSENTS.map((key, index) => (
              <div key={key} className="space-y-1">
                <label className="flex items-start gap-3 text-sm">
                  <input type="checkbox" required checked={consents[key]}
                    onChange={event => setConsents(previous => ({ ...previous, [key]: event.target.checked }))}
                    data-testid={`checkout-consent-${key}`} className="mt-1 size-4 shrink-0 accent-blue-500" />
                  <span>{labels[index]} <span aria-hidden="true">*</span></span>
                </label>
                {(key === "terms" || key === "privacy") && (
                  <a href={key === "terms" ? "/terms" : "/privacy"} target="_blank" rel="noopener noreferrer"
                    aria-label={labels[index]} className="ms-7 inline-flex items-center gap-1 text-xs text-sky-300 underline">
                    {key === "terms" ? "/terms" : "/privacy"} <ExternalLink size={12} aria-hidden="true" />
                  </a>
                )}
              </div>
            ))}
            <div className="space-y-3 border-t border-white/10 pt-4">
              {OPTIONAL_CHECKOUT_CONSENTS.map((key, index) => (
                <label key={key} className="flex items-start gap-3 text-sm">
                  <input type="checkbox" checked={consents[key]}
                    onChange={event => setConsents(previous => ({ ...previous, [key]: event.target.checked }))}
                    data-testid={`checkout-consent-${key}`} className="mt-1 size-4 shrink-0 accent-blue-500" />
                  <span>{labels[index + 4]}</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        {/* Action Button */}
        {enterpriseContract && !isSubscriptionVerified && (
          <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-100">
            {t("Aucun prélèvement Enterprise n’est créé ici. Signez les accords SaaS, puis finalisez l’espace. La facturation attend le contrat.", "No Enterprise charge is created here. Sign the SaaS agreements, then finish the workspace. Billing waits for the contract.")}
            <a className="block mt-2 underline" href="/settings/contracts">{t("Ouvrir les contrats", "Open contracts")}</a>
          </div>
        )}

        {!enterpriseContract && !isSubscriptionVerified && (
          <div className="text-center pt-2 space-y-3">
            <button
              type="button"
              data-testid="card-first-checkout-btn"
              onClick={() => void handleCreateStripeCheckout()}
              disabled={isRedirecting || isSkippingCard || (cardFirstPending && !allConsentsAccepted)}
              className="w-full py-3.5 rounded-xl bg-gradient-to-r from-blue-600 to-[#0076FF] hover:opacity-95 text-sm font-bold text-white shadow-lg shadow-blue-500/25 transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
            >
              <CreditCard className="w-4 h-4" />
              <span>{isRedirecting ? t("Redirection vers Stripe Checkout…", "Redirecting to Stripe Checkout…") : cardFirstPending ? t("Configurer un moyen de paiement sécurisé (0,00 $)", "Set up a secure payment method ($0.00)") : checkoutAction}</span>
              <ExternalLink className="w-4 h-4" />
            </button>
            {cardFirstPending && (
              <button
                type="button"
                onClick={() => void handleStartWithoutCard()}
                disabled={isRedirecting || isSkippingCard || !allConsentsAccepted}
                data-testid="skip-card-start-trial-btn"
                className="w-full py-3 rounded-xl border border-white/15 bg-white/[0.04] hover:bg-white/[0.08] text-xs font-semibold text-slate-200 transition-all cursor-pointer disabled:opacity-50"
              >
                {isSkippingCard
                  ? t("Activation de l'essai…", "Starting trial…")
                  : t("Commencer mes 7 jours gratuits sans enregistrer de carte maintenant", "Start my 7 free days without saving a card now")}
              </button>
            )}
            <p className="text-[11px] text-slate-500 mt-2">
              {cardFirstPending ? trialConsent.notice : copy.checkout.simulatedSuccessNotice}
            </p>
          </div>
        )}

        {isSubscriptionVerified && (
          <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 text-center flex items-center justify-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            <span>{t("Stripe a confirmé le parcours. Vous pouvez finaliser votre espace.", "Stripe has confirmed the flow. You can finish setting up your workspace.")}</span>
          </div>
        )}
      </div>
    </OnboardingWizardLayout>
  );
}

