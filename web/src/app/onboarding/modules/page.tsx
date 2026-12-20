"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  Layers,
  Sparkles,
  ShoppingBag,
  Users,
  PhoneCall,
  FileSearch,
  Megaphone,
  Calculator,
  Workflow,
  Scale,
  Bot,
  Video,
  CheckCircle2,
  Calendar,
  Info,
  Check,
  Building2,
} from "lucide-react";
import { OnboardingWizardLayout } from "@/components/onboarding/onboarding-wizard-layout";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getOnboardingCopy } from "@/lib/i18n/onboarding-multistep-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { preselectRecommendedModules, recommendedModulesForSectors } from "@/lib/sectors/company-sectors";

interface BusinessModuleItem {
  key: string;
  name: string;
  description: string;
  category: string;
  icon: any;
  isAvailable: boolean;
  integrations: string;
  isPremium?: boolean;
}

const AVAILABLE_MODULES: BusinessModuleItem[] = [
  {
    key: "retail",
    name: "Retail Intelligence",
    description: "Analyse prédictive des ventes, gestion intelligente des stocks et alertes d'anomalies en temps réel.|Predictive sales analysis, intelligent inventory, and real-time anomaly alerts.",
    category: "Commerce|Commerce",
    icon: ShoppingBag,
    isAvailable: true,
    integrations: "Shopify, WooCommerce, CSV, Parquet",
  },
  {
    key: "crm",
    name: "CRM IA & Relations Clients|CRM AI and client relationships",
    description: "Fiches clients unifiées, historique commercial, scoring et copilot commercial automatisé.|Unified client records, sales history, scoring, and an automated sales copilot.",
    category: "Clients|Clients",
    icon: Users,
    isAvailable: true,
    integrations: "Google Calendar, Outlook, Hubspot",
  },
  {
    key: "voice",
    name: "Voice AI & Standard Téléphonique|Voice AI and phone switchboard",
    description: "Agent vocal conversationnel 24/7 capable de répondre, filtrer les appels et assister les employés au travail.|24/7 conversational voice agent that answers, filters calls, and assists employees at work.",
    category: "Communication|Communication",
    icon: PhoneCall,
    isAvailable: true,
    integrations: "Telnyx, Retell, Numéros locaux dédiés|Telnyx, Retell, dedicated local numbers",
    isPremium: true,
  },
  {
    key: "hr",
    name: "Ressources Humaines (HR AI)|Human resources (HR AI)",
    description: "Organigramme d'équipe, fiches de poste & SOPs métiers, compétences, congés et coaching vocal.|Team chart, job descriptions and trade SOPs, skills, leave, and voice coaching.",
    category: "Ressources Humaines|Human resources",
    icon: Users,
    isAvailable: true,
    integrations: "Hiérarchie d'entreprise, NIP vocal, Rituels d'équipe, Suivi des tâches|Company hierarchy, voice PIN, team rituals, task tracking",
  },
  {
    key: "ocr",
    name: "OCR & Traitement Documentaire|OCR and document processing",
    description: "Numérisation et extraction intelligente des factures, contrats, reçus et bordereaux d'expédition.|Scan and extract invoices, contracts, receipts, and shipping slips.",
    category: "Documents|Documents",
    icon: FileSearch,
    isAvailable: true,
    integrations: "PDF, Scans, Multi-pages, JSON",
  },
  {
    key: "marketing",
    name: "Marketing AI",
    description: "Génération automatique de campagnes ciblées, newsletters et fiches produits indexées sur votre catalogue.|Automatic targeted campaigns, newsletters, and product sheets indexed on your catalog.",
    category: "Croissance|Growth",
    icon: Megaphone,
    isAvailable: true,
    integrations: "Meta Ads, Google Ads, Mailchimp",
  },
  {
    key: "accounting",
    name: "Accounting AI",
    description: "Rapprochement bancaire intelligent, pré-comptabilisation et détection automatique des écarts fiscaux.|Intelligent bank matching, pre-accounting, and automatic tax-gap detection.",
    category: "Finance|Finance",
    icon: Calculator,
    isAvailable: true,
    integrations: "QuickBooks, Xero, Formats bancaires|QuickBooks, Xero, bank formats",
  },
  {
    key: "workflow",
    name: "Automations & Workflows",
    description: "Déclencheurs, conditions et actions automatisées entre vos données, le CRM et vos applications externes.|Triggers, conditions, and automated actions across your data, CRM, and external apps.",
    category: "Opérations|Operations",
    icon: Workflow,
    isAvailable: true,
    integrations: "Webhooks, API REST, Central Avenqo",
  },
  {
    key: "legal",
    name: "Legal AI",
    description: "Analyse assistée de conformité contractuelle, clauses sensibles et révision documentaire rapide.|Assisted contract compliance review, sensitive clauses, and fast document review.",
    category: "Juridique|Legal",
    icon: Scale,
    isAvailable: true,
    integrations: "Accords SaaS, NDA, Loi 25 / RGPD|SaaS agreements, NDA, Law 25 / GDPR",
  },
  {
    key: "ai_agents",
    name: "Agents Spécialisés|Specialized agents",
    description: "Flotte d'assistants autonomes affectés aux opérations quotidiennes de votre entreprise.|A fleet of autonomous assistants assigned to your company's daily operations.",
    category: "IA Avancée|Advanced AI",
    icon: Bot,
    isAvailable: true,
    integrations: "Central AI, Workspace Tools",
    isPremium: true,
  },
  {
    key: "media",
    name: "Media & Studio AI",
    description: "Génération de contenus multimodaux et scripts de présentation de marque sécurisés.|Multimodal content generation and secured brand presentation scripts.",
    category: "Contenu|Content",
    icon: Video,
    isAvailable: true,
    integrations: "Banque d'actifs, Historique|Asset library, history",
  },
  {
    key: "appointments",
    name: "Prise de Rendez-vous Avancée|Advanced appointment booking",
    description: "Module dédié à la réservation de consultations. Actuellement disponible dans le CRM IA.|Module for consultation booking. Currently available inside CRM AI.",
    category: "Opérations|Operations",
    icon: Calendar,
    isAvailable: false,
    integrations: "Inclus dans CRM IA|Included in CRM AI",
  },
];

