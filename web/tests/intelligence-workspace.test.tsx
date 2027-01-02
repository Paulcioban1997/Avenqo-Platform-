import React, { useEffect, useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";
import { IntelligenceModeProvider, useIntelligenceMode } from "@/lib/intelligence-mode-context";

const state = vi.hoisted(() => ({ identity: { company: { id: "tenant-a" }, user: { id: "user-a" } }, connected: vi.fn(), disconnected: vi.fn() }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ identity: state.identity }) }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/dashboard/dashboard-view", () => ({ DashboardView: () => (
  <div>
    <input aria-label="Historical period" defaultValue="all" />
    <p>Period comparison</p>
  </div>
) }));
vi.mock("@/components/accounting/accounting-view", () => ({ AccountingView: ({ initialTab }: { initialTab?: string }) => <h2>{initialTab === "realtime" ? "Accounting realtime" : "Accounting history"}</h2> }));
vi.mock("@/components/dashboard/live-dashboard-panel", () => ({ LiveDashboardPanel: function Panel() {
  const [sector, setSector] = useState("transport");
  useEffect(() => { state.connected(); return () => { state.disconnected(); }; }, []);
  return <input aria-label="Live sector" value={sector} onChange={e => setSector(e.target.value)} />;
} }));

describe("exclusive intelligence modes", () => {
  beforeEach(() => { vi.clearAllMocks(); state.identity.company.id = "tenant-a"; });
  it("switches data modes directly and tells the shell which filters belong to the visible mode", () => {
    function SourceHeader() {
      const mode = useIntelligenceMode()?.mode;
      return <p role="status">{mode === "history" ? "Historical source selector" : mode === "live" ? "Live source status" : mode === "global" ? "Global data label" : "Choose a mode"}</p>;
    }
    render(<IntelligenceModeProvider><SourceHeader /><IntelligenceWorkspace /></IntelligenceModeProvider>);
    expect(screen.getByRole("status")).toHaveTextContent("Global data label");
    fireEvent.click(screen.getByRole("tab", { name: "Données historiques" }));
    expect(screen.getByRole("status")).toHaveTextContent("Historical source selector");
    expect(screen.getByText("Period comparison")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(screen.getByRole("status")).toHaveTextContent("Live source status");
    expect(screen.getByText("Period comparison")).not.toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Données globales" }));
    expect(screen.getByRole("status")).toHaveTextContent("Global data label");
  });
  it("keeps company, sector, and selected period when switching modes directly", async () => {
    render(<IntelligenceWorkspace />);
    expect(screen.getByRole("region", { name: "Modes de données" })).toHaveAttribute("data-company-id", "tenant-a");
    expect(screen.queryByRole("textbox", { name: "Historical period" })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Live sector" })).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ville ou adresse publique" })).toHaveValue("");
    expect(screen.getByRole("heading", { name: "Données globales" })).toBeInTheDocument();
    expect(state.connected).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("tab", { name: "Données historiques" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Historical period" }), { target: { value: "quarter" } });
    expect(screen.getByText("Period comparison")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(screen.queryByRole("textbox", { name: "Historical period" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Live sector" }), { target: { value: "hair" } });
    fireEvent.click(screen.getByRole("tab", { name: "Données globales" }));
    await waitFor(() => expect(state.disconnected).toHaveBeenCalled());
    expect(screen.getByRole("region", { name: "Modes de données" })).toHaveAttribute("data-company-id", "tenant-a");
    fireEvent.click(screen.getByRole("tab", { name: "Données historiques" }));
    expect(screen.getByRole("textbox", { name: "Historical period" })).toHaveValue("quarter");
    expect(screen.getByText("Period comparison")).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "Live sector" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(screen.getByRole("textbox", { name: "Live sector" })).toHaveValue("hair");
    expect(screen.getByRole("region", { name: "Modes de données" })).toHaveAttribute("data-company-id", "tenant-a");
  });
  it("discards the previous tenant's workspace and returns to tenant-scoped global intelligence", () => {
    const { rerender } = render(<IntelligenceWorkspace />);
    fireEvent.change(screen.getByRole("textbox", { name: "Ville ou adresse publique" }), { target: { value: "Nairobi" } });
    expect(screen.getByRole("textbox", { name: "Ville ou adresse publique" })).toHaveValue("Nairobi");
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    state.identity.company.id = "tenant-b";
    rerender(<IntelligenceWorkspace />);
    expect(screen.queryByRole("textbox", { name: "Historical period" })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Live sector" })).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ville ou adresse publique" })).toHaveValue("");
    expect(screen.getByRole("heading", { name: "Données globales" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Modes de données" })).toHaveAttribute("data-company-id", "tenant-b");
  });
  it("separates accounting history from operational live data", () => {
    render(<IntelligenceWorkspace accounting />);
    expect(screen.queryByRole("tab", { name: "Données globales" })).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Données historiques" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Données en temps réel" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Données globales" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Données historiques" }));
    expect(screen.getByRole("heading", { name: "Accounting history" })).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(screen.getByRole("heading", { name: "Accounting realtime" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Accounting history" })).not.toBeInTheDocument();
  });
});

