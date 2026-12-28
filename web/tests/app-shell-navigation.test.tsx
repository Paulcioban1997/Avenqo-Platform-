import React, { type ReactNode } from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/shell/app-shell";
import { LOCALES } from "@/lib/i18n/locales";
import { localizeModuleName } from "@/lib/i18n/status-labels";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";

const state = vi.hoisted(() => ({ locale: "fr", pathname: "/dashboard", retailActive: false, retailRead: false }));

vi.mock("next/image", () => ({ default: ({ alt }: { alt: string }) => <img alt={alt} /> }));
vi.mock("next/navigation", () => ({ usePathname: () => state.pathname, useRouter: () => ({ push: () => undefined }) }));
vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: { children: ReactNode; href: string } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => <a href={href} {...props}>{children}</a>,
}));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: state.locale, setLocale: () => undefined }) }));
vi.mock("@/lib/api-request", () => ({
  apiFetch: vi.fn(async (url: string) => {
    if (url.includes("/modules/entitlements")) {
      return { ok: true, json: async () => ({ active_modules: ["crm", "accounting", "hr", "voice", ...(state.retailActive ? ["retail"] : [])] }) };
    }
    return { ok: false, json: async () => ({}) };
  }),
}));
vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    loading: false,
    identity: {
      user: { id: "u1", first_name: "Ada", last_name: "Admin", role: "owner", is_platform_admin: false, permissions: ["data:read", "data:manage", "company:manage", "modules:manage", "billing:manage", "ai:use", "accounting:read", "crm:clients:read", ...(state.retailRead ? ["retail:read"] : [])] },
      company: { id: "c1", name: "Produits Ero" },
      organizations: [],
    },
    activeDataSources: [],
    credits: { remaining: 10, limit: 100, monthlyAllocation: 100, monthlyRemaining: 10, purchasedRemaining: 0 },
    creditError: null,
    error: null,
    sourceError: null,
    reload: async () => undefined,
  }),
}));
vi.mock("@/components/shell/global-source-selector", () => ({ GlobalSourceSelector: () => <div>source</div> }));
vi.mock("@/components/shell/command-palette", () => ({ CommandPalette: () => null }));
vi.mock("@/components/shell/avenqo-copilot", () => ({ AvenqoCopilot: () => null }));
vi.mock("@/components/shell/credit-meter", () => ({ CreditMeter: () => null }));
vi.mock("@/components/shell/workspace-readiness-gate", () => ({ WorkspaceReadinessGate: ({ children }: { children: ReactNode }) => <>{children}</> }));
vi.mock("@/components/region-language-selector", () => ({ RegionLanguageSelector: () => null }));
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => null }));
vi.mock("@/components/admin/platform-console", () => ({ PlatformConsole: () => null }));

const globalV3 = JSON.parse(
  readFileSync(resolve(process.cwd(), "../shared/locales/global_v3.json"), "utf8"),
) as Record<string, Record<string, string>>;

function sidebar() {
  return within(screen.getByTestId("app-sidebar"));
}

