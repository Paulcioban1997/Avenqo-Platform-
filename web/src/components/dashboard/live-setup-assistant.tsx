"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Cable, CheckCircle2, Copy, CreditCard, Plug, Send, Sparkles, Webhook } from "lucide-react";
import type { LiveBiCopy } from "@/lib/i18n/live-bi-copy";
import type { LiveOpsCopy } from "@/lib/i18n/live-ops-copy";
import { getAuthHeaders } from "@/lib/api-headers";

type MethodId = "connect_software" | "payment_system" | "api_webhook" | "manual_operation" | "compatible_connector";

const METHODS: Array<{
  id: MethodId;
  icon: typeof Plug;
  title: keyof LiveOpsCopy;
  description: keyof LiveOpsCopy;
}> = [
  { id: "connect_software", icon: Plug, title: "mSoftwareT", description: "mSoftwareD" },
  { id: "payment_system", icon: CreditCard, title: "mPaymentT", description: "mPaymentD" },
  { id: "api_webhook", icon: Webhook, title: "mApiT", description: "mApiD" },
  { id: "manual_operation", icon: Send, title: "mManualT", description: "mManualD" },
  { id: "compatible_connector", icon: Cable, title: "mConnectorT", description: "mConnectorD" },
];

interface CreatedSource {
  id: string;
  name: string;
  webhook_secret?: string | null;
}

