"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BarChart3, FileText, Lightbulb, ScanSearch, Send, ShieldCheck, Sparkles, TrendingUp, X } from "lucide-react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { EiCard, EiPlate } from "./cosmic-primitives";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  failed?: boolean;
}

/**
 * Contextual assistant for the module. It talks to the real Central AI endpoints (the answer is produced
 * server-side from the tenant's authorised data) and never shows a presence indicator it cannot verify.
 */
export function EiAssistantPanel({ onClose, pageContext }: { onClose?: () => void; pageContext: string }) {
  const { locale, c, shared } = useEiCopy();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const conversation = useRef<string | null>(null);
  const logRef = useRef<HTMLDivElement | null>(null);

  const prompts = [
    { text: c.promptSales, icon: BarChart3 },
    { text: c.promptForecast, icon: TrendingUp },
    { text: c.promptAnomalies, icon: ScanSearch },
    { text: c.promptQuality, icon: ShieldCheck },
    { text: c.promptActions, icon: Lightbulb },
    { text: c.promptReport, icon: FileText },
  ];

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [messages, thinking]);

  const send = useCallback(
    async (raw: string) => {
      const content = raw.trim();
      if (!content || thinking) return;
      setMessages((current) => [...current, { id: crypto.randomUUID(), role: "user", content }]);
      setInput("");
      setThinking(true);
      try {
        let conversationId = conversation.current;
        if (!conversationId) {
          const created = await apiFetch("/api/v1/ai/chat/conversations", { method: "POST", body: JSON.stringify({ title: content.slice(0, 54), locale }) });
          const body = await created.json();
          conversationId = String(body.id);
          conversation.current = conversationId;
        }
        const response = await apiFetch(`/api/v1/ai/central/conversations/${encodeURIComponent(conversationId)}/messages`, {
          method: "POST",
          headers: { "Idempotency-Key": crypto.randomUUID() },
          body: JSON.stringify({ content, locale, page_context: pageContext }),
        });
        const data = await response.json();
        window.dispatchEvent(new Event("avenqo:ai-credits-updated"));
        const answer = typeof data.answer === "string" ? data.answer.trim() : "";
        setMessages((current) => [...current, { id: crypto.randomUUID(), role: "assistant", content: answer || c.assistantError, failed: !answer }]);
      } catch (error) {
        const exhausted = error instanceof ApiRequestError && error.category === "subscription_error";
        setMessages((current) => [...current, { id: crypto.randomUUID(), role: "assistant", content: exhausted ? shared.creditsExhausted : c.assistantError, failed: true }]);
      } finally {
        setThinking(false);
      }
    },
    [c.assistantError, locale, pageContext, shared.creditsExhausted, thinking],
  );

  return (
    <EiCard as="div" role="complementary" className="ei-assistant" aria-label={shared.assistantTitle} data-testid="ei-assistant" style={{ padding: "0.9rem" }}>
      <div className="flex items-center gap-3">
        <EiPlate icon={Sparkles} tone="blue" />
        <div className="min-w-0 flex-1">
          <h3 className="ei-card-title">{shared.assistantTitle}</h3>
          <p className="ei-card-sub">{c.assistantContext}</p>
        </div>
        {onClose ? (
          <button type="button" className="ei-btn" onClick={onClose} aria-label={c.closeAssistant} style={{ minHeight: "2.25rem", padding: "0.35rem" }}>
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <div ref={logRef} className="ei-scroll flex min-h-0 flex-1 flex-col gap-2.5" role="log" aria-live="polite" style={{ maxHeight: "22rem" }}>
        <div className="rounded-xl border px-3 py-2.5 text-xs" style={{ borderColor: "var(--ei-line-soft)", background: "color-mix(in srgb, var(--ei-primary) 10%, transparent)", lineHeight: 1.5 }}>
          {c.assistantGreeting}
        </div>
        {messages.map((message) => (
          <div
            key={message.id}
            className="rounded-xl px-3 py-2 text-xs"
            data-role={message.role}
            style={{
              alignSelf: message.role === "user" ? "flex-end" : "stretch",
              maxWidth: message.role === "user" ? "92%" : "100%",
              whiteSpace: "pre-wrap",
              overflowWrap: "anywhere",
              lineHeight: 1.5,
              border: "1px solid var(--ei-line-soft)",
              background: message.role === "user" ? "color-mix(in srgb, var(--ei-primary) 26%, transparent)" : message.failed ? "color-mix(in srgb, var(--ei-rose) 10%, transparent)" : "color-mix(in srgb, var(--ei-text) 4%, transparent)",
            }}
          >
            {message.content}
          </div>
        ))}
        {thinking ? (
          <div className="text-xs ei-muted" role="status">
            {shared.thinking}
          </div>
        ) : null}
      </div>

      <div className="flex flex-col gap-1.5" data-testid="ei-prompts">
        {prompts.map(({ text, icon: Icon }) => (
          <button key={text} type="button" className="ei-prompt" disabled={thinking} onClick={() => void send(text)}>
            <Icon className="h-4 w-4 flex-none" style={{ color: "var(--ei-accent)" }} aria-hidden="true" />
            <span className="min-w-0 flex-1">{text}</span>
          </button>
        ))}
      </div>

      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void send(input);
        }}
      >
        <input className="ei-input" value={input} onChange={(event) => setInput(event.target.value)} placeholder={c.askPlaceholder} aria-label={c.askPlaceholder} maxLength={2000} disabled={thinking} />
        <button type="submit" className="ei-btn" data-variant="primary" disabled={thinking || !input.trim()} aria-label={c.send} style={{ padding: "0.35rem 0.7rem" }}>
          <Send className="h-4 w-4 rtl:-scale-x-100" aria-hidden="true" />
        </button>
      </form>
    </EiCard>
  );
}
