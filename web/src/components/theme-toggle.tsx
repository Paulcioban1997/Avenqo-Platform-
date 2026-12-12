"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";

import { useLocale } from "@/lib/i18n/locale-context";
import { hasPersonalTheme } from "@/lib/themes/theme-runtime";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";

export function ThemeToggle() {
  const { locale } = useLocale();
  const themeWords = getApplicationCatalog(locale).company;
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [mounted, setMounted] = useState(false);
  const [premiumLocked, setPremiumLocked] = useState(false);

  useEffect(() => {
    setMounted(true);
    const stored = window.localStorage.getItem("avenqo_theme_mode");
    if (stored === "dark" || (!stored && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
      setTheme("dark");
      document.documentElement.classList.add("dark");
    } else {
      setTheme("light");
      document.documentElement.classList.remove("dark");
    }
    const sync = () => setPremiumLocked(hasPersonalTheme());
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-premium-theme"] });
    return () => observer.disconnect();
  }, []);

  function toggle() {
    if (hasPersonalTheme()) return;
    const next = theme === "light" ? "dark" : "light";
    setTheme(next);
    window.localStorage.setItem("avenqo_theme_mode", next);
    if (next === "dark") {
      document.documentElement.classList.add("dark");
    } else {
      document.documentElement.classList.remove("dark");
    }
  }

  if (!mounted) {
    return (
      <div className="theme-toggle-placeholder" style={{ width: 34, height: 34 }} />
    );
  }

  const ariaLabel = `${themeWords.settingsThemeLabel}: ${theme === "dark" ? themeWords.settingsThemeLight : themeWords.settingsThemeDark}`;
  const titleText = premiumLocked ? `${themeWords.settingsThemeLabel}: ${document.documentElement.dataset.premiumTheme ?? ""}` : ariaLabel;

  return (
    <button
      type="button"
      onClick={toggle}
      className="theme-toggle-btn"
      aria-label={ariaLabel}
      aria-disabled={premiumLocked || undefined}
      disabled={premiumLocked}
      title={titleText}
      data-testid="theme-toggle-btn"
    >
      {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
    </button>
  );
}
