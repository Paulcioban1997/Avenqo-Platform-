"use client";
import { localizeModuleName } from "@/lib/i18n/status-labels";

import Link from "next/link";
import { useRouter } from "next/navigation";
import Image from "next/image";
import { ArrowLeft, ArrowRight, CheckCircle2, Eye, EyeOff, LoaderCircle, AlertCircle } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { RegionLanguageSelector } from "./region-language-selector";
import { ThemeToggle } from "./theme-toggle";
import { useLocale } from "@/lib/i18n/locale-context";
import { resolveLocaleCode } from "@/lib/i18n/locales";
import { writeSignupIntent } from "@/lib/signup-intent";
import { hasExplicitLocaleThisSession, reconcileLoginLocale } from "@/lib/i18n/locale-persistence";
import { getAuthStrings } from "@/lib/i18n/auth-dictionary";
import { resetBrowserSessionRecovery } from "@/lib/api-request";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import {
  companySectorLabel,
  companySectorOptions,
  companySubsectorOptions,
  isCompanySectorCode,
  isCompanySubsectorCode,
} from "@/lib/sectors/company-sectors";

interface RegistrationPlan {
  code: string;
  name: string;
  module_limit: number | null;
  requires_sales_contact: boolean;
  monthly_price_cad?: number | null;
  annual_price_cad?: number | null;
  monthly_price_usd: number | null;
  monthly_price?: number | null;
  modules: { key: string; display_name: string; description: string; selectable: boolean }[];
}

export type AuthMode = "login" | "register" | "forgot-password" | "reset-password";

type ApiPayload = {
  message?: string;
  detail?: string | Array<{ msg?: string }>;
  error?: {
    message?: string;
    details?: Array<{ msg?: string }>;
  };
  access_token?: string;
  refresh_token?: string;
  user?: { first_name?: string };
  company?: { preferred_language?: string | null };
};

function isPasswordStrong(pw: string): boolean {
  if (pw.length < 10) return false;
  const hasUpper = /[A-Z]/.test(pw);
  const hasLower = /[a-z]/.test(pw);
  const hasDigit = /[0-9]/.test(pw);
  const hasSymbol = /[^A-Za-z0-9]/.test(pw);
  return hasUpper && hasLower && hasDigit && hasSymbol;
}

export function registrationSector(value: FormDataEntryValue | null, locale: string): { sector_code: string; industry: string } {
  if (!isCompanySectorCode(value)) {
    return { sector_code: "", industry: "" };
  }
  return { sector_code: value, industry: companySectorLabel(value, locale) };
}

export function registrationSubsector(value: FormDataEntryValue | null, sectorCode: string): { subsector_code: string } {
  if (!isCompanySubsectorCode(value, sectorCode)) {
    return { subsector_code: "" };
  }
  return { subsector_code: String(value) };
}

