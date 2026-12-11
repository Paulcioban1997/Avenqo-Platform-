"use client";

import React from "react";
import Link from "next/link";
import { Cable, CreditCard, Plug, Send, Webhook } from "lucide-react";
import type { LiveBiCopy } from "@/lib/i18n/live-bi-copy";

const STEPS: Array<{
  id: string;
  href: string;
  icon: typeof Plug;
  titleKey: keyof LiveBiCopy;
}> = [
  { id: "connect_software", href: "/connections", icon: Plug, titleKey: "setupStepConnectSoftware" },
  { id: "payment_system", href: "/connections", icon: CreditCard, titleKey: "setupStepPayment" },
  { id: "api_webhook", href: "/settings/live", icon: Webhook, titleKey: "setupStepApiWebhook" },
  { id: "manual_operation", href: "#live-manual-entry", icon: Send, titleKey: "setupStepManual" },
  { id: "compatible_connector", href: "/connections", icon: Cable, titleKey: "setupStepConnector" },
];

export function LiveSetupAssistant({
  copy,
  hasLiveSource,
  hasRealOps,
}: {
  copy: LiveBiCopy;
  hasLiveSource?: boolean;
  hasRealOps?: boolean;
}) {
  return (
    <section
      data-testid="live-setup-assistant"
      className="rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]"
    >
      <div className="space-y-1">
        <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{copy.setupAssistantTitle}</h3>
        <p className="text-xs text-slate-500 dark:text-slate-400">{copy.setupAssistantSubtitle}</p>
        {(hasLiveSource || hasRealOps) && (
          <p className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
            {hasRealOps ? copy.statusConnected : copy.statusIdle}
          </p>
        )}
      </div>
      <ol className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5">
        {STEPS.map((step, index) => {
          const Icon = step.icon;
          const isAnchor = step.href.startsWith("#");
          const content = (
            <>
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#0076FF]/10 text-[#0076FF]">
                <Icon size={14} aria-hidden />
              </span>
              <span className="min-w-0">
                <span className="block text-[10px] font-bold uppercase tracking-wide text-slate-400">
                  {index + 1}
                </span>
                <span className="block text-xs font-semibold text-slate-800 dark:text-slate-100">{copy[step.titleKey]}</span>
              </span>
            </>
          );
          const className =
            "flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-slate-50/80 p-3 transition hover:border-[#0076FF]/40 hover:bg-white dark:border-white/10 dark:bg-[#111D3D] dark:hover:bg-[#152347]";
          return (
            <li key={step.id}>
              {isAnchor ? (
                <a href={step.href} className={className}>
                  {content}
                </a>
              ) : (
                <Link href={step.href} className={className}>
                  {content}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
