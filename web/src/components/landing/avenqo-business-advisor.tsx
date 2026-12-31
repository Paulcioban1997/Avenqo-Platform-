"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Bot, Calculator, Minimize2, Send, Sparkles, X } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";

type Msg = { role: "assistant" | "user"; text: string; links?: { label: string; href: string }[] };

function AvenqoRobotAvatar() {
  return (
    <svg viewBox="0 0 48 48" className="w-9 h-9 shrink-0" aria-hidden="true">
      <defs>
        <linearGradient id="avRobotBg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#06b6d4" />
          <stop offset="100%" stopColor="#6366f1" />
        </linearGradient>
      </defs>
      <circle cx="24" cy="24" r="22" fill="url(#avRobotBg)" opacity="0.22" />
      <rect x="11" y="13" width="26" height="22" rx="9" fill="#0b1530" stroke="#38bdf8" strokeWidth="2" />
      <rect x="15" y="18" width="18" height="9" rx="4.5" fill="#061229" />
      <circle cx="20" cy="22.5" r="2.2" fill="#22d3ee" />
      <circle cx="28" cy="22.5" r="2.2" fill="#a78bfa" />
      <line x1="24" y1="8" x2="24" y2="13" stroke="#38bdf8" strokeWidth="2" />
      <circle cx="24" cy="7" r="2.2" fill="#22d3ee" />
      <path d="M19 30 Q24 33 29 30" stroke="#38bdf8" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    </svg>
  );
}

const WELCOME_FR =
  "Bonjour ! Je suis votre assistant AVENQO. Dans quel secteur votre entreprise exerce-t-elle ses activités ? Découvrez comment notre intelligence artificielle peut vous aider à optimiser vos opérations, analyser vos données et simplifier votre gestion quotidienne.";
const WELCOME_EN =
  "Hello! I'm your AVENQO advisor. Which industry does your business operate in? Discover how our AI helps optimize operations, analyze data and simplify daily management.";

function renderInlineBold(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={idx} className="font-semibold text-white">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    ),
  );
}