export function AuthForm({ mode }: { mode: AuthMode }) {
  const router = useRouter();
  const isRegister = mode === "register";
  const isForgot = mode === "forgot-password";
  const isReset = mode === "reset-password";
  const isLogin = mode === "login";

  const [tokenFromUrl, setTokenFromUrl] = useState("");
  useEffect(() => {
    if (typeof window !== "undefined") {
      window.setTimeout(() => setTokenFromUrl(new URLSearchParams(window.location.search).get("token") || ""), 0);
    }
  }, []);

  const { locale, setLocale } = useLocale();
  const s = getAuthStrings(locale);
  const t = getAppTranslations(locale);
  const localeDefaults = CANONICAL_LOCALES.find(item => item.code === locale);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [needsMfa, setNeedsMfa] = useState(false);
  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>();
  const [isError, setIsError] = useState(false);
  const [isSuccess, setIsSuccess] = useState(false);
  const [plans, setPlans] = useState<RegistrationPlan[]>([]);
  const [chosenPlan, setChosenPlan] = useState("");
  const [chosenInterval, setChosenInterval] = useState<"month" | "year">("month");
  const [chosenCurrency, setChosenCurrency] = useState(localeDefaults?.currency || "CAD");
  const [chosenModules, setChosenModules] = useState<string[]>([]);
  const [timezone, setTimezone] = useState("");
  const [chosenSector, setChosenSector] = useState("");
  const [chosenSubsector, setChosenSubsector] = useState("");
  const [sectorSearch, setSectorSearch] = useState("");
  useEffect(() => {
    if (!isRegister) return;
    const controller = new AbortController();
    queueMicrotask(async () => {
      if (controller.signal.aborted) return;
      setTimezone(Intl.DateTimeFormat().resolvedOptions().timeZone);
      try {
        const response = await fetch('/api/v1/billing/plans', { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error('catalog_unavailable');
        const data: RegistrationPlan[] = await response.json();
        if (!controller.signal.aborted) {
          const requested = new URLSearchParams(window.location.search);
          const requestedPlan = requested.get("plan");
          const requestedInterval = requested.get("interval") === "year" ? "year" : "month";
          const requestedCurrency = requested.get("currency") || "CAD";
          const requestedLang = requested.get("lang");
          const requestedPack = requested.get("pack");
          setChosenInterval(requestedInterval);
          setChosenCurrency(requestedCurrency);
          if (requestedLang) setLocale(resolveLocaleCode(requestedLang), { explicit: true });
          writeSignupIntent({
            plan: requestedPlan,
            interval: requestedInterval,
            currency: requestedCurrency,
            lang: requestedLang || locale,
            pack: requestedPack,
          });
          setPlans(data);
          setChosenPlan(current =>
            data.find(plan => plan.code === current)?.code ??
            data.find(plan => plan.code === requestedPlan)?.code ??
            data[0]?.code ??
            ""
          );
        }
      } catch { if (!controller.signal.aborted) { setIsError(true); setMessage(s.genericError); } }
    });
    return () => controller.abort();
  }, [isRegister, s.genericError]);
  const registrationPlan = plans.find(plan => plan.code === chosenPlan);
  const currencyNames = isRegister && typeof Intl.DisplayNames === "function"
    ? new Intl.DisplayNames([localeDefaults?.bcp47 ?? locale], { type: "currency", fallback: "none" })
    : undefined;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage(undefined);
    setIsError(false);

    const form = new FormData(event.currentTarget);
    const email = (form.get("email")?.toString() || "").trim().toLowerCase();
    const password = form.get("password")?.toString() || "";
    const confirmPassword = form.get("confirm_password")?.toString() || "";

    if (isReset) {
      if (!tokenFromUrl) {
        setIsError(true);
        setMessage(s.missingToken);
        setBusy(false);
        return;
      }
      if (password !== confirmPassword) {
        setIsError(true);
        setMessage(s.passwordsDoNotMatch);
        setBusy(false);
        return;
      }
      if (!isPasswordStrong(password)) {
        setIsError(true);
        setMessage(s.passwordTooWeak);
        setBusy(false);
        return;
      }
    }

    let payload: Record<string, unknown>;
    if (isRegister) {
      if (!registrationPlan || registrationPlan.module_limit != null && chosenModules.length > registrationPlan.module_limit) {
        setIsError(true); setMessage(s.genericError); setBusy(false); return;
      }
      const chosen = registrationSector(form.get("sector_code") || chosenSector, locale);
      const subsector = registrationSubsector(form.get("subsector_code") || chosenSubsector, chosen.sector_code);
      if (!chosen.sector_code) {
        setIsError(true);
        setMessage(locale.startsWith("fr") ? "Choisissez le secteur de l’entreprise." : "Choose the company sector.");
        setBusy(false);
        return;
      }
      const customName = String(form.get("custom_sector_name") || "").trim();
      if (chosen.sector_code === "custom" && customName.length < 2) {
        setIsError(true);
        setMessage(locale.startsWith("fr") ? "Indiquez le nom de votre secteur." : "Enter the name of your business sector.");
        setBusy(false);
        return;
      }
      payload = {
        company_name: form.get("company_name"),
        company_email: form.get("company_email") || email,
        first_name: form.get("first_name"),
        last_name: form.get("last_name"),
        email: email,
        password: password,
        country: form.get("country") || localeDefaults?.bcp47.split('-').at(-1),
        city: form.get("city"),
        timezone: timezone,
        ...chosen,
        ...(chosen.sector_code === "custom" ? { industry: customName, business_description: String(form.get("business_description") || "").trim() } : {}),
        ...subsector,
        currency_code: form.get("currency_code") || localeDefaults?.currency,
        preferred_language: locale,
        company_size: form.get("company_size") || "1-10",
        billing_email: form.get("company_email") || email,
        plan_code: chosenPlan,
        billing_cycle: chosenInterval === "year" ? "annual" : "monthly",
        selected_modules: chosenModules,
      };
    } else if (isForgot) {
      payload = { email: email };
    } else if (isReset) {
      payload = { token: tokenFromUrl, new_password: password };
    } else {
      payload = { email: email, password: password, ...(otp.trim() ? { otp: otp.trim() } : {}) };
    }

    try {
      const endpoint = isForgot
        ? "/api/auth/forgot-password"
        : isReset
        ? "/api/auth/reset-password"
        : `/api/auth/${mode}`;

      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = (await response.json()) as ApiPayload;

      if (!response.ok) {
        const detail = Array.isArray(data.detail)
          ? data.detail.map((item) => item.msg).filter(Boolean).join(" ")
          : data.detail;
        const errorDetails = data.error?.details
          ?.map((item) => item.msg)
          .filter(Boolean)
          .join(" ");

        let errorMsg = detail || errorDetails || data.error?.message || data.message;
        if (isLogin && (String(errorMsg).includes("mfa_required") || response.status === 401 && String(errorMsg).toLowerCase().includes("mfa"))) {
          setNeedsMfa(true);
          setIsError(false);
          setMessage(locale.startsWith("fr") ? "Entrez le code de votre application d’authentification." : "Enter the code from your authenticator app.");
          setBusy(false);
          return;
        }
        if (typeof errorMsg === "string") {
          // Remove Pydantic "Value error, " prefix
          errorMsg = errorMsg.replace(/^Value error,\s*/i, "").trim();
          // Fix UTF-8 mojibake
          errorMsg = errorMsg
            .replace(/caractÃ¨re spÃ©cial/g, "caractère spécial")
            .replace(/vÃ©rifiÃ©e/g, "vérifiée")
            .replace(/Ã©/g, "é")
            .replace(/Ã¨/g, "è")
            .replace(/Ã /g, "à");

          const lower = errorMsg.toLowerCase();
          if (lower.includes("mot de passe") && (lower.includes("minuscule") || lower.includes("caractère") || lower.includes("special"))) {
            errorMsg = s.passwordTooWeak;
          }
        }
        if (isReset && response.status === 400) {
          errorMsg = s.linkInvalid || s.linkExpired || errorMsg;
        }
        throw new Error(errorMsg || s.genericError);
      }

      if (typeof window !== "undefined" && isLogin) {
        if (data.access_token) {
          localStorage.setItem("avenqo_token", data.access_token);
          localStorage.setItem("avenqo_access_token", data.access_token);
        }
        if (data.refresh_token) {
          localStorage.setItem("avenqo_refresh_token", data.refresh_token);
        }
      }

      if (isLogin) {
        resetBrowserSessionRecovery();
        const reconciled = reconcileLoginLocale(data.company?.preferred_language, locale, hasExplicitLocaleThisSession());
        if (reconciled.locale !== locale) setLocale(reconciled.locale, { explicit: false });
        if (reconciled.persistCompany) {
          void fetch("/api/v1/locale-preferences", {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json", "X-Requested-With": "avenqo-web" },
            body: JSON.stringify({ locale: reconciled.locale }),
          }).catch(() => undefined);
        }
        router.push("/dashboard");
        return;
      }

      setIsSuccess(true);
      if (isForgot) {
        setMessage(s.forgotPasswordSuccess);
      } else if (isReset) {
        setMessage(s.resetSuccess);
      } else if (isRegister) {
        setMessage(
          data.message ||
            s.forgotPasswordSuccess
        );
      }
    } catch (error) {
      setIsError(true);
      setMessage(error instanceof Error ? error.message : s.genericError);
    } finally {
      setBusy(false);
    }
  }

  // Titles & Descriptors
  const asideTitle = isRegister
    ? s.asideRegisterTitle
    : isForgot
    ? s.asideForgotTitle
    : isReset
    ? s.asideResetTitle
    : s.asideLoginTitle;

  const asideDesc = isRegister
    ? s.asideRegisterDesc
    : isForgot
    ? s.asideForgotDesc
    : isReset
    ? s.asideResetDesc
    : s.asideLoginDesc;

  const badgeText = isRegister
    ? s.badgeRegister
    : isForgot
    ? s.badgeForgot
    : isReset
    ? s.badgeReset
    : s.badgeLogin;

  const headingText = isRegister
    ? s.headingRegister
    : isForgot
    ? s.headingForgot
    : isReset
    ? s.headingReset
    : s.headingLogin;

  const subheadingText = isRegister
    ? s.subheadingRegister
    : isForgot
    ? s.subheadingForgot
    : isReset
    ? s.subheadingReset
    : s.subheadingLogin;

  return (
    <div className="auth-layout">
      <aside className="auth-aside">
        <Link href="/" className="auth-back">
          <ArrowLeft size={16} /> {s.backToHome}
        </Link>
        <div className="auth-aside-copy">
          <span>{s.workspace}</span>
          <h1>{asideTitle}</h1>
          <p>{asideDesc}</p>
        </div>
        <p className="auth-legal">{s.legal}</p>
      </aside>

      <section className="auth-panel">
        <div className="auth-top-controls" data-testid="auth-top-controls">
          <RegionLanguageSelector />
          <ThemeToggle />
        </div>

        <div className="auth-form-wrap">
          <Link href="/" className="auth-wordmark" aria-label={s.backToHome}>
            <Image src="/brand/avenqo-logo.png" alt="Avenqo" width={1920} height={864} priority />
          </Link>

          <div className="auth-heading">
            <span>{badgeText}</span>
            <h2>{headingText}</h2>
            <p>{subheadingText}</p>
          </div>

          {isReset && !tokenFromUrl && !isSuccess && (
            <div className="auth-message error">
              <AlertCircle size={18} />
              <div>
                <p>{s.missingToken}</p>
                <Link href="/forgot-password" className="auth-forgot-link" style={{ marginTop: 8, display: "inline-block" }}>
                  {s.forgotPasswordTitle}
                </Link>
              </div>
            </div>
          )}

          {(!isReset || tokenFromUrl || isSuccess) && (
            <form onSubmit={submit} className="auth-form">
              {isRegister && (
                <>
                  <div className="auth-field-row">
                    <AuthField name="first_name" label={s.firstName} autoComplete="given-name" />
                    <AuthField name="last_name" label={s.lastName} autoComplete="family-name" />
                  </div>
                  <AuthField
                    name="company_name"
                    label={s.organization}
                    autoComplete="organization"
                    placeholder={s.organization}
                  />
                  <div className="auth-field-row">
                    <AuthField
                      name="city"
                      label={locale === "en" ? "Official city" : "Ville officielle"}
                      autoComplete="address-level2"
                      placeholder={locale === "en" ? "City" : "Ville"}
                    />
                    <label className="auth-field">
                      <span>{s.industry}</span>
                      <input type="search" value={sectorSearch} onChange={event => setSectorSearch(event.target.value)} placeholder={locale.startsWith("fr") ? "Rechercher un secteur" : "Search sectors"} aria-label={locale.startsWith("fr") ? "Rechercher un secteur" : "Search sectors"} />
                      <select
                        name="sector_code"
                        value={chosenSector}
                        required
                        onChange={(event) => {
                          setChosenSector(event.target.value);
                          setChosenSubsector("");
                        }}
                      >
                        <option value="" disabled>{locale === "en" ? "Choose a sector" : "Choisir un secteur"}</option>
                        {companySectorOptions(locale).filter(option => option.code === "custom" || option.code === chosenSector || option.label.toLocaleLowerCase().includes(sectorSearch.trim().toLocaleLowerCase())).map((option) => (
                          <option key={option.code} value={option.code}>{option.label}</option>
                        ))}
                      </select>
                    </label>
                    {chosenSector === "custom" && <>
                      <label className="auth-field"><span>{locale.startsWith("fr") ? "Nom de votre secteur *" : "Your sector name *"}</span><input name="custom_sector_name" required minLength={2} maxLength={120} /></label>
                      <label className="auth-field"><span>{locale.startsWith("fr") ? "Décrivez votre activité" : "Describe your business"}</span><textarea name="business_description" maxLength={2000} rows={3} /></label>
                    </>}
                    <label className="auth-field">
                      <span>{locale.startsWith("fr") ? "Sous-secteur (facultatif)" : "Subsector (optional)"}</span>
                      <select
                        name="subsector_code"
                        value={chosenSubsector}
                        disabled={!chosenSector}
                        onChange={(event) => setChosenSubsector(event.target.value)}
                      >
                        <option value="">{locale.startsWith("fr") ? "Aucun sous-secteur" : "No subsector"}</option>
                        {companySubsectorOptions(chosenSector, locale).map((option) => (
                          <option key={option.code} value={option.code}>{option.label}</option>
                        ))}
                      </select>
                    </label>
                    <label className="auth-field">
                      <span>{locale === "en" ? "Team size" : "Taille de l'équipe"}</span>
                      <select name="company_size" defaultValue="1-10" required>
                        <option value="1-10">1-10 {locale === "en" ? "employees" : "employés"}</option>
                        <option value="11-50">11-50 {locale === "en" ? "employees" : "employés"}</option>
                        <option value="51-200">51-200 {locale === "en" ? "employees" : "employés"}</option>
                        <option value="201+">201+ {locale === "en" ? "employees" : "employés"}</option>
                      </select>
                    </label>
                  </div>
                  <div className="auth-field-row">
                    <label className="auth-field">
                      <span>{locale === "en" ? "Country code (ISO)" : "Code pays (ISO)"}</span>
                      <input name="country" defaultValue={localeDefaults?.bcp47.split('-').at(-1)} maxLength={2} minLength={2} required />
                    </label>
                    <label className="auth-field">
                      <span>{locale === "en" ? "Currency" : "Devise"}</span>
                      <select name="currency_code" value={chosenCurrency} onChange={event => setChosenCurrency(event.target.value)} required>
                        {[...new Set(CANONICAL_LOCALES.map(item => item.currency))].map(currency => {
                          const name = currencyNames?.of(currency);
                          return <option key={currency} value={currency}>{name ? `${currency} – ${name}` : currency}</option>;
                        })}
                      </select>
                    </label>
                  </div>
                  <div className="auth-field-row">
                    <AuthField name="company_email" label={s.billingEmail} type="email" autoComplete="email" placeholder={s.billingEmail} />
                    <label className="auth-field">
                      <span>{locale === "en" ? "Formula / Plan" : "Formule d'abonnement"}</span>
                      <select name="plan_code" value={chosenPlan} onChange={event => { setChosenPlan(event.target.value); setChosenModules([]); }} required>
                        {plans.map(plan => {
                          const annual = chosenInterval === "year";
                          const cadPrice = annual
                            ? (plan.annual_price_cad ?? (plan.code === "base" ? 749.99 : plan.code === "professional" ? 2149.99 : 4799.99))
                            : (plan.monthly_price_cad ?? plan.monthly_price ?? 69.99);
                          const isFr = locale.startsWith("fr");
                          const period = annual ? (isFr ? "année" : "year") : (isFr ? "mois" : "month");
                          const prefix = plan.requires_sales_contact ? (isFr ? "À partir de " : "From ") : "";
                          const priceStr = isFr
                            ? `${prefix}${cadPrice.toFixed(2).replace(".", ",")} $ CAD / ${period}`
                            : `${prefix}$${cadPrice.toFixed(2)} CAD / ${period}`;
                          return <option key={plan.code} value={plan.code}>{plan.name} · {priceStr}</option>;
                        })}
                      </select>
                    </label>
                  </div>
                  <p className="text-sm text-slate-600">{locale.startsWith("fr")
                    ? `Offre retenue: ${chosenPlan || "—"} · périodicité ${chosenInterval === "year" ? "annuelle" : "mensuelle"} · CAD. Le prix affiché est celui du catalogue approuvé.`
                    : `Selected offer: ${chosenPlan || "—"} · ${chosenInterval === "year" ? "yearly" : "monthly"} · CAD. The displayed price is the approved catalog.`}</p>
                  {registrationPlan?.requires_sales_contact && <p className="text-sm text-slate-600">{locale.startsWith("fr") ? "Enterprise: créez l’entreprise, puis validez le contrat avant toute facturation." : "Enterprise: create the company, then confirm the contract before any billing."}</p>}
                  <label className="auth-field"><span>{locale === "en" ? "Timezone" : "Fuseau horaire"}</span><input name="timezone" value={timezone} onChange={event => setTimezone(event.target.value)} required /></label>
                  <fieldset className="space-y-2"><legend className="text-sm font-semibold">{t.navigation.agentsAi} · {chosenModules.length}/{registrationPlan?.module_limit ?? registrationPlan?.modules.filter(m => m.selectable).length ?? 0}</legend><div className="grid gap-2 sm:grid-cols-2">{registrationPlan?.modules.filter(module => module.selectable).map(module => <label key={module.key} className="flex items-start gap-2 text-sm"><input type="checkbox" checked={chosenModules.includes(module.key)} disabled={!module.selectable || !chosenModules.includes(module.key) && registrationPlan.module_limit != null && chosenModules.length >= registrationPlan.module_limit} onChange={event => setChosenModules(event.target.checked ? [...chosenModules, module.key] : chosenModules.filter(key => key !== module.key))} /><span>{localizeModuleName(module.key, locale)}</span></label>)}</div></fieldset>
                </>
              )}

              {!isReset && (
                <AuthField
                  name="email"
                  label={isForgot ? s.emailAddress : s.email}
                  type="email"
                  autoComplete="email"
                  placeholder={s.emailAddress}
                />
              )}

              {(isLogin || isRegister) && (
                <label className="auth-field">
                  <div className="auth-field-header">
                    <span>{s.password}</span>
                    {isLogin && (
                      <Link
                        href="/forgot-password"
                        className="auth-forgot-link"
                        tabIndex={0}
                        aria-label={s.forgotPasswordLink}
                      >
                        {s.forgotPasswordLink}
                      </Link>
                    )}
                  </div>
                  <div className="password-field">
                    <input
                      name="password"
                      type={showPassword ? "text" : "password"}
                      autoComplete={isRegister ? "new-password" : "current-password"}
                      minLength={isRegister ? 10 : 1}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((visible) => !visible)}
                      aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                    >
                      {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                    </button>
                  </div>
                  {isRegister && <small>{s.passwordHint}</small>}
                </label>
              )}

              {isLogin && needsMfa && (
                <label className="auth-field">
                  <span>{locale.startsWith("fr") ? "Code d’authentification ou de récupération" : "Authentication or recovery code"}</span>
                  <input
                    name="otp"
                    autoComplete="one-time-code"
                    minLength={6}
                    maxLength={20}
                    value={otp}
                    onChange={(event) => setOtp(event.target.value)}
                    required
                  />
                </label>
              )}

              {isReset && !isSuccess && (
                <>
                  <label className="auth-field">
                    <span>{s.newPassword}</span>
                    <div className="password-field">
                      <input
                        name="password"
                        type={showPassword ? "text" : "password"}
                        autoComplete="new-password"
                        minLength={10}
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((visible) => !visible)}
                        aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                      >
                        {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                      </button>
                    </div>
                    <small>{s.passwordHint}</small>
                  </label>

                  <label className="auth-field">
                    <span>{s.confirmPassword}</span>
                    <div className="password-field">
                      <input
                        name="confirm_password"
                        type={showConfirmPassword ? "text" : "password"}
                        autoComplete="new-password"
                        minLength={10}
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowConfirmPassword((visible) => !visible)}
                        aria-label={showConfirmPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                      >
                        {showConfirmPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                      </button>
                    </div>
                  </label>
                </>
              )}

              {message && (
                <div className={`auth-message ${isError ? "error" : "success"}`} role="status">
                  {isError ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
                  <span>{message}</span>
                </div>
              )}

              {isSuccess && (isReset || isRegister) && (
                <Link
                  href="/login"
                  className="auth-submit"
                  style={{ textDecoration: "none" }}
                >
                  {s.loginSubmit} <ArrowRight size={17} />
                </Link>
              )}

              {(!isSuccess || isLogin) && (
                <button className="auth-submit" type="submit" disabled={busy || isRegister && (!registrationPlan || registrationPlan.requires_sales_contact)}>
                  {busy ? (
                    <LoaderCircle className="spin" size={18} />
                  ) : (
                    <>
                      {isRegister
                        ? s.registerSubmit
                        : isForgot
                        ? s.sendResetLink
                        : isReset
                        ? s.resetSubmit
                        : s.loginSubmit}
                      <ArrowRight size={17} />
                    </>
                  )}
                </button>
              )}
            </form>
          )}

          <div className="auth-switch">
            {isLogin && (
              <p>
                {s.newToAvenqoPrompt} <Link href="/register">{s.createOrgLink}</Link>
              </p>
            )}
            {isRegister && (
              <p>
                {s.hasAccountPrompt} <Link href="/login">{s.signInLink}</Link>
              </p>
            )}
            {(isForgot || isReset) && (
              <p>
                <Link href="/login" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <ArrowLeft size={15} /> {s.backToLogin}
                </Link>
              </p>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

function AuthField({
  name,
  label,
  type = "text",
  autoComplete,
  placeholder,
}: {
  name: string;
  label: string;
  type?: string;
  autoComplete?: string;
  placeholder?: string;
}) {
  return (
    <label className="auth-field">
      <span>{label}</span>
      <input name={name} type={type} autoComplete={autoComplete} placeholder={placeholder} required />
    </label>
  );
}

