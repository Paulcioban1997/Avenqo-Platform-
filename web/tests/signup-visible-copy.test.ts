import { describe, expect, it } from "vitest";
import { signupProgress, signupText } from "../src/lib/i18n/signup-visible-copy";
import { CANONICAL_LOCALES } from "../src/lib/i18n/canonical-locales.generated";

const visibleKeys = [
  "AVENQO — Configure your workspace", "7-day free trial", "Sign in", "Signup progress",
  "Your account", "Company", "Size & location", "Sector", "Organization", "Plan", "Modules",
  "Tools & data", "Activate", "1. Your personal account", "First name", "Last name",
  "Work email", "Password", "Confirm password", "Toggle password visibility",
  "Toggle confirm visibility",
  "Minimum 10 characters: lowercase, uppercase, digit, and special character.",
  "Enter your first and last name.", "Enter a valid work email address.", "Back", "Next",
];

describe("signup visible copy", () => {
  for (const locale of ["ro", "tr", "ro-RO", "tr-TR"]) {
    it(`has explicit translations of account and navigation strings for ${locale}`, () => {
      for (const key of visibleKeys) {
        const value = signupText(locale, key);
        expect(value?.trim()).toBeTruthy();
        expect(value).not.toBe(key);
      }
    });
  }
  it("uses dynamic counts without translated-text lookup", () => {
    expect(signupProgress("ro", 2, 9, "Companie")).toBe("Pasul 2 din 9 · Companie");
    expect(signupProgress("tr", 2, 10, "Şirket")).toBe("2/10. adım · Şirket");
    expect(signupProgress("en", 2, 9, "Company")).toBe("Step 2 of 9 · Company");
    expect(signupProgress("fr", 2, 9, "Entreprise")).toBe("Étape 2 sur 9 · Entreprise");
    expect(signupProgress("ja", 2, 9, "会社")).toBe("2 / 9 · 会社");
  });
  it("does not override other locale catalogs or inherited object keys", () => {
    expect(signupText("ja", "Your account")).toBe("個人アカウント");
    expect(signupText("fr", "Your account")).toBeUndefined();
    expect(signupText("en", "Your account")).toBeUndefined();
    expect(signupText("ro", "toString")).toBeUndefined();
    expect(signupText("ro", "Untranslated later-step string")).toBeUndefined();
    expect(signupText("ja", "toString")).toBeUndefined();
    expect(signupText("ja", "Untranslated later-step string")).toBeUndefined();
  });
  it.each(CANONICAL_LOCALES.filter(({ code }) => !/^(fr|en)(-|$)/.test(code))) ("provides all 26 visible account-shell strings in $code", ({ code }) => {
    for (const key of visibleKeys) {
      const value = signupText(code, key);
      expect(value?.trim(), `${code}: ${key}`).toBeTruthy();
      expect(value, `${code}: ${key}`).not.toMatch(/\uFFFD|\?{2,}/);
    }
    for (const key of ["Your account", "Confirm password", "Minimum 10 characters: lowercase, uppercase, digit, and special character."]) {
      expect(signupText(code, key), `${code}: ${key}`).not.toBe(key);
    }
  });
});