export function LiveSetupAssistant({
  copy,
  ops,
  hasLiveSource,
  hasRealOps,
  isLive = false,
  canManage = true,
  canEnter = true,
  onRefresh,
  onTryDemo,
}: {
  copy: LiveBiCopy;
  ops: LiveOpsCopy;
  hasLiveSource?: boolean;
  hasRealOps?: boolean;
  isLive?: boolean;
  canManage?: boolean;
  canEnter?: boolean;
  onRefresh?: () => void;
  onTryDemo?: () => void;
}) {
  const [open, setOpen] = useState(true);
  const userToggled = useRef(false);
  const [step, setStep] = useState(0);
  const [method, setMethod] = useState<MethodId>("connect_software");
  const [sourceName, setSourceName] = useState("");
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<CreatedSource | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (hasRealOps && !userToggled.current) setOpen(false);
  }, [hasRealOps]);

  const createWebhook = async (event: React.FormEvent) => {
    event.preventDefault();
    const name = sourceName.trim();
    if (!name || creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const resp = await fetch("/api/v1/live/sources", {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ name, mode: "webhook_api", provider: "custom_webhook" }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      setCreated((await resp.json()) as CreatedSource);
      setSourceName("");
      onRefresh?.();
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Error");
    } finally {
      setCreating(false);
    }
  };

  const copySecret = async () => {
    if (!created?.webhook_secret) return;
    try {
      await navigator.clipboard.writeText(created.webhook_secret);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const stepLabels = [ops.stepChoose, ops.stepConnect, ops.stepVerify];
  const endpoint =
    created && typeof window !== "undefined" ? `${window.location.origin}/api/v1/live/webhooks/${created.id}` : "";
  const connectsViaConnections = method === "connect_software" || method === "payment_system" || method === "compatible_connector";

  return (
    <details
      data-testid="live-setup-assistant"
      open={open}
      onToggle={(event) => {
        const next = (event.target as HTMLDetailsElement).open;
        if (next !== open) {
          userToggled.current = true;
          setOpen(next);
        }
      }}
      className="rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]"
    >
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2">
        <Sparkles size={15} className="text-[#0076FF]" aria-hidden />
        <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{ops.wizardTitle}</h3>
        {(hasLiveSource || hasRealOps) && (
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
            isLive
              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
              : "bg-slate-200 text-slate-600 dark:bg-white/10 dark:text-slate-300"
          }`}>
            {isLive ? copy.statusConnected : hasRealOps ? copy.statusDelayed : copy.statusIdle}
          </span>
        )}
      </summary>

      <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">{ops.wizardIntro}</p>

      <ol className="mt-3 flex flex-wrap gap-1.5" aria-label={ops.wizardTitle}>
        {stepLabels.map((label, index) => (
          <li key={label}>
            <button
              type="button"
              onClick={() => setStep(index)}
              aria-current={step === index ? "step" : undefined}
              className={`inline-flex min-h-9 items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-bold ${
                step === index ? "bg-[#0076FF] text-white" : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-300"
              }`}
            >
              <span className="tabular-nums">{index + 1}</span>
              {label}
            </button>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <div className="mt-4 space-y-3">
          <h4 className="text-xs font-extrabold text-slate-700 dark:text-slate-200">{ops.methodsTitle}</h4>
          <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5">
            {METHODS.map(({ id, icon: Icon, title, description }) => {
              const selected = method === id;
              return (
                <li key={id}>
                  <button
                    type="button"
                    aria-pressed={selected}
                    onClick={() => {
                      setMethod(id);
                      setStep(1);
                    }}
                    className={`flex h-full w-full flex-col items-start gap-2 rounded-xl border p-3 text-start transition ${
                      selected
                        ? "border-[#0076FF] bg-[#0076FF]/5"
                        : "border-slate-200/80 bg-slate-50/80 hover:border-[#0076FF]/40 dark:border-white/10 dark:bg-[#111D3D]"
                    }`}
                  >
                    <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#0076FF]/10 text-[#0076FF]">
                      <Icon size={14} aria-hidden />
                    </span>
                    <span className="text-xs font-bold text-slate-900 dark:text-slate-100">{ops[title]}</span>
                    <span className="text-[11px] leading-snug text-slate-500 dark:text-slate-400">{ops[description]}</span>
                  </button>
                </li>
              );
            })}
          </ul>
          <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-[11px] font-semibold text-amber-800 dark:text-amber-200">
            {ops.fileNotLive}
          </p>
        </div>
      )}

      {step === 1 && (
        <div className="mt-4 space-y-3 text-xs">
          <h4 className="font-extrabold text-slate-700 dark:text-slate-200">
            {ops[METHODS.find((m) => m.id === method)!.title]}
          </h4>
          {connectsViaConnections && (
            <Link
              href="/connections"
              className="inline-flex min-h-10 items-center rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white"
            >
              {ops.openConnections}
            </Link>
          )}
          {method === "api_webhook" &&
            (canManage ? (
              <form onSubmit={createWebhook} className="space-y-2">
                <label className="block font-semibold text-slate-600 dark:text-slate-300">
                  {ops.sourceName}
                  <input
                    type="text"
                    value={sourceName}
                    maxLength={180}
                    onChange={(e) => setSourceName(e.target.value)}
                    className="mt-1 block w-full max-w-md rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 dark:border-white/10 dark:bg-[#111D3D]"
                  />
                </label>
                <button
                  type="submit"
                  disabled={creating || !sourceName.trim()}
                  className="inline-flex min-h-10 items-center rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white disabled:opacity-50"
                >
                  {ops.createWebhook}
                </button>
                {createError && <p className="font-semibold text-rose-600">{createError}</p>}
                {created?.webhook_secret && (
                  <div className="space-y-1.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3" data-testid="live-webhook-created">
                    <p className="font-semibold text-emerald-800 dark:text-emerald-200">{ops.secretOnce}</p>
                    <div className="flex flex-wrap items-center gap-2">
                      <code className="break-all rounded bg-white/70 px-2 py-1 font-mono text-[11px] dark:bg-black/30">
                        {created.webhook_secret}
                      </code>
                      <button
                        type="button"
                        onClick={() => void copySecret()}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-600/40 px-2 py-1 font-bold"
                      >
                        <Copy size={12} aria-hidden />
                        {copied ? <CheckCircle2 size={12} aria-hidden /> : null}
                        {ops.copy}
                      </button>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300">
                      {ops.endpointLabel}: <code className="break-all font-mono">{endpoint}</code>
                    </p>
                  </div>
                )}
              </form>
            ) : (
              <p className="font-semibold text-amber-700 dark:text-amber-300">{ops.needManage}</p>
            ))}
          {method === "manual_operation" &&
            (canEnter ? (
              <a
                href="#live-manual-entry"
                className="inline-flex min-h-10 items-center rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white"
              >
                {copy.quickOpTitle}
              </a>
            ) : (
              <p className="font-semibold text-amber-700 dark:text-amber-300">{ops.entryDenied}</p>
            ))}
          <div>
            <button
              type="button"
              onClick={() => setStep(2)}
              className="inline-flex min-h-9 items-center rounded-lg border border-slate-200 px-3 py-1.5 font-semibold dark:border-white/10"
            >
              {ops.stepVerify}
            </button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="mt-4 space-y-3 text-xs">
          <p
            className={`flex items-center gap-2 font-semibold ${
              isLive ? "text-emerald-600 dark:text-emerald-400" : "text-slate-600 dark:text-slate-300"
            }`}
          >
            <CheckCircle2 size={14} aria-hidden />
            {isLive ? ops.feedActive : hasRealOps ? copy.statusDelayed : ops.waitingFirstOp}
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onRefresh?.()}
              className="inline-flex min-h-10 items-center rounded-xl bg-[#0076FF] px-4 py-2 font-bold text-white"
            >
              {ops.checkConnection}
            </button>
            {!hasRealOps && onTryDemo && (
              <button
                type="button"
                onClick={onTryDemo}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-amber-400/50 px-4 py-2 font-bold text-amber-800 dark:text-amber-200"
              >
                <Sparkles size={13} aria-hidden />
                {ops.tryDemo}
              </button>
            )}
          </div>
        </div>
      )}
    </details>
  );
}
