"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CalendarClock, Clock, ShieldCheck, Sparkles, X, Download, AlertTriangle } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export interface TrialLifecycleState {
  company_id: string;
  lifecycle_state:
    | "ONBOARDING_IN_PROGRESS"
    | "TRIAL_ACTIVE"
    | "TRIAL_GRACE_PERIOD"
    | "PAYMENT_PENDING"
    | "SUBSCRIPTION_ACTIVE"
    | "SUBSCRIPTION_PAST_DUE"
    | "ACCESS_EXPIRED"
    | "SUBSCRIPTION_CANCELLED";
  stripe_status: string;
  plan_code: string;
  reference_timezone: string;
  onboarding_completed_at: string | null;
  trial_started_at: string | null;
  trial_reminder_at: string | null;
  trial_ends_at: string | null;
  grace_started_at: string | null;
  grace_ends_at: string | null;
  access_expired_at: string | null;
  subscription_started_at: string | null;
  first_payment_confirmed_at: string | null;
  next_renewal_at: string | null;
  display_local: {
    activation: string | null;
    reminder_96h: string | null;
    trial_ends: string | null;
    grace_started: string | null;
    grace_ends: string | null;
    access_expires: string | null;
    next_renewal: string | null;
  };
  active_popup: "reminder_96h" | "last_day" | "grace_period" | null;
  trial_days_elapsed: number;
  grace_days_remaining: number;
  read_only_mode: boolean;
  operational_access_allowed: boolean;
  has_stripe_subscription: boolean;
  price_schedule?: string;
  is_legacy_schedule?: boolean;
  contractual_price_label?: string | null;
  acquired_monthly_ai_credits?: number | null;
  last_payment_amount_cents?: number | null;
  last_payment_currency?: string | null;
  last_payment_at?: string | null;
}

const PLAN_SUMMARY: Record<string, { label: string; price: string; detailFr: string; detailEn: string }> = {
  base: {
    label: "Base",
    price: "39,99 $ CAD / mois",
    detailFr: "2 modules · 6 500 crédits IA mensuels",
    detailEn: "2 modules · 6,500 monthly AI credits",
  },
  professional: {
    label: "Professional",
    price: "89,99 $ CAD / mois",
    detailFr: "5 modules · 25 000 crédits IA mensuels",
    detailEn: "5 modules · 25,000 monthly AI credits",
  },
  enterprise: {
    label: "Enterprise",
    price: "À partir de 249,99 $ CAD / mois",
    detailFr: "Modules et capacités selon contrat",
    detailEn: "Custom modules and capacities per contract",
  },
};

