import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CompanyAiAnalysisSettings } from "@/components/settings/company-ai-analysis-settings";

const localeState = vi.hoisted(() => ({ locale: "fr" }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: localeState.locale }) }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api-request", () => ({ apiFetch: request }));

const profile = (overrides: Record<string, unknown> = {}) => ({
  mode: "classic",
  automatic_analysis: false,
  manual_analysis: false,
  can_edit: true,
  ...overrides,
});

beforeEach(() => {
  vi.clearAllMocks();
  localeState.locale = "fr";
});

describe("company AI analysis settings", () => {
  it("defaults the visible mode to classic for a new company", async () => {
    request.mockResolvedValueOnce(Response.json(profile()));
    render(<CompanyAiAnalysisSettings />);
    expect(await screen.findByRole("radio", { name: /Classique/ })).toBeChecked();
    expect(screen.queryByRole("button", { name: "Analyser maintenant" })).toBeNull();
  });

  it("saves on-demand mode without enabling automatic analysis", async () => {
    request
      .mockResolvedValueOnce(Response.json(profile()))
      .mockResolvedValueOnce(Response.json(profile({ mode: "on_demand", manual_analysis: true })));
    render(<CompanyAiAnalysisSettings />);
    fireEvent.click(await screen.findByRole("radio", { name: /À la demande/ }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le mode" }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    const [url, options] = request.mock.calls[1];
    expect(url).toBe("/api/v1/company/ai-analysis");
    expect(options.method).toBe("PUT");
    expect(JSON.parse(options.body)).toEqual({ mode: "on_demand" });
    expect(await screen.findByRole("button", { name: "Analyser maintenant" })).toBeVisible();
  });
});