describe("workspace navigation", () => {
  beforeEach(() => {
    state.locale = "fr";
    state.pathname = "/dashboard";
    state.retailActive = false;
    state.retailRead = false;
  });
  afterEach(() => cleanup());

  it(
    "shows a single Human Resources entry in every locale without the HR / HR AI duplicate",
    async () => {
      for (const { code } of LOCALES) {
        state.locale = code;
        render(<AppShell><p>content</p></AppShell>);
        const expected = code.startsWith("fr") ? "Ressources humaines" : code.startsWith("en") ? "Human Resources" : globalV3[code]["Human Resources"];
        await waitFor(() => expect(sidebar().getAllByRole("link").filter((link) => link.getAttribute("href") === "/hr")).toHaveLength(1));
        const hr = sidebar().getAllByRole("link").find((link) => link.getAttribute("href") === "/hr");
        expect(hr, code).toHaveTextContent(expected);
        expect(screen.getByTestId("app-sidebar").textContent, code).not.toMatch(/HR AI|\(HR\)|HR IA/);
        if (!code.startsWith("en")) expect(expected, code).not.toBe("Human Resources");
        cleanup();
      }
    },
    20_000,
  );

  it.each([[true, false], [false, true], [false, false]])("hides retail without both entitlement (%s) and permission (%s)", async (active, read) => {
    state.retailActive = active;
    state.retailRead = read;
    render(<AppShell><p>content</p></AppShell>);
    await waitFor(() => expect(sidebar().getAllByRole("link").some((link) => link.getAttribute("href") === "/crm")).toBe(true));
    expect(sidebar().getAllByRole("link").some((link) => link.getAttribute("href") === "/retail")).toBe(false);
  });

  it("exposes a distinct localized commerce route to authorized users in every locale", async () => {
    state.retailActive = true;
    state.retailRead = true;
    for (const { code } of LOCALES) {
      state.locale = code;
      render(<AppShell><p>content</p></AppShell>);
      await waitFor(() => expect(sidebar().getAllByRole("link").filter((link) => link.getAttribute("href") === "/retail")).toHaveLength(1));
      const link = sidebar().getAllByRole("link").find((item) => item.getAttribute("href") === "/retail");
      expect(link, code).toHaveTextContent(localizeModuleName("retail", code));
      const main = sidebar().getAllByRole("navigation")[0];
      expect(within(main).getAllByRole("link").slice(0, 2).map(item => item.getAttribute("href"))).toEqual(["/home", "/dashboard"]);
      expect(sidebar().getAllByRole("link").find(item => item.getAttribute("href") === "/crm")).toHaveTextContent(localizeModuleName("crm", code));
      expect(sidebar().getAllByRole("link").find(item => item.getAttribute("href") === "/voice")).toHaveTextContent(localizeModuleName("voice", code));
      cleanup();
    }
  }, 20_000);

  it("links the three data modes from the dashboard entry with their technical ids", async () => {
    render(<AppShell><p>content</p></AppShell>);
    const group = await screen.findByTestId("data-mode-links-dashboard");
    const links = within(group).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual([
      "/dashboard?mode=global",
      "/dashboard?mode=live",
      "/dashboard?mode=history",
    ]);
    expect(links.map((link) => link.textContent)).toEqual([
      "Données globales",
      "Données en temps réel",
      "Données historiques",
    ]);
  });

  it("keeps real-time and historical accounting modes reachable from the accounting entry", async () => {
    state.pathname = "/accounting";
    render(<AppShell><p>content</p></AppShell>);
    const group = await screen.findByTestId("data-mode-links-accounting");
    expect(within(group).getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/accounting?mode=live",
      "/accounting?mode=history",
    ]);
  });

  it("localizes the mode links in RTL and non-Latin locales", async () => {
    state.locale = "ar";
    render(<AppShell><p>content</p></AppShell>);
    const group = await screen.findByTestId("data-mode-links-dashboard");
    expect(within(group).getAllByRole("link").map((link) => link.textContent)).toEqual([
      globalV3.ar["Global Data"],
      globalV3.ar["Real-Time Data"],
      globalV3.ar["Historical Data"],
    ]);
  });

  it("wraps bottom navigation labels instead of cutting them with an ellipsis", async () => {
    render(<AppShell><p>content</p></AppShell>);
    const nav = screen.getByTestId("mobile-bottom-nav");
    const t = getAppTranslations("fr");
    expect(within(nav).getAllByRole("link").slice(0, 2).map(item => item.getAttribute("href"))).toEqual(["/home", "/dashboard"]);
    for (const label of [t.navigation.dashboard, "Documents", t.shell.copilotButton, "Réseaux", t.shell.workspace]) {
      const text = within(nav).getByText(label);
      expect(text.className).toContain("line-clamp-2");
      expect(text.className).not.toContain("truncate");
      expect(text.className).not.toMatch(/max-w-16/);
    }
    expect(within(nav).getByRole("link", { name: t.navigation.dashboard })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("button", { name: t.shell.workspace })).toHaveAttribute("aria-controls", "app-sidebar");
  });

  it("lets content flow under a sticky header instead of an inner scroll container", () => {
    render(<AppShell><p>content</p></AppShell>);
    expect(screen.getByTestId("app-main").className).not.toContain("overflow-y-auto");
    expect(screen.getByTestId("app-body").className).not.toMatch(/(^|\s)overflow-hidden(\s|$)/);
    expect(screen.getByTestId("app-sidebar").className).toContain("top-[var(--app-header-h,0px)]");
  });
});

describe("company-space copy has no English fallback", () => {
  const visible = {
    dashboard: ["greetingMorning", "greetingAfternoon", "greetingEvening", "dateRange7d", "dateRange30d", "dateRangeCustom", "trendTitle", "trendSubtitle", "aiInsightNoPriority"],
    shell: ["searchPlaceholder", "aiCredits", "upgradePlan", "mainOperations", "artificialIntelligence", "platformData", "workspace", "quickSearch", "notifications"],
    navigation: ["dataHub"],
  } as const;

  it("localizes the shell and dashboard strings in every non-English locale", () => {
    const english = getAppTranslations("en") as unknown as Record<string, Record<string, string>>;
    const untranslated: string[] = [];
    for (const locale of LOCALES) {
      const code = typeof locale === "string" ? locale : (locale as { code: string }).code;
      if (code.startsWith("en")) continue;
      const t = getAppTranslations(code) as unknown as Record<string, Record<string, string>>;
      for (const [section, keys] of Object.entries(visible)) {
        for (const key of keys) {
          if (t[section][key] === english[section][key] && !(code.startsWith("fr") && key === "notifications")) untranslated.push(`${code}:${section}.${key}`);
        }
      }
    }
    expect(untranslated).toEqual([]);
    expect(getAppTranslations("ar").shell.workspace).toBe("مساحتي");
    expect(getAppTranslations("de").dashboard.dateRange7d).toBe("Letzte 7 Tage");
  });
});