export default function OnboardingModulesPage() {
  const router = useRouter();
  const { locale } = useLocale();
  const copy = getOnboardingCopy(locale);
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  const localize = (value: string) => {
    const [french, english] = value.split("|");
    return t(french, english ?? french);
  };

  const [isLoading, setIsLoading] = useState(true);
  const [saveStatus, setSaveStatus] = useState<"saving" | "saved" | "idle">("idle");
  const [industryName, setIndustryName] = useState<string>("Commerce & Détail");
  const [recommendedKeys, setRecommendedKeys] = useState<string[]>([]);
  const [selectedModules, setSelectedModules] = useState<string[]>(["retail", "crm", "voice", "hr"]);

  useEffect(() => {
    async function fetchState() {
      try {
        const headers = getAuthHeaders();
        const res = await apiFetch("/api/v1/onboarding/state", { headers });
        if (res.ok) {
          const data = await res.json();
          const ind = data.company_info?.industry || "Commerce & Détail";
          setIndustryName(ind);

          const selectable = AVAILABLE_MODULES.filter((m) => m.isAvailable).map((m) => m.key);
          const recommended = recommendedModulesForSectors([data.company_info?.sector_code], selectable);
          setRecommendedKeys(recommended);
          const plans: Array<{ code: string; max_selectable_modules: number | null }> = data.subscription?.plans ?? [];
          const plan = plans.find((p) => p.code === data.subscription?.selected_plan);
          if (data.modules?.selected_modules && Array.isArray(data.modules.selected_modules) && data.modules.selected_modules.length > 0) {
            setSelectedModules(data.modules.selected_modules);
          } else {
            // Pre-select sector recommended modules
            setSelectedModules(preselectRecommendedModules(recommended, plan?.max_selectable_modules));
          }
        }
      } catch (err) {
        console.error("Erreur de chargement modules:", err);
      } finally {
        setIsLoading(false);
      }
    }
    void fetchState();
  }, []);

  const toggleModule = (key: string, isAvailable: boolean) => {
    if (!isAvailable) return;
    setSelectedModules((prev) =>
      prev.includes(key) ? prev.filter((m) => m !== key) : [...prev, key]
    );
  };

  const handleSaveAndContinue = async () => {
    setSaveStatus("saving");
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/onboarding/step/modules", {
        method: "PUT",
        headers,
        body: JSON.stringify({ selected_modules: selectedModules }),
      });
      if (res.ok) {
        setSaveStatus("saved");
        router.push("/onboarding/design");
      }
    } catch (err) {
      console.error("Erreur de sauvegarde modules:", err);
      setSaveStatus("idle");
    }
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#060B13] flex items-center justify-center text-slate-400">
        {t("Chargement des modules…", "Loading modules…")}
      </div>
    );
  }

  return (
    <OnboardingWizardLayout
      currentStepIndex={2}
      title={copy.modules.title}
      subtitle={copy.modules.subtitle}
      onNext={() => void handleSaveAndContinue()}
      isNextDisabled={selectedModules.length === 0}
      saveStatus={saveStatus}
    >
      <div className="space-y-6">
        {/* Sector AI Recommendations Banner */}
        <div className="p-4 rounded-2xl bg-gradient-to-r from-blue-900/40 via-indigo-950/40 to-cyan-950/40 border border-blue-500/30 flex items-start justify-between flex-wrap gap-4 shadow-lg">
          <div className="flex items-start gap-3">
            <div className="p-2.5 rounded-xl bg-blue-600/20 text-[#00D4FF] border border-blue-500/40 shrink-0 mt-0.5">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h4 className="text-sm font-bold text-white">
                  {t("Recommandations IA pour votre secteur", "AI recommendations for your sector")}: <span className="text-[#00D4FF]">{industryName}</span>
                </h4>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                  {t("Adapté à votre métier", "Adapted to your trade")}
                </span>
              </div>
              <p className="text-xs text-slate-300 mt-1 leading-relaxed">
                {t(
                  "Les modules ci-dessous ont été pré-sélectionnés pour maximiser la rentabilité de votre entreprise, automatiser le support téléphonique et outiller vos collaborateurs sans alourdir vos coûts.",
                  "The modules below were preselected to improve business results, automate phone support, and equip your team without adding unnecessary cost.",
                )}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSelectedModules(recommendedKeys)}
            className="px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0076FF] hover:bg-blue-600 text-white transition shrink-0"
          >
            {t("Activer la sélection recommandée", "Enable the recommended selection")} ({recommendedKeys.length})
          </button>
        </div>

        {/* Modules Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {AVAILABLE_MODULES.map((mod) => {
            const isSelected = selectedModules.includes(mod.key);
            const isRecommended = recommendedKeys.includes(mod.key);
            const Icon = mod.icon;

            return (
              <div
                key={mod.key}
                onClick={() => toggleModule(mod.key, mod.isAvailable)}
                className={`relative rounded-2xl p-5 border transition-all flex flex-col justify-between ${
                  !mod.isAvailable
                    ? "opacity-50 cursor-not-allowed bg-slate-900/20 border-white/[0.04]"
                    : isSelected
                    ? "bg-[#0B132B] border-[#0076FF] ring-2 ring-blue-500/30 shadow-xl cursor-pointer"
                    : "bg-[#0B132B]/50 border-white/[0.08] hover:border-white/20 hover:bg-[#0B132B] cursor-pointer"
                }`}
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between">
                    <div className="flex items-center gap-3">
                      <div
                        className={`p-2.5 rounded-xl ${
                          isSelected
                            ? "bg-[#0076FF] text-white shadow-md shadow-blue-500/30"
                            : "bg-slate-900 text-slate-400 border border-white/10"
                        }`}
                      >
                        <Icon className="w-5 h-5" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h4 className="text-sm font-bold text-white">{localize(mod.name)}</h4>
                          {mod.isPremium && (
                            <span className="text-[10px] font-extrabold uppercase px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                              Pro
                            </span>
                          )}
                        </div>
                        <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                          {localize(mod.category)}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      {isRecommended && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          {t("Recommandé", "Recommended")}
                        </span>
                      )}
                      <div
                        className={`w-5 h-5 rounded-md flex items-center justify-center transition-colors ${
                          isSelected
                            ? "bg-[#0076FF] text-white"
                            : "border border-white/20 bg-slate-900/60"
                        }`}
                      >
                        {isSelected && <Check className="w-3.5 h-3.5" />}
                      </div>
                    </div>
                  </div>

                  <p className="text-xs text-slate-400 leading-relaxed">{localize(mod.description)}</p>
                </div>

                <div className="pt-4 border-t border-white/[0.06] mt-4 flex items-center justify-between text-[11px] text-slate-500">
                  <span>{t("Intégrations", "Integrations")}: {localize(mod.integrations)}</span>
                  {!mod.isAvailable && <span className="italic">{t("Bientôt disponible", "Coming soon")}</span>}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </OnboardingWizardLayout>
  );
}
