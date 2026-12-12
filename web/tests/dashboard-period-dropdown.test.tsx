import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DashboardView } from "@/components/dashboard/dashboard-view";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { SessionProvider } from "@/lib/session-context";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const dashboardUrls: string[] = [];

beforeEach(() => {
  dashboardUrls.length = 0;
  window.localStorage.setItem("avenqo-locale", "fr");
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/auth/me")) return Response.json({ user: { id: "test-user", first_name: "Alex" }, company: { id: "test-tenant", name: "Test tenant", subscription_plan: "base" } });
    if (url.includes("/api/v1/dashboard")) {
      dashboardUrls.push(url);
      return Response.json({
        company: { currency: "CAD" },
        kpis: [{ key: "revenue", value: 1200, available: true }, { key: "orders", value: 4, available: true }],
        trend: { points: [{ period: "2019-06", revenue: 1200, orders: 4 }] },
        data_date_span: { min_date: "2019-01-01", max_date: "2019-06-30" },
      });
    }
    return Response.json({});
  }));
});

afterEach(() => vi.unstubAllGlobals());

async function renderDashboard() {
  await act(async () => {
    render(<LocaleProvider><SessionProvider><DashboardView historicalOnly /></SessionProvider></LocaleProvider>);
  });
  return (await screen.findByTestId("dashboard-period-selector")) as HTMLSelectElement;
}

it("offers every period as a dropdown option, including the dataset-relative and custom ranges", async () => {
  const select = await renderDashboard();
  const labels = within(select).getAllByRole("option").map((option) => option.textContent);
  expect(labels).toEqual(expect.arrayContaining(["Toute la période", "7 derniers jours", "30 derniers jours", "Ce trimestre"]));
  const values = within(select).getAllByRole("option").map((option) => (option as HTMLOptionElement).value);
  expect(values).toEqual(["all", "7d", "30d", "quarter", "dataset_30d", "custom"]);
  expect(select.value).toBe("all");
});

it("requests the selected period from the API when the dropdown changes", async () => {
  const select = await renderDashboard();
  fireEvent.change(select, { target: { value: "7d" } });
  await waitFor(() => expect(dashboardUrls.some((url) => url.includes("period=last_7_days"))).toBe(true));
  fireEvent.change(select, { target: { value: "quarter" } });
  await waitFor(() => expect(select.value).toBe("quarter"));
});

it("shows the custom range inputs, prefilled from the dataset coverage, when 'custom' is chosen", async () => {
  const select = await renderDashboard();
  await waitFor(() => expect(within(select).getAllByRole("option").length).toBe(6));
  fireEvent.change(select, { target: { value: "custom" } });
  const inputs = await waitFor(() => {
    const found = document.querySelectorAll<HTMLInputElement>('input[type="date"]');
    expect(found.length).toBe(2);
    return found;
  });
  expect(inputs[0].value).toBe("2019-01-01");
  expect(inputs[1].value).toBe("2019-06-30");
});
