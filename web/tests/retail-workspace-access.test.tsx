import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { RetailWorkspace } from "@/components/retail/retail-workspace";
import { apiFetch, ApiRequestError } from "@/lib/api-request";

const state = vi.hoisted(() => ({ companyId: "c1", permissions: ["retail:read"] }));
vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    identity: { company: { id: state.companyId, name: "QA" }, user: { id: "u1", permissions: state.permissions } },
    reload: async () => {},
  }),
}));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/api-request", async (original) => ({
  ...await original<typeof import("@/lib/api-request")>(),
  apiFetch: vi.fn(),
}));
vi.mock("@/components/retail/retail-intelligence-view", () => ({
  RetailIntelligenceView: () => <div>Commercial workspace</div>,
}));

describe("retail direct route access", () => {
  beforeEach(() => {
    state.companyId = "c1";
    state.permissions = ["retail:read"];
    vi.mocked(apiFetch).mockReset();
  });
  afterEach(cleanup);
  it("does not load commercial data without retail permission", () => {
    state.permissions = ["data:read"];
    render(<RetailWorkspace />);
    expect(screen.queryByText("Commercial workspace")).toBeNull();
    expect(apiFetch).not.toHaveBeenCalled();
  });
  it("keeps module content unmounted until server authorizes it", async () => {
    let complete!: (response: Response) => void;
    vi.mocked(apiFetch).mockReturnValueOnce(new Promise((resolve) => { complete = resolve; }));
    render(<RetailWorkspace />);
    expect(screen.queryByText("Commercial workspace")).toBeNull();
    expect(apiFetch).toHaveBeenCalledWith("/api/v1/retail/status", expect.anything());
    complete(new Response("{}"));
    expect(await screen.findByText("Commercial workspace")).toBeTruthy();
  });
  it("fails closed when server denies entitlement or when the tenant changes", async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(new Response("{}"));
    const { rerender } = render(<RetailWorkspace />);
    expect(await screen.findByText("Commercial workspace")).toBeTruthy();
    state.companyId = "c2";
    vi.mocked(apiFetch).mockRejectedValueOnce(new ApiRequestError("unauthorized", 403, undefined, "MODULE_NOT_ENTITLED", "retail"));
    rerender(<RetailWorkspace />);
    expect(screen.queryByText("Commercial workspace")).toBeNull();
    expect(await screen.findByText("Module non activé")).toBeTruthy();
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(2));
  });
});
