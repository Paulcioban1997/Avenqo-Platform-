export type SignupInterval = "month" | "year";

export type SignupIntent = {
  plan: string | null;
  interval: SignupInterval;
  currency: string;
  country?: string;
  lang: string;
  pack: string | null;
};

const STORAGE_KEY = "avenqo_signup_intent";

export function writeSignupIntent(intent: SignupIntent): void {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(intent));
}

export function readSignupIntent(): SignupIntent | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SignupIntent>;
    return {
      plan: typeof parsed.plan === "string" ? parsed.plan : null,
      interval: parsed.interval === "year" ? "year" : "month",
      currency: typeof parsed.currency === "string" && parsed.currency.length === 3 ? parsed.currency : "CAD",
      ...(typeof parsed.country === "string" && /^[A-Z]{2}$/.test(parsed.country) ? { country: parsed.country } : {}),
      lang: typeof parsed.lang === "string" ? parsed.lang : "fr",
      pack: typeof parsed.pack === "string" ? parsed.pack : null,
    };
  } catch {
    return null;
  }
}
