"use client";

import React, { useState, useRef, useEffect } from "react";
import Image from "next/image";
import {
  Send,
  Mic,
  Sparkles,
  Calendar,
  Clock,
  Search,
  Bell,
  BarChart3,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  X,
  ChevronRight,
} from "lucide-react";
import type { AppTranslations } from "@/lib/i18n/app-dictionary";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { attendanceLabel } from "./crm-format";

interface Message {
  id: string;
  sender: "user" | "copilot";
  content: string;
  timestamp: string;
  action?: string;
  status?: "success" | "conflict" | "error";
  details?: unknown;
}

interface SpeechRecognitionResultLike {
  0?: { transcript?: string };
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  resultIndex?: number;
  results?: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort?: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;
type SpeechRecognitionWindow = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

const messageId = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;
const messageTimestamp = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

interface CRMCopilotPanelProps {
  t: AppTranslations;
  userName?: string;
  onAppointmentCreated?: () => void;
  onOpenAppointment?: () => void;
  onSelectAction?: (action: string) => void;
  onClose?: () => void;
  isFloating?: boolean;
}

export function CRMCopilotPanel({
  t,
  userName = "Utilisateur",
  onAppointmentCreated,
  onOpenAppointment,
  onClose,
  isFloating = false,
}: CRMCopilotPanelProps) {
  const { locale } = useLocale();
  const isSpanish = locale === "es";
  const isEnglish = locale.startsWith("en");
  const isRomanian = locale.startsWith("ro");
  const errorPrompt = t.copilot.errorPrompt?.trim() || (locale.startsWith("fr") ? "La demande n’a pas abouti. Aucune action n’est confirmée. Réessayez." : "The request did not complete. No action is confirmed. Please retry.");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Message[]>([
    {
      id: "welcome-1",
      sender: "copilot",
      content: isSpanish
          ? `${t.copilot.title}: ${userName}`
        : isRomanian
          ? `${t.copilot.title}: ${userName}`
        : isEnglish
          ? `${t.copilot.title}: ${userName}`
          : `${t.copilot.title}: ${userName}`,
      timestamp: messageTimestamp(),
    },
  ]);
  const pendingRequestRef = useRef<{ content: string; key: string } | null>(null);
  const sendLockRef = useRef(false);
  const [isThinking, setIsThinking] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [freeSlots, setFreeSlots] = useState<Array<{ date: string; start_time: string; end_time: string }>>([]);

  useEffect(() => {
    let active = true;
    void apiFetch("/api/v1/crm/assistant/slots?duration_minutes=60&days=2", { headers: getAuthHeaders() })
      .then(async (res) => {
        if (!res.ok) return;
        const data = (await res.json()) as { slots?: Array<{ date: string; start_time: string; end_time: string }> };
        if (active && Array.isArray(data.slots)) setFreeSlots(data.slots.slice(0, 4));
      })
      .catch(() => {
        /* ignore offline */
      });
    return () => {
      active = false;
    };
  }, []);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const recognitionGenerationRef = useRef(0);
  const dictationBaseRef = useRef("");
  const finalSegmentsRef = useRef(new Map<number, string>());
  const interimSegmentsRef = useRef(new Map<number, string>());
  const requestControllerRef = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const toggleDictation = () => {
    if (recognitionRef.current) {
      recognitionRef.current?.stop();
      return;
    }
    const { SpeechRecognition, webkitSpeechRecognition } = window as SpeechRecognitionWindow;
    const Recognition = SpeechRecognition || webkitSpeechRecognition;
    if (!Recognition) {
      setMessages((prev) => [...prev, {
        id: messageId("c"),
        sender: "copilot",
        content: isRomanian ? "Dictarea vocală nu este disponibilă în acest browser." : locale.startsWith("fr") ? "La dictée vocale n'est pas disponible dans ce navigateur." : "Voice dictation is not available in this browser.",
        timestamp: messageTimestamp(),
        status: "error",
      }]);
      return;
    }
    const recognition = new Recognition();
    const generation = ++recognitionGenerationRef.current;
    dictationBaseRef.current = input.trimEnd();
    finalSegmentsRef.current = new Map();
    interimSegmentsRef.current = new Map();
    recognition.lang = locale;
    recognition.interimResults = true;
    recognition.continuous = true;
    recognition.onstart = () => {
      if (generation === recognitionGenerationRef.current) setIsListening(true);
    };
    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      if (generation !== recognitionGenerationRef.current) return;
      const results = event.results;
      const firstChanged = typeof event.resultIndex === "number" && Number.isInteger(event.resultIndex)
        ? event.resultIndex
        : 0;
      for (let index = firstChanged; results && index < results.length; index += 1) {
        const result = results[index];
        const transcript = String(result?.[0]?.transcript ?? "").trim();
        if (!transcript) continue;
        if (result.isFinal) {
          if (!finalSegmentsRef.current.has(index)) finalSegmentsRef.current.set(index, transcript);
          interimSegmentsRef.current.delete(index);
        } else if (!finalSegmentsRef.current.has(index)) {
          interimSegmentsRef.current.set(index, transcript);
        }
      }
      const transcript = [...new Set([...finalSegmentsRef.current.keys(), ...interimSegmentsRef.current.keys()])]
        .sort((left, right) => left - right)
        .map((index) => finalSegmentsRef.current.get(index) ?? interimSegmentsRef.current.get(index) ?? "")
        .filter(Boolean)
        .join(" ");
      const base = dictationBaseRef.current;
      setInput(`${base}${base && transcript ? " " : ""}${transcript}`);
    };
    recognition.onerror = () => {
      if (generation === recognitionGenerationRef.current) setIsListening(false);
    };
    recognition.onend = () => {
      if (generation !== recognitionGenerationRef.current) return;
      const transcript = [...finalSegmentsRef.current.entries()]
        .sort(([left], [right]) => left - right)
        .map(([, text]) => text)
        .join(" ");
      const base = dictationBaseRef.current;
      setInput(`${base}${base && transcript ? " " : ""}${transcript}`);
      setIsListening(false);
      recognitionRef.current = null;
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      recognitionRef.current = null;
      setIsListening(false);
    }
  };

