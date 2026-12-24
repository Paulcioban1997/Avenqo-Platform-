"use client";

import { useState } from "react";
import { CheckCircle2, Copy, ExternalLink, KeyRound, Plug, Webhook, X, Zap } from "lucide-react";
import { apiFetch } from "@/lib/api-request";

export interface GuidedConnectorTarget {
  key: string;
  name: string;
  status: string;
  setup_mode?: "oauth_1click" | "api_key_guided" | "universal_webhook";
  guided_steps_fr?: string[];
  guided_steps_en?: string[];
  official_api?: string;
}

interface ProvisionedWebhook {
  source_id: string;
  webhook_path: string;
  signing_secret_once: string;
  signature_header: string;
}

export function GuidedConnectorWizard({
  connector,
  locale,
  onClose,
}: {
  connector: GuidedConnectorTarget;
  locale: string;
  onClose: () => void;
}) {
  const fr = locale.startsWith("fr");
  const initialMode = connector.setup_mode || "universal_webhook";
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [apiKey, setApiKey] = useState("");
  const [webhookData, setWebhookData] = useState<ProvisionedWebhook | null>(null);
  const [testOk, setTestOk] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const steps = fr
    ? (connector.guided_steps_fr ?? [
        `Activez le pont sécurisé pour ${connector.name}.`,
        "Copiez l'URL Webhook générée dans votre logiciel ou Zapier/Make.",
        "Cliquez sur Tester le signal pour confirmer la réception.",
      ])
    : (connector.guided_steps_en ?? [
        `Enable the secure bridge for ${connector.name}.`,
        "Copy the generated Webhook URL into your app or Zapier/Make.",
        "Click Test signal to confirm live delivery.",
      ]);

  const origin = typeof window !== "undefined" ? window.location.origin : "https://avenqo.ca";

  const copyText = async (txt: string) => {
    try {
      await navigator.clipboard.writeText(txt);
    } catch {
      /* ignore clipboard denied */
    }
  };

  const handleProvisionWebhook = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/live/universal-webhook/provision", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: `${connector.name} — Pont Universel`, provider: connector.key }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setError(body.detail || (fr ? "Impossible de créer le pont webhook." : "Unable to provision webhook."));
        return;
      }
      const data = (await res.json()) as ProvisionedWebhook;
      setWebhookData(data);
      setStep(2);
    } finally {
      setBusy(false);
    }
  };

  const handleTestWebhook = async () => {
    if (!webhookData) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/live/universal-webhook/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_id: webhookData.source_id }),
      });
      if (!res.ok) {
        setError(fr ? "Le signal test n'a pas abouti." : "Test signal failed.");
        return;
      }
      const body = (await res.json()) as { message?: string };
      setTestOk(body.message || (fr ? "Connexion vérifiée !" : "Connection verified!"));
      setStep(3);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={fr ? `Connecter ${connector.name} en 2 minutes` : `Connect ${connector.name} in 2 minutes`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg space-y-5 rounded-3xl border border-cyan-400/25 bg-white p-6 text-xs shadow-2xl dark:bg-[#08172c]"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3 dark:border-white/10">
          <div className="flex items-center gap-2.5">
            <div className="rounded-xl bg-cyan-500/20 p-2 text-cyan-500">
              {initialMode === "oauth_1click" ? (
                <Zap size={18} />
              ) : initialMode === "api_key_guided" ? (
                <KeyRound size={18} />
              ) : (
                <Webhook size={18} />
              )}
            </div>
            <div>
              <h3 className="text-base font-extrabold text-slate-900 dark:text-white">
                {fr ? `Connecter ${connector.name} en 2 minutes` : `Connect ${connector.name} in 2 minutes`}
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {initialMode === "oauth_1click"
                  ? fr ? "Parcours 1 clic (OAuth officiel)" : "1-click official OAuth"
                  : initialMode === "api_key_guided"
                    ? fr ? "Assistant clé API guidé en 3 étapes" : "Guided 3-step API key wizard"
                    : fr ? "Pont Universel sans code (Zapier / Make / API)" : "No-code Universal Bridge (Zapier / Make / API)"}
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1 hover:bg-slate-100 dark:hover:bg-white/10">
            <X size={16} />
          </button>
        </header>

        {/* Simple 3-step indicator */}
        <div className="grid grid-cols-3 gap-2 text-center text-[11px] font-bold">
          {[
            [1, fr ? "1. Préparer" : "1. Prepare"],
            [2, fr ? "2. Connecter" : "2. Connect"],
            [3, fr ? "3. Vérifié" : "3. Verified"],
          ].map(([n, lbl]) => (
            <div
              key={n}
              className={`rounded-xl py-1.5 ${
                step === n
                  ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white"
                  : step > (n as number)
                    ? "bg-emerald-500/20 text-emerald-600 dark:text-emerald-300"
                    : "bg-slate-100 text-slate-500 dark:bg-white/5"
              }`}
            >
              {lbl}
            </div>
          ))}
        </div>

        <ol className="space-y-2 rounded-2xl bg-slate-50 p-4 text-slate-700 dark:bg-slate-950/60 dark:text-slate-200">
          {steps.map((s, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full bg-cyan-500/20 text-[10px] font-bold text-cyan-600 dark:text-cyan-300">
                {idx + 1}
              </span>
              <span>{s}</span>
            </li>
          ))}
        </ol>

        {error && (
          <div className="rounded-xl border border-rose-400/35 bg-rose-500/10 p-3 text-rose-700 dark:text-rose-200">
            {error}
          </div>
        )}

        {step === 1 && (
          <div className="space-y-3">
            {connector.official_api?.startsWith("http") && (
              <a
                href={connector.official_api}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 font-semibold text-cyan-600 hover:underline dark:text-cyan-300"
              >
                <ExternalLink size={12} /> {fr ? `Ouvrir la documentation officielle ${connector.name}` : `Open official ${connector.name} docs`}
              </a>
            )}
            {initialMode === "api_key_guided" && (
              <div>
                <label className="mb-1 block font-bold text-slate-700 dark:text-slate-200">
                  {fr ? "Collez votre clé API (facultatif si vous utilisez le Pont Universel)" : "Paste your API key (or use Universal Bridge)"}
                </label>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value.trim())}
                  placeholder="sk_live_… / Bearer …"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 font-mono text-xs dark:border-white/15 dark:bg-slate-900"
                />
              </div>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleProvisionWebhook()}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2.5 font-bold text-white shadow"
            >
              <Plug size={15} />
              {busy
                ? fr ? "Création sécurisée…" : "Provisioning…"
                : fr ? "Générer mon URL de connexion en 1 clic" : "Generate my 1-click connection URL"}
            </button>
          </div>
        )}

        {step === 2 && webhookData && (
          <div className="space-y-3">
            <div className="rounded-xl border border-cyan-400/30 bg-cyan-500/5 p-3">
              <div className="mb-1 flex items-center justify-between font-bold text-cyan-700 dark:text-cyan-300">
                <span>URL Webhook AVENQO</span>
                <button type="button" onClick={() => void copyText(`${origin}${webhookData.webhook_path}`)} className="inline-flex items-center gap-1 hover:underline">
                  <Copy size={12} /> Copier
                </button>
              </div>
              <code className="block break-all text-[11px]">{`${origin}${webhookData.webhook_path}`}</code>
            </div>
            <div className="rounded-xl border border-amber-400/30 bg-amber-500/5 p-3">
              <div className="mb-1 flex items-center justify-between font-bold text-amber-700 dark:text-amber-300">
                <span>{fr ? "Secret de signature (affiché une seule fois)" : "Signing secret (shown once)"}</span>
                <button type="button" onClick={() => void copyText(webhookData.signing_secret_once)} className="inline-flex items-center gap-1 hover:underline">
                  <Copy size={12} /> Copier
                </button>
              </div>
              <code className="block break-all text-[11px]">{webhookData.signing_secret_once}</code>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleTestWebhook()}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 font-bold text-white"
            >
              <CheckCircle2 size={15} />
              {busy ? fr ? "Vérification…" : "Checking…" : fr ? "Tester le signal maintenant (0 crédit IA)" : "Test signal now (0 AI credits)"}
            </button>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4 text-center">
            <CheckCircle2 size={36} className="mx-auto text-emerald-400" />
            <p className="text-sm font-extrabold text-emerald-600 dark:text-emerald-300">
              {testOk || (fr ? "Pont Universel activé et vérifié !" : "Universal Bridge active and verified!")}
            </p>
            <button
              type="button"
              onClick={onClose}
              className="w-full rounded-xl bg-[#0076FF] px-4 py-2.5 font-bold text-white"
            >
              {fr ? "Terminer" : "Done"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
