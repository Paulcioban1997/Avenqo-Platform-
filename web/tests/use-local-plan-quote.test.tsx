import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useLocalPlanQuote } from "@/lib/use-local-plan-quote";
import { MASTER_PLAN_CODES } from "@/lib/master-local-prices";

const rows = (country: string, currency: string) => MASTER_PLAN_CODES.map(code => ({
  code, billing_country: country, currency, local_price_available: true,
  monthly_price: 60, annual_price: 600,
}));

describe("country quote requests", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("ignores a delayed response for the previously selected country", async () => {
    let resolveUS!: (value: Response) => void;
    const mockFetch = vi.fn((url: string) =>
      url.includes("country=US") ? new Promise<Response>(resolve => { resolveUS = resolve; })
        : Promise.resolve(new Response(JSON.stringify(rows("FR", "EUR")))));
    vi.stubGlobal("fetch", mockFetch);
    const { result, rerender } = renderHook(({ country }) => useLocalPlanQuote(country), { initialProps: { country: "US" } });
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(1));
    rerender({ country: "FR" });
    await waitFor(() => expect(result.current.quote?.currency).toBe("EUR"));
    await act(async () => { resolveUS(new Response(JSON.stringify(rows("US", "USD")))); });
    expect(result.current.quote?.country).toBe("FR");
  });

  it("never treats an unavailable foreign quote as a usable CAD price", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(rows("CA", "CAD")))));
    const { result } = renderHook(() => useLocalPlanQuote("NZ"));
    await waitFor(() => expect(result.current.pending).toBe(false));
    expect(result.current.quote).toBeNull();
  });
});
