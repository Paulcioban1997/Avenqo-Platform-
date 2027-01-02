"use client";

import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialModuleCount, commercialPlanCopy } from "@/lib/commercial-plan-copy";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  CreditCard,
  Database,
  Eye,
  EyeOff,
  Globe2,
  Layers,
  LoaderCircle,
  MapPin,
  Network,
  ShieldCheck,
  Sparkles,
  Upload,
  User,
  AlertCircle,
} from "lucide-react";
import { RegionLanguageSelector } from "@/components/region-language-selector";
import { ThemeToggle } from "@/components/theme-toggle";
import { countryCode, countryOptions, timezoneOptions, timezoneLabel } from "@/lib/worldwide-location";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAuthStrings } from "@/lib/i18n/auth-dictionary";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { signupText, signupProgress } from "@/lib/i18n/signup-visible-copy";
import { signupPaymentStepCopy } from "@/lib/i18n/signup-payment-step-copy";
import { trialConsentCopy } from "@/lib/i18n/trial-consent-copy";
import { customSectorSignupCopy } from "@/lib/i18n/custom-sector-signup-copy";
import { localizeModuleDescription, localizeModuleName } from "@/lib/i18n/status-labels";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import {
  companySectorLabel,
  companySubsectorLabel,
  companySectorOptions,
  companySubsectorOptions,
  recommendedModulesForSectors,
} from "@/lib/sectors/company-sectors";
import { writeSignupIntent } from "@/lib/signup-intent";
import { SectorConnectorSelector } from "@/components/connectors/sector-connector-selector";
import { billingCountry, countryForLocale, formatLocalPrice, MASTER_PLAN_CODES, type MasterPlanCode } from "@/lib/master-local-prices";
import { useLocalPlanQuote } from "@/lib/use-local-plan-quote";
import { localPriceUnavailable } from "@/lib/i18n/local-price-status";

interface RegistrationPlan {
  code: string;
  name: string;
  module_limit: number | null;
  requires_sales_contact: boolean;
  monthly_price_cad?: number | null;
  annual_price_cad?: number | null;
  monthly_price_usd: number | null;
  modules: { key: string; display_name: string; description: string; selectable: boolean }[];
}

interface WizardDraft {
  firstName: string;
  lastName: string;
  email: string;
  password: string;
  confirmPassword: string;
  companyName: string;
  tradeName: string;
  companyEmail: string;
  logoDataUrl: string;
  logoName: string;
  country: string;
  provinceState: string;
  city: string;
  addressStreet: string;
  postalCode: string;
  currencyCode: string;
  timezone: string;
  geoStatus: "idle" | "geocoded" | "failed";
  geoSource: string;
  sectorCode: string;
  customSectorName: string;
  subsectorCode: string;
  headcountBracket: string;
  exactHeadcount: string;
  siteCount: string;
  primaryActivityCode: string;
  primaryClassificationSystem: string;
  primaryActivityTitle: string;
  businessDescription: string;
  configMode: "ai_recommended" | "manual";
  orgStructure: "solo" | "team_manager" | "hierarchical_departments" | "multidivisional";
  departments: string[];
  siteOrganization: "single_site" | "multi_site" | "international";
  workMode: "onsite" | "remote" | "hybrid_mobile";
  deferredSetup: boolean;
  planCode: string;
  interval: "month" | "year";
  selectedModules: string[];
  dataIntent: string;
  trialTermsAccepted: boolean;
}

const STORAGE_KEY = "avenqo_signup_wizard_v2";

const HEADCOUNT_BRACKETS: Array<{ id: string; labelFr: string; labelEn: string }> = [
  { id: "1", labelFr: "1 — Travailleur autonome", labelEn: "1 — Solo worker" },
  { id: "2-5", labelFr: "2 à 5", labelEn: "2 to 5" },
  { id: "6-10", labelFr: "6 à 10", labelEn: "6 to 10" },
  { id: "11-20", labelFr: "11 à 20", labelEn: "11 to 20" },
  { id: "21-50", labelFr: "21 à 50", labelEn: "21 to 50" },
  { id: "51-100", labelFr: "51 à 100", labelEn: "51 to 100" },
  { id: "101-250", labelFr: "101 à 250", labelEn: "101 to 250" },
  { id: "251-500", labelFr: "251 à 500", labelEn: "251 to 500" },
  { id: "501-1000", labelFr: "501 à 1 000", labelEn: "501 to 1,000" },
  { id: "1001-5000", labelFr: "1 001 à 5 000", labelEn: "1,001 to 5,000" },
  { id: "5001-10000", labelFr: "5 001 à 10 000", labelEn: "5,001 to 10,000" },
  { id: "10001-50000", labelFr: "10 001 à 50 000", labelEn: "10,001 to 50,000" },
  { id: "50001-100000", labelFr: "50 001 à 100 000", labelEn: "50,001 to 100,000" },
  { id: "100001-500000", labelFr: "100 001 à 500 000", labelEn: "100,001 to 500,000" },
  { id: "500000+", labelFr: "Plus de 500 000", labelEn: "Over 500,000" },
];



const ORG_STRUCTURES: Array<{ id: WizardDraft["orgStructure"]; labelFr: string; labelEn: string }> = [
  { id: "solo", labelFr: "Travailleur indépendant", labelEn: "Solo operator" },
  { id: "team_manager", labelFr: "Équipe avec un responsable", labelEn: "Team with a manager" },
  { id: "hierarchical_departments", labelFr: "Structure hiérarchique avec départements", labelEn: "Hierarchical structure with departments" },
  { id: "multidivisional", labelFr: "Organisation multidivisionnelle", labelEn: "Multidivisional organization" },
];

const DEPARTMENTS: Array<{ id: string; labelFr: string; labelEn: string }> = [
  { id: "executive", labelFr: "Direction générale", labelEn: "Executive management" },
  { id: "operations", labelFr: "Opérations", labelEn: "Operations" },
  { id: "finance", labelFr: "Comptabilité & finances", labelEn: "Accounting & finance" },
  { id: "hr", labelFr: "Ressources humaines", labelEn: "Human resources" },
  { id: "sales_marketing", labelFr: "Ventes & marketing", labelEn: "Sales & marketing" },
  { id: "customer_service", labelFr: "Service à la clientèle", labelEn: "Customer service" },
  { id: "logistics", labelFr: "Logistique", labelEn: "Logistics" },
  { id: "it", labelFr: "Informatique", labelEn: "Information technology" },
];

const SITE_ORGS: Array<{ id: WizardDraft["siteOrganization"]; labelFr: string; labelEn: string }> = [
  { id: "single_site", labelFr: "Établissement unique", labelEn: "Single location" },
  { id: "multi_site", labelFr: "Plusieurs établissements", labelEn: "Multiple locations" },
  { id: "international", labelFr: "Organisation internationale", labelEn: "International organization" },
];

const WORK_MODES: Array<{ id: WizardDraft["workMode"]; labelFr: string; labelEn: string }> = [
  { id: "onsite", labelFr: "Sur place", labelEn: "On-site" },
  { id: "remote", labelFr: "À distance", labelEn: "Remote" },
  { id: "hybrid_mobile", labelFr: "Hybride ou mobile", labelEn: "Hybrid or mobile" },
];

const SECTOR_DEFAULT_DEPTS: Record<string, string[]> = {
  transport: ["executive", "operations", "finance", "logistics"],
  delivery_courier: ["executive", "operations", "logistics", "customer_service"],
  pharmacy: ["executive", "operations", "finance", "hr"],
  retail: ["executive", "operations", "sales_marketing", "finance"],
  construction: ["executive", "operations", "finance", "logistics"],
  restaurant: ["executive", "operations", "finance", "hr"],
  it_services: ["executive", "operations", "it", "sales_marketing"],
};

const DATA_SOURCE_CHOICES = [
  { id: "csv", labelFr: "Importer des fichiers CSV / Excel / JSON", labelEn: "Import CSV / Excel / JSON files" },
  { id: "shopify", labelFr: "Connecter Shopify / WooCommerce", labelEn: "Connect Shopify / WooCommerce" },
  { id: "pos", labelFr: "Connecter un système POS / paiement", labelEn: "Connect a POS / payment system" },
  { id: "transport", labelFr: "Connecter Samsara / ISAAC / Geotab", labelEn: "Connect Samsara / ISAAC / Geotab" },
  { id: "later", labelFr: "Terminer cette étape plus tard", labelEn: "Complete this step later" },
];

function passwordScore(pw: string): number {
  let s = 0;
  if (pw.length >= 10) s += 1;
  if (/[a-z]/.test(pw)) s += 1;
  if (/[A-Z]/.test(pw)) s += 1;
  if (/[0-9]/.test(pw)) s += 1;
  if (/[^A-Za-z0-9]/.test(pw)) s += 1;
  return s;
}

