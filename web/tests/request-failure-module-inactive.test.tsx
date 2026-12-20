import { expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { RequestFailure } from "@/components/ui/request-failure";
import { ApiRequestError } from "@/lib/api-request";
import { LocaleProvider } from "@/lib/i18n/locale-context";

vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));

it("shows an actionable module-inactive state instead of a generic retry", () => {
  const error = new ApiRequestError("unauthorized", 403, "Accès non autorisé", "module_inactive", "crm");
  render(<LocaleProvider><RequestFailure error={error} retry={() => {}} /></LocaleProvider>);
  expect(screen.getByText("Module non activé")).toBeTruthy();
  expect(screen.getByRole("link").getAttribute("href")).toBe("/modules/crm");
  expect(screen.queryByRole("button")).toBeNull();
});

it("keeps the retry button for ordinary failures", () => {
  const error = new ApiRequestError("backend_error", 500, "Erreur");
  render(<LocaleProvider><RequestFailure error={error} retry={() => {}} /></LocaleProvider>);
  expect(screen.getByRole("button")).toBeTruthy();
});

it("shows a non-sensitive correlation id on request failure", () => {
  const error = new ApiRequestError("timeout", undefined, undefined, undefined, undefined, "corr-123");
  render(<LocaleProvider><RequestFailure error={error} retry={() => {}} /></LocaleProvider>);
  expect(screen.getByText("Référence corr-123")).toBeTruthy();
});
