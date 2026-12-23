import React from "react";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TransportDriverView } from "@/components/sector/transport-driver-view";
import { TransportDispatchView } from "@/components/sector/transport-dispatch-view";
import { PharmacyWorkspaceView } from "@/components/sector/pharmacy-workspace-view";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api-request", () => ({ apiFetch }));

describe("Phase 5 Sector Views", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders AVENQO Driver HOS gauges and driving safety notice", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        eld: {
          driver_name: "Marc",
          vehicle_code: "Camion 018",
          duty_status: "ON",
          display_status: "En service",
          driving_remaining_minutes: 342,
          on_duty_remaining_minutes: 438,
          break_remaining_minutes: 135,
          cycle_remaining_minutes: 1900,
          availability_verified: true,
          source_provider: "samsara",
          synced_at: "2026-12-23T12:00:00Z",
          compliance_notice: "Lecture seule",
        },
        missions: [{ id: "m1", reference: "DSP-1", origin_city: "Montréal", destination_city: "Québec", status: "assigned", instructions: null }],
        documents: [],
      }),
    });

    render(<TransportDriverView />);
    expect(await screen.findByText("05:42")).toBeInTheDocument();
    expect(screen.getByText("Montréal — Québec")).toBeInTheDocument();
    expect(screen.getByText(/Aucune interaction distrayante/i)).toBeInTheDocument();
  });

  it("renders AVENQO Fleet Control with stale ELD À vérifier badge", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        summary: { drivers_count: 1, on_mission_count: 0, resting_count: 0, to_verify_count: 1, available_count: 0 },
        drivers: [{
          id: "d1",
          driver_name: "Jean",
          vehicle_code: "Camion 023",
          display_status: "À vérifier",
          driving_remaining_minutes: 75,
          availability_verified: false,
          recommended_for_dispatch: false,
          source_provider: "isaac_instruments",
        }],
        dispatches: [],
        documents: [],
        eld_disclaimer: "AVENQO ne remplace jamais les ELD certifiés.",
        connectors: [{ provider: "isaac_instruments", status: "partner_approval_pending" }],
      }),
    });

    render(<TransportDispatchView />);
    expect(await screen.findByText("À vérifier")).toBeInTheDocument();
    expect(screen.getByText(/ne remplace jamais les ELD certifiés/i)).toBeInTheDocument();
  });

  it("renders Pharmacy synthetic prototype disclaimer", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        is_synthetic_prototype: true,
        regulatory_notice: "Prototype strictement synthétique et administratif. Aucun diagnostic.",
        summary: { inventory_items: 1, pending_human_counts: 1, prep_tasks_open: 0, awaiting_pharmacist_review: 0 },
        inventory: [],
        prep_queue: [],
      }),
    });

    render(<PharmacyWorkspaceView />);
    expect(await screen.findByText(/Données synthétiques uniquement/i)).toBeInTheDocument();
    expect(screen.getByText(/Aucun diagnostic/i)).toBeInTheDocument();
  });
});