function defaultDraft(defaultCurrency: string): WizardDraft {
  return {
    firstName: "",
    lastName: "",
    email: "",
    password: "",
    confirmPassword: "",
    companyName: "",
    tradeName: "",
    companyEmail: "",
    logoDataUrl: "",
    logoName: "",
    country: "Canada",
    provinceState: "",
    city: "",
    addressStreet: "",
    postalCode: "",
    currencyCode: defaultCurrency || "CAD",
    timezone: "America/Toronto",
    geoStatus: "idle",
    geoSource: "",
    sectorCode: "",
    customSectorName: "",
    subsectorCode: "",
    headcountBracket: "2-5",
    exactHeadcount: "",
    siteCount: "1",
    primaryActivityCode: "",
    primaryClassificationSystem: "",
    primaryActivityTitle: "",
    businessDescription: "",
    configMode: "ai_recommended",
    orgStructure: "hierarchical_departments",
    departments: ["executive", "operations", "finance", "logistics"],
    siteOrganization: "single_site",
    workMode: "hybrid_mobile",
    deferredSetup: false,
    planCode: "professional",
    interval: "month",
    selectedModules: [],
    dataIntent: "later",
    trialTermsAccepted: false,
  };
}

export function CosmicSignupWizard() {
  const { locale, billingCountryCode, setBillingCountry } = useLocale();
  const billingCopy = commercialBillingCopy(locale);
  const isFr = locale.startsWith("fr");
  const t = (fr: string, en: string) => signupText(locale, en) ?? globalV3Text(locale, fr, en);
  const customCopy = customSectorSignupCopy(locale);
  const s = getAuthStrings(locale);
  const localeDefaults = CANONICAL_LOCALES.find((item) => item.code === locale);

  const [step, setStep] = useState(1);
  const [ageGatePassed, setAgeGatePassed] = useState(false);
  const [showMinorNotice, setShowMinorNotice] = useState(false);
  const [draft, setDraft] = useState<WizardDraft>(() => defaultDraft(localeDefaults?.currency || "CAD"));
  const [plans, setPlans] = useState<RegistrationPlan[]>([]);
  const chosenCountry = billingCountry(draft.country);
  const { quote: localQuote } = useLocalPlanQuote(chosenCountry && chosenCountry.code !== "CA" ? chosenCountry.code : null);
  const hasLocalTariff = Boolean(chosenCountry && (chosenCountry.code === "CA" || localQuote));
  const unavailable = localPriceUnavailable(locale);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [geoBusy, setGeoBusy] = useState(false);
  const [submitBusy, setSubmitBusy] = useState(false);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");
  const [activityQuery, setActivityQuery] = useState("");
  const [worldwideActivities, setWorldwideActivities] = useState<Array<{ system: string; code: string; title: string; avenqo_sector: string }>>([]);
  const [selectedConnectors, setSelectedConnectors] = useState<string[]>([]);
  const hydratedRef = useRef(false);
  const signupIntentAppliedRef = useRef(false);

  // Live official worldwide economic activities search (SCIAN, NAICS, NACE Rev. 2.1, UK SIC, ISIC Rev. 4)
  useEffect(() => {
    if (step !== 4) return;
    const iso = countryCode(draft.country);
    const timer = setTimeout(() => {
      void fetch(
        `/api/v1/sector-engine/worldwide/activities?q=${encodeURIComponent(activityQuery)}&country=${encodeURIComponent(iso)}&locale=${encodeURIComponent(locale)}&limit=12`,
      )
        .then(async (r) => {
          if (!r.ok) return;
          const data = (await r.json()) as { activities?: Array<{ system: string; code: string; title: string; avenqo_sector: string }> };
          setWorldwideActivities(data.activities || []);
        })
        .catch(() => {});
    }, 200);
    return () => clearTimeout(timer);
  }, [step, activityQuery, draft.country, locale]);

  const paymentStep = signupPaymentStepCopy(locale);
  const trialCopy = trialConsentCopy(locale);
  const steps = useMemo(
    () => [
      { id: 1, label: t("Votre compte", "Your account"), icon: User },
      { id: 2, label: t("Entreprise", "Company"), icon: Building2 },
      { id: 3, label: t("Taille & lieu", "Size & location"), icon: MapPin },
      { id: 4, label: t("Secteur", "Sector"), icon: Globe2 },
      { id: 5, label: t("Organisation", "Organization"), icon: Network },
      { id: 6, label: t("Abonnement", "Plan"), icon: Sparkles },
      { id: 7, label: t("Modules", "Modules"), icon: Layers },
      { id: 8, label: t("Outils & données", "Tools & data"), icon: Database },
      { id: 9, label: t("Activation", "Activate"), icon: ShieldCheck },
      { id: 10, label: paymentStep.title, icon: CreditCard },
    ],
    [locale],
  );

  // Restore saved progress without passwords
  useEffect(() => {
    if (hydratedRef.current || typeof window === "undefined") return;
    hydratedRef.current = true;
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Partial<WizardDraft>;
        setDraft((cur) => ({ ...cur, ...parsed, password: "", confirmPassword: "" }));
      }
    } catch {
      // Ignore corrupt session draft
    }
    try {
      setDraft((cur) => ({
        ...cur,
        timezone: cur.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Toronto",
      }));
    } catch {
      // Keep default timezone
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || !hydratedRef.current) return;
    const { password: _p, confirmPassword: _c, ...safeDraft } = draft;
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(safeDraft));
    } catch {
      // Ignore quota errors (e.g. large logo)
    }
  }, [draft]);

  // Fetch canonical plans + apply URL query params
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/billing/plans", { signal: controller.signal, cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error("plans_unavailable");
        const data = (await res.json()) as RegistrationPlan[];
        if (controller.signal.aborted) return;
        const requested = new URLSearchParams(window.location.search);
        // URL parameters are initial intent, not a constraint on later user choices.
        // LocaleProvider handles the initial language. Never reset a user's language here.
        const applyInitialIntent = !signupIntentAppliedRef.current;
        signupIntentAppliedRef.current = true;
        const reqPlan = applyInitialIntent ? requested.get("plan") : null;
        const reqInterval = requested.get("interval") === "year" ? "year" : "month";
        const explicitCountry = billingCountry(requested.get("country") || "") ?? (requested.get("currency") === "CAD" ? billingCountry("CA") : undefined);
        const intentCountry = explicitCountry ?? billingCountry(billingCountryCode || "") ?? countryForLocale(locale) ?? billingCountry("CA")!;
        const reqCurrency = intentCountry.currency;
        const reqLang = requested.get("lang");
        const reqPack = requested.get("pack");
        if (applyInitialIntent) {
          writeSignupIntent({
            plan: reqPlan,
            interval: reqInterval,
            currency: reqCurrency,
            country: intentCountry.code,
            lang: reqLang || locale,
            pack: reqPack,
          });
        }
        setPlans(data);
        setDraft((cur) => ({
          ...cur,
          interval: applyInitialIntent && requested.get("interval") ? reqInterval : cur.interval,
          country: applyInitialIntent && (explicitCountry || !cur.city) ? intentCountry.value : cur.country,
          currencyCode: applyInitialIntent && (explicitCountry || !cur.city) ? reqCurrency : billingCountry(cur.country)?.currency || "CAD",
          planCode:
            data.find((p) => p.code === reqPlan)?.code ??
            data.find((p) => p.code === cur.planCode)?.code ??
            data[0]?.code ??
            "professional",
        }));
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError(t("Impossible de charger le catalogue des offres.", "Unable to load plans catalog."));
        }
      });
    return () => controller.abort();
  }, [locale, localeDefaults?.currency, billingCountryCode]);

  const activePlan = plans.find((p) => p.code === draft.planCode) ?? null;
  const selectedLocalQuote = MASTER_PLAN_CODES.includes(draft.planCode as MasterPlanCode)
    ? localQuote?.plans[draft.planCode as MasterPlanCode] : null;
  const selectedPrice = chosenCountry?.code === "CA"
    ? (draft.interval === "year" ? activePlan?.annual_price_cad : activePlan?.monthly_price_cad)
    : selectedLocalQuote?.[draft.interval === "year" ? "annual" : "monthly"];
  const maxModules = activePlan?.module_limit ?? null;
  const sectorOptions = useMemo(() => companySectorOptions(locale), [locale]);
  const subsectorOptions = useMemo(
    () => (draft.sectorCode ? companySubsectorOptions(draft.sectorCode, locale) : []),
    [draft.sectorCode, locale],
  );
  const recommendedModules = useMemo(() => {
    if (!draft.sectorCode) return [];
    const selectable = activePlan?.modules.filter((m) => m.selectable).map((m) => m.key);
    return recommendedModulesForSectors([draft.sectorCode], selectable);
  }, [draft.sectorCode, activePlan?.modules]);

  const update = <K extends keyof WizardDraft>(key: K, value: WizardDraft[K]) => {
    setError("");
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const handleLogoFile = (file: File | null) => {
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setError(t("Formats acceptés : PNG, JPEG ou WebP uniquement (SVG refusé).", "Allowed formats: PNG, JPEG or WebP only (SVG rejected)."));
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setError(t("Le logo doit faire moins de 2 Mo.", "Logo must be smaller than 2 MB."));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setDraft((prev) => ({ ...prev, logoDataUrl: reader.result as string, logoName: file.name }));
        setError("");
      }
    };
    reader.readAsDataURL(file);
  };

  const verifyLocation = async () => {
    if (!draft.city.trim() || !draft.country.trim()) {
      setError(t("Indiquez la ville et le pays avant de vérifier.", "Enter city and country before verifying."));
      return;
    }
    setGeoBusy(true);
    setError("");
    try {
      const res = await fetch("/api/v1/auth/geocode-preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          city: draft.city.trim(),
          country: draft.country.trim(),
          region: draft.provinceState.trim() || null,
          street: draft.addressStreet.trim() || null,
          postal_code: draft.postalCode.trim() || null,
        }),
      });
      const payload = (await res.json()) as { status?: string; timezone?: string | null; source?: string | null };
      if (res.ok && payload.status === "geocoded") {
        setDraft((prev) => ({
          ...prev,
          geoStatus: "geocoded",
          geoSource: payload.source || "verified",
          timezone: payload.timezone || prev.timezone,
        }));
      } else {
        setDraft((prev) => ({ ...prev, geoStatus: "failed", geoSource: "" }));
      }
    } catch {
      setDraft((prev) => ({ ...prev, geoStatus: "failed", geoSource: "" }));
    } finally {
      setGeoBusy(false);
    }
  };

  const toggleModule = (key: string) => {
    setError("");
    setDraft((prev) => {
      if (prev.selectedModules.includes(key)) {
        return { ...prev, selectedModules: prev.selectedModules.filter((k) => k !== key) };
      }
      if (maxModules !== null && prev.selectedModules.length >= maxModules) {
        setError(
          t(
            `Ce forfait inclut jusqu'à ${maxModules} modules métier.`,
            `This plan includes up to ${maxModules} business modules.`,
          ),
        );
        return prev;
      }
      return { ...prev, selectedModules: [...prev.selectedModules, key] };
    });
  };

  const validateStep = (current: number): string | null => {
    if (current === 1) {
      if (!draft.firstName.trim() || !draft.lastName.trim()) {
        return t("Renseignez votre prénom et votre nom.", "Enter your first and last name.");
      }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.email.trim())) {
        return t("Entrez un courriel professionnel valide.", "Enter a valid work email address.");
      }
      if (passwordScore(draft.password) < 5) {
        return s.passwordTooWeak;
      }
      if (draft.password !== draft.confirmPassword) {
        return s.passwordsDoNotMatch;
      }
    } else if (current === 2) {
      if (draft.companyName.trim().length < 2) {
        return t("Indiquez le nom de votre entreprise.", "Enter your company name.");
      }
    } else if (current === 3) {
      if (!draft.country.trim() || !draft.city.trim()) {
        return t("Indiquez le pays et la ville de l'entreprise.", "Enter the company country and city.");
      }
    } else if (current === 4) {
      if (!draft.sectorCode) {
        return t("Choisissez votre secteur d'activité.", "Choose your business sector.");
      }
      if (draft.sectorCode === "custom" && draft.customSectorName.trim().length < 2) {
        return customCopy.required;
      }
    } else if (current === 5) {
      if (!draft.deferredSetup && draft.orgStructure === "hierarchical_departments" && draft.departments.length === 0) {
        return t("Sélectionnez au moins un département ou reportez ce réglage.", "Select at least one department or defer this setup.");
      }
    } else if (current === 6) {
      if (!draft.planCode) {
        return t("Choisissez un abonnement.", "Choose a subscription plan.");
      }
      if (!hasLocalTariff) return unavailable;
    } else if (current === 7) {
      if (maxModules !== null && draft.selectedModules.length > maxModules) {
        return t(`Maximum ${maxModules} modules pour ce forfait.`, `Maximum ${maxModules} modules for this plan.`);
      }
    } else if (current === 9) {
      if (!ageGatePassed) {
        return t(
          "Veuillez confirmer votre admissibilité avant l'activation du compte.",
          "Please confirm your eligibility before activating the account.",
        );
      }
      if (!draft.trialTermsAccepted) {
        return t(
          "Veuillez accepter les conditions d'essai gratuit de 7 jours et de traitement des données.",
          "Please accept the 7-day free trial and data processing terms.",
        );
      }
    }
    return null;
  };

  const next = () => {
    const issue = validateStep(step);
    if (issue) {
      setError(issue);
      return;
    }
    setError("");
    if (step === 4 && draft.sectorCode) {
      const preset = SECTOR_DEFAULT_DEPTS[draft.sectorCode];
      if (preset) {
        setDraft((prev) => ({ ...prev, departments: preset }));
      }
    }
    setStep((cur) => Math.min(steps.length, cur + 1));
  };

  const prev = () => {
    setError("");
    setStep((cur) => Math.max(1, cur - 1));
  };

  const submit = async () => {
    for (let index = 1; index < steps.length; index += 1) {
      const issue = validateStep(index);
      if (issue) {
        setStep(index);
        setError(issue);
        return;
      }
    }
    setSubmitBusy(true);
    setError("");
    try {
      const payload = {
        company_name: draft.companyName.trim(),
        trade_name: draft.tradeName.trim() || null,
        company_email: (draft.companyEmail.trim() || draft.email.trim()).toLowerCase(),
        billing_email: (draft.companyEmail.trim() || draft.email.trim()).toLowerCase(),
        first_name: draft.firstName.trim(),
        last_name: draft.lastName.trim(),
        email: draft.email.trim().toLowerCase(),
        password: draft.password,
        country: draft.country.trim(),
        province_state: draft.provinceState.trim() || null,
        city: draft.city.trim(),
        address_street: draft.addressStreet.trim() || null,
        postal_code: draft.postalCode.trim() || null,
        timezone: draft.timezone.trim() || "America/Toronto",
        currency_code: chosenCountry?.currency || "CAD",
        ...(chosenCountry && chosenCountry.code !== "CA" ? { billing_country: chosenCountry.code } : {}),
        preferred_language: locale,
        sector_code: draft.sectorCode,
        subsector_code: draft.subsectorCode || null,
        industry: draft.sectorCode === "custom" ? draft.customSectorName.trim() : companySectorLabel(draft.sectorCode, locale),
        business_description: draft.businessDescription.trim() || null,
        is_adult_18_plus: ageGatePassed,
        plan_code: draft.planCode,
        billing_cycle: draft.interval === "year" ? "annual" : "monthly",
        selected_modules: draft.selectedModules,
        current_tools: draft.dataIntent !== "later" ? [draft.dataIntent] : [],
        company_logo_data_url: draft.logoDataUrl || null,
        trial_terms_accepted: draft.trialTermsAccepted,
        enterprise_config: {
          org_structure: draft.headcountBracket === "1" ? "solo" : draft.orgStructure,
          departments: draft.headcountBracket === "1" ? [] : draft.departments,
          site_organization: draft.siteOrganization,
          work_mode: draft.workMode,
          deferred_setup: draft.deferredSetup,
          headcount_bracket: draft.headcountBracket,
          exact_headcount: draft.exactHeadcount ? Number(draft.exactHeadcount) : null,
          site_count: draft.siteCount ? Number(draft.siteCount) : 1,
          primary_activity_code: draft.primaryActivityCode || null,
          primary_classification_system: draft.primaryClassificationSystem || null,
          business_description: draft.businessDescription.trim() || null,
          config_mode: draft.configMode,
        },
      };
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = (await res.json()) as { message?: string; detail?: string | Array<{ msg?: string }> };
      if (!res.ok) {
        const msg = Array.isArray(data.detail)
          ? data.detail.map((i) => i.msg).filter(Boolean).join(" ")
          : data.detail || data.message || s.genericError;
        throw new Error(String(msg).replace(/^Value error,\s*/i, "").trim());
      }
      if (typeof window !== "undefined") {
        window.sessionStorage.removeItem(STORAGE_KEY);
      }
      setSuccessMsg(
        data.message ||
          t(
            "Votre compte est créé. Vérifiez votre courriel pour poursuivre l'activation.",
            "Your account is created. Verify your email to continue activation.",
          ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : s.genericError);
    } finally {
      setSubmitBusy(false);
    }
  };

  const progressPct = Math.round((step / steps.length) * 100);
  const pwScore = passwordScore(draft.password);

  if (successMsg) {
    return (
      <main className="min-h-screen bg-gradient-to-b from-slate-50 to-white px-4 py-12 text-slate-900 dark:from-[#030918] dark:via-[#061329] dark:to-[#040b18] dark:text-white">
        <div className="mx-auto max-w-xl rounded-3xl border border-emerald-400/30 bg-white p-8 text-center shadow-2xl dark:bg-[#081730]">
          <div className="mx-auto mb-4 flex size-14 items-center justify-center rounded-2xl bg-emerald-500/15 text-emerald-500">
            <CheckCircle2 size={32} />
          </div>
          <h1 className="text-2xl font-extrabold">{t("Bienvenue sur AVENQO", "Welcome to AVENQO")}</h1>
          <p className="mt-2 font-semibold" data-testid="signup-payment-step-progress">{signupProgress(locale, 10, steps.length, paymentStep.title)}</p>
          <p className="mt-3 text-sm leading-relaxed text-slate-600 dark:text-slate-300">{successMsg}</p>
          <p className="mt-2 text-xs font-semibold text-amber-700 dark:text-amber-200" role="status">{paymentStep.notConfigured}</p>
          <p className="mt-2 text-sm">{paymentStep.verifyFirst}</p>
          <p className="mt-2 text-xs text-slate-500 dark:text-cyan-200/80">
            {t(
              "L'inscription ne déclenche aucun prélèvement. Les accords et les étapes d'activation applicables seront présentés après la vérification du courriel.",
              "Registration does not trigger a charge. Applicable agreements and activation steps will be presented after email verification.",
            )}
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-6 py-3 text-sm font-bold text-white shadow-lg"
            >
              {t("Se connecter à mon espace", "Sign in to my workspace")}
              <ArrowRight size={16} />
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-gradient-to-b from-slate-50 via-white to-slate-100 text-slate-900 dark:from-[#020816] dark:via-[#06132b] dark:to-[#030918] dark:text-white">
      {/* Top Bar */}
      <header className="mx-auto flex max-w-5xl items-center justify-between px-4 py-5 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <Image src="/brand/avenqo-logo.png" alt="AVENQO" width={120} height={32} className="h-7 w-auto" />
          <span className="hidden rounded-full border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-cyan-700 dark:text-cyan-200 sm:inline">
            {t("Essai gratuit 7 jours", "7-day free trial")}
          </span>
        </Link>
        <div className="flex items-center gap-2">
          <div className="rounded-xl border border-slate-300 bg-slate-900 px-1.5 py-0.5 text-white dark:border-white/15 dark:bg-white/10">
            <RegionLanguageSelector appearance="app" onBillingCountryChange={(code) => {
              const selected = billingCountry(code);
              if (selected) setDraft((prev) => ({ ...prev, country: selected.value, currencyCode: selected.currency, geoStatus: "idle" }));
            }} />
          </div>
          <ThemeToggle />
          <Link
            href="/login"
            className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-white/5 dark:text-slate-100"
          >
            {t("Connexion", "Sign in")}
          </Link>
        </div>
      </header>

      <div className="mx-auto max-w-4xl px-4 pb-16 sm:px-6">
        <div className="mb-6 text-center">
          <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
            {t("AVENQO — Configuration de votre espace", "AVENQO — Configure your workspace")}
          </h1>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-blue-100/75">
            {signupProgress(locale, step, steps.length, steps[step - 1].label)}
          </p>
        </div>

        {/* Interactive 10-step progress; payment resumes after verified sign-in. */}
        <nav aria-label={t("Progression de l'inscription", "Signup progress")} className="mb-6">
          <div className="mb-3 h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#0076FF] via-[#00B4D8] to-[#8B5CF6] transition-all duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>
          <ol className="grid grid-cols-2 gap-2 sm:grid-cols-5 lg:grid-cols-10">
            {steps.map((st) => {
              const Icon = st.icon;
              const done = st.id < step;
              const active = st.id === step;
              return (
                <li key={st.id}>
                  <button
                    type="button"
                    disabled={st.id > step}
                    onClick={() => {
                      if (st.id <= step) {
                        setError("");
                        setStep(st.id);
                      }
                    }}
                    className={`flex w-full flex-col items-center gap-1 rounded-xl border px-1.5 py-2 text-center text-[10px] font-bold transition ${
                      active
                        ? "border-cyan-400 bg-cyan-500/15 text-cyan-700 dark:text-cyan-200"
                        : done
                          ? "border-emerald-400/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-200"
                          : "border-slate-200 bg-white/60 text-slate-400 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-500"
                    }`}
                  >
                    {done ? <Check size={13} /> : <Icon size={13} />}
                    <span className="truncate max-w-full">{st.label}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>

        {/* Step Card */}
        <section className="rounded-3xl border border-slate-200 bg-white p-6 shadow-xl dark:border-cyan-400/20 dark:bg-[#07152a]/95 sm:p-8">
          {error && (
            <div role="alert" className="mb-5 flex items-start gap-2.5 rounded-2xl border border-rose-400/40 bg-rose-500/10 px-4 py-3 text-xs font-medium text-rose-700 dark:text-rose-200">
              <AlertCircle size={16} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* STEP 1 — Personal Account */}
          {step === 1 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold">{t("1. Votre compte personnel", "1. Your personal account")}</h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Prénom", "First name")}</span>
                  <input
                    type="text"
                    value={draft.firstName}
                    onChange={(e) => update("firstName", e.target.value)}
                    autoComplete="given-name"
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Nom", "Last name")}</span>
                  <input
                    type="text"
                    value={draft.lastName}
                    onChange={(e) => update("lastName", e.target.value)}
                    autoComplete="family-name"
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
              </div>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Courriel professionnel", "Work email")}</span>
                <input
                  type="email"
                  value={draft.email}
                  onChange={(e) => update("email", e.target.value)}
                  autoComplete="email"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                />
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Mot de passe", "Password")}</span>
                  <div className="relative">
                    <input
                      type={showPassword ? "text" : "password"}
                      value={draft.password}
                      onChange={(e) => update("password", e.target.value)}
                      autoComplete="new-password"
                      className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 pe-10 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
                      aria-label={t("Afficher le mot de passe", "Toggle password visibility")}
                      className="absolute end-3 top-1/2 -translate-y-1/2 text-slate-400"
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                  <div className="mt-1 flex gap-1">
                    {[1, 2, 3, 4, 5].map((lvl) => (
                      <span
                        key={lvl}
                        className={`h-1 flex-1 rounded-full ${
                          pwScore >= lvl
                            ? pwScore >= 5
                              ? "bg-emerald-500"
                              : pwScore >= 3
                                ? "bg-amber-400"
                                : "bg-rose-400"
                            : "bg-slate-200 dark:bg-white/10"
                        }`}
                      />
                    ))}
                  </div>
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Confirmer le mot de passe", "Confirm password")}</span>
                  <div className="relative">
                    <input
                      type={showConfirm ? "text" : "password"}
                      value={draft.confirmPassword}
                      onChange={(e) => update("confirmPassword", e.target.value)}
                      autoComplete="new-password"
                      className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 pe-10 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirm((v) => !v)}
                      aria-label={t("Afficher la confirmation", "Toggle confirm visibility")}
                      className="absolute end-3 top-1/2 -translate-y-1/2 text-slate-400"
                    >
                      {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </label>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {t(
                  "Minimum 10 caractères : minuscule, majuscule, chiffre et caractère spécial.",
                  "Minimum 10 characters: lowercase, uppercase, digit, and special character.",
                )}
              </p>
            </div>
          )}

          {/* STEP 2 — Company Identity & Logo */}
          {step === 2 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold">{t("2. Identité de votre entreprise", "2. Company identity")}</h2>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Dénomination légale", "Legal company name")}</span>
                <input
                  type="text"
                  value={draft.companyName}
                  onChange={(e) => update("companyName", e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                />
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Nom commercial (facultatif)", "Trade name (optional)")}</span>
                  <input
                    type="text"
                    value={draft.tradeName}
                    onChange={(e) => update("tradeName", e.target.value)}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Courriel entreprise (facultatif)", "Company email (optional)")}</span>
                  <input
                    type="email"
                    value={draft.companyEmail}
                    onChange={(e) => update("companyEmail", e.target.value)}
                    placeholder={draft.email || "contact@company.com"}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
              </div>
              <div className="rounded-2xl border border-dashed border-cyan-400/35 bg-cyan-500/5 p-5">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-center gap-3">
                    {draft.logoDataUrl ? (
                      <img
                        src={draft.logoDataUrl}
                        alt={t("Aperçu du logo", "Logo preview")}
                        className="size-14 rounded-xl border border-white/15 bg-white object-contain p-1"
                      />
                    ) : (
                      <div className="flex size-14 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
                        <Upload size={22} />
                      </div>
                    )}
                    <div>
                      <p className="text-xs font-bold">
                        {t("Logo de l'entreprise (PNG, JPEG ou WebP)", "Company logo (PNG, JPEG or WebP)")}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {draft.logoName || t("Optionnel · Maximum 2 Mo · Modifiable dans les paramètres", "Optional · Max 2 MB · Editable in settings")}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="cursor-pointer rounded-xl bg-cyan-500/15 px-3.5 py-2 text-xs font-bold text-cyan-700 hover:bg-cyan-500/25 dark:text-cyan-200">
                      {t("Choisir un logo", "Choose logo")}
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => handleLogoFile(e.target.files?.[0] ?? null)}
                      />
                    </label>
                    {draft.logoDataUrl && (
                      <button
                        type="button"
                        onClick={() => setDraft((prev) => ({ ...prev, logoDataUrl: "", logoName: "" }))}
                        className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-semibold dark:border-white/15"
                      >
                        {t("Retirer", "Remove")}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* STEP 3 — Company Size (1..>500,000) & Official Location (BEFORE Sector!) */}
          {step === 3 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold">{t("3. Taille de l'entreprise et localisation", "3. Company size and location")}</h2>
              <div className="rounded-2xl border border-cyan-500/20 bg-cyan-500/5 p-4 space-y-3" data-testid="phase8-headcount-section">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-cyan-800 dark:text-cyan-200">
                    {t("Combien de personnes travaillent dans votre entreprise ?", "How many people work in your company?")}
                  </span>
                  <span className="text-[11px] text-slate-500 dark:text-slate-400">
                    {t("Distinct du nombre de sièges de votre abonnement", "Distinct from subscription seat limits")}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-5">
                  {HEADCOUNT_BRACKETS.map((b) => {
                    const selected = draft.headcountBracket === b.id;
                    return (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() =>
                          setDraft((prev) => ({
                            ...prev,
                            headcountBracket: b.id,
                            orgStructure: b.id === "1" ? "solo" : prev.orgStructure === "solo" ? "team_manager" : prev.orgStructure,
                            departments: b.id === "1" ? [] : prev.departments,
                          }))
                        }
                        className={`rounded-xl border px-2 py-2 text-[11px] font-semibold transition ${
                          selected
                            ? "border-[#0076FF] bg-[#0076FF] text-white"
                            : "border-slate-300 bg-white text-slate-700 hover:border-cyan-400 dark:border-white/15 dark:bg-[#0c1d38] dark:text-slate-200"
                        }`}
                      >
                        {t(b.labelFr, b.labelEn)}
                      </button>
                    );
                  })}
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="space-y-1 text-xs font-semibold">
                    <span>{t("Effectif exact (facultatif)", "Exact headcount (optional)")}</span>
                    <input
                      type="number"
                      min={1}
                      value={draft.exactHeadcount}
                      onChange={(e) => update("exactHeadcount", e.target.value)}
                      placeholder="Ex. 76"
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                    />
                  </label>
                  <label className="space-y-1 text-xs font-semibold">
                    <span>{t("Nombre de sites / établissements", "Number of locations / sites")}</span>
                    <input
                      type="number"
                      min={1}
                      value={draft.siteCount}
                      onChange={(e) => update("siteCount", e.target.value)}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                    />
                  </label>
                </div>
                {draft.headcountBracket === "1" && (
                  <p className="text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                    {t("Travailleur autonome : aucun département ni hiérarchie obligatoire ne vous sera imposé.", "Solo worker: no mandatory departments or hierarchy will be forced.")}
                  </p>
                )}
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Pays", "Country")}</span>
                  <select
                    value={draft.country}
                    onChange={(e) => { const value = e.target.value; const selected = billingCountry(value); if (selected) setBillingCountry?.(selected.code); setDraft((prev) => ({ ...prev, country: value, currencyCode: selected?.currency || "CAD", geoStatus: "idle" })); }}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  >
                    {countryOptions(locale, draft.country).map(option => (
                      <option key={option.code} value={option.value}>{option.label}</option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Province / État / Région", "Province / State / Region")}</span>
                  <input
                    type="text"
                    value={draft.provinceState}
                    onChange={(e) => setDraft((prev) => ({ ...prev, provinceState: e.target.value, geoStatus: "idle" }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Ville", "City")}</span>
                  <input
                    type="text"
                    value={draft.city}
                    onChange={(e) => setDraft((prev) => ({ ...prev, city: e.target.value, geoStatus: "idle" }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Code postal", "Postal code")}</span>
                  <input
                    type="text"
                    value={draft.postalCode}
                    onChange={(e) => setDraft((prev) => ({ ...prev, postalCode: e.target.value, geoStatus: "idle" }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
              </div>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Adresse professionnelle (facultatif)", "Business address (optional)")}</span>
                <input
                  type="text"
                  value={draft.addressStreet}
                  onChange={(e) => setDraft((prev) => ({ ...prev, addressStreet: e.target.value, geoStatus: "idle" }))}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                />
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="space-y-1 text-xs font-semibold">
                  <span>{t("Devise principale", "Primary currency")}</span>
                  <input readOnly value={chosenCountry?.currency || ""} className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white" />
                </label>
                <div className="space-y-1 text-xs font-semibold">
                  <span>{t("Fuseau horaire", "Timezone")}</span>
                  <select aria-label={t("Fuseau horaire", "Timezone")} value={draft.timezone} onChange={e => setDraft(prev => ({ ...prev, timezone: e.target.value, geoStatus: "idle" }))} className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white">
                    {timezoneOptions(draft.timezone).map(zone => <option key={zone} value={zone}>{timezoneLabel(zone, locale)}</option>)}
                  </select>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => void verifyLocation()}
                  disabled={geoBusy}
                  className="inline-flex items-center gap-2 rounded-xl border border-cyan-400/40 bg-cyan-500/15 px-4 py-2 text-xs font-bold text-cyan-700 hover:bg-cyan-500/25 disabled:opacity-50 dark:text-cyan-200"
                >
                  {geoBusy ? <LoaderCircle size={14} className="animate-spin" /> : <MapPin size={14} />}
                  {t("Vérifier la localisation et le fuseau horaire", "Verify location & timezone")}
                </button>
                {draft.geoStatus === "failed" && (
                  <span className="text-xs font-semibold text-amber-600 dark:text-amber-300">
                    {t("Localisation non confirmée — vérifiez le nom de la ville.", "Location not confirmed — check the city name.")}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* STEP 4 — Sector (required) & Subsector (optional / "Non précisé") */}
          {step === 4 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold">{t("4. Secteur et sous-secteur d'activité", "4. Sector and subsector")}</h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {t(
                  "Votre espace, vos KPI, vos modules recommandés et vos postes s'adaptent automatiquement. Le sous-secteur reste facultatif.",
                  "Your workspace, KPIs, recommended modules, and roles adapt automatically. Subsector is optional.",
                )}
              </p>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Rechercher dans les classifications économiques mondiales (SCIAN, NAICS, NACE, ISIC)", "Search worldwide official economic classifications (NAICS, NACE, UK SIC, ISIC)")}</span>
                <input
                  type="text"
                  value={activityQuery}
                  onChange={(e) => setActivityQuery(e.target.value)}
                  placeholder={t("Ex. frigorifique, pharmacie, restaurant, coiffure, construction...", "e.g. refrigerated, pharmacy, restaurant, hair, construction...")}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                />
                {worldwideActivities.length > 0 && (
                  <div className="mt-2 flex max-h-32 flex-wrap gap-1.5 overflow-y-auto">
                    {worldwideActivities.map((act) => (
                      <button
                        key={`${act.system}:${act.code}`}
                        type="button"
                        onClick={() =>
                          setDraft((prev) => ({
                            ...prev,
                            primaryActivityCode: act.code,
                            primaryClassificationSystem: act.system,
                            primaryActivityTitle: act.title,
                            sectorCode: sectorOptions.some((o) => o.code === act.avenqo_sector) ? act.avenqo_sector : prev.sectorCode,
                          }))
                        }
                        className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold ${
                          draft.primaryActivityCode === act.code
                            ? "border-[#0076FF] bg-[#0076FF]/15 text-[#0076FF] dark:text-cyan-200"
                            : "border-slate-200 bg-slate-50 text-slate-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-300"
                        }`}
                      >
                        {act.system} {act.code} · {act.title.slice(0, 48)}
                      </button>
                    ))}
                  </div>
                )}
              </label>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Décrivez votre entreprise avec vos mots (facultatif)", "Describe your business in your own words (optional)")}</span>
                <textarea
                  rows={2}
                  maxLength={2000}
                  value={draft.businessDescription}
                  onChange={(e) => update("businessDescription", e.target.value)}
                  placeholder={t("Ex. Entreprise de transport frigorifique avec 60 chauffeurs et 3 sites.", "e.g. Refrigerated freight company with 60 drivers and 3 sites.")}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                />
              </label>
              <label className="block space-y-1 text-xs font-semibold">
                <span>{t("Secteur d'activité (obligatoire)", "Business sector (required)")}</span>
                <select
                  aria-label={t("Secteur d'activité", "Business sector")}
                  value={draft.sectorCode}
                  onChange={(e) => setDraft((prev) => ({ ...prev, sectorCode: e.target.value, subsectorCode: "" }))}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                >
                  <option value="">{t("Sélectionnez votre secteur...", "Select your sector...")}</option>
                  {sectorOptions.map((opt) => (
                    <option key={opt.code} value={opt.code}>{opt.label}</option>
                  ))}
                </select>
              </label>
              <div
                data-testid="visual-sector-grid"
                className="grid max-h-56 grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3"
              >
                {sectorOptions.map((opt, idx) => {
                  const active = draft.sectorCode === opt.code;
                  const gradients = [
                    "from-cyan-500/25 via-blue-600/20 to-slate-900",
                    "from-indigo-500/25 via-purple-600/20 to-slate-900",
                    "from-emerald-500/25 via-teal-600/20 to-slate-900",
                    "from-sky-500/25 via-indigo-600/20 to-slate-900",
                  ];
                  return (
                    <button
                      key={opt.code}
                      type="button"
                      onClick={() => setDraft((prev) => ({ ...prev, sectorCode: opt.code, subsectorCode: "" }))}
                      className={`group rounded-xl border p-2.5 text-left transition bg-gradient-to-br ${gradients[idx % gradients.length]} ${
                        active
                          ? "border-cyan-400 ring-1 ring-cyan-400/60"
                          : "border-white/10 hover:border-cyan-400/45"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span className="text-[10px] font-mono text-cyan-300/80">
                          {String(idx + 1).padStart(2, "0")}
                        </span>
                        {active && <CheckCircle2 className="w-3.5 h-3.5 text-cyan-300" />}
                      </div>
                      <div className="text-[11px] font-bold leading-snug text-white line-clamp-2">
                        {opt.label}
                      </div>
                    </button>
                  );
                })}
              </div>
              {draft.sectorCode === "custom" && (
                <label className="block space-y-1 text-xs font-semibold">
                  <span>{customCopy.label} *</span>
                  <input
                    aria-label={customCopy.label}
                    value={draft.customSectorName}
                    onChange={(e) => update("customSectorName", e.target.value)}
                    minLength={2}
                    maxLength={120}
                    required
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  />
                </label>
              )}
              {draft.sectorCode && (
                <label className="block space-y-1 text-xs font-semibold">
                  <span>{t("Sous-secteur (facultatif)", "Subsector (optional)")}</span>
                  <select
                    aria-label={t("Sous-secteur", "Subsector")}
                    value={draft.subsectorCode}
                    onChange={(e) => update("subsectorCode", e.target.value)}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-[#0c1d38] dark:text-white"
                  >
                    <option value="">{t("Non précisé", "Not specified")}</option>
                    {subsectorOptions.map((sub) => (
                      <option key={sub.code} value={sub.code}>{sub.label}</option>
                    ))}
                  </select>
                </label>
              )}
              {draft.sectorCode && (
                <div className="rounded-2xl border border-cyan-400/25 bg-cyan-500/5 p-4 text-xs">
                  <p className="font-bold text-cyan-700 dark:text-cyan-200">
                    {t("Configuration sectorielle prête", "Sector configuration ready")} : {companySectorLabel(draft.sectorCode, locale)}
                  </p>
                  <p className="mt-1 text-slate-600 dark:text-slate-300">
                    {draft.subsectorCode
                      ? t("Spécialisation appliquée à votre espace.", "Specialization applied to your workspace.")
                      : t("Configuration générale valide du secteur chargée (modifiable plus tard dans Paramètres).", "Valid general sector configuration loaded (editable later in Settings).")}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* STEP 5 — Enterprise Configuration Engine (exact founder mockup) */}
          {step === 5 && (
            <div className="space-y-5">
              <div>
                <h2 className="text-lg font-extrabold">{t("5. Configurez votre entreprise", "5. Configure your company")}</h2>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  {t(
                    "Personnalisez votre environnement selon votre organisation. Aucun droit sensible n'est accordé automatiquement sans votre validation.",
                    "Customize your workspace to match your organization. No sensitive permissions are automatically granted without your approval.",
                  )}
                </p>
              </div>

              <div className="grid gap-3 sm:grid-cols-2" data-testid="phase8-config-mode-toggle">
                <button
                  type="button"
                  onClick={() => update("configMode", "ai_recommended")}
                  className={`rounded-2xl border p-3.5 text-left transition ${
                    draft.configMode === "ai_recommended"
                      ? "border-[#0076FF] bg-[#0076FF]/15 text-slate-900 dark:text-white"
                      : "border-slate-200 bg-white text-slate-700 dark:border-white/10 dark:bg-[#0c1d38] dark:text-slate-300"
                  }`}
                >
                  <p className="text-xs font-bold flex items-center gap-1.5"><Sparkles size={14} className="text-cyan-400" />{t("Avec l'intelligence Avenqo (Recommandé)", "With Avenqo Intelligence (Recommended)")}</p>
                  <p className="mt-1 text-[11px] opacity-80">{t("Recommandations selon votre taille, pays et activité. Validation requise.", "Recommendations grounded in your size, country, and activity. Owner approval required.")}</p>
                </button>
                <button
                  type="button"
                  onClick={() => update("configMode", "manual")}
                  className={`rounded-2xl border p-3.5 text-left transition ${
                    draft.configMode === "manual"
                      ? "border-[#0076FF] bg-[#0076FF]/15 text-slate-900 dark:text-white"
                      : "border-slate-200 bg-white text-slate-700 dark:border-white/10 dark:bg-[#0c1d38] dark:text-slate-300"
                  }`}
                >
                  <p className="text-xs font-bold">{t("Configuration manuelle", "Manual configuration")}</p>
                  <p className="mt-1 text-[11px] opacity-80">{t("Choisissez vous-même vos départements, postes et permissions.", "Choose your own departments, roles, and permissions.")}</p>
                </button>
              </div>

              <div className="space-y-2">
                <p className="text-xs font-bold">{t("Structure organisationnelle", "Organizational structure")}</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {ORG_STRUCTURES.map((opt) => {
                    const checked = draft.orgStructure === opt.id;
                    return (
                      <label
                        key={opt.id}
                        className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs font-semibold transition ${
                          checked
                            ? "border-cyan-400 bg-cyan-500/15 text-cyan-800 dark:text-cyan-100"
                            : "border-slate-200 bg-slate-50/70 dark:border-white/10 dark:bg-white/[0.03]"
                        }`}
                      >
                        <input
                          type="radio"
                          name="orgStructure"
                          checked={checked}
                          onChange={() => update("orgStructure", opt.id)}
                          className="accent-cyan-500"
                        />
                        <span>{t(opt.labelFr, opt.labelEn)}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-2">
                <p className="text-xs font-bold">{t("Départements de votre entreprise", "Company departments")}</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {DEPARTMENTS.map((dept) => {
                    const checked = draft.departments.includes(dept.id);
                    return (
                      <label
                        key={dept.id}
                        className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs font-semibold transition ${
                          checked
                            ? "border-cyan-400 bg-cyan-500/15 text-cyan-800 dark:text-cyan-100"
                            : "border-slate-200 bg-slate-50/70 dark:border-white/10 dark:bg-white/[0.03]"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setDraft((prev) => ({
                              ...prev,
                              departments: checked
                                ? prev.departments.filter((d) => d !== dept.id)
                                : [...prev.departments, dept.id],
                            }))
                          }
                          className="accent-cyan-500"
                        />
                        <span>{t(dept.labelFr, dept.labelEn)}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                  <p className="text-xs font-bold">{t("Organisation des établissements", "Location organization")}</p>
              <div className="space-y-2">
                    {SITE_ORGS.map((opt) => {
                      const checked = draft.siteOrganization === opt.id;
                      return (
                        <label
                          key={opt.id}
                          className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
                            checked
                              ? "border-cyan-400 bg-cyan-500/15 text-cyan-800 dark:text-cyan-100"
                              : "border-slate-200 bg-slate-50/70 dark:border-white/10 dark:bg-white/[0.03]"
                          }`}
                        >
                          <input
                            type="radio"
                            name="siteOrganization"
                            checked={checked}
                            onChange={() => update("siteOrganization", opt.id)}
                            className="accent-cyan-500"
                          />
                          <span>{t(opt.labelFr, opt.labelEn)}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>

              <div className="space-y-2">
                  <p className="text-xs font-bold">{t("Mode de travail", "Work mode")}</p>
              <div className="space-y-2">
                    {WORK_MODES.map((opt) => {
                      const checked = draft.workMode === opt.id;
                      return (
                        <label
                          key={opt.id}
                          className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
                            checked
                              ? "border-cyan-400 bg-cyan-500/15 text-cyan-800 dark:text-cyan-100"
                              : "border-slate-200 bg-slate-50/70 dark:border-white/10 dark:bg-white/[0.03]"
                          }`}
                        >
                          <input
                            type="radio"
                            name="workMode"
                            checked={checked}
                            onChange={() => update("workMode", opt.id)}
                            className="accent-cyan-500"
                          />
                          <span>{t(opt.labelFr, opt.labelEn)}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
              </div>

              <label className="flex items-start gap-2.5 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs dark:border-white/10 dark:bg-white/[0.03]">
                <input
                  type="checkbox"
                  checked={draft.deferredSetup}
                  onChange={(e) => update("deferredSetup", e.target.checked)}
                  className="mt-0.5 accent-cyan-500"
                />
                <span>
                  {t(
                    "Reporter les réglages non essentiels (postes, divisions, circuits d'approbation) après l'inscription.",
                    "Defer non-essential settings (positions, divisions, approval workflows) until after signup.",
                  )}
                </span>
              </label>

              <div
                data-testid="enterprise-config-summary"
                className="rounded-2xl border border-emerald-400/30 bg-emerald-500/10 p-4 text-xs"
              >
                <p className="flex items-center gap-2 font-bold text-emerald-700 dark:text-emerald-200">
                  <CheckCircle2 size={15} />
                  {t("Configuration personnalisée", "Custom configuration")}
                </p>
                <p className="mt-1 text-slate-700 dark:text-slate-200">
                  {t(
                    `${draft.departments.length} département(s) sélectionné(s) · ${ORG_STRUCTURES.find((o) => o.id === draft.orgStructure)?.labelFr ?? draft.orgStructure}`,
                    `${draft.departments.length} department(s) selected · ${ORG_STRUCTURES.find((o) => o.id === draft.orgStructure)?.labelEn ?? draft.orgStructure}`,
                  )}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                  {t(
                    "Les capacités finales respecteront votre abonnement (aucune taille d'équipe manuelle requise).",
                    "Final capacities strictly follow your subscription plan (no manual team size required).",
                  )}
                </p>
              </div>
            </div>
          )}

          {/* STEP 6 — Subscription Plan (NO manual team size field!) */}
          {step === 6 && (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-extrabold">{t("6. Choix de l'abonnement", "6. Choose your plan")}</h2>
                <div className="inline-flex rounded-full border border-slate-200 bg-slate-100 p-1 text-xs font-bold dark:border-white/15 dark:bg-[#0c1d38]" role="group" aria-label={billingCopy.period} dir="ltr">
                  <button
                    type="button"
                    aria-pressed={draft.interval === "month"}
                    onClick={() => update("interval", "month")}
                    className={`rounded-full px-3.5 py-1.5 ${draft.interval === "month" ? "bg-[#0076FF] text-white" : "text-slate-600 dark:text-slate-300"}`}
                  >
                    {billingCopy.monthly}
                  </button>
                  <button
                    type="button"
                    aria-pressed={draft.interval === "year"}
                    onClick={() => update("interval", "year")}
                    className={`rounded-full px-3.5 py-1.5 ${draft.interval === "year" ? "bg-[#0076FF] text-white" : "text-slate-600 dark:text-slate-300"}`}
                  >
                    {billingCopy.annual}
                  </button>
                </div>
              </div>

              <div className="grid gap-4 md:grid-cols-3">
                {plans.map((plan) => {
                  const selected = draft.planCode === plan.code;
                  const localPlan = MASTER_PLAN_CODES.includes(plan.code as MasterPlanCode) ? localQuote?.plans[plan.code as MasterPlanCode] : null;
                  const price = chosenCountry?.code === "CA" ? (draft.interval === "year" ? plan.annual_price_cad : plan.monthly_price_cad) : localPlan?.[draft.interval === "year" ? "annual" : "monthly"];
                  return (
                    <button
                      key={plan.code}
                      type="button"
                      onClick={() => setDraft((prev) => ({
                        ...prev,
                        planCode: plan.code,
                      }))}
                      className={`flex flex-col rounded-2xl border p-5 text-start transition ${
                        selected
                          ? "border-cyan-400 bg-cyan-500/10 ring-2 ring-cyan-400/30"
                          : "border-slate-200 bg-slate-50/70 hover:border-cyan-400/50 dark:border-white/10 dark:bg-white/[0.03]"
                      }`}
                    >
                      <div className="flex w-full items-center justify-between">
                        <span className="text-sm font-extrabold">{plan.name}</span>
                        {selected && <CheckCircle2 size={18} className="text-cyan-400" />}
                      </div>
                      <p className="mt-3 text-2xl font-extrabold tabular-nums">
                        {plan.requires_sales_contact && <span className="me-1 text-xs font-semibold opacity-75">{billingCopy.from}</span>}
                        {price != null && chosenCountry ? formatLocalPrice(price, chosenCountry.currency, locale) : unavailable}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {chosenCountry?.currency} / {draft.interval === "year" ? billingCopy.year : billingCopy.month}
                      </p>
                      <ul className="mt-4 space-y-2 text-xs text-slate-700 dark:text-slate-200">
                        <li className="flex items-center gap-2"><Check size={14} className="text-cyan-400" />{commercialModuleCount(locale, plan.module_limit, plan.modules.filter(m => m.selectable).length)}</li>
                        {commercialPlanCopy(locale)[plan.code === "enterprise" ? 2 : plan.code === "professional" ? 1 : 0].items.map(item => <li key={item} className="flex items-center gap-2"><Check size={14} className="text-cyan-400" />{item}</li>)}
                      </ul>
                    </button>
                  );
                })}
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {t(
                  "Chaque employé dispose de son propre compte sur invitation. Les droits acquis des clients existants sont préservés.",
                  "Each employee can have their own invited account. Existing customers' acquired rights are preserved.",
                )}
              </p>
            </div>
          )}

          {/* STEP 7 — Module Customization */}
          {step === 7 && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-extrabold">{t("7. Configuration des modules", "7. Module selection")}</h2>
                <span className="rounded-full border border-cyan-400/35 bg-cyan-500/15 px-3 py-1 text-xs font-extrabold text-cyan-700 dark:text-cyan-200">
                  {draft.selectedModules.length} / {maxModules ?? activePlan?.modules.filter(m => m.selectable).length ?? 0}
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {t(
                  "AVENQO Central est toujours inclus et ne consomme pas d'emplacement module.",
                  "AVENQO Central is always included and does not consume a module slot.",
                )}
              </p>
              {maxModules !== null && recommendedModules.length > maxModules && (
                <p className="rounded-xl border border-purple-400/40 p-3 text-sm" role="status">
                  {t("Vos recommandations dépassent la capacité du forfait. Choisissez vos priorités ou revenez au choix du forfait pour une offre supérieure.", "Your recommendations exceed the plan capacity. Choose your priorities or return to select a larger plan.")}
                </p>
              )}
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {(activePlan?.modules ?? []).filter((m) => m.selectable && m.key !== "workflow").map((mod) => {
                  const active = draft.selectedModules.includes(mod.key);
                  const isRec = recommendedModules.includes(mod.key);
                  return (
                    <button
                      key={mod.key}
                      type="button"
                      onClick={() => toggleModule(mod.key)}
                      aria-pressed={active}
                      className={`flex flex-col items-start rounded-2xl border p-4 text-start transition ${
                        active
                          ? "border-cyan-400 bg-cyan-500/15 ring-1 ring-cyan-400/30"
                          : "border-slate-200 bg-slate-50/70 hover:border-cyan-400/40 dark:border-white/10 dark:bg-white/[0.03]"
                      }`}
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span className="text-sm font-bold">{localizeModuleName(mod.key, locale)}</span>
                        {active && <CheckCircle2 size={16} className="text-cyan-400" />}
                      </div>
                      {isRec && (
                        <span className="mt-1 rounded-full bg-purple-500/20 px-2 py-0.5 text-[10px] font-bold text-purple-700 dark:text-purple-200">
                          {t("Recommandé pour votre secteur", "Recommended for your sector")}
                        </span>
                      )}
                      <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600 dark:text-slate-300">
                        {localizeModuleDescription(mod.key, locale, mod.description)}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* STEP 8 — Connect Data or Skip for Later */}
          {step === 8 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold">{t("8. Connexion des données", "8. Connect data")}</h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {t(
                  "Choisissez comment vous prévoyez alimenter votre espace. Vous pouvez terminer cette étape plus tard sans bloquer l'activation.",
                  "Choose how you plan to feed your workspace. You can complete this step later without blocking activation.",
                )}
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                {DATA_SOURCE_CHOICES.map((opt) => {
                  const selected = draft.dataIntent === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => update("dataIntent", opt.id)}
                      className={`flex items-center justify-between rounded-2xl border p-4 text-start text-xs font-bold transition ${
                        selected
                          ? "border-cyan-400 bg-cyan-500/15 text-cyan-800 dark:text-cyan-100"
                          : "border-slate-200 bg-slate-50/70 dark:border-white/10 dark:bg-white/[0.03]"
                      }`}
                    >
                      <span>{t(opt.labelFr, opt.labelEn)}</span>
                      {selected && <CheckCircle2 size={16} className="text-cyan-400" />}
                    </button>
                  );
                })}
              </div>
              <SectorConnectorSelector
                sectorCode={draft.sectorCode}
                selected={selectedConnectors}
                onChange={setSelectedConnectors}
              />
            </div>
          )}

          {/* STEP 9 — Summary & 7-Day Free Trial Activation */}
          {step === 9 && (
            <div className="space-y-5">
              <h2 className="text-lg font-extrabold">{t("9. Récapitulatif et activation", "9. Summary and activation")}</h2>
              <dl className="grid gap-3 rounded-2xl border border-cyan-400/20 bg-slate-50 p-4 text-xs dark:bg-[#0c1d38] sm:grid-cols-2">
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Compte", "Account")}</dt>
                  <dd className="mt-0.5 font-bold">{draft.firstName} {draft.lastName} · {draft.email}</dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Entreprise", "Company")}</dt>
                  <dd className="mt-0.5 font-bold">{draft.companyName}{draft.tradeName ? ` (${draft.tradeName})` : ""}</dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Localisation & Fuseau", "Location & Timezone")}</dt>
                  <dd className="mt-0.5 font-bold">{draft.city}, {draft.country} · <span className="font-mono">{draft.timezone}</span></dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Secteur", "Sector")}</dt>
                  <dd className="mt-0.5 font-bold">
                    {draft.sectorCode === "custom" ? draft.customSectorName : companySectorLabel(draft.sectorCode, locale)}
                    {draft.subsectorCode ? ` · ${companySubsectorLabel(draft.subsectorCode, locale)}` : ` · ${t("Non précisé", "Not specified")}`}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Structure entreprise", "Company setup")}</dt>
                  <dd className="mt-0.5 font-bold">
                    {ORG_STRUCTURES.find((o) => o.id === draft.orgStructure)?.[isFr ? "labelFr" : "labelEn"]} · {draft.departments.length} {t("département(s)", "dept(s)")}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Abonnement", "Plan")}</dt>
                  <dd className="mt-0.5 font-bold">{activePlan?.name} ({draft.interval === "year" ? t("Annuel", "Annual") : t("Mensuel", "Monthly")})</dd>
                </div>
                <div>
                  <dt className="text-slate-500 dark:text-slate-400">{t("Modules sélectionnés", "Selected modules")}</dt>
                  <dd className="mt-0.5 font-bold">{draft.selectedModules.length > 0 ? draft.selectedModules.map((key) => localizeModuleName(key, locale)).join(", ") : t("À choisir plus tard", "Choose later")}</dd>
                </div>
              </dl>

              {/* Account-owner eligibility is checked only at activation, not while configuring the workspace. */}
              {!ageGatePassed && (
                <div className="mb-6 rounded-2xl border border-cyan-400/25 bg-slate-50 p-5 dark:bg-[#0c1d38]" data-testid="age-eligibility-gate">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="space-y-1 max-w-2xl">
                      <div className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-cyan-700 dark:text-cyan-300">
                        <ShieldCheck size={12} />
                        {t("Admissibilité · 18 ans et plus", "Eligibility · 18+")}
                      </div>
                      <h2 className="text-base font-extrabold">
                        {t("Confirmez votre âge avant de créer votre espace professionnel", "Confirm your age before creating your business workspace")}
                      </h2>
                      <p className="text-xs text-slate-600 dark:text-slate-300">
                        {t(
                          "L'accès standard à AVENQO est réservé aux personnes âgées de 18 ans et plus. Cette confirmation est simple et ne vous prend qu'un clic.",
                          "Standard AVENQO access is reserved for adults aged 18 and older. This confirmation takes just one click.",
                        )}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <button
                        type="button"
                        data-testid="age-gate-confirm-adult"
                        onClick={() => {
                          setShowMinorNotice(false);
                          setAgeGatePassed(true);
                        }}
                        className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2.5 text-xs font-bold text-white shadow hover:opacity-95"
                      >
                        <CheckCircle2 size={15} />
                        {t("J'ai 18 ans ou plus", "I am 18 or older")}
                      </button>
                      <button
                        type="button"
                        data-testid="age-gate-minor-btn"
                        onClick={() => setShowMinorNotice(true)}
                        className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 dark:border-white/15 dark:text-slate-200 dark:hover:bg-white/10"
                      >
                        {t("J'ai moins de 18 ans", "I am under 18")}
                      </button>
                    </div>
                  </div>
                  {showMinorNotice && (
                    <div className="mt-4 rounded-xl border border-amber-400/40 bg-amber-500/10 p-3.5 text-xs text-amber-800 dark:text-amber-200" data-testid="age-gate-minor-notice">
                      <p className="font-bold">
                        {t("Parcours entrepreneur mineur temporairement désactivé", "Minor entrepreneur pathway currently unavailable")}
                      </p>
                      <p className="mt-1">
                        {t(
                          "Pour protéger les jeunes utilisateurs et respecter les politiques des fournisseurs d'IA, la création de compte pour les moins de 18 ans nécessite une validation juridique et une revue humaine préalable. Aucun accès IA n'est accordé sans cette validation.",
                          "To protect younger users and comply with AI provider policies, accounts for users under 18 require legal validation and prior human review. No AI access is granted without approval.",
                        )}
                      </p>
                    </div>
                  )}
                </div>
              )}

              <div className="rounded-2xl border border-amber-400/30 bg-amber-500/10 p-4 text-xs text-amber-900 dark:text-amber-100">
                <p className="font-bold">{t("Conditions de l'essai gratuit de 7 jours", "7-day free trial terms")}</p>
                <p className="mt-1 leading-relaxed opacity-90">
                  {t(
                    "L'essai admissible offre 7 jours sans prélèvement immédiat. Vous devrez vérifier votre courriel, accepter les accords applicables et terminer les étapes d'activation indiquées. Les modalités de paiement et d'annulation sont confirmées avant tout abonnement. Aucune donnée n'est supprimée en cas d'expiration.",
                    "The eligible trial offers 7 days with no immediate charge. Verify your email, accept the applicable agreements, and complete the indicated activation steps. Payment and cancellation terms are confirmed before any subscription. No data is deleted upon expiration.",
                  )}
                </p>
              </div>

              <label className="flex items-start gap-3 text-xs">
                <input
                  type="checkbox"
                  checked={draft.trialTermsAccepted}
                  onChange={(e) => update("trialTermsAccepted", e.target.checked)}
                  className="mt-0.5 size-4 rounded border-slate-300"
                />
                <span>
                  {t(
                    "J'accepte les conditions d'essai gratuit de 7 jours et de traitement des données d'AVENQO.",
                    "I accept AVENQO's 7-day free trial and data processing terms.",
                  )}
                </span>
              </label>
            </div>
          )}

          {step === 10 && (
            <section className="space-y-4" data-testid="signup-payment-step">
              <h2 className="text-lg font-extrabold">{signupProgress(locale, 10, steps.length, paymentStep.title)}</h2>
              <div className="rounded-2xl border border-cyan-400/25 bg-slate-50 p-5 dark:bg-[#0c1d38]">
                <div className="flex items-center gap-2 text-sm font-bold text-amber-700 dark:text-amber-200" role="status">
                  <CreditCard size={18} aria-hidden="true" />
                  {paymentStep.notConfigured}
                </div>
                <p className="mt-3 text-sm leading-relaxed">{paymentStep.verifyFirst}</p>
                <p className="mt-3 text-xs font-semibold text-slate-600 dark:text-slate-300">
                  {t("Essai gratuit 7 jours", "7-day free trial")} · {activePlan?.name} · {draft.interval === "year" ? t("Annuel", "Annual") : t("Mensuel", "Monthly")}
                </p>
                <dl className="mt-4 grid gap-2 text-xs">
                  <div className="flex justify-between gap-3">
                    <dt>{t("Abonnement", "Plan")}</dt>
                    <dd className="font-bold tabular-nums" data-testid="signup-payment-plan-price">
                      {selectedPrice != null && chosenCountry ? formatLocalPrice(selectedPrice, chosenCountry.currency, locale) : unavailable}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt>{t("Montant dû aujourd’hui", "Amount due today")}</dt>
                    <dd className="font-bold tabular-nums">{chosenCountry ? formatLocalPrice(0, chosenCountry.currency, locale) : "—"}</dd>
                  </div>
                  <div className="flex justify-between gap-3"><dt>{t("Premier prélèvement", "First charge")}</dt><dd className="text-end">{trialCopy.firstCharge}</dd></div>
                  <div className="flex justify-between gap-3"><dt>{t("Renouvellement", "Renewal")}</dt><dd className="text-end">{trialCopy.renewal}</dd></div>
                </dl>
              </div>
            </section>
          )}

          {/* Footer Navigation */}
          <div className="mt-8 flex items-center justify-between gap-3 border-t border-slate-200 pt-5 dark:border-white/10">
            <button
              type="button"
              onClick={prev}
              disabled={step === 1 || submitBusy}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 px-4 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-white/15 dark:text-slate-200 dark:hover:bg-white/10"
            >
              <ArrowLeft size={14} />
              {t("Précédent", "Back")}
            </button>

            {step < steps.length ? (
              <button
                type="button"
                onClick={next}
                data-testid="signup-next-btn"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2.5 text-xs font-bold text-white shadow-lg hover:opacity-95"
              >
                {t("Suivant", "Next")}
                <ArrowRight size={14} />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void submit()}
                disabled={submitBusy}
                data-testid="signup-activate-btn"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] via-[#00B4D8] to-[#8B5CF6] px-6 py-2.5 text-xs font-bold text-white shadow-lg hover:opacity-95 disabled:opacity-60"
              >
                {submitBusy ? <LoaderCircle size={15} className="animate-spin" /> : <Sparkles size={15} />}
                {t("Créer mon compte", "Create my account")}
              </button>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}

