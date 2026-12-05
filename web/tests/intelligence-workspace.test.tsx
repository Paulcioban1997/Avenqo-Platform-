import React, { useEffect, useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";
import { IntelligenceModeProvider, useIntelligenceMode } from "@/lib/intelligence-mode-context";

const state = vi.hoisted(() => ({ identity: { company: { id: "tenant-a" }, user: { id: "user-a" } }, connected: vi.fn(), disconnected: vi.fn() }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ identity: state.identity }) }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/dashboard/dashboard-view", () => ({ DashboardView: () => <input aria-label="Historical period" defaultValue="all" /> }));
vi.mock("@/components/accounting/accounting-view", () => ({ AccountingView: () => <h2>Accounting history</h2> }));
vi.mock("@/components/dashboard/live-dashboard-panel", () => ({ LiveDashboardPanel: function Panel() {
  const [sector, setSector] = useState("transport");
  useEffect(() => { state.connected(); return () => { state.disconnected(); }; }, []);
  return <input aria-label="Live sector" value={sector} onChange={e => setSector(e.target.value)} />;
} }));

describe("exclusive intelligence modes", () => {
  beforeEach(() => { vi.clearAllMocks(); state.identity.company.id = "tenant-a"; });
  it("informs the shell which source controls belong to the visible mode", () => {
    function SourceHeader() {
      const mode = useIntelligenceMode()?.mode;
      return <p role="status">{mode === "history" ? "Historical source selector" : mode === "live" ? "Live source status" : "Choose a mode"}</p>;
    }
    render(<IntelligenceModeProvider><SourceHeader /><IntelligenceWorkspace /></IntelligenceModeProvider>);
    expect(screen.getByRole("status")).toHaveTextContent("Choose a mode");
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Intelligence historique/ }));
    expect(screen.getByRole("status")).toHaveTextContent("Historical source selector");
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Live Intelligence/ }));
    expect(screen.getByRole("status")).toHaveTextContent("Live source status");
  });
  it("starts with global intelligence and preserves independent filters while suspending hidden live effects", async () => {
    render(<IntelligenceWorkspace />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Business Global Intelligence" })).toBeInTheDocument();
    expect(state.connected).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Intelligence historique/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Historical period" }), { target: { value: "quarter" } });
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Live Intelligence/ }));
    expect(screen.queryByRole("textbox", { name: "Historical period" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Live sector" }), { target: { value: "hair" } });
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    await waitFor(() => expect(state.disconnected).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Intelligence historique/ }));
    expect(screen.getByRole("textbox", { name: "Historical period" })).toHaveValue("quarter");
    expect(screen.queryByRole("textbox", { name: "Live sector" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Live Intelligence/ }));
    expect(screen.getByRole("textbox", { name: "Live sector" })).toHaveValue("hair");
  });
  it("discards the previous tenant's workspace and returns to tenant-scoped global intelligence", () => {
    const { rerender } = render(<IntelligenceWorkspace />);
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Live Intelligence/ }));
    state.identity.company.id = "tenant-b";
    rerender(<IntelligenceWorkspace />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Business Global Intelligence" })).toBeInTheDocument();
  });
  it("separates accounting history from operational live data", () => {
    render(<IntelligenceWorkspace accounting />);
    fireEvent.click(screen.getByRole("button", { name: /Intelligence historique/ }));
    expect(screen.getByRole("heading", { name: "Accounting history" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Changer de mode" }));
    fireEvent.click(screen.getByRole("button", { name: /Live Intelligence/ }));
    expect(screen.queryByRole("heading", { name: "Accounting history" })).not.toBeInTheDocument();
  });
});
