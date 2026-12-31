"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { useLocale } from "@/lib/i18n/locale-context";
import { ArrowRight, BookOpen, Download, GraduationCap, PlayCircle, ShieldCheck } from "lucide-react";

type GuideItem = {
  slug: string;
  title_fr: string;
  title_en: string;
  summary_fr: string;
  summary_en: string;
  target_route: string;
  category: string;
  version: string;
  updated_at: string;
};

type ExerciseItem = { id: string; title_fr: string; title_en: string; route: string; badge: string };

const ROLE_TOUR_LABELS: Record<string, { fr: string; en: string }> = {
  owner: { fr: "Propriétaire", en: "Owner" },
  director: { fr: "Direction", en: "Director" },
  accountant: { fr: "Comptable", en: "Accountant" },
  dispatcher: { fr: "Répartiteur", en: "Dispatcher" },
  driver: { fr: "Chauffeur", en: "Driver" },
  server: { fr: "Serveur", en: "Server" },
  cashier: { fr: "Caissier", en: "Cashier" },
  receptionist: { fr: "Réceptionniste", en: "Receptionist" },
  clinic: { fr: "Clinique", en: "Clinic" },
  mechanic: { fr: "Mécanicien", en: "Mechanic" },
  technician: { fr: "Technicien", en: "Technician" },
  hr: { fr: "Ressources humaines", en: "HR" },
  marketing: { fr: "Marketing", en: "Marketing" },
};

export default function DocsPage() {
  const { locale } = useLocale();
  const isEn = locale.startsWith("en");
  const [guides, setGuides] = useState<GuideItem[]>([]);
  const [exercises, setExercises] = useState<ExerciseItem[]>([]);
  const [roles, setRoles] = useState<string[]>([]);

  useEffect(() => {
    void fetch("/api/v1/academy/guides")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.guides) setGuides(data.guides);
        if (data?.practice_exercises) setExercises(data.practice_exercises);
        if (data?.available_role_tours) setRoles(data.available_role_tours);
      })
      .catch(() => {});
  }, []);

  return (
    <main className="min-h-screen flex flex-col bg-background text-foreground">
      <Header />
      <section className="section page-shell" style={{ paddingTop: 132, paddingBottom: 80, maxWidth: 1120, margin: "0 auto" }}>
        <div className="text-center max-w-3xl mx-auto mb-12 space-y-4">
          <span className="section-kicker inline-flex items-center gap-2">
            <GraduationCap className="w-4 h-4" /> AVENQO Academy &amp; Guide IA
          </span>
          <h1 style={{ fontSize: "clamp(30px, 4vw, 48px)", fontWeight: 800, letterSpacing: "-0.02em" }}>
            {isEn ? "Documentation, Interactive Tours & Manuals" : "Documentation, Formations & Manuels PDF"}
          </h1>
          <p className="text-sm sm:text-base text-slate-400">
            {isEn
              ? "Included in all three plans (no 12th module). Static guides consume zero AI credits."
              : "Inclus dans les trois abonnements (aucun douzième module ERP). Les guides statiques consomment 0 crédit IA."}
          </p>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <a
              href="/api/v1/academy/manual/general.pdf"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 px-5 py-2.5 text-sm font-bold text-white"
            >
              <Download className="w-4 h-4" />
              {isEn ? "Download General PDF Manual" : "Télécharger le manuel général PDF"}
            </a>
            <Link
              href="/trust"
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 dark:border-white/15 bg-slate-100 dark:bg-white/5 px-5 py-2.5 text-sm font-semibold text-slate-800 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-white/10"
            >
              <ShieldCheck className="w-4 h-4" />
              {isEn ? "Trust & Privacy Center" : "Centre de confiance"}
            </Link>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 mb-12">
          {guides.map((g) => (
            <article key={g.slug} className="rounded-2xl border border-white/10 bg-[#0A1328]/75 p-5 flex flex-col gap-3">
              <div className="flex items-start justify-between gap-2">
                <BookOpen className="w-5 h-5 text-cyan-400 shrink-0" />
                <span className="text-[10px] font-mono text-slate-400">v{g.version}</span>
              </div>
              <h2 className="text-sm font-bold text-white">{isEn ? g.title_en : g.title_fr}</h2>
              <p className="text-xs text-slate-300 flex-1">{isEn ? g.summary_en : g.summary_fr}</p>
              <div className="flex items-center justify-between pt-2 border-t border-white/10 text-xs">
                <Link href={g.target_route} className="inline-flex items-center gap-1 text-cyan-300 font-semibold hover:underline">
                  {isEn ? "Open" : "Ouvrir"} <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <a href={`/api/v1/academy/manual/${g.slug}.pdf`} className="inline-flex items-center gap-1 text-slate-400 hover:text-white">
                  <Download className="w-3.5 h-3.5" /> PDF
                </a>
              </div>
            </article>
          ))}
        </div>

        {exercises.length > 0 && (
          <section className="rounded-2xl border border-indigo-500/30 bg-[#0B1430]/75 p-6 mb-10">
            <h2 className="text-lg font-bold text-white mb-2 flex items-center gap-2">
              <PlayCircle className="w-5 h-5 text-indigo-400" />
              {isEn ? "Isolated Practice Mode (Simulation)" : "Mode apprentissage isolé (SIMULATION)"}
            </h2>
            <p className="text-xs text-slate-300 mb-4">
              {isEn
                ? "Practice safely with fictional demo data without modifying real company records."
                : "Exercez-vous librement avec des données fictives sans modifier les véritables données de votre entreprise."}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {exercises.map((ex) => (
                <Link key={ex.id} href={ex.route} className="rounded-xl border border-white/10 bg-white/[0.04] p-3 hover:border-indigo-400/50">
                  <span className="inline-block rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-300 mb-1.5">{ex.badge}</span>
                  <div className="text-xs font-semibold text-white">{isEn ? ex.title_en : ex.title_fr}</div>
                </Link>
              ))}
            </div>
          </section>
        )}

        {roles.length > 0 && (
          <section className="rounded-2xl border border-white/10 bg-[#091224]/75 p-6">
            <h2 className="text-base font-bold text-white mb-3">
              {isEn ? "Role-adapted interactive tours (13 roles)" : "Parcours interactifs adaptés par profession (13 rôles)"}
            </h2>
            <div className="flex flex-wrap gap-2">
              {roles.map((r) => {
                const label = ROLE_TOUR_LABELS[r];
                return (
                  <span key={r} className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-semibold text-cyan-200">
                    {label ? (isEn ? label.en : label.fr) : r}
                  </span>
                );
              })}
            </div>
          </section>
        )}
      </section>
      <SiteFooter />
    </main>
  );
}
