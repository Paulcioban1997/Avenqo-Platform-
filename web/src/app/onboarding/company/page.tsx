"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  Building2,
  MapPin,
  Users,
  UserCheck,
  Search,
  Check,
  ShieldCheck,
  Bookmark,
} from "lucide-react";
import { OnboardingWizardLayout } from "@/components/onboarding/onboarding-wizard-layout";
import { CompanyLegalProfileForm } from "@/components/onboarding/company-legal-profile-form";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getOnboardingCopy } from "@/lib/i18n/onboarding-multistep-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import {
  INDUSTRY_CATALOG,
  INDUSTRY_CATEGORIES,
  IndustryItem,
  getLocalizedCategory,
  getLocalizedIndustryItem,
} from "@/components/voice/voice-industry-catalog";
import { companySectorOptions, companySectorLabel, companySubsectorOptions, isCompanySectorCode, isCompanySubsectorCode, recommendedModulesForSectors } from "@/lib/sectors/company-sectors";

const MODULE_BADGES: Record<string, readonly [string, string]> = {
  retail: ["Retail IA", "Retail AI"],
  crm: ["CRM IA", "CRM AI"],
  voice: ["Voice IA", "Voice AI"],
  accounting: ["Comptabilité IA", "Accounting AI"],
  marketing: ["Marketing IA", "Marketing AI"],
  ocr: ["OCR IA", "OCR AI"],
  hr: ["HR AI", "HR AI"],
};

type LocalizedPair = readonly [string, string];

function getSectorRecommendations(sectorName: string): {
  benefits: LocalizedPair[];
  compliance: LocalizedPair;
} {
  const s = sectorName.toLowerCase();
  if (s.includes("auto") || s.includes("mécani") || s.includes("garage")) {
    return {
      benefits: [
        ["Réception d'appels 24/7 et qualification de pannes pendant que les mécaniciens sont sous les ponts", "24/7 call answering and breakdown qualification while mechanics are under the lifts"],
        ["Vérification instantanée de compatibilité des pièces par numéro VIN ou modèle", "Instant parts compatibility checks by VIN or model"],
        ["Numérisation OCR immédiate des factures de pièces fournisseurs et bons de livraison", "Immediate OCR of supplier parts invoices and delivery notes"],
      ],
      compliance: ["Normes environnementales de recyclage des huiles et pièces usagées, devis écrits obligatoires.", "Environmental rules for used oil and parts recycling, written quotes required."],
    };
  }
  if (s.includes("construct") || s.includes("bâtiment") || s.includes("rénov") || s.includes("renov") || s.includes("building")) {
    return {
      benefits: [
        ["Ne manquez aucun appel client pendant que vous êtes sur un chantier avec du bruit", "Do not miss a client call while you are on a noisy job site"],
        ["Qualification des demandes de devis et planification des visites d'estimation", "Qualify quote requests and schedule estimate visits"],
        ["Extraction OCR immédiate des factures de quincaillerie et matériaux", "Immediate OCR of hardware and materials invoices"],
      ],
      compliance: ["Licences RBQ / CCQ (Québec) et obligations légales sur les soumissions écrites.", "RBQ / CCQ licences (Quebec) and legal duties for written bids."],
    };
  }
  if (s.includes("beaut") || s.includes("coiff") || s.includes("esthét") || s.includes("spa") || s.includes("hair")) {
    return {
      benefits: [
        ["Réception d'appels et réservation de soins pendant que les coiffeurs sont occupés", "Answer calls and book treatments while stylists are busy"],
        ["Fiches clientes détaillées avec historique des prestations et formules de coloration", "Detailed client records with service history and colour formulas"],
        ["Campagnes automatiques de rappel après 6 à 8 semaines d'intervalle", "Automatic recall campaigns after a 6 to 8 week interval"],
      ],
      compliance: ["Consentement pour les relances promotionnelles par SMS.", "Consent required for promotional SMS follow-ups."],
    };
  }
  if (s.includes("santé") || s.includes("médic") || s.includes("clinique") || s.includes("health") || s.includes("clinic") || s.includes("medical")) {
    return {
      benefits: [
        ["Prise et modification de rendez-vous médicaux sans saturer le standard", "Book and change medical appointments without overloading the front desk"],
        ["Rappels automatiques de rendez-vous pour réduire le taux d'absentéisme", "Automatic appointment reminders to reduce no-shows"],
        ["Transfert prioritaire vers le personnel soignant qualifié selon protocole", "Priority transfer to qualified care staff according to protocol"],
      ],
      compliance: ["Conformité stricte Loi 25 / HIPAA sur la confidentialité des dossiers médicaux.", "Strict Law 25 / HIPAA confidentiality for medical records."],
    };
  }
  if (s.includes("restau") || s.includes("traiteur") || s.includes("hôtel") || s.includes("hotel") || s.includes("cater")) {
    return {
      benefits: [
        ["Prise de réservations de tables et gestion des arrivées en plein coup de feu", "Take table bookings and manage arrivals during peak service"],
        ["Gestion automatique des allergies alimentaires et régimes spécifiques", "Automatic handling of food allergies and special diets"],
        ["Relance de fidélisation pour événements et banquets privés", "Loyalty follow-up for private events and banquets"],
      ],
      compliance: ["Normes MAPAQ d'hygiène et salubrité alimentaire.", "MAPAQ food hygiene and sanitation standards."],
    };
  }
  if (s.includes("transport") || s.includes("logist")) {
    return {
      benefits: [
        ["Suivi des livraisons et statut des expéditions communiqué par téléphone aux clients", "Share delivery tracking and shipment status with clients by phone"],
        ["Extraction OCR automatique des bordereaux de transport (CMR, connaissements)", "Automatic OCR of transport documents (CMR, bills of lading)"],
        ["Affectation optimisée des tournées et disponibilité des chauffeurs", "Optimized route assignment and driver availability"],
      ],
      compliance: ["Respect des temps de repos réglementaires et contrôle des licences de transport.", "Respect regulated rest times and check transport licences."],
    };
  }
  return {
    benefits: [
      ["Disponibilité des articles en boutique, suivi de commande et prise de messages", "In-store item availability, order tracking, and message taking"],
      ["Analyse prédictive des ventes et anticipation des ruptures de stock", "Predictive sales analysis and stock-out anticipation"],
      ["Réconciliation bancaire automatisée et relances clients intelligentes", "Automated bank reconciliation and intelligent client follow-ups"],
    ],
    compliance: ["Conformité taxes de vente (TPS/TVQ) et protection des données clients (Loi 25 / RGPD).", "Sales tax compliance (GST/QST) and client data protection (Law 25 / GDPR)."],
  };
}