  const suggestedActions: Array<{ label: string; kind: "create" | "slots" | "clients" | "reminders" | "today" | "report"; icon: typeof Calendar }> = isSpanish
    ? [
        { label: "Crear una cita", kind: "create", icon: Calendar },
        { label: "Encontrar una franja libre", kind: "slots", icon: Clock },
        { label: "Buscar un cliente", kind: "clients", icon: Search },
        { label: "Enviar recordatorios", kind: "reminders", icon: Bell },
        { label: "Ver mis citas de hoy", kind: "today", icon: Calendar },
        { label: "Generar un informe", kind: "report", icon: BarChart3 },
      ]
    : isRomanian
      ? [
          { label: "Creează o programare", kind: "create", icon: Calendar },
          { label: "Găsește un interval liber", kind: "slots", icon: Clock },
          { label: "Caută un client", kind: "clients", icon: Search },
          { label: "Trimite mementouri", kind: "reminders", icon: Bell },
          { label: "Programările de astăzi", kind: "today", icon: Calendar },
          { label: "Generează un raport", kind: "report", icon: BarChart3 },
        ]
      : isEnglish
      ? [
          { label: "Create an appointment", kind: "create", icon: Calendar },
          { label: "Find an available slot", kind: "slots", icon: Clock },
          { label: "Search for a customer", kind: "clients", icon: Search },
          { label: "Send reminders", kind: "reminders", icon: Bell },
          { label: "View today's appointments", kind: "today", icon: Calendar },
          { label: "Generate a report", kind: "report", icon: BarChart3 },
        ]
      : [
          { label: "Créer un rendez-vous", kind: "create", icon: Calendar },
          { label: "Trouver un créneau libre", kind: "slots", icon: Clock },
          { label: "Rechercher un client", kind: "clients", icon: Search },
          { label: "Envoyer des rappels", kind: "reminders", icon: Bell },
          { label: "Voir mes rendez-vous aujourd'hui", kind: "today", icon: Calendar },
          { label: "Générer un rapport", kind: "report", icon: BarChart3 },
        ];

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isThinking]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      recognitionGenerationRef.current += 1;
      const recognition = recognitionRef.current;
      recognitionRef.current = null;
      if (recognition) {
        recognition.onresult = null;
        recognition.onend = null;
        recognition.onerror = null;
        recognition.onstart = null;
        recognition.abort?.();
      }
      requestControllerRef.current?.abort();
    };
  }, []);

  const appendMessage = (sender: "user" | "copilot", content: string) => {
    setMessages((prev) => [...prev, { id: messageId(sender), sender, content, timestamp: messageTimestamp() }]);
  };

  const handleQuickAction = async (action: { label: string; kind: "create" | "slots" | "clients" | "reminders" | "today" | "report" }) => {
    if (sendLockRef.current) return;
    sendLockRef.current = true;
    const french = locale.startsWith("fr");
    appendMessage("user", action.label);
    if (action.kind === "create") {
      onOpenAppointment?.();
      appendMessage("copilot", french
        ? "Le formulaire de rendez-vous est ouvert. Aucun rendez-vous n’est créé tant que vous ne l’enregistrez pas."
        : "The appointment form is open. Nothing is booked until you save it.");
      sendLockRef.current = false;
      return;
    }
    setIsThinking(true);
    try {
      const headers = getAuthHeaders();
      let content = french ? "La demande n’a pas abouti." : "The request did not complete.";
      if (action.kind === "today") {
        const start = new Date();
        start.setHours(0, 0, 0, 0);
        const end = new Date();
        end.setHours(23, 59, 59, 999);
        const response = await apiFetch(`/api/v1/crm/appointments?start_date=${encodeURIComponent(start.toISOString())}&end_date=${encodeURIComponent(end.toISOString())}`, { headers });
        const rows = await response.json();
        const count = Array.isArray(rows) ? rows.length : 0;
        content = french ? `${count} rendez-vous aujourd’hui dans le CRM de cette entreprise.` : `${count} appointments today in this company’s CRM.`;
      } else if (action.kind === "slots") {
        const day = new Date();
        const target = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
        const response = await apiFetch(`/api/v1/crm/availability/slots?target_date=${target}`, { headers });
        const payload = await response.json() as { count?: number; state?: string; available?: boolean };
        if (payload.state === "UNCONFIGURED") {
          content = french ? "Les horaires de cette entreprise ne sont pas configurés. Aucun créneau n’est proposé." : "This company’s business hours are not configured. No slot is offered.";
        } else {
          const count = typeof payload.count === "number" ? payload.count : 0;
          content = french ? `${count} créneau(x) libre(s) le ${target} pour cette entreprise.` : `${count} open slot(s) on ${target} for this company.`;
        }
      } else if (action.kind === "clients") {
        const response = await apiFetch("/api/v1/crm/clients?limit=20", { headers });
        const rows = await response.json();
        const names = Array.isArray(rows) ? rows.map((row) => (typeof row?.full_name === "string" ? row.full_name : "")).filter(Boolean).slice(0, 5) : [];
        const count = Array.isArray(rows) ? rows.length : 0;
        content = french
          ? `Le CRM de cette entreprise retourne ${count} client(s)${names.length ? ` : ${names.join(", ")}` : ""}.`
          : `This company’s CRM returns ${count} client(s)${names.length ? `: ${names.join(", ")}` : ""}.`;
      } else if (action.kind === "reminders") {
        const response = await apiFetch("/api/v1/crm/automations", { headers });
        const rows = await response.json();
        const count = Array.isArray(rows) ? rows.length : 0;
        const active = Array.isArray(rows) ? rows.filter((row) => row?.is_active).length : 0;
        content = french
          ? `Aucun rappel n’a été envoyé. Cette entreprise a ${count} automatisation(s), dont ${active} active(s).`
          : `No reminder was sent. This company has ${count} automation(s), ${active} active.`;
      } else {
        // Real AVENQO Central AI report grounded in authorized CRM context (never a static KPI echo)
        let convId = conversationId;
        if (!convId) {
          const convRes = await apiFetch("/api/v1/ai/chat/conversations", {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify({ title: french ? "Rapport CRM IA" : "CRM AI Report", locale }),
          });
          if (convRes.ok) {
            const convData = (await convRes.json()) as { id?: string };
            convId = convData.id ? String(convData.id) : null;
            if (convId) setConversationId(convId);
          }
        }
        if (convId) {
          const aiPrompt = french
            ? "Génère un véritable rapport CRM synthétique et actionnable à partir de nos données autorisées (clients, rendez-vous, taux de présence, relances prioritaires et prochaines actions recommandées). Ne te limite pas à répéter les chiffres."
            : "Generate an actionable CRM executive report grounded in our authorized data (clients, appointments, attendance, priority follow-ups, and recommended next actions). Do not merely echo raw KPIs.";
          const aiRes = await apiFetch(`/api/v1/ai/central/conversations/${encodeURIComponent(convId)}/messages`, {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
            body: JSON.stringify({ content: aiPrompt, locale, page_context: "/crm" }),
          });
          if (aiRes.ok) {
            const aiData = (await aiRes.json()) as { answer?: string };
            window.dispatchEvent(new Event("avenqo:ai-credits-updated"));
            if (typeof aiData.answer === "string" && aiData.answer.trim()) {
              content = aiData.answer.trim();
            } else {
              content = errorPrompt;
            }
          } else {
            content = french
              ? "L'assistant IA est temporairement indisponible pour générer ce rapport complet. Réessayez dans un instant."
              : "The AI assistant is temporarily unavailable to generate this report. Please retry shortly.";
          }
        } else {
          content = errorPrompt;
        }
      }
      appendMessage("copilot", content);
    } catch {
      appendMessage("copilot", errorPrompt);
    } finally {
      if (mountedRef.current) setIsThinking(false);
      sendLockRef.current = false;
    }
  };

  const handleSendMessage = async (textToSend?: string) => {
    const query = (textToSend || input).trim();
    if (!query || sendLockRef.current) return;
    sendLockRef.current = true;
    const pendingRequest = pendingRequestRef.current?.content === query
      ? pendingRequestRef.current
      : { content: query, key: crypto.randomUUID() };
    pendingRequestRef.current = pendingRequest;
    const controller = new AbortController();
    requestControllerRef.current = controller;
    const timeout = window.setTimeout(() => {
      controller.abort();
    }, 45_000);

    const userMsg: Message = {
      id: messageId("u"),
      sender: "user",
      content: query,
      timestamp: messageTimestamp(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setIsThinking(true);

    try {
      let activeConversationId = conversationId;
      if (!activeConversationId) {
        const conversationResponse = await apiFetch("/api/v1/ai/chat/conversations", {
          method: "POST",
          headers: { "Content-Type": "application/json", ...getAuthHeaders() },
          body: JSON.stringify({ title: query.slice(0, 54) }),
          signal: controller.signal,
        });
        if (!conversationResponse.ok) throw new Error("Conversation creation failed");
        const conversation = await conversationResponse.json();
        activeConversationId = conversation.id;
        setConversationId(activeConversationId);
      }

      const res = await apiFetch(`/api/v1/ai/central/conversations/${activeConversationId}/messages`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": pendingRequest.key,
          ...getAuthHeaders(),
        },
        body: JSON.stringify({
          content: query,
          locale,
          page_context: "/crm",
        }),
        signal: controller.signal,
      });

      if (res.ok) {
        const data = await res.json();
        const answer = typeof data.answer === "string" ? data.answer.trim() : "";
        const outcomes: Array<{ tool_name?: string; tool?: string; success?: boolean; confirmed?: boolean; error?: string; data?: { error?: string } }> = Array.isArray(data.tool_outcomes) ? data.tool_outcomes : [];
        const bookingTools = ["create_appointment", "update_appointment", "cancel_appointment", "book_appointment"];
        const fakeBookingClaim = outcomes.some((outcome) => bookingTools.includes(outcome.tool_name ?? outcome.tool ?? "") && outcome.success && !outcome.confirmed);
        const confirmedBooking = outcomes.some((outcome) => outcome.success && outcome.confirmed && bookingTools.includes(outcome.tool_name ?? outcome.tool ?? ""));
        const toolError = outcomes.find((outcome) => !outcome.success)?.data?.error || outcomes.find((outcome) => outcome.error)?.error;
        if ((answer && !fakeBookingClaim) || confirmedBooking) pendingRequestRef.current = null;
        const copilotMsg: Message = {
          id: messageId("c"),
          sender: "copilot",
          content: fakeBookingClaim
            ? errorPrompt
            : (answer || (typeof toolError === "string" ? toolError : errorPrompt)),
          timestamp: messageTimestamp(),
          status: fakeBookingClaim ? "error" : (data.status === "success" || answer ? "success" : "error"),
          details: data,
        };
        setMessages((prev) => [...prev, copilotMsg]);

        // Auto-refresh calendar and KPIs if appointment created
        if (confirmedBooking) {
          onAppointmentCreated?.();
        }
      } else {
        const copilotMsg: Message = {
          id: messageId("c"),
          sender: "copilot",
          content: errorPrompt,
          timestamp: messageTimestamp(),
          status: "error",
        };
        setMessages((prev) => [...prev, copilotMsg]);
      }
    } catch {
      if (!mountedRef.current) return;
      const copilotMsg: Message = {
        id: messageId("c"),
        sender: "copilot",
          content: errorPrompt,
        timestamp: messageTimestamp(),
        status: "error",
      };
      setMessages((prev) => [...prev, copilotMsg]);
    } finally {
      window.clearTimeout(timeout);
      if (requestControllerRef.current === controller) requestControllerRef.current = null;
      sendLockRef.current = false;
      if (mountedRef.current) setIsThinking(false);
    }
  };

  return (
    <aside
      className={`flex flex-col bg-white dark:bg-[#0B132B] border-l border-slate-200/80 dark:border-white/[0.08] transition-all duration-200 ${
        isFloating
          ? "fixed right-0 top-16 bottom-0 w-80 sm:w-96 z-40 shadow-2xl"
          : "w-80 xl:w-96 shrink-0 h-[calc(100vh-5rem)] sticky top-20 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm dark:shadow-none"
      }`}
    >
      {/* COPILOT HEADER */}
      <div className="p-4 border-b border-slate-200/80 dark:border-white/[0.08] flex items-center justify-between bg-slate-50/50 dark:bg-white/[0.02] rounded-t-2xl">
        <div className="flex items-center gap-3">
          <div className="relative">
            <Image
              src="/brand/avenqo-icon.png"
              alt={t.copilot.title}
              width={34}
              height={34}
              className="rounded-xl object-contain shadow-xs shadow-blue-500/25"
            />
            <span className="absolute -bottom-0.5 -right-0.5 flex h-2.5 w-2.5">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500 border border-white dark:border-[#0B132B]" />
            </span>
          </div>
          <div>
            <div className="font-extrabold text-sm text-slate-900 dark:text-white tracking-tight flex items-center gap-1.5">
              <span>{t.copilot.title}</span>
              <Sparkles className="w-3.5 h-3.5 text-[#00D4FF]" />
            </div>
            <div className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 inline-block" />
              <span>{t.copilot.statusActive}</span>
            </div>
          </div>
        </div>

        {onClose && (
          <button
            onClick={onClose}
            className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-white/[0.06] transition"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* CHAT MESSAGES AREA */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
        {/* SUGGESTED ACTIONS PILLS */}
        <div className="space-y-1.5 pb-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 dark:text-slate-500 px-1">
            {t.commandPalette.actionsGroup}
          </div>
          <div className="grid grid-cols-1 gap-1.5">
            {suggestedActions.map((act, idx) => {
              const Icon = act.icon;
              return (
                <button
                  key={idx}
                  onClick={() => void handleQuickAction(act)}
                  className="flex items-center justify-between px-3 py-2 rounded-xl bg-slate-100/80 dark:bg-white/[0.04] hover:bg-blue-50 dark:hover:bg-blue-950/40 text-slate-700 dark:text-[#94A3B8] hover:text-[#0076FF] dark:hover:text-[#00D4FF] border border-slate-200/50 dark:border-white/[0.04] transition group text-left"
                >
                  <div className="flex items-center gap-2 truncate">
                    <Icon className="w-3.5 h-3.5 text-slate-400 group-hover:text-[#0076FF] dark:group-hover:text-[#00D4FF] shrink-0" />
                    <span className="text-[11px] font-medium truncate">{act.label}</span>
                  </div>
                  <ChevronRight className="w-3 h-3 text-slate-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
                </button>
              );
            })}
          </div>
        </div>

        <div className="border-t border-slate-200/60 dark:border-white/[0.06] my-2" />

        {/* MESSAGES */}
        {messages.map((m) => (
          <div
            key={m.id}
            className={`flex flex-col ${m.sender === "user" ? "items-end" : "items-start"} space-y-1 animate-in fade-in duration-200`}
          >
            <div
              role={m.status === "error" ? "alert" : undefined}
              className={`max-w-[90%] p-3 rounded-2xl ${
                m.sender === "user"
                  ? "bg-gradient-to-r from-[#0076FF] to-[#005bd3] text-white rounded-br-xs shadow-xs"
                  : "bg-slate-100 dark:bg-[#111D3D] text-slate-800 dark:text-[#F4F7FB] border border-slate-200/60 dark:border-white/[0.06] rounded-bl-xs"
              }`}
            >
              <p className="whitespace-pre-line leading-relaxed text-[11px]">{m.content}</p>

              {/* SPECIAL ACTION BADGES */}
              {m.action === "appointment_created" && (
                <div className="mt-2.5 p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-700 dark:text-emerald-400 flex items-center gap-2">
                  <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                  <span className="text-[10px] font-bold">{t.integrations.googleCalendarConnected}</span>
                </div>
              )}
              {m.status === "conflict" && (
                <div className="mt-2.5 p-2 rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-700 dark:text-amber-400 flex items-center gap-2">
                  <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                  <span className="text-[10px] font-bold">{t.crm.actions.mutationError}</span>
                </div>
              )}
            </div>
            <span className="text-[9px] text-slate-400 px-1">{m.timestamp}</span>
          </div>
        ))}

        {isThinking && (
          <div className="flex items-center gap-2 text-slate-400 dark:text-slate-500 p-2 text-[11px] animate-pulse">
            <RefreshCw className="w-3.5 h-3.5 animate-spin text-[#0076FF]" />
            <span>{isSpanish ? "Verificando disponibilidad y ejecutando..." : isRomanian ? "Se verifică disponibilitatea și se execută..." : isEnglish ? "Checking availability and executing..." : "Vérification des disponibilités & exécution..."}</span>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* FREE SLOTS SUGGESTION (0 AI credit deterministic) */}
      {freeSlots.length > 0 && (
        <div className="mx-3 mt-2.5 rounded-xl border border-cyan-400/25 bg-cyan-500/10 p-2.5 text-[11px]">
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="flex items-center gap-1 font-bold text-cyan-800 dark:text-cyan-200">
              <Clock className="h-3.5 w-3.5" />
              {isEnglish ? "Free slots available" : isRomanian ? "Intervale libere" : "Créneaux libres détectés"}
            </span>
            <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[9px] font-bold text-emerald-700 dark:text-emerald-300">
              0 crédit IA
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {freeSlots.map((slot) => (
              <button
                key={`${slot.date}-${slot.start_time}`}
                type="button"
                onClick={() => onOpenAppointment?.()}
                className="rounded-lg border border-cyan-400/35 bg-white/80 px-2 py-1 text-[10px] font-bold text-slate-900 hover:bg-cyan-500/20 dark:bg-slate-900/70 dark:text-white"
              >
                {slot.date.slice(5)} · {slot.start_time}–{slot.end_time}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* INPUT AREA */}
      <div className="p-3 border-t border-slate-200/80 dark:border-white/[0.08] bg-slate-50/40 dark:bg-white/[0.02] rounded-b-2xl">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSendMessage();
          }}
          className="relative flex items-center"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={isSpanish ? "Haz una pregunta o escribe un comando..." : isRomanian ? "Pune o întrebare sau introdu o comandă..." : isEnglish ? "Ask a question or enter a command..." : "Posez-moi une question ou donnez une commande..."}
            disabled={isThinking}
            className="w-full pl-3 pr-10 py-2.5 text-xs rounded-xl bg-white dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08] text-slate-900 dark:text-white placeholder-slate-400 focus:outline-hidden focus:ring-2 focus:ring-[#0076FF] transition"
          />
          <button
            type="button"
            onClick={toggleDictation}
            disabled={isThinking}
            className={`absolute right-10 p-1.5 rounded-lg transition ${isListening ? "bg-red-500 text-white animate-pulse" : "text-slate-500 hover:bg-slate-100 dark:hover:bg-white/[0.08]"}`}
            title={isListening ? (isRomanian ? "Oprește dictarea" : isEnglish ? "Stop dictation" : "Arrêter la dictée") : (isRomanian ? "Dictează o comandă" : isEnglish ? "Dictate a command" : "Dicter une commande")}
            aria-label={isListening ? (isRomanian ? "Oprește dictarea" : isEnglish ? "Stop dictation" : "Arrêter la dictée") : (isRomanian ? "Dictează o comandă" : isEnglish ? "Dictate a command" : "Dicter une commande")}
          >
            <Mic className="w-3.5 h-3.5" />
          </button>
          <button
            type="submit"
            disabled={!input.trim() || isThinking}
            className="absolute right-1.5 p-1.5 rounded-lg bg-gradient-to-r from-[#0076FF] to-[#00D4FF] text-white disabled:opacity-40 hover:opacity-90 transition shadow-xs"
            title={t.copilot.sendButton}
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
        <div className="mt-1.5 text-center text-[9px] text-slate-400 dark:text-slate-500">
          {t.copilot.activeSourcesLabel}
        </div>
      </div>
    </aside>
  );
}