export function AvenqoBusinessAdvisor() {
  const { locale } = useLocale();
  const isEn = locale.startsWith("en");
  const [open, setOpen] = useState(false);
  const [showSim, setShowSim] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<Msg[]>([{ role: "assistant", text: isEn ? WELCOME_EN : WELCOME_FR }]);

  // Illustrative ROI Simulator state (clearly labeled simulation!)
  const [units, setUnits] = useState(25);
  const [costPerUnit, setCostPerUnit] = useState(4500);
  const [reductionPct, setReductionPct] = useState(3);
  const [adminHours, setAdminHours] = useState(20);
  const [hourlyRate, setHourlyRate] = useState(35);
  const [planPrice, setPlanPrice] = useState<number>(199.99);

  const fuelSavings = units * costPerUnit * (reductionPct / 100);
  const timeValue = adminHours * hourlyRate;
  const netMonthly = fuelSavings + timeValue - planPrice;
  const netAnnual = netMonthly * 12;

  const sendMessage = async (text: string) => {
    const clean = text.trim();
    if (!clean || busy) return;
    setMessages((prev) => [...prev, { role: "user", text: clean }]);
    setInput("");
    setBusy(true);
    try {
      const res = await fetch("/api/v1/public/business-advisor/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: clean, locale, turn: Math.min(20, messages.length + 1) }),
      });
      if (!res.ok) throw new Error("unavailable");
      const data = await res.json();
      setMessages((prev) => [...prev, { role: "assistant", text: data.reply, links: data.links }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: isEn
            ? "AVENQO supports 54 sectors, 11 ERP modules and a 7-day free trial with no automatic charge. Explore /pricing or /signup."
            : "AVENQO couvre 54 secteurs, 11 modules ERP et un essai gratuit de 7 jours sans prélèvement automatique. Consultez /pricing ou /signup.",
          links: [
            { label: isEn ? "Pricing" : "Tarifs", href: "/pricing" },
            { label: isEn ? "Free trial" : "Essai gratuit", href: "/signup" },
          ],
        },
      ]);
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <button
        type="button"
        data-testid="avenqo-advisor-launcher"
        onClick={() => setOpen(true)}
        aria-label={isEn ? "Open AVENQO AI Business Advisor" : "Ouvrir l'assistant commercial AVENQO IA"}
        className="fixed bottom-4 right-4 z-40 flex items-center gap-2.5 rounded-full border border-cyan-400/40 bg-[#081229]/95 px-3.5 py-2.5 text-white shadow-[0_12px_40px_rgba(6,182,212,0.3)] backdrop-blur-md transition hover:scale-105"
      >
        <AvenqoRobotAvatar />
        <span className="hidden sm:inline text-xs font-bold tracking-wide">
          {isEn ? "AVENQO AI Advisor" : "Assistant AVENQO IA"}
        </span>
      </button>
    );
  }

  return (
    <aside
      data-testid="avenqo-advisor-widget"
      aria-label={isEn ? "AVENQO AI Business Advisor" : "Assistant commercial AVENQO IA"}
      className="fixed bottom-4 right-4 z-50 flex w-[calc(100vw-2rem)] max-w-[390px] max-h-[82vh] flex-col overflow-hidden rounded-2xl border border-cyan-400/35 bg-[#071024]/95 text-slate-100 shadow-[0_20px_70px_rgba(6,182,212,0.28)] backdrop-blur-xl"
    >
      <header className="flex items-center justify-between gap-2 border-b border-white/10 bg-gradient-to-r from-[#0b1b3d] to-[#14173c] px-4 py-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <AvenqoRobotAvatar />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-sm font-bold text-white">
              AVENQO AI <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
            </div>
            <div className="text-[11px] text-emerald-300">
              {isEn ? "Your intelligent advisor" : "Votre conseiller intelligent"}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowSim((v) => !v)}
            title={isEn ? "ROI Simulator" : "Simulateur d'économies"}
            className={`rounded-lg p-1.5 text-xs ${showSim ? "bg-cyan-500/25 text-cyan-200" : "text-slate-300 hover:bg-white/10"}`}
          >
            <Calculator className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => setOpen(false)} aria-label={isEn ? "Minimize" : "Réduire"} className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10">
            <Minimize2 className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => setOpen(false)} aria-label={isEn ? "Close" : "Fermer"} className="rounded-lg p-1.5 text-slate-300 hover:bg-white/10">
            <X className="w-4 h-4" />
          </button>
        </div>
      </header>

      {showSim ? (
        <div className="overflow-y-auto p-4 space-y-3 text-xs">
          <div className="font-bold text-cyan-300">
            {isEn ? "AVENQO Savings Simulator (Illustrative)" : "Simulateur d'économies AVENQO (Simulation)"}
          </div>
          <label className="block space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Vehicles / units" : "Unités / véhicules"}</span><b>{units}</b></div>
            <input type="range" min={1} max={100} value={units} onChange={(e) => setUnits(Number(e.target.value))} className="w-full accent-cyan-400" />
          </label>
          <label className="block space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Monthly spend / unit" : "Dépense mensuelle / unité"}</span><b>{costPerUnit.toLocaleString("fr-CA")} $</b></div>
            <input type="range" min={500} max={10000} step={250} value={costPerUnit} onChange={(e) => setCostPerUnit(Number(e.target.value))} className="w-full accent-cyan-400" />
          </label>
          <label className="block space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Hypothetical reduction" : "Réduction hypothétique"}</span><b>{reductionPct} %</b></div>
            <input type="range" min={1} max={15} value={reductionPct} onChange={(e) => setReductionPct(Number(e.target.value))} className="w-full accent-cyan-400" />
          </label>
          <label className="block space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Admin hours saved / mo" : "Heures admin économisées / mois"}</span><b>{adminHours} h</b></div>
            <input type="range" min={0} max={80} value={adminHours} onChange={(e) => setAdminHours(Number(e.target.value))} className="w-full accent-cyan-400" />
          </label>
          <label className="block space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Admin hourly rate" : "Coût horaire admin"}</span><b>{hourlyRate} $</b></div>
            <input type="range" min={20} max={100} value={hourlyRate} onChange={(e) => setHourlyRate(Number(e.target.value))} className="w-full accent-cyan-400" />
          </label>
          <div className="flex gap-2">
            {[69.99, 199.99, 449.99].map((p) => (
              <button key={p} type="button" onClick={() => setPlanPrice(p)} className={`flex-1 rounded-lg border px-2 py-1.5 text-[11px] font-semibold ${planPrice === p ? "border-cyan-400 bg-cyan-500/20 text-white" : "border-white/10 text-slate-300"}`}>
                {p === 69.99 ? "Base" : p === 199.99 ? "Pro" : "Ent."} {p.toFixed(2).replace(".", ",")} $
              </button>
            ))}
          </div>
          <div className="rounded-xl border border-emerald-400/25 bg-emerald-500/10 p-3 space-y-1">
            <div className="flex justify-between"><span>{isEn ? "Potential monthly benefit" : "Bénéfice mensuel potentiel"}</span><b className="text-emerald-300">{netMonthly.toFixed(2).replace(".", ",")} $ CA</b></div>
            <div className="flex justify-between"><span>{isEn ? "Potential annual benefit" : "Bénéfice annuel potentiel"}</span><b className="text-emerald-300">{netAnnual.toFixed(2).replace(".", ",")} $ CA</b></div>
          </div>
          <p className="text-[10px] text-slate-400">
            {isEn
              ? "Illustrative CAD simulation before tax. Savings are not guaranteed and exclude connector/integration costs."
              : "Simulation illustrative en CAD avant taxes. Économies non garanties, hors coûts des connecteurs et d'intégration."}
          </p>
        </div>
      ) : (
        <>
          <div className="flex-1 overflow-y-auto p-3.5 space-y-3 text-xs">
            {messages.map((m, i) => (
              <div key={i} className={`rounded-xl px-3 py-2.5 leading-relaxed ${m.role === "user" ? "ml-8 bg-cyan-600/30 text-white" : "mr-4 bg-white/[0.06] text-slate-100"}`}>
                <div className="whitespace-pre-line">{renderInlineBold(m.text)}</div>
                {m.links && m.links.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {m.links.map((l) => (
                      <a key={l.href} href={l.href} className="rounded-full border border-cyan-400/35 bg-cyan-500/10 px-2.5 py-0.5 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-500/20">
                        {l.label}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            ))}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {(isEn
                ? ["Restaurant", "Retail", "Transport & Logistics", "Pricing"]
                : ["Restauration", "Commerce de détail", "Transport et logistique", "Tarifs & Essai"]
              ).map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => void sendMessage(chip)}
                  className="rounded-full border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] text-slate-200 hover:border-cyan-400/50 hover:text-cyan-200"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendMessage(input);
            }}
            className="flex items-center gap-2 border-t border-white/10 p-3"
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={isEn ? "Ask about your sector…" : "Posez une question sur votre secteur…"}
              className="flex-1 rounded-xl border border-white/15 bg-slate-950/70 px-3 py-2 text-xs text-white placeholder:text-slate-400 focus:border-cyan-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label={isEn ? "Send" : "Envoyer"}
              className="rounded-xl bg-gradient-to-r from-cyan-500 to-indigo-500 p-2 text-white disabled:opacity-50"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </>
      )}
    </aside>
  );
}
