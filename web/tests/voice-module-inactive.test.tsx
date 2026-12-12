import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { SessionProvider } from "@/lib/session-context";
import { VoiceModuleView } from "@/components/settings/voice-module-view";

vi.mock("next/navigation", () => ({
  usePathname: () => "/voice",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

function capabilities(enabledModules: string[]) {
  return {
    tenant_id: "inactive-tenant",
    subscription_plan: "base",
    subscription_status: "active",
    enabled_modules: enabledModules,
    plan_compatible_modules: ["retail", "voice"],
    available_agents: [],
    permissions: ["ai:use", "modules:manage"],
    locale: "fr",
    timezone: "America/Toronto",
    authorized_sources: { sources: [] },
    language_matrix: [],
  };
}

async function mountInactive(limitReached: boolean) {
  window.localStorage.setItem("avenqo-locale", "fr");
  let voiceActive = false;
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input, options) => {
      const url = String(input);
      const method = options?.method ?? "GET";
      calls.push(`${method} ${url}`);
      if (url.endsWith("/auth/me")) {
        return Response.json({
          user: { id: "owner", role: "owner" },
          company: { id: "inactive-tenant", name: "Restaurant Beta" },
        });
      }
      if (url.endsWith("/voice/capabilities")) return Response.json(capabilities(voiceActive ? ["retail", "voice"] : ["retail"]));
      if (url.endsWith("/voice/status")) {
        return Response.json({ voice_status: "NOT_CONFIGURED", business_number: null, dispatcher_number: "+14380000000" });
      }
      if (url.endsWith("/modules/voice/activate") && method === "POST" && limitReached) {
        return Response.json({ success: false, error: { code: "HTTP_ERROR", message: "conflit" } }, { status: 409 });
      }
      if (url.endsWith("/modules/voice/activate") && method === "POST") {
        voiceActive = true;
        return Response.json({ module: "voice", active: true });
      }
      if (url.endsWith("/sources/context")) return Response.json({ state: "NO_SOURCES", sources: [] });
      if (url.endsWith("/sources")) return Response.json([]);
      return Response.json({});
    })
  );

  render(
    <LocaleProvider>
      <SessionProvider>
        <VoiceModuleView />
      </SessionProvider>
    </LocaleProvider>
  );

  const panel = await screen.findByTestId("voice-module-inactive");
  expect(panel).toHaveTextContent("Module non activé");
  expect(screen.queryByText("+14380000000")).not.toBeInTheDocument();
  expect(screen.queryByText(/Provisioning prêt/i)).not.toBeInTheDocument();
  expect(screen.queryByRole("navigation", { name: /Voice/i })).not.toBeInTheDocument();

  return { calls };
}

describe("Voice module inactive state", () => {
  it("shows an activation call-to-action instead of the configuration when Voice is not active, then activates for real", async () => {
    const { calls } = await mountInactive(false);
    fireEvent.click(screen.getByRole("button", { name: /Activer le module maintenant/i }));
    await waitFor(() => expect(calls).toContain("POST /api/v1/modules/voice/activate"));
    await waitFor(() => expect(screen.queryByTestId("voice-module-inactive")).not.toBeInTheDocument());
  });

  it("explains the plan module limit when activation is refused with a conflict", async () => {
    const { calls } = await mountInactive(true);
    fireEvent.click(screen.getByRole("button", { name: /Activer le module maintenant/i }));
    await waitFor(() => expect(calls).toContain("POST /api/v1/modules/voice/activate"));
    expect(await screen.findByText(/Limite de modules atteinte/i)).toBeInTheDocument();
    expect(screen.getByTestId("voice-module-inactive")).toBeInTheDocument();
  });
});
