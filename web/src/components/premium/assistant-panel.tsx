"use client";

import React, { useEffect, useRef, useState } from "react";
import { BarChart3, ChevronRight, LineChart, Maximize2, PanelRightClose, Send, ShieldCheck, Sparkles, TriangleAlert, Lightbulb, FileText } from "lucide-react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { premiumCopy } from "./premium-copy";

interface Message {
  id: string;
  sender: "user" | "assistant";
  content: string;
  sourceName?: string;
  failed?: boolean;
}

const ACTION_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  sales: BarChart3,
  forecast: LineChart,
  anomalies: TriangleAlert,
  quality: ShieldCheck,
  actions: Lightbulb,
  report: FileText,
};

/**
 * Contextual AI assistant docked beside the dashboard. It talks to the same IA Central endpoints
 * as the full assistant drawer; the company comes from the server-side session, never from this component.
 */
export function AssistantPanel({
  locale,
  firstName,
  activeRoute,
  errorText,
  onOpenFull,
  onCollapse,
}: {
  locale: string;
  firstName: string;
  activeRoute: string;
  errorText: string;
  onOpenFull: () => void;
  onCollapse: () => void;
}) {
  const copy = premiumCopy(locale);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const conversationRef = useRef<string | null>(null);
  const pendingRef = useRef<{ content: string; key: string } | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, thinking]);

  async function send(text: string) {
    const query = text.trim();
    if (!query || thinking) return;
    const pending = pendingRef.current?.content === query ? pendingRef.current : { content: query, key: crypto.randomUUID() };
    pendingRef.current = pending;
    setMessages((previous) => [...previous, { id: crypto.randomUUID(), sender: "user", content: query }]);
    setInput("");
    setThinking(true);
    try {
      const headers = { "Content-Type": "application/json", ...getAuthHeaders() };
      if (conversationRef.current === null) {
        const created = await apiFetch("/api/v1/ai/chat/conversations", {
          method: "POST",
          headers,
          body: JSON.stringify({ title: query.slice(0, 54), locale }),
        });
        if (!created.ok) throw new Error("conversation");
        conversationRef.current = (await created.json()).id;
      }
      const response = await apiFetch(`/api/v1/ai/central/conversations/${conversationRef.current}/messages`, {
        method: "POST",
        headers: { ...headers, "Idempotency-Key": pending.key },
        body: JSON.stringify({ content: query, locale, page_context: activeRoute }),
      });
      if (!response.ok) throw new Error("answer");
      const data = await response.json();
      pendingRef.current = null;
      window.dispatchEvent(new Event("avenqo:ai-credits-updated"));
      const outcomes: Array<{ success?: boolean; error?: string; data?: { error?: string } }> = Array.isArray(data.tool_outcomes) ? data.tool_outcomes : [];
      const toolError = outcomes.find((outcome) => !outcome.success)?.error || outcomes.find((outcome) => outcome.data?.error)?.data?.error;
      const answer = (typeof data.answer === "string" && data.answer.trim()) || (typeof toolError === "string" ? toolError : errorText);
      setMessages((previous) => [...previous, {
        id: crypto.randomUUID(),
        sender: "assistant",
        content: answer,
        sourceName: data.grounded_source && data.status === "success" ? String(data.grounded_source) : undefined,
      }]);
    } catch (error) {
      setMessages((previous) => [...previous, {
        id: crypto.randomUUID(),
        sender: "assistant",
        content: error instanceof ApiRequestError && error.publicMessage ? error.publicMessage : errorText,
        failed: true,
      }]);
    } finally {
      setThinking(false);
    }
  }

  return (
    <section aria-label={copy.assistantTitle} data-testid="assistant-panel" className="pw-card flex h-full min-h-0 flex-col overflow-hidden">
      <div className="flex items-center gap-2 border-b border-(--pw-border-soft) px-3 py-2.5">
        <span className="flex size-8 items-center justify-center rounded-lg bg-[linear-gradient(135deg,var(--pw-primary),var(--pw-accent))] text-white shadow-[0_0_16px_-2px_var(--pw-primary)]">
          <Sparkles className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1 leading-tight">
          <h2 className="truncate text-[13px] font-bold text-(--pw-text)">{copy.assistantTitle}</h2>
          <p className="text-[10px] font-semibold text-(--pw-positive)">{copy.assistantSubtitle}</p>
        </div>
        <button type="button" onClick={onOpenFull} aria-label={copy.assistantOpenFull} title={copy.assistantOpenFull} className="rounded-md p-1.5 text-(--pw-muted) hover:bg-(--pw-chip) hover:text-(--pw-text)">
          <Maximize2 className="size-3.5" aria-hidden="true" />
        </button>
        <button type="button" onClick={onCollapse} aria-label={copy.assistantCollapse} title={copy.assistantCollapse} className="rounded-md p-1.5 text-(--pw-muted) hover:bg-(--pw-chip) hover:text-(--pw-text)">
          <PanelRightClose className="size-3.5 rtl:rotate-180" aria-hidden="true" />
        </button>
      </div>

      <div className="pw-scroll min-h-0 flex-1 space-y-2.5 overflow-y-auto px-3 py-3" aria-live="polite">
        <div className="flex gap-2">
          <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-(--pw-chip) text-(--pw-accent)"><Sparkles className="size-3" aria-hidden="true" /></span>
          <p className="rounded-xl rounded-ss-sm bg-(--pw-chip) px-3 py-2 text-[11px] leading-relaxed text-(--pw-text)">{copy.assistantGreeting(firstName)}</p>
        </div>

        {messages.length === 0 && (
          <ul className="space-y-1.5">
            {copy.quickActions.map((action) => {
              const Icon = ACTION_ICONS[action.id] ?? Sparkles;
              return (
                <li key={action.id}>
                  <button
                    type="button"
                    onClick={() => void send(action.prompt)}
                    disabled={thinking}
                    className="flex w-full items-center gap-2 rounded-lg border border-(--pw-border-soft) bg-[color-mix(in_srgb,var(--pw-surface)_70%,transparent)] px-2.5 py-2 text-start text-[11px] font-semibold text-(--pw-text) transition-colors hover:border-(--pw-border) hover:bg-(--pw-chip) disabled:opacity-60"
                  >
                    <Icon className="size-3.5 shrink-0 text-(--pw-accent)" />
                    <span className="min-w-0 flex-1">{action.label}</span>
                    <ChevronRight className="size-3.5 shrink-0 text-(--pw-muted) rtl:rotate-180" aria-hidden="true" />
                  </button>
                </li>
              );
            })}
          </ul>
        )}

        {messages.map((message) => (
          <div key={message.id} className={message.sender === "user" ? "flex justify-end" : "flex gap-2"}>
            {message.sender === "assistant" && (
              <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-(--pw-chip) text-(--pw-accent)"><Sparkles className="size-3" aria-hidden="true" /></span>
            )}
            <div className={`max-w-[88%] whitespace-pre-wrap rounded-xl px-3 py-2 text-[11px] leading-relaxed ${message.sender === "user" ? "rounded-ee-sm bg-(--pw-primary) text-white" : message.failed ? "rounded-ss-sm bg-[color-mix(in_srgb,var(--pw-warning)_14%,transparent)] text-(--pw-text)" : "rounded-ss-sm bg-(--pw-chip) text-(--pw-text)"}`}>
              {message.content}
              {message.sourceName && <p className="mt-1.5 border-t border-(--pw-border-soft) pt-1 text-[9.5px] text-(--pw-muted)">{copy.assistantSource} : {message.sourceName}</p>}
            </div>
          </div>
        ))}
        {thinking && <p role="status" className="ps-8 text-[10.5px] text-(--pw-muted) motion-safe:animate-pulse">{copy.assistantThinking}</p>}
        <div ref={endRef} />
      </div>

      <form
        className="flex items-center gap-2 border-t border-(--pw-border-soft) p-2.5"
        onSubmit={(event) => {
          event.preventDefault();
          void send(input);
        }}
      >
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder={copy.assistantPlaceholder}
          aria-label={copy.assistantPlaceholder}
          maxLength={2000}
          className="h-9 min-w-0 flex-1 rounded-lg border border-(--pw-border) bg-[color-mix(in_srgb,var(--pw-canvas)_60%,transparent)] px-3 text-[11px] text-(--pw-text) placeholder:text-(--pw-faint) focus-visible:outline-2 focus-visible:outline-(--pw-accent)"
        />
        <button
          type="submit"
          disabled={thinking || !input.trim()}
          aria-label={copy.assistantSend}
          className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-(--pw-primary) text-white shadow-[0_0_16px_-4px_var(--pw-primary)] disabled:opacity-50"
        >
          <Send className="size-4 rtl:-scale-x-100" aria-hidden="true" />
        </button>
      </form>
    </section>
  );
}
