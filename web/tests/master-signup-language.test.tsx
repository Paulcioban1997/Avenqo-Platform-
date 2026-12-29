import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CosmicSignupWizard } from "@/components/onboarding/cosmic-signup-wizard";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { LOCALES } from "@/lib/i18n/locales";

vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => null }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
  window.sessionStorage.clear();
  window.localStorage.clear();
});

describe("Master signup locale", () => {
  it("does not reapply the French URL language after selecting Romanian", async () => {
    window.history.replaceState({}, "", "/signup?plan=enterprise&interval=year&lang=fr&currency=CAD");
    const plans = [{ code: "enterprise", name: "Enterprise", module_limit: null,
      requires_sales_contact: false, monthly_price_usd: null, modules: [] }];
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => ({ ok: true, json: async () => plans }));
    vi.stubGlobal("fetch", fetchMock);
    render(<LocaleProvider><CosmicSignupWizard /></LocaleProvider>);
    await waitFor(() => expect(document.documentElement.lang).toBe("fr"));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/v1/billing/plans", expect.anything()));
    const french = LOCALES.find(entry => entry.code === "fr")!.nativeName;
    const romanian = LOCALES.find(entry => entry.code === "ro")!.nativeName;
    fireEvent.click(screen.getByRole("button", { name: french }));
    fireEvent.click(screen.getByRole("menuitem", { name: new RegExp(romanian, "i") }));
    await waitFor(() => expect(document.documentElement.lang).toBe("ro"));
    await waitFor(() => expect(screen.getByRole("button", { name: romanian })).toBeInTheDocument());
    await waitFor(() => expect(fetchMock.mock.calls.filter(call => call[0] === "/api/v1/billing/plans").length).toBeGreaterThan(1));
    expect(document.documentElement.lang).toBe("ro");
  });
});