export function TrialLifecycleTimestampCard({ state }: { state: TrialLifecycleState }) {
  const { locale } = useLocale();
  const tx = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const plan = PLAN_SUMMARY[(state.plan_code || "professional").toLowerCase()] ?? PLAN_SUMMARY.professional;

  const badgeLabel =
    state.lifecycle_state === "SUBSCRIPTION_ACTIVE"
      ? tx("Abonnement actif", "Active subscription")
      : state.lifecycle_state === "TRIAL_ACTIVE"
        ? tx("Essai gratuit actif", "Active free trial")
        : state.lifecycle_state === "TRIAL_GRACE_PERIOD"
          ? tx("Délai supplémentaire (lecture seule)", "Grace period (read-only)")
          : state.lifecycle_state === "ACCESS_EXPIRED"
            ? tx("Accès expiré", "Access expired")
            : tx("En attente", "Pending");

  return (
    <div
      data-testid="trial-lifecycle-timestamp-card"
      className="rounded-2xl border border-cyan-500/20 bg-gradient-to-br from-[#071528] via-[#0B1C38] to-[#081226] p-6 text-white shadow-xl"
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-bold tracking-tight">
            {tx("Abonnement et facturation", "Subscription and billing")}
          </h3>
          <span className="mt-1 inline-flex items-center rounded-full border border-emerald-400/30 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
            {badgeLabel}
          </span>
        </div>
        <span className="text-xs text-slate-400">{state.reference_timezone}</span>
      </div>

      <div className="mb-5 rounded-xl border border-white/10 bg-white/[0.04] p-4">
        <p className="text-xs text-slate-400">{tx("Abonnement sélectionné", "Selected plan")}</p>
        <p className="mt-0.5 text-xl font-bold">{plan.label}</p>
        <p className="mt-1 text-2xl font-extrabold text-[#38BDF8]">{state.contractual_price_label || plan.price}</p>
        <p className="mt-1 text-xs text-slate-400">
          {state.first_payment_confirmed_at || state.lifecycle_state === "SUBSCRIPTION_ACTIVE"
            ? tx("Paiement confirmé par Stripe", "Payment confirmed by Stripe")
            : tx("Aucun paiement effectué", "No payment made")}
        </p>
        {state.last_payment_amount_cents != null && state.last_payment_amount_cents > 0 && (
          <p className="mt-0.5 text-[11px] text-slate-300">
            {tx("Dernier paiement", "Last payment")} : {(state.last_payment_amount_cents / 100).toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {state.last_payment_currency || "CAD"}
          </p>
        )}
      </div>

      <dl className="divide-y divide-white/10 text-sm">
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-slate-400">{tx("Activation de votre espace", "Workspace activation")}</dt>
          <dd className="font-mono font-semibold">{state.display_local.activation ?? "—"}</dd>
        </div>
        {(state.lifecycle_state !== "SUBSCRIPTION_ACTIVE" || state.display_local.trial_ends) && (
          <div className="flex items-center justify-between py-2.5">
            <dt className="text-slate-400">{tx("Fin de votre essai gratuit", "Free trial end")}</dt>
            <dd className="font-mono font-semibold">{state.display_local.trial_ends ?? "—"}</dd>
          </div>
        )}
        {(state.lifecycle_state !== "SUBSCRIPTION_ACTIVE" || state.display_local.grace_ends) && (
          <div className="flex items-center justify-between py-2.5">
            <dt className="text-slate-400">{tx("Fin du délai supplémentaire", "Grace period end")}</dt>
            <dd className="font-mono font-semibold">{state.display_local.grace_ends ?? "—"}</dd>
          </div>
        )}
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-slate-400">{tx("Activation de l'abonnement", "Subscription activation")}</dt>
          <dd className="font-mono font-semibold">
            {state.subscription_started_at
              ? new Date(state.subscription_started_at).toLocaleString(locale, { timeZone: state.reference_timezone })
              : tx("En attente de souscription", "Awaiting subscription")}
          </dd>
        </div>
        <div className="flex items-center justify-between py-2.5">
          <dt className="text-slate-400">{tx("Prochain renouvellement", "Next renewal")}</dt>
          <dd className="font-mono font-semibold">
            {state.display_local.next_renewal ?? tx("Non applicable", "Not applicable")}
          </dd>
        </div>
      </dl>

      {state.lifecycle_state !== "SUBSCRIPTION_ACTIVE" && (
        <Link
          href="/billing"
          className="mt-5 flex w-full items-center justify-center rounded-xl bg-[#0076FF] px-4 py-3 text-sm font-bold text-white transition hover:bg-[#1a84ff]"
        >
          {tx("Activer mon abonnement", "Activate my subscription")}
        </Link>
      )}
      <p className="mt-3 text-center text-[11px] text-slate-400">
        {tx("Heures affichées dans votre fuseau horaire de référence.", "Times shown in your reference timezone.")}
      </p>
    </div>
  );
}

export function TrialLifecycleOverlays({ enabled = true }: { enabled?: boolean }) {
  const { locale } = useLocale();
  const tx = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [state, setState] = useState<TrialLifecycleState | null>(null);
  const [hidden, setHidden] = useState(false);

  const load = useCallback(async () => {
    if (!enabled) return;
    try {
      const res = await fetch("/api/v1/billing/trial-lifecycle", { cache: "no-store" });
      if (!res.ok) return;
      const data = (await res.json()) as TrialLifecycleState;
      setState(data);
    } catch {
      // Non-fatal UI check
    }
  }, [enabled]);

  useEffect(() => {
    void load();
  }, [load]);

  const dismiss = async (popupType: "reminder_96h" | "last_day" | "grace_period") => {
    setHidden(true);
    try {
      await fetch("/api/v1/billing/trial-lifecycle/ack", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ popup_type: popupType }),
      });
    } catch {
      // ignore
    }
  };

  if (!state) return null;
  const plan = PLAN_SUMMARY[(state.plan_code || "professional").toLowerCase()] ?? PLAN_SUMMARY.professional;

  return (
    <>
      {/* Persistent banner during 7-day read-only grace period */}
      {state.lifecycle_state === "TRIAL_GRACE_PERIOD" && (
        <div
          data-testid="trial-grace-banner"
          className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-500/30 bg-amber-500/15 px-4 py-2 text-xs text-amber-100"
        >
          <span className="inline-flex items-center gap-2 font-semibold">
            <AlertTriangle className="h-4 w-4 text-amber-300" />
            {tx(
              `Essai terminé — accès en lecture seule. Il reste ${state.grace_days_remaining} jour(s) avant fermeture le ${state.display_local.access_expires ?? ""}.`,
              `Trial ended — read-only access. ${state.grace_days_remaining} day(s) left before closure on ${state.display_local.access_expires ?? ""}.`,
            )}
          </span>
          <Link
            href="/billing"
            className="rounded-lg bg-[#0076FF] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#1a84ff]"
          >
            {tx("Activer mon abonnement", "Activate my subscription")}
          </Link>
        </div>
      )}

      {/* Modal #1 — 96h Reminder */}
      {!hidden && state.active_popup === "reminder_96h" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm">
          <div data-testid="trial-popup-96h" className="relative w-full max-w-lg rounded-3xl border border-cyan-400/25 bg-[#071528] p-8 text-center text-white shadow-2xl">
            <button type="button" onClick={() => void dismiss("reminder_96h")} aria-label="Close" className="absolute right-4 top-4 text-slate-400 hover:text-white">
              <X className="h-5 w-5" />
            </button>
            <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-cyan-500/15 text-cyan-300">
              <Sparkles className="h-7 w-7" />
            </div>
            <h2 className="text-2xl font-bold">{tx("Votre aventure avec Avenqo ne fait que commencer.", "Your journey with Avenqo is just beginning.")}</h2>
            <p className="mt-2 text-sm text-slate-300">
              {tx("Vous profitez actuellement de votre essai gratuit. Continuez à découvrir les fonctionnalités adaptées à votre entreprise.", "You are currently enjoying your free trial. Keep exploring the features tailored to your business.")}
            </p>
            <div className="mt-6 rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-left">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">{tx("Progression de votre essai", "Trial progress")}</span>
                <span className="font-bold">{Math.max(4, state.trial_days_elapsed)} / 7 {tx("jours", "days")}</span>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800">
                <div className="h-full rounded-full bg-[#0076FF]" style={{ width: `${Math.min(100, Math.max(57, (state.trial_days_elapsed / 7) * 100))}%` }} />
              </div>
              <p className="mt-2 text-xs text-sky-300">{tx("Encore trois jours minimum pour explorer Avenqo.", "At least three days left to explore Avenqo.")}</p>
            </div>
            <Link href="/billing" onClick={() => void dismiss("reminder_96h")} className="mt-6 flex w-full items-center justify-center rounded-xl bg-[#0076FF] py-3 text-sm font-bold text-white hover:bg-[#1a84ff]">
              {tx("Découvrir mon abonnement", "Explore my subscription")}
            </Link>
            <button type="button" onClick={() => void dismiss("reminder_96h")} className="mt-3 text-sm text-slate-300 hover:text-white">
              {tx("Continuer mon essai gratuit", "Continue my free trial")}
            </button>
            <p className="mt-4 text-xs text-slate-400">{tx("Aucun engagement. Aucun paiement automatique sans votre accord.", "No commitment. No automatic payment without your consent.")}</p>
          </div>
        </div>
      )}

      {/* Modal #2 — Last Day of Trial */}
      {!hidden && state.active_popup === "last_day" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
          <div data-testid="trial-popup-last-day" className="relative w-full max-w-lg rounded-3xl border border-sky-400/25 bg-[#071528] p-8 text-center text-white shadow-2xl">
            <button type="button" onClick={() => void dismiss("last_day")} aria-label="Close" className="absolute right-4 top-4 text-slate-400 hover:text-white">
              <X className="h-5 w-5" />
            </button>
            <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-sky-500/15 text-sky-300">
              <CalendarClock className="h-7 w-7" />
            </div>
            <h2 className="text-2xl font-bold">{tx("Votre essai gratuit se termine aujourd'hui.", "Your free trial ends today.")}</h2>
            <div className="mt-5 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <p className="text-xs text-slate-400">{tx("Fin de votre essai gratuit", "Free trial ends")}</p>
              <p className="mt-1 text-2xl font-extrabold">{tx("Aujourd'hui, 23 h 59", "Today, 23:59")}</p>
            </div>
            <div className="mt-3 rounded-2xl border border-cyan-500/20 bg-white/[0.03] p-4 text-left">
              <p className="text-xs text-sky-300">{tx("Votre abonnement sélectionné", "Your selected plan")}</p>
              <p className="text-lg font-bold">{plan.label}</p>
              <p className="text-xl font-extrabold">{plan.price}</p>
              <p className="text-xs text-slate-400">{tx(plan.detailFr, plan.detailEn)}</p>
            </div>
            <Link href="/billing" onClick={() => void dismiss("last_day")} className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-[#0076FF] py-3 text-sm font-bold text-white hover:bg-[#1a84ff]">
              <ShieldCheck className="h-4 w-4" />
              {tx("Activer mon abonnement", "Activate my subscription")}
            </Link>
            <button type="button" onClick={() => void dismiss("last_day")} className="mt-3 text-sm text-slate-300 hover:text-white">
              {tx("Continuer mon essai pour aujourd'hui", "Continue my trial for today")}
            </button>
          </div>
        </div>
      )}

      {/* Modal #3 — 7-Day Grace Period */}
      {!hidden && state.active_popup === "grace_period" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
          <div data-testid="trial-popup-grace" className="relative w-full max-w-lg rounded-3xl border border-amber-400/30 bg-[#071528] p-8 text-center text-white shadow-2xl">
            <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-amber-500/15 text-amber-300">
              <Clock className="h-7 w-7" />
            </div>
            <h2 className="text-2xl font-bold">{tx("Votre période d'essai est terminée.", "Your trial period has ended.")}</h2>
            <p className="mt-2 text-sm text-slate-300">
              {tx("Votre espace et vos données restent disponibles en accès limité pendant votre délai supplémentaire.", "Your workspace and data remain available in limited read-only mode during your grace period.")}
            </p>
            <div className="mt-5 rounded-2xl border border-white/10 bg-white/[0.04] p-5">
              <p className="text-xs text-slate-400">{tx("Temps restant avant fermeture des accès", "Time left before access closure")}</p>
              <p className="mt-1 text-4xl font-extrabold text-amber-300">
                {state.grace_days_remaining} {tx("jours", "days")}
              </p>
            </div>
            <Link href="/billing" onClick={() => void dismiss("grace_period")} className="mt-5 flex w-full items-center justify-center rounded-xl bg-[#0076FF] py-3 text-sm font-bold text-white hover:bg-[#1a84ff]">
              {tx("Activer mon abonnement", "Activate my subscription")}
            </Link>
            <Link href="/documents" onClick={() => void dismiss("grace_period")} className="mt-2.5 flex w-full items-center justify-center gap-2 rounded-xl border border-white/15 py-2.5 text-sm font-semibold text-white hover:bg-white/[0.05]">
              <Download className="h-4 w-4" />
              {tx("Télécharger mes documents", "Download my documents")}
            </Link>
            <p className="mt-4 text-xs text-slate-400">
              {tx("Sans souscription avant la date indiquée, votre accès opérationnel sera automatiquement fermé. Aucun montant ne vous sera facturé sans autorisation.", "Without subscribing before the stated date, operational access will automatically close. No amount will be charged without your authorization.")}
            </p>
          </div>
        </div>
      )}
    </>
  );
}
