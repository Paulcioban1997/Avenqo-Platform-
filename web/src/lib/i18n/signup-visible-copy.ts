import { getApplicationCatalog } from "./generated-app-catalogs";
import { publicCommercialCopy } from "./public-commercial-copy";
import { SIGNUP_ACCOUNT_NOTES } from "./signup-account-notes";

/** Explicit translations for the visible signup shell and personal-account step.
 * Do not use interpolated text as a translation key. Other wizard strings
 * continue through the shared application catalogs.
 */
const COPY = {
  ro: {
    "AVENQO — Configure your workspace": "AVENQO — Configurați-vă spațiul de lucru",
    "7-day free trial": "7 zile de probă gratuită",
    "Sign in": "Conectare",
    "Signup progress": "Progresul înregistrării",
    "Your account": "Contul dvs.",
    "Company": "Companie",
    "Size & location": "Dimensiune și locație",
    "Sector": "Domeniu de activitate",
    "Organization": "Organizație",
    "Plan": "Abonament",
    "Modules": "Module",
    "Tools & data": "Instrumente și date",
    "Activate": "Activare",
    "1. Your personal account": "1. Contul dvs. personal",
    "First name": "Prenume",
    "Last name": "Nume",
    "Work email": "E-mail profesional",
    "Password": "Parolă",
    "Confirm password": "Confirmați parola",
    "Toggle password visibility": "Comutați vizibilitatea parolei",
    "Toggle confirm visibility": "Comutați vizibilitatea confirmării parolei",
    "Minimum 10 characters: lowercase, uppercase, digit, and special character.": "Minimum 10 caractere: literă mică, literă mare, cifră și caracter special.",
    "Enter your first and last name.": "Introduceți prenumele și numele.",
    "Enter a valid work email address.": "Introduceți o adresă de e-mail profesională validă.",
    "Back": "Înapoi",
    "Next": "Următorul",
  },
  tr: {
    "AVENQO — Configure your workspace": "AVENQO — Çalışma alanınızı yapılandırın",
    "7-day free trial": "7 günlük ücretsiz deneme",
    "Sign in": "Giriş yap",
    "Signup progress": "Kayıt ilerlemesi",
    "Your account": "Hesabınız",
    "Company": "Şirket",
    "Size & location": "Büyüklük ve konum",
    "Sector": "Sektör",
    "Organization": "Organizasyon",
    "Plan": "Abonelik",
    "Modules": "Modüller",
    "Tools & data": "Araçlar ve veriler",
    "Activate": "Etkinleştirme",
    "1. Your personal account": "1. Kişisel hesabınız",
    "First name": "Ad",
    "Last name": "Soyad",
    "Work email": "İş e-postası",
    "Password": "Şifre",
    "Confirm password": "Şifreyi onayla",
    "Toggle password visibility": "Şifre görünürlüğünü değiştir",
    "Toggle confirm visibility": "Şifre onayının görünürlüğünü değiştir",
    "Minimum 10 characters: lowercase, uppercase, digit, and special character.": "En az 10 karakter: küçük harf, büyük harf, rakam ve özel karakter.",
    "Enter your first and last name.": "Adınızı ve soyadınızı girin.",
    "Enter a valid work email address.": "Geçerli bir iş e-posta adresi girin.",
    "Back": "Geri",
    "Next": "İleri",
  },
} satisfies Record<string, Record<string, string>>;

export function signupText(locale: string, english: string): string | undefined {
  const language = locale.toLowerCase().split("-")[0];
  const dictionary = (COPY as Record<string, Record<string, string>>)[language];
  if (dictionary && Object.prototype.hasOwnProperty.call(dictionary, english)) return dictionary[english];
  const notes = Object.prototype.hasOwnProperty.call(SIGNUP_ACCOUNT_NOTES, language) ? SIGNUP_ACCOUNT_NOTES[language] : undefined;
  if (!notes) return undefined;
  const catalog = getApplicationCatalog(language);
  const { auth, globalV3: shared } = catalog;
  const [account, sizeLocation, toolsData, workEmail, confirmPassword, togglePassword, toggleConfirmation, passwordRule, missingName, invalidWorkEmail] = notes;
  // Several older shared entries contained literal question marks or verb forms instead of subscription nouns.
  const company = ({ ru: "Компания", uk: "Компанія", el: "Εταιρεία" } as Record<string, string>)[language] ?? shared.Company;
  const plan = ({ ru: "Тариф", uk: "Тариф", el: "Πρόγραμμα συνδρομής", ka: "გამოწერა", hy: "Բաժանորդագրություն", ar: "الاشتراك", he: "מינוי", fa: "اشتراک", af: "Intekening", zh: "订阅方案", ms: "Langganan", id: "Paket", vi: "Gói đăng ký" } as Record<string, string>)[language] ?? shared.Plan;
  const sector = language === "ta" ? "தொழில் துறை" : shared.Sector;
  const activation = language === "pa" ? "ਸਰਗਰਮ ਕਰਨਾ" : shared.Activation;
  const values: Record<string, string> = {
    "AVENQO — Configure your workspace": auth.registerSubtitle,
    "7-day free trial": publicCommercialCopy(language).trialDays,
    "Sign in": auth.loginTitle,
    "Signup progress": shared["Onboarding progress"],
    "Your account": account,
    "Company": company,
    "Size & location": sizeLocation,
    "Sector": sector,
    "Organization": auth.organisation,
    "Plan": plan,
    "Modules": shared.Modules,
    "Tools & data": toolsData,
    "Activate": activation,
    "1. Your personal account": `${new Intl.NumberFormat(locale, { useGrouping: false }).format(1)}. ${account}`,
    "First name": auth.firstName,
    "Last name": auth.lastName,
    "Work email": workEmail,
    "Password": auth.password,
    "Confirm password": confirmPassword,
    "Toggle password visibility": togglePassword,
    "Toggle confirm visibility": toggleConfirmation,
    "Minimum 10 characters: lowercase, uppercase, digit, and special character.": passwordRule,
    "Enter your first and last name.": missingName,
    "Enter a valid work email address.": invalidWorkEmail,
    "Back": shared.Back,
    "Next": auth.continueLabel,
  };
  return Object.prototype.hasOwnProperty.call(values, english) ? values[english] : undefined;
}

/** Locale formatted numbers; no English fallback for the dynamic sentence. */
export function signupProgress(locale: string, step: number, total: number, label: string): string {
  const lang = locale.toLowerCase().split("-")[0];
  const fmt = new Intl.NumberFormat(locale, { useGrouping: false });
  const current = fmt.format(step);
  const count = fmt.format(total);
  if (lang === "fr") return `Étape ${current} sur ${count} · ${label}`;
  if (lang === "en") return `Step ${current} of ${count} · ${label}`;
  if (lang === "ro") return `Pasul ${current} din ${count} · ${label}`;
  if (lang === "tr") return `${current}/${count}. adım · ${label}`;
  return `${current} / ${count} · ${label}`;
}
