"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getContractsUi } from "@/lib/i18n/contracts-ui-copy";

const REACHABLE = ["/settings", "/billing", "/credits", "/onboarding", "/team", "/employees", "/legal", "/support", "/data"];

type Access = {
  workspace_open?: boolean;
  activation_state?: string;
  trial_active?: boolean;
  trial_expired?: boolean;
  trial_days_remaining?: number;
  legacy_session?: boolean;
  invited_member?: boolean;
  contracts_path?: string;
  checkout_path?: string;
  post_trial_contracts?: { signed_count?: number; total_required?: number };
};

export function WorkspaceReadinessGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const copy = getContractsUi(locale).copy;
  const [access, setAccess] = useState<Access | null>(null);
  const [failed, setFailed] = useState(false);
  const reachable = REACHABLE.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));

  useEffect(() => {
    let cancelled = false;
    apiFetch("/api/v1/onboarding/workspace-access")
      .then(async (response) => {
        if (!response.ok) {
          if (!cancelled) setFailed(true);
          return;
        }
        const payload = await response.json();
        if (!cancelled) setAccess(payload);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [pathname]);

  const trialBanner =
    access?.trial_active && typeof access.trial_days_remaining === "number" ? (
      <div
        role="status"
        data-testid="trial-countdown-banner"
        className={`mb-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border px-4 py-2.5 text-xs ${
          access.trial_days_remaining <= 1
            ? "border-amber-400/45 bg-amber-500/15 text-amber-900 dark:text-amber-100"
            : "border-cyan-400/30 bg-cyan-500/10 text-cyan-950 dark:text-cyan-100"
        }`}
      >
        <span className="font-semibold">
          {isFr
            ? `Essai gratuit : ${access.trial_days_remaining} jour(s) restant(s)${
                access.trial_days_remaining <= 1 ? " — pensez à valider vos 3 contrats pour continuer sans interruption." : ""
              }`
            : `Free trial: ${access.trial_days_remaining} day(s) remaining${
                access.trial_days_remaining <= 1 ? " — validate your 3 contracts to continue without interruption." : ""
              }`}
        </span>
        <Link
          href={access.contracts_path || "/settings/contracts"}
          className="rounded-lg border border-current/25 px-2.5 py-1 text-[11px] font-bold hover:opacity-90"
        >
          {isFr ? "Voir mes contrats" : "View my contracts"}
        </Link>
      </div>
    ) : null;

  if (reachable || failed || !access || access.workspace_open || access.invited_member) {
    return (
      <>
        {trialBanner}
        {children}
      </>
    );
  }

  const expired = Boolean(access.trial_expired);
  const signedCount = access.post_trial_contracts?.signed_count ?? 0;
  const totalReq = access.post_trial_contracts?.total_required ?? 3;

  return (
    <section
      data-testid={expired ? "trial-expired-gate" : "contracts-gate"}
      className="mx-auto max-w-xl space-y-4 rounded-2xl border border-cyan-400/25 bg-white p-6 shadow-xl dark:bg-[#0B132B]"
    >
      <h2 className="text-lg font-bold text-slate-900 dark:text-white">
        {expired
          ? isFr
            ? "Votre essai gratuit de 7 jours est terminé"
            : "Your 7-day free trial has ended"
          : copy.gateTitle}
      </h2>
      <p className="text-sm leading-relaxed text-slate-700 dark:text-slate-200">
        {expired
          ? isFr
            ? `Finalisez votre abonnement et vos ${totalReq} contrats obligatoires (${signedCount}/${totalReq} validés) pour réactiver l'ensemble des fonctionnalités. Aucune donnée n'est supprimée ; vos exports, paramètres et l'annulation restent accessibles.`
            : `Finalize your subscription and all ${totalReq} mandatory contracts (${signedCount}/${totalReq} validated) to restore full access. No data is deleted; exports, settings, and cancellation remain available.`
          : copy.gateBody}
      </p>
      <div className="flex flex-wrap gap-2">
        <Link href={access.contracts_path || "/settings/contracts"} className="inline-flex h-9 items-center rounded-xl bg-[#0076FF] px-3 text-xs font-semibold text-white">
          {copy.gateContracts}
        </Link>
        <Link href={access.checkout_path || "/onboarding/checkout"} className="inline-flex h-9 items-center rounded-xl border border-slate-300 px-3 text-xs font-semibold text-slate-800 dark:border-white/15 dark:text-white">
          {copy.gateCheckout}
        </Link>
        <Link href="/data" className="inline-flex h-9 items-center rounded-xl border border-slate-300 px-3 text-xs font-semibold text-slate-800 dark:border-white/15 dark:text-white">
          {isFr ? "Exporter mes données" : "Export my data"}
        </Link>
      </div>
    </section>
  );
}