export default function OnboardingCompanyPage() {
  const router = useRouter();
  const { locale } = useLocale();
  const copy = getOnboardingCopy(locale);
  const isFr = locale?.startsWith("fr") ?? false;
  const t = (french: string, english: string) => globalV3Text(locale, french, english);

  const [isLoading, setIsLoading] = useState(true);
  const [saveStatus, setSaveStatus] = useState<"saving" | "saved" | "idle">("idle");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [industrySearch, setIndustrySearch] = useState<string>("");
  const [failedImages, setFailedImages] = useState<Record<string, boolean>>({});
  const [proposal, setProposal] = useState<{config_id: string; ai_used: boolean; status: string; recommended_modules: string[]; recommended_kpis: string[]; recommended_tasks: string[]; roles: {title: string}[]} | null>(null);
  const [proposalBusy, setProposalBusy] = useState(false);
  const [proposalFingerprint, setProposalFingerprint] = useState("");
  const [proposalError, setProposalError] = useState("");

  const [formData, setFormData] = useState({
    commercial_name: "",
    legal_name: "",
    country: "Canada",
    region: "Québec",
    timezone: "America/Montreal",
    industry: "",
    sector_code: "",
    subsector_code: "",
    team_size: "1-10",
    website: "",
    description: "",
    authorized_rep_first_name: "",
    authorized_rep_last_name: "",
    authorized_rep_title: "Président",
  });

  useEffect(() => {
    async function fetchState() {
      try {
        const headers = getAuthHeaders();
        const res = await apiFetch("/api/v1/onboarding/state", { headers });
        if (res.ok) {
          const data = await res.json();
          if (data.company_info) {
            setFormData((prev) => ({
              ...prev,
              commercial_name: data.company_info.commercial_name || prev.commercial_name,
              legal_name: data.company_info.legal_name || prev.legal_name,
              country: data.company_info.country || prev.country,
              region: data.company_info.region || prev.region,
              timezone: data.company_info.timezone || prev.timezone,
              industry: data.company_info.industry || "",
              sector_code: isCompanySectorCode(data.company_info.sector_code) ? data.company_info.sector_code : prev.sector_code,
              subsector_code: isCompanySubsectorCode(data.company_info.subsector_code, data.company_info.sector_code)
                ? data.company_info.subsector_code
                : "",
              team_size: data.company_info.team_size || prev.team_size,
              website: data.company_info.website || prev.website,
              description: data.company_info.description || prev.description,
              authorized_rep_first_name: data.company_info.authorized_rep_first_name || prev.authorized_rep_first_name,
              authorized_rep_last_name: data.company_info.authorized_rep_last_name || prev.authorized_rep_last_name,
              authorized_rep_title: data.company_info.authorized_rep_title || prev.authorized_rep_title,
            }));
          }
        }
      } catch (err) {
        console.error("Erreur de chargement état onboarding:", err);
      } finally {
        setIsLoading(false);
      }
    }
    void fetchState();
  }, []);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (["industry", "description", "country", "team_size"].includes(name)) setProposal(null);
  };

  const handleSelectSector = (item: IndustryItem) => {
    setProposal(null);
    setFormData((prev) => ({
      ...prev,
      industry: item.id === "custom" ? (prev.sector_code === "custom" ? prev.industry : "") : (isFr ? item.nameFr : item.nameEn),
      sector_code: isCompanySectorCode(item.id) ? item.id : "",
      subsector_code: "",
    }));
  };

  const handleSaveAndContinue = async () => {
    setSaveStatus("saving");
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/onboarding/step/company", {
        method: "PUT",
        headers,
        body: JSON.stringify(formData),
      });
      if (res.ok) {
        setSaveStatus("saved");
        router.push("/onboarding/modules");
      } else {
        setSaveStatus("idle");
        setProposalError(t("Impossible d’enregistrer cette étape.", "Could not save this step."));
      }
    } catch (err) {
      console.error("Erreur lors de la sauvegarde de l'étape:", err);
      setSaveStatus("idle");
    }
  };

  const proposalInput = JSON.stringify([formData.industry, formData.description, formData.country, formData.team_size, locale]);
  const analyzeCustomSector = async () => {
    setProposalBusy(true);
    setProposalError("");
    try {
      const headers = getAuthHeaders();
      const saved = await apiFetch("/api/v1/onboarding/step/company", { method: "PUT", headers, body: JSON.stringify(formData) });
      if (!saved.ok) throw new Error("save");
      const response = await apiFetch("/api/v1/sector-engine/ai/recommend-workspace", {
        method: "POST", headers,
        body: JSON.stringify({sector_code: "custom", description: [formData.industry, formData.description].filter(Boolean).join("\n").slice(0, 2000), headcount_bracket: formData.team_size, locale, allow_ai: true}),
      });
      if (!response.ok) throw new Error("recommend");
      setProposal(await response.json());
      setProposalFingerprint(proposalInput);
    } catch {
      setProposalError(t("Analyse indisponible. Vous pouvez poursuivre manuellement.", "Analysis unavailable. You can continue manually."));
    } finally { setProposalBusy(false); }
  };

  const approveCustomSector = async () => {
    if (!proposal || proposal.status === "active" || proposalFingerprint !== proposalInput) return;
    setProposalBusy(true);
    setProposalError("");
    try {
      const response = await apiFetch("/api/v1/sector-engine/workspace-config/apply", {
        method: "POST", headers: getAuthHeaders(),
        body: JSON.stringify({config_id: proposal.config_id, config_mode: proposal.ai_used ? "ai_recommended" : "manual"}),
      });
      if (!response.ok) throw new Error("approval");
      setProposal({...proposal, status: "active"});
    } catch {
      setProposalError(t("Configuration non enregistrée. Réessayez.", "Configuration not saved. Try again."));
    } finally { setProposalBusy(false); }
  };

  const filteredIndustries = INDUSTRY_CATALOG.filter((item) => {
    if (item.id === "custom") return true;
    if (selectedCategory !== "all" && item.category !== selectedCategory) {
      return false;
    }
    if (industrySearch.trim()) {
      const q = industrySearch.trim().toLowerCase();
      const localized = getLocalizedIndustryItem(item.id, locale);
      return (
        item.nameFr.toLowerCase().includes(q) ||
        item.nameEn.toLowerCase().includes(q) ||
        item.descFr.toLowerCase().includes(q) ||
        item.descEn.toLowerCase().includes(q) ||
        Boolean(localized?.name.toLowerCase().includes(q)) ||
        Boolean(localized?.desc.toLowerCase().includes(q))
      );
    }
    return true;
  });

  const extraSectors = companySectorOptions(locale).filter(option => !INDUSTRY_CATALOG.some(item => item.id === option.code));
  const activeSector = INDUSTRY_CATALOG.find((item) => item.id === formData.sector_code) ?? null;

  const recommendations = getSectorRecommendations(formData.industry);
  const recommendedModules = recommendedModulesForSectors([formData.sector_code])
    .map((key) => {
      const badge = MODULE_BADGES[key];
      return badge ? t(badge[0], badge[1]) : key;
    });

  const isFormValid =
    formData.commercial_name.trim().length >= 2 &&
    formData.authorized_rep_first_name.trim().length >= 1 &&
    formData.authorized_rep_last_name.trim().length >= 1 &&
    isCompanySectorCode(formData.sector_code) &&
    (!formData.subsector_code || isCompanySubsectorCode(formData.subsector_code, formData.sector_code)) &&
    formData.industry.trim().length >= 2;

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#060B13] flex items-center justify-center text-slate-400">
        {t("Chargement de l'environnement…", "Loading the workspace…")}
      </div>
    );
  }

  return (
    <OnboardingWizardLayout
      currentStepIndex={1}
      title={copy.company.title}
      subtitle={copy.company.subtitle}
      onNext={() => void handleSaveAndContinue()}
      isNextDisabled={!isFormValid}
      saveStatus={saveStatus}
    >
      <div className="bg-[#0B132B]/80 border border-white/[0.08] rounded-2xl p-6 sm:p-8 space-y-8 shadow-xl">
        <div className="border-b border-white/[0.08] pb-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-bold text-white uppercase tracking-wider">
            <Building2 className="w-4 h-4 text-[#0076FF]" />
            <span>{t("Identité de l'Organisation", "Organization identity")}</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div>
              <label htmlFor="commercial_name" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.commercialName} *
              </label>
              <input
                id="commercial_name"
                name="commercial_name"
                type="text"
                required
                value={formData.commercial_name}
                onChange={handleChange}
                placeholder={t("Ex. Produits Ero Inc.", "e.g. Ero Products Inc.")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF] transition-colors"
              />
            </div>

            <div>
              <label htmlFor="legal_name" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.legalName}
              </label>
              <input
                id="legal_name"
                name="legal_name"
                type="text"
                value={formData.legal_name}
                onChange={handleChange}
                placeholder={t("Ex. 9488-0000 Québec Inc.", "e.g. 9488-0000 Quebec Inc.")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF] transition-colors"
              />
            </div>
          </div>
        </div>

        <div className="border-b border-white/[0.08] pb-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-bold text-white uppercase tracking-wider">
            <MapPin className="w-4 h-4 text-emerald-400" />
            <span>{t("Territoire & Fuseau Horaire", "Territory and time zone")}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
            <div>
              <label htmlFor="country" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.country}
              </label>
              <select
                id="country"
                name="country"
                value={formData.country}
                onChange={handleChange}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white text-sm focus:outline-none focus:border-[#0076FF]"
              >
                <option value="Canada">Canada 🇨🇦</option>
                <option value="États-Unis">{t("États-Unis 🇺🇸", "United States 🇺🇸")}</option>
                <option value="France">France 🇫🇷</option>
                <option value="Royaume-Uni">{t("Royaume-Uni 🇬🇧", "United Kingdom 🇬🇧")}</option>
                <option value="International">{t("Autre / International 🌐", "Other / International 🌐")}</option>
              </select>
            </div>

            <div>
              <label htmlFor="region" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.region}
              </label>
              <input
                id="region"
                name="region"
                type="text"
                value={formData.region}
                onChange={handleChange}
                placeholder={t("Québec, Ontario, etc.", "Quebec, Ontario, etc.")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white text-sm focus:outline-none focus:border-[#0076FF]"
              />
            </div>

            <div>
              <label htmlFor="timezone" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.timezone}
              </label>
              <select
                id="timezone"
                name="timezone"
                value={formData.timezone}
                onChange={handleChange}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white text-sm focus:outline-none focus:border-[#0076FF]"
              >
                <option value="America/Montreal">{t("Amérique/Montréal (EST/EDT)", "America/Montreal (EST/EDT)")}</option>
                <option value="America/Toronto">{t("Amérique/Toronto (EST/EDT)", "America/Toronto (EST/EDT)")}</option>
                <option value="America/Vancouver">{t("Amérique/Vancouver (PST/PDT)", "America/Vancouver (PST/PDT)")}</option>
                <option value="America/New_York">{t("Amérique/New York (EST/EDT)", "America/New York (EST/EDT)")}</option>
                <option value="Europe/Paris">Europe/Paris (CET/CEST)</option>
                <option value="UTC">UTC</option>
              </select>
            </div>
          </div>
        </div>

        <div className="border-b border-white/[0.08] pb-8 space-y-5">
          <div className="space-y-1">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <span className="text-lg">🏢</span>
                <h3 className="text-sm font-extrabold text-white uppercase tracking-wider">
                  {t("Secteur d'Activité & Métier (Universel pour le monde entier)", "Industry and trade (worldwide)")}
                </h3>
              </div>
              <span className="text-xs font-bold text-[#0076FF] bg-blue-500/10 px-3 py-1 rounded-full border border-blue-500/20">
                {t("Secteur sélectionné", "Selected sector")}: {activeSector ? (getLocalizedIndustryItem(activeSector.id, locale)?.name ?? formData.industry) : t("Aucun secteur choisi", "No sector chosen")}
              </span>
            </div>
            <p className="text-xs text-slate-400">
              {t(
                "Choisissez votre domaine d'activité. Avenqo adapte automatiquement le vocabulaire, les standards opératoires (SOP), le Voice Coach et les recommandations de modules.",
                "Choose your field of activity. Avenqo automatically adapts the vocabulary, operating standards (SOPs), Voice Coach, and module recommendations.",
              )}
            </p>
          </div>

          <div className="space-y-3">
            <div className="relative">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={industrySearch}
                onChange={(e) => setIndustrySearch(e.target.value)}
                placeholder={t(
                  "Rechercher une industrie, mot-clé ou profession (ex: Automobile, Plomberie, Coiffure, Clinique)...",
                  "Search an industry, keyword, or trade (e.g. Automotive, Plumbing, Hair, Clinic)...",
                )}
                className="w-full pl-10 pr-4 py-2.5 rounded-xl text-xs bg-slate-900 border border-white/10 text-white placeholder-slate-500 focus:outline-none focus:border-[#0076FF]"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2 overflow-x-auto pb-1">
              {INDUSTRY_CATEGORIES.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => setSelectedCategory(cat.id)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition shrink-0 ${
                    selectedCategory === cat.id
                      ? "bg-[#0076FF] text-white shadow-sm shadow-blue-500/30"
                      : "bg-slate-900 text-slate-400 hover:text-white border border-white/[0.06] hover:border-white/20"
                  }`}
                >
                  {getLocalizedCategory(cat.id, locale)}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 max-h-[480px] overflow-y-auto pr-1">
            {filteredIndustries.map((ind) => {
              const localized = getLocalizedIndustryItem(ind.id, locale);
              const title = localized?.name ?? (isFr ? ind.nameFr : ind.nameEn);
              const desc = localized?.desc ?? (isFr ? ind.descFr : ind.descEn);
              const isSelected = ind.id === formData.sector_code;
              const isImgFailed = failedImages[ind.id] || false;

              return (
                <div
                  key={ind.id}
                  onClick={() => handleSelectSector(ind)}
                  className={`group relative rounded-2xl overflow-hidden border cursor-pointer transition flex flex-col justify-between ${
                    isSelected
                      ? "border-[#0076FF] ring-2 ring-blue-500/40 bg-slate-900/90 shadow-lg shadow-blue-500/10"
                      : "border-white/10 bg-slate-900/50 hover:border-white/20 hover:bg-slate-900"
                  }`}
                >
                  <div className="relative h-28 w-full overflow-hidden bg-slate-950">
                    <img
                      src={isImgFailed ? ind.fallbackSvg : ind.image}
                      alt={title}
                      onError={(e) => {
                        const target = e.currentTarget as HTMLImageElement;
                        target.onerror = null;
                        setFailedImages((prev) => ({ ...prev, [ind.id]: true }));
                        target.src = ind.fallbackSvg;
                      }}
                      className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-105"
                    />
                    <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/20 to-transparent" />
                    {isSelected ? (
                      <div className="absolute top-2.5 right-2.5 p-1 rounded-md bg-[#0076FF] text-white shadow-md">
                        <Check className="w-4 h-4" />
                      </div>
                    ) : (
                      <div className="absolute top-2.5 right-2.5 p-1 rounded-md bg-black/60 text-white/80">
                        <Bookmark className="w-3.5 h-3.5" />
                      </div>
                    )}
                  </div>
                  <div className="p-3.5 space-y-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-sm shrink-0">{ind.icon}</span>
                      <h4 className="font-bold text-xs text-white truncate">{title}</h4>
                    </div>
                    <p className="text-[11px] text-slate-400 leading-snug line-clamp-2">
                      {desc}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>

          {selectedCategory === "all" || selectedCategory === "other" ? (
            <div className="flex flex-wrap gap-2">
              {extraSectors.filter(option => option.label.toLocaleLowerCase().includes(industrySearch.trim().toLocaleLowerCase()) || option.code === formData.sector_code).map(option => (
                <button key={option.code} type="button" aria-pressed={formData.sector_code === option.code} onClick={() => setFormData(prev => ({ ...prev, sector_code: option.code, industry: companySectorLabel(option.code, locale), subsector_code: "" }))} className={`rounded-xl border p-3 text-sm ${formData.sector_code === option.code ? "border-blue-400 bg-blue-900" : "border-white/10 bg-slate-900"}`}>{option.label}</button>
              ))}
            </div>
          ) : null}
          {formData.sector_code === "custom" ? (
            <div className="space-y-3 rounded-2xl border border-blue-500/20 p-5">
              <label className="block text-sm font-semibold" htmlFor="custom-sector-name">{t("Nom de votre secteur *", "Your sector name *")}</label>
              <input id="custom-sector-name" name="industry" value={formData.industry} onChange={handleChange} required minLength={2} maxLength={120} className="w-full rounded-xl bg-slate-900 border border-white/10 p-3" />
              <p className="text-xs text-slate-300">{t("Décrivez vos activités ci-dessous pour personnaliser votre environnement professionnel.", "Describe your activities below to personalize your workspace.")}</p>
            </div>
          ) : activeSector ? (
          <div className="p-5 rounded-2xl bg-gradient-to-br from-[#0B1536] to-[#0A1026] border border-blue-500/20 space-y-4 shadow-lg">
            <div className="flex items-start justify-between flex-wrap gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-600/20 border border-blue-500/30 text-white flex items-center justify-center text-xl shrink-0">
                  {activeSector.icon}
                </div>
                <div>
                  <h4 className="text-sm font-bold text-white flex items-center gap-2">
                    <span>{getLocalizedIndustryItem(activeSector.id, locale)?.name ?? formData.industry}</span>
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                      {t("Vérifié", "Verified")}
                    </span>
                  </h4>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {getLocalizedIndustryItem(activeSector.id, locale)?.desc ?? (isFr ? activeSector.descFr : activeSector.descEn)}
                  </p>
                </div>
              </div>

              <div className="space-y-1.5 sm:text-right">
                <span className="text-[10px] uppercase font-extrabold tracking-wider text-slate-400 block">
                  {t("Modules Recommandés pour votre secteur", "Recommended modules for your sector")}
                </span>
                <div className="flex flex-wrap sm:justify-end gap-1.5">
                  {recommendedModules.map((m) => (
                    <span
                      key={m}
                      className="px-2.5 py-1 rounded-lg text-xs font-bold bg-[#0076FF]/20 text-blue-300 border border-[#0076FF]/40"
                    >
                      {m}
                    </span>
                  ))}
                </div>
              </div>
            </div>

            <div className="border-t border-white/[0.06] pt-3 grid grid-cols-1 md:grid-cols-3 gap-3">
              {recommendations.benefits.map((benefit, idx) => (
                <div key={idx} className="flex items-start gap-2 text-xs text-slate-300">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span className="leading-snug">{t(benefit[0], benefit[1])}</span>
                </div>
              ))}
            </div>

            <div className="border-t border-white/[0.06] pt-3 flex items-center gap-2 text-xs text-emerald-400/90 font-medium">
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{t("Conformité & Sécurité", "Compliance and security")}: {t(recommendations.compliance[0], recommendations.compliance[1])}</span>
            </div>
          </div>
          ) : formData.sector_code ? (
            <p className="text-sm text-slate-300">{companySectorLabel(formData.sector_code, locale)}</p>
          ) : (
            <p className="text-xs text-slate-400">
              {t("Choisissez un secteur avant de continuer. Aucun secteur n’est présélectionné.", "Choose a sector before continuing. No sector is preselected.")}
            </p>
          )}
          {isCompanySectorCode(formData.sector_code) ? (
            <div className="space-y-3">
              <p className="text-xs font-semibold text-slate-300">
                {t("Sous-secteur (facultatif). Vous pouvez continuer sans en choisir.", "Subsector (optional). You can continue without selecting one.")}
              </p>
              <div className="flex flex-wrap gap-2">
                {companySubsectorOptions(formData.sector_code, locale).map((option) => {
                  const selected = formData.subsector_code === option.code;
                  return (
                    <button
                      key={option.code}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => setFormData((prev) => ({ ...prev, subsector_code: selected ? "" : option.code }))}
                      className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                        selected
                          ? "bg-[#0076FF] text-white"
                          : "bg-slate-900 text-slate-300 border border-white/10 hover:border-white/20"
                      }`}
                    >
                      {option.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>

        <div className="border-b border-white/[0.08] pb-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-bold text-white uppercase tracking-wider">
            <Users className="w-4 h-4 text-amber-400" />
            <span>{t("Équipe & Présentation", "Team and presentation")}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div>
              <label htmlFor="team_size" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.teamSize}
              </label>
              <select
                id="team_size"
                name="team_size"
                value={formData.team_size}
                onChange={handleChange}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white text-sm focus:outline-none focus:border-[#0076FF]"
              >
                <option value="1-5">{t("1 à 5 employés", "1 to 5 employees")}</option>
                <option value="6-20">{t("6 à 20 employés", "6 to 20 employees")}</option>
                <option value="21-50">{t("21 à 50 employés", "21 to 50 employees")}</option>
                <option value="50+">{t("Plus de 50 employés", "More than 50 employees")}</option>
              </select>
            </div>

            <div>
              <label htmlFor="website" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.website}
              </label>
              <input
                id="website"
                name="website"
                type="url"
                value={formData.website}
                onChange={handleChange}
                placeholder="https://example.com"
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF]"
              />
            </div>
          </div>

          <div>
            <label htmlFor="description" className="block text-xs font-semibold text-slate-300 mb-1.5">
              {copy.company.description}
            </label>
            <textarea
              id="description"
              name="description"
              rows={2}
              maxLength={2000}
              value={formData.description}
              onChange={handleChange}
              placeholder={t(
                "Présentez brièvement vos activités et les processus que vous souhaitez accélérer avec Avenqo IA.",
                "Briefly describe your activities and the processes you want to speed up with Avenqo AI.",
              )}
              className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF] resize-none"
            />
            {formData.sector_code === "custom" && (
              <div className="mt-3 space-y-3 rounded-xl border border-blue-500/30 p-4">
                <button type="button" disabled={proposalBusy || formData.industry.trim().length < 2 || !formData.description.trim()} onClick={() => void analyzeCustomSector()} className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50">
                  {proposalBusy ? t("Analyse…", "Analyzing…") : t("Analyser mon activité", "Analyze my business")}
                </button>
                {proposalError && <p role="alert" className="text-sm text-amber-300">{proposalError}</p>}
                {proposal && proposalFingerprint === proposalInput && <div className="space-y-2 text-sm">
                  <p>{proposal.ai_used ? t("Recommandation IA", "AI recommendation") : t("Proposition basée sur le catalogue (IA indisponible)", "Catalog-based proposal (AI unavailable)")}</p>
                  <p>{t("Modules proposés", "Proposed modules")}: {proposal.recommended_modules.join(", ")}</p>
                  <p>{t("Indicateurs proposés", "Proposed indicators")}: {proposal.recommended_kpis.join(", ")}</p>
                  <p>{t("Métiers proposés", "Proposed jobs")}: {proposal.roles.map(role => role.title).join(", ")}</p>
                  <p>{t("Tâches proposées", "Proposed tasks")}: {proposal.recommended_tasks.join(", ")}</p>
                  <button type="button" disabled={proposalBusy || proposal.status === "active"} onClick={() => void approveCustomSector()} className="rounded-lg border border-blue-400 px-4 py-2 text-white disabled:opacity-50">
                    {proposal.status === "active" ? t("Configuration approuvée", "Configuration approved") : t("Valider cette configuration", "Approve this configuration")}
                  </button>
                </div>}
              </div>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex items-center gap-2 text-sm font-bold text-white uppercase tracking-wider">
            <UserCheck className="w-4 h-4 text-purple-400" />
            <span>{t("Responsable Autorisé (Signataire)", "Authorized representative (signatory)")}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
            <div>
              <label htmlFor="authorized_rep_first_name" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.repFirstName} *
              </label>
              <input
                id="authorized_rep_first_name"
                name="authorized_rep_first_name"
                type="text"
                required
                value={formData.authorized_rep_first_name}
                onChange={handleChange}
                placeholder={t("Prénom", "First name")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF]"
              />
            </div>

            <div>
              <label htmlFor="authorized_rep_last_name" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.repLastName} *
              </label>
              <input
                id="authorized_rep_last_name"
                name="authorized_rep_last_name"
                type="text"
                required
                value={formData.authorized_rep_last_name}
                onChange={handleChange}
                placeholder={t("Nom", "Last name")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-[#0076FF]"
              />
            </div>

            <div>
              <label htmlFor="authorized_rep_title" className="block text-xs font-semibold text-slate-300 mb-1.5">
                {copy.company.repTitle}
              </label>
              <input
                id="authorized_rep_title"
                name="authorized_rep_title"
                type="text"
                value={formData.authorized_rep_title}
                onChange={handleChange}
                placeholder={t("Ex. Président, Propriétaire", "e.g. President, Owner")}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-900/80 border border-white/10 text-white text-sm focus:outline-none focus:border-[#0076FF]"
              />
            </div>
          </div>
        </div>
      </div>
      <CompanyLegalProfileForm onSaved={(profile) => setFormData(previous => ({
        ...previous,
        legal_name: String(profile.legal_name || ""),
        country: String(profile.country || previous.country),
        region: String(profile.province_state || previous.region),
        industry: String(profile.industry || previous.industry),
        authorized_rep_first_name: String(profile.authorized_representative_first_name || ""),
        authorized_rep_last_name: String(profile.authorized_representative_last_name || ""),
        authorized_rep_title: String(profile.authorized_representative_title || ""),
      }))} />
    </OnboardingWizardLayout>
  );
}

