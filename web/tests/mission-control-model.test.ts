import { describe, expect, it } from "vitest";
import type { Overview } from "@/components/admin/platform-types";
import {
  activeCompanyCount,
  aiUsageRows,
  COMPANY_METADATA_FIELDS,
  detectEnvironment,
  healthRows,
  missionAlerts,
  monthlyMoneySeries,
  monthOverMonth,
  planAllowances,
  planSlices,
  recentActivity,
  securityChecks,
} from "@/components/admin/mission-control/mission-model";
import { buildOverview, catalog } from "../scripts/pmc-fixture.mjs";

const fixture = () => buildOverview() as unknown as Overview;
const now = new Date("2026-12-12T09:30:00Z");

describe("Mission Control revenue series", () => {
  it("never counts test Stripe payments in commercial revenue", () => {
    const overview = fixture();
    const commercial = monthlyMoneySeries(overview.statistics, "commercial", 12);
    expect(commercial).not.toBeNull();
    const view = overview.statistics!.views.commercial;
    const committed = view.monthly.reduce((sum, row) => sum + row.revenue_commercial_live, 0);
    expect(commercial!.revenue.reduce((sum, value) => sum + value, 0)).toBe(committed);
    const testTotal = view.monthly.reduce((sum, row) => sum + row.stripe_test_mode, 0);
    expect(testTotal).toBeGreaterThan(0);
    expect(commercial!.testMode.reduce((sum, value) => sum + value, 0)).toBe(testTotal);
    expect(commercial!.revenue).not.toEqual(commercial!.testMode);
  });

  it("keeps test payments out of the revenue line even when the row carries a large test amount", () => {
    const overview = fixture();
    overview.statistics!.views.commercial.monthly.push({
      month: "2026-12", currency: "CAD", revenue_commercial_live: 0, revenue_subscriptions: 0, revenue_credit_packs: 0,
      cashed_live_non_commercial: 0, stripe_test_mode: 999_999, unknown_mode: 0,
    });
    const series = monthlyMoneySeries(overview.statistics, "commercial", 12)!;
    expect(Math.max(...series.revenue)).toBeLessThan(999_999);
    expect(Math.max(...series.testMode)).toBeGreaterThanOrEqual(999_999);
  });

  it("returns null instead of a figure when statistics are missing", () => {
    expect(monthlyMoneySeries(undefined, "commercial", 12)).toBeNull();
  });

  it("compares complete months only", () => {
    const months = ["2026-09", "2026-10", "2026-11", "2026-12"];
    const delta = monthOverMonth([100, 200, 300, 5], months, "2026-12");
    expect(delta?.month).toBe("2026-11");
    expect(delta?.percent).toBeCloseTo(50);
    expect(monthOverMonth([0, 0, 300, 5], months, "2026-12")).toBeNull();
    expect(monthOverMonth([100], ["2026-12"], "2026-12")).toBeNull();
  });
});

describe("Mission Control computed health and alerts", () => {
  it("marks unmeasured services as not evaluated, never as operational", () => {
    const rows = healthRows(fixture(), { apiLatencyMs: 31, now });
    const byId = Object.fromEntries(rows.map((row) => [row.id, row.state]));
    expect(byId).toMatchObject({ api: "ok", database: "ok", reconciliation: "ok", ai: "not_evaluated", voice: "not_evaluated" });
  });

  it("reports a stale reconciliation and an unreachable database", () => {
    const overview = fixture();
    overview.last_reconciliation_at = "2026-12-09T00:00:00Z";
    overview.infrastructure = { ...overview.infrastructure, database: "unreachable" } as Overview["infrastructure"];
    const rows = healthRows(overview, { apiLatencyMs: null, now });
    expect(rows.find((row) => row.id === "reconciliation")?.state).toBe("late");
    expect(rows.find((row) => row.id === "database")?.state).toBe("down");
    const kinds = missionAlerts(overview, { allowances: planAllowances(catalog.plans as never), now }).map((alert) => alert.kind);
    expect(kinds).toEqual(expect.arrayContaining(["database_down", "reconciliation_late", "payment_overdue", "unclassified"]));
  });

  it("derives no alert when nothing is wrong", () => {
    const overview = fixture();
    overview.companies = overview.companies.map((company) => ({ ...company, billing_status: "active", classification: "commercial", cancel_at_period_end: false, ai_credits_used: 1 }));
    expect(missionAlerts(overview, { allowances: {}, now })).toEqual([]);
  });

  it("security checks are computed from the payload, not asserted", () => {
    const overview = fixture();
    expect(securityChecks(overview).every((check) => check.passed)).toBe(true);
    const leaky = { ...overview, companies: [{ ...overview.companies[0], owner_email: "x@example.test" }] } as unknown as Overview;
    expect(securityChecks(leaky).find((check) => check.id === "company_fields")?.passed).toBe(false);
    expect(securityChecks({ ...overview, business_access: true } as unknown as Overview).find((check) => check.id === "business_access")?.passed).toBe(false);
    expect(securityChecks({ ...overview, impersonation: true } as unknown as Overview).find((check) => check.id === "impersonation")?.passed).toBe(false);
    expect(securityChecks({ ...overview, scope: "tenant" } as unknown as Overview).find((check) => check.id === "scope")?.passed).toBe(false);
  });

  it("allowlists only SaaS metadata and no business, customer or document field", () => {
    for (const forbidden of ["email", "owner_email", "phone", "address", "customers", "crm_clients", "documents", "transactions", "invoice_lines", "stripe_customer_id"]) {
      expect(COMPANY_METADATA_FIELDS.has(forbidden)).toBe(false);
    }
  });
});

describe("Mission Control aggregates", () => {
  it("builds plan slices, usage rows and activity from metadata only", () => {
    const overview = fixture();
    const slices = planSlices(overview.plans);
    expect(slices.reduce((sum, slice) => sum + slice.percent, 0)).toBeCloseTo(100);
    const rows = aiUsageRows(overview.companies, planAllowances(catalog.plans as never));
    expect(rows[0].used).toBeGreaterThanOrEqual(rows[rows.length - 1].used);
    expect(rows.every((row) => row.used != null)).toBe(true);
    expect(activeCompanyCount(overview.companies)).toBeLessThan(overview.companies.length);
    const activity = recentActivity(overview, [], 5);
    expect(activity.length).toBeLessThanOrEqual(5);
    expect(JSON.stringify(activity)).not.toMatch(/@|invoice|customer|document/i);
  });

  it("names the environment from the hostname", () => {
    expect(detectEnvironment("avenqo.ca")).toBe("production");
    expect(detectEnvironment("localhost")).toBe("local");
    expect(detectEnvironment("avenqo-sandbox.vercel.app")).toBe("sandbox");
  });
});
