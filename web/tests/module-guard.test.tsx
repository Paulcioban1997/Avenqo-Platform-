import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ModuleGuard } from "@/components/common/module-guard";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { clearEntitlementsCache } from "@/lib/modules/entitlements-check";

vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));
afterEach(() => { cleanup(); clearEntitlementsCache(); vi.unstubAllGlobals(); });

function stub(status: number, body: unknown) {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/api/v1/modules/entitlements")) {
      return new Response(JSON.stringify({ active_modules: ["accounting", "crm", "marketing"] }), { status: 200 });
    }
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

it("skips the probe request and shows module-inactive when entitlements exclude the module", async () => {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/api/v1/modules/entitlements")) {
      return new Response(JSON.stringify({ active_modules: ["accounting", "crm"] }), { status: 200 });
    }
    return new Response(JSON.stringify({}), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  render(<LocaleProvider><ModuleGuard module="marketing" probe="/api/v1/ads/status"><p>Page marketing</p></ModuleGuard></LocaleProvider>);
  expect(await screen.findByText("Module non activé")).toBeTruthy();
  expect(screen.queryByText("Page marketing")).toBeNull();
  expect(screen.getByRole("link").getAttribute("href")).toBe("/modules/marketing");
  expect(fn.mock.calls.some(([u]) => String(u).includes("/api/v1/ads/status"))).toBe(false);
});

it("replaces the page with the module-inactive state when the probe is entitled-out", async () => {
  stub(403, { error: { code: "MODULE_NOT_ENTITLED", details: { module: "marketing" } } });
  render(<LocaleProvider><ModuleGuard module="marketing" probe="/api/v1/ads/status"><p>Page marketing</p></ModuleGuard></LocaleProvider>);
  expect(await screen.findByText("Module non activé")).toBeTruthy();
  expect(screen.queryByText("Page marketing")).toBeNull();
  expect(screen.getByRole("link").getAttribute("href")).toBe("/modules/marketing");
});

it("keeps the page when the module is active", async () => {
  stub(200, {});
  render(<LocaleProvider><ModuleGuard module="marketing" probe="/api/v1/ads/status"><p>Page marketing</p></ModuleGuard></LocaleProvider>);
  expect(await screen.findByText("Page marketing")).toBeTruthy();
  expect(screen.queryByText("Module non activé")).toBeNull();
});
