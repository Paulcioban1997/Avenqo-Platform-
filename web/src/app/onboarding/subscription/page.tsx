"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  CreditCard,
  Check,
  Sparkles,
  Zap,
  Building2,
  Shield,
  Layers,
  ArrowRight,
  AlertTriangle,
} from "lucide-react";
import { OnboardingWizardLayout } from "@/components/onboarding/onboarding-wizard-layout";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getOnboardingCopy } from "@/lib/i18n/onboarding-multistep-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { readSignupIntent } from "@/lib/signup-intent";
import Link from "next/link";

export default function OnboardingSubscriptionPage() {
  const router = useRouter();
  const { locale } = useLocale();
  const copy = getOnboardingCopy(locale);
  const t = (french: string, english: string) => globalV3Text(locale, french, english);

  const [isLoading, setIsLoading] = useState(true);
  const [saveStatus, setSaveStatus] = useState<"saving" | "saved" | "idle">("idle");
  const [selectedPlan, setSelectedPlan] = useState<"base" | "professional" | "enterprise">("professional");
  const [currency, setCurrency] = useState("CAD");
  const [billingCycle, setBillingCycle] = useState<"monthly" | "annual">("monthly");
  const [selectedModules, setSelectedModules] = useState<string[]>(["retail", "crm"]);

  useEffect(() => {
    async function fetchState() {
      try {
        const headers = getAuthHeaders();
        const res = await apiFetch("/api/v1/onboarding/state", { headers });
        if (res.ok) {
          const data = await res.json();
          if (data.subscription?.selected_plan) {
            const p = data.subscription.selected_plan.toLowerCase();
            if (p === "base" || p === "professional" || p === "enterprise") {
              setSelectedPlan(p);
            }
          }
          if (data.modules?.selected_modules) {
            setSelectedModules(data.modules.selected_modules);
          }
          if (data.subscription?.billing_cycle === "annual") {
            setBillingCycle("annual");
          }
          if (data.subscription?.currency) {
            setCurrency(data.subscription.currency);
          } else if (data.company_info?.country !== "Canada") {
            setCurrency("USD");
          }
        }
        const intent = readSignupIntent();
        if (intent?.plan === "base" || intent?.plan === "professional" || intent?.plan === "enterprise") {
          setSelectedPlan(intent.plan);
        }
        if (intent?.interval === "year") setBillingCycle("annual");
        if (intent?.currency) setCurrency(intent.currency);
      } catch (err) {
        console.error("Erreur de chargement plan:", err);
      } finally {
        setIsLoading(false);
      }
    }
    void fetchState();
  }, []);

  const handleSelectPlan = (plan: "base" | "professional" | "enterprise") => {
    setSelectedPlan(plan);
  };

  const handleSaveAndContinue = async () => {
    setSaveStatus("saving");
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/onboarding/step/subscription", {
        method: "PUT",
        headers,
        body: JSON.stringify({
          plan_code: selectedPlan,
          billing_cycle: billingCycle,
          currency: currency,
        }),
      });
      if (res.ok) {
        setSaveStatus("saved");
        router.push("/onboarding/checkout");
      }
    } catch (err) {
      console.error("Erreur de sauvegarde plan:", err);
      setSaveStatus("idle");
    }
  };

  const maxAllowed = selectedPlan === "base" ? 2 : selectedPlan === "professional" ? 5 : Number.POSITIVE_INFINITY;
  const isModuleCountExceeded = selectedModules.length > maxAllowed;

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#060B13] flex items-center justify-center text-slate-400">
        {t("Chargement des offres d'abonnement…", "Loading subscription offers…")}
      </div>
    );
  }

  return (
    <OnboardingWizardLayout
      currentStepIndex={6}
      title={copy.subscription.title}
      subtitle={copy.subscription.subtitle}
      onNext={() => void handleSaveAndContinue()}
      nextLabel={selectedPlan === "enterprise" ? t("Continuer vers la validation du contrat", "Continue to contract validation") : t("Procéder au paiement sécurisé", "Continue to secure payment")}
      saveStatus={saveStatus}
    >
      <div className="space-y-8">
        {/* Module reconciliation warning if needed */}
        {isModuleCountExceeded && (
          <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
            <div className="text-xs text-amber-200">
              <span className="font-bold block text-sm text-amber-300 mb-0.5">
                {t("Ajustement de votre sélection de modules", "Adjust your module selection")}
              </span>
              {t("Vous avez présélectionné", "You preselected")} {selectedModules.length} {t("modules, alors que le plan Base en inclut 2 au choix. En choisissant Base, vos 2 premiers modules prioritaires seront activés, ou vous pouvez opter pour l'offre Professional (jusqu'à 5 modules inclus).", "modules, while the Base plan includes 2 of your choice. Choosing Base activates your first 2 priority modules, or you can select Professional (up to 5 included modules).")}
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 text-xs">
          <button type="button" onClick={() => setBillingCycle("monthly")} className={`px-3 py-1 rounded-lg font-bold ${billingCycle === "monthly" ? "bg-[#0076FF] text-white" : "text-slate-400"}`}>{t("Mensuel", "Monthly")}</button>
          <button type="button" onClick={() => setBillingCycle("annual")} className={`px-3 py-1 rounded-lg font-bold ${billingCycle === "annual" ? "bg-[#0076FF] text-white" : "text-slate-400"}`}>{t("Annuel", "Yearly")}</button>
        </div>

        <p className="text-xs text-slate-300">
            {t(
            `Périodicité retenue: ${billingCycle === "annual" ? "annuelle" : "mensuelle"}. Le prélèvement utilisera le tarif Stripe de cette périodicité, ou sera refusé s’il est absent.`,
            `Selected period: ${billingCycle === "annual" ? "yearly" : "monthly"}. Checkout uses the Stripe price for that period, or is refused if it is missing.`,
          )}
        </p>

        {/* Currency Switcher */}
        <div className="flex items-center justify-end gap-2 text-xs">
          <span className="text-slate-400 font-semibold">{t("Devise de facturation :", "Billing currency:")}</span>
          <div className="bg-slate-900 border border-white/10 rounded-xl p-1 flex items-center gap-1">
            <button
              type="button"
              onClick={() => setCurrency("CAD")}
              className={`px-3 py-1 rounded-lg font-bold text-xs transition-colors ${
                currency === "CAD" ? "bg-[#0076FF] text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              CAD ($)
            </button>
            <button
              type="button"
              onClick={() => setCurrency("USD")}
              className={`px-3 py-1 rounded-lg font-bold text-xs transition-colors ${
                currency === "USD" ? "bg-[#0076FF] text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              USD ($)
            </button>
          </div>
        </div>

        {/* Pricing Cards Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* BASE PLAN */}
          <div
            role="button"
            tabIndex={0}
            onClick={() => handleSelectPlan("base")}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                handleSelectPlan("base");
              }
            }}
            className={`p-6 sm:p-8 rounded-2xl border transition-all text-left flex flex-col justify-between cursor-pointer select-none ${
              selectedPlan === "base"
                ? "bg-[#0B132B] border-[#0076FF] shadow-xl shadow-blue-500/20 ring-2 ring-[#0076FF]"
                : "bg-[#0B132B]/60 border-white/[0.08] hover:border-white/20 hover:bg-[#0B132B]"
            }`}
          >
            <div>
              <div className="flex items-center justify-between mb-4">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  {t("Offre essentielle", "Essential offer")}
                </span>
                {selectedPlan === "base" && (
                  <span className="px-2.5 py-1 rounded-full bg-blue-500/20 text-[#00D4FF] border border-blue-500/30 text-xs font-bold">
                    {t("Sélectionné", "Selected")}
                  </span>
                )}
              </div>

              <h3 className="text-2xl font-extrabold text-white">Base</h3>
              <p className="text-xs text-slate-400 mt-1">
                {t("Pour petites entreprises souhaitant digitaliser leurs opérations clés.", "For small companies digitizing key operations.")}
              </p>

              <div className="mt-6 mb-6 pb-6 border-b border-white/[0.08]">
                <div className="flex items-baseline gap-2">
                  <span className="text-4xl font-extrabold text-white">
                    {currency === "CAD" ? (billingCycle === "annual" ? "399,99 $" : "39,99 $") : "21,99 $"}
                  </span>
                  <span className="text-xs text-slate-400 font-semibold">
                    {currency} / {billingCycle === "annual" ? t("année", "year") : t("mois", "month")}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500 mt-1">{billingCycle === "annual" ? t("Facturé annuellement · essai de 7 jours", "Billed yearly · 7-day trial") : t("Facturé mensuellement · essai de 7 jours", "Billed monthly · 7-day trial")}</div>
              </div>

              <ul className="space-y-3 text-xs text-slate-300">
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span><strong>{t("2 modules métier inclus", "2 business modules included")}</strong> {t("au choix", "of your choice")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span><strong>{t("6 500 crédits IA inclus", "6,500 AI credits included")}</strong> {t("chaque mois", "each month")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Central AI inclus sans restriction", "Central AI included without restriction")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Utilisateurs illimités et 1 agent vocal", "Unlimited users and 1 voice agent")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Imports de données volumineux jusqu'à", "Large data imports up to")} <strong>250 Mo</strong></span>
                </li>
              </ul>
            </div>
          </div>

          {/* PROFESSIONAL PLAN */}
          <div
            role="button"
            tabIndex={0}
            onClick={() => handleSelectPlan("professional")}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                handleSelectPlan("professional");
              }
            }}
            className={`p-6 sm:p-8 rounded-2xl border transition-all text-left flex flex-col justify-between cursor-pointer select-none relative overflow-hidden ${
              selectedPlan === "professional"
                ? "bg-[#0B132B] border-[#0076FF] shadow-2xl shadow-blue-500/25 ring-2 ring-[#0076FF]"
                : "bg-[#0B132B]/60 border-white/[0.08] hover:border-white/20 hover:bg-[#0B132B]"
            }`}
          >
            {/* Top highlight ribbon */}
            <div className="absolute top-0 right-0 bg-gradient-to-l from-blue-600 to-[#0076FF] text-white text-[10px] font-extrabold uppercase px-4 py-1 rounded-bl-xl shadow-xs">
              {t("Recommandé", "Recommended")}
            </div>

            <div>
              <div className="flex items-center justify-between mb-4">
                <span className="text-xs font-bold uppercase tracking-wider text-[#00D4FF]">
                  {t("Performance complète", "Full performance")}
                </span>
                {selectedPlan === "professional" && (
                  <span className="px-2.5 py-1 rounded-full bg-blue-500/20 text-[#00D4FF] border border-blue-500/30 text-xs font-bold mr-16">
                    {t("Sélectionné", "Selected")}
                  </span>
                )}
              </div>

              <h3 className="text-2xl font-extrabold text-white">Professional</h3>
              <p className="text-xs text-slate-400 mt-1">
                {t("La suite complète multi-modules pour automatiser la croissance.", "The full multi-module suite to automate growth.")}
              </p>

              <div className="mt-6 mb-6 pb-6 border-b border-white/[0.08]">
                <div className="flex items-baseline gap-2">
                  <span className="text-4xl font-extrabold text-white">
                    {currency === "CAD" ? (billingCycle === "annual" ? "899,99 $" : "89,99 $") : "36,99 $"}
                  </span>
                  <span className="text-xs text-slate-400 font-semibold">
                    {currency} / {billingCycle === "annual" ? t("année", "year") : t("mois", "month")}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500 mt-1">{billingCycle === "annual" ? t("Facturé annuellement · essai de 7 jours", "Billed yearly · 7-day trial") : t("Facturé mensuellement · essai de 7 jours", "Billed monthly · 7-day trial")}</div>
              </div>

              <ul className="space-y-3 text-xs text-slate-300">
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span><strong>{t("Jusqu'à 5 modules inclus", "Up to 5 modules included")}</strong> {t("simultanément", "at once")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span><strong>{t("25 000 crédits IA inclus", "25,000 AI credits included")}</strong> {t("chaque mois", "each month")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Voice AI avec 3 agents et 2 appels simultanés", "Voice AI with 3 agents and 2 simultaneous calls")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Utilisateurs illimités et 3 sites d'exploitation", "Unlimited users and 3 operating sites")}</span>
                </li>
                <li className="flex items-center gap-2.5">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t("Imports jusqu'à", "Imports up to")} <strong>250 Mo</strong> {t("et priorité d'inférence IA", "and AI inference priority")}</span>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div
          role="button"
          tabIndex={0}
          onClick={() => handleSelectPlan("enterprise")}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              handleSelectPlan("enterprise");
            }
          }}
          className={`p-6 rounded-2xl border text-left cursor-pointer ${selectedPlan === "enterprise" ? "bg-[#0B132B] border-[#0076FF] ring-2 ring-[#0076FF]" : "bg-[#0B132B]/60 border-white/[0.08]"}`}
        >
          <h3 className="text-2xl font-extrabold text-white">Enterprise</h3>
          <p className="text-sm text-slate-300 mt-2">
            {t("À partir de", "From")} {currency === "CAD" ? (billingCycle === "annual" ? "2 499,99 $" : "249,99 $") : "—"} / {billingCycle === "annual" ? t("année", "year") : t("mois", "month")}
          </p>
          <p className="text-xs text-slate-400 mt-2">{t("Inscription et configuration d’abord. Facturation seulement après validation du contrat.", "Sign up and configure first. Billing only after the contract is confirmed.")}</p>
        </div>

        {/* Enterprise Banner on quote */}
        <div className="p-5 rounded-2xl bg-white/[0.02] border border-white/[0.06] flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="p-2.5 rounded-xl bg-purple-500/10 text-purple-400 border border-purple-500/20 shrink-0">
              <Building2 className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-bold text-white">{t("Besoin d'un déploiement sur mesure ?", "Need a custom deployment?")}</h4>
              <p className="text-xs text-slate-400 mt-0.5">
                {t("L’offre Enterprise donne accès à tous les modules disponibles. Utilisateurs, crédits IA et stockage sont détaillés dans votre offre.", "Enterprise provides access to all available modules. Users, AI credits and storage are detailed in your offer.")}
              </p>
            </div>
          </div>

          <Link href="/billing/customize" className="px-4 py-2 rounded-xl border border-white/10 hover:bg-white/[0.04] text-xs font-semibold text-slate-200 transition-colors shrink-0 text-center">
            {t("Personnaliser mon abonnement", "Customize my subscription")}
          </Link>
          <a
            href="mailto:contact@avenqo.ca?subject=Demande%20Enterprise"
            className="px-4 py-2 rounded-xl border border-white/10 hover:bg-white/[0.04] text-xs font-semibold text-slate-200 transition-colors shrink-0 text-center"
          >
            {copy.subscription.contactSales}
          </a>
        </div>
      </div>
    </OnboardingWizardLayout>
  );
}

