import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import {
  TRADING_STREAM_COPY,
  normalizeStreamState,
  providerStateFromHealth,
  streamStateLabel,
} from "@/lib/i18n/trading-stream-copy";
import { TradingView } from "@/components/trading/trading-view";

const apiFetch = vi.fn();
vi.mock("@/lib/api-request", () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }));

vi.mock("lightweight-charts", () => ({
  createChart: () => ({
    applyOptions: vi.fn(),
    addSeries: () => ({
      setData: vi.fn(),
      coordinateToPrice: vi.fn(),
      priceScale: () => ({ applyOptions: vi.fn() }),
    }),
    priceScale: () => ({ applyOptions: vi.fn() }),
    timeScale: () => ({ fitContent: vi.fn() }),
    subscribeCrosshairMove: vi.fn(),
    remove: vi.fn(),
  }),
  CandlestickSeries: {},
  HistogramSeries: {},
  LineSeries: {},
  ColorType: { Solid: 0 },
  CrosshairMode: { Normal: 0 },
}));

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

describe("market stream state copy", () => {
  it("covers every canonical locale for every state and provenance label", () => {
    expect(CANONICAL_LOCALES.length).toBe(44);
    for (const locale of CANONICAL_LOCALES) {
      const copy = TRADING_STREAM_COPY[locale.code];
      expect(copy, locale.code).toBeDefined();
      for (const [key, value] of Object.entries(copy)) {
        expect(value, `${key} in ${locale.code}`).toBeTruthy();
      }
    }
  });

  it("maps backend states, legacy freshness values and legacy health to one of the five states", () => {
    expect(normalizeStreamState("live")).toBe("LIVE");
    expect(normalizeStreamState("DEGRADED")).toBe("DEGRADED");
    expect(normalizeStreamState("nonsense")).toBe("UNAVAILABLE");
    expect(normalizeStreamState(undefined)).toBe("UNAVAILABLE");
    expect(providerStateFromHealth({ connected: true })).toBe("LIVE");
    expect(providerStateFromHealth({ connected: true, state: "STALE" })).toBe("STALE");
    expect(providerStateFromHealth({ connected: false })).toBe("UNAVAILABLE");
    expect(providerStateFromHealth(undefined)).toBe("UNAVAILABLE");
    expect(streamStateLabel(TRADING_STREAM_COPY.fr, "STALE")).toBe("Périmé");
    expect(streamStateLabel(TRADING_STREAM_COPY.en, "DEGRADED")).toBe("Degraded");
  });
});

describe("TradingView real-time provenance", () => {
  beforeEach(() => {
    apiFetch.mockReset();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
  });

  it("shows provider states, the real source, the last update and the fallback, and never invents a price", async () => {
    const updatedAt = Date.UTC(2026, 11, 14, 2, 19, 31);
    apiFetch.mockImplementation((url: string) => {
      if (url.startsWith("/api/v1/trading/status")) {
        return json({
          message: "ok",
          streams: {
            binance: { connected: false, state: "UNAVAILABLE", breaker: "open", restricted: true, reason: "region_restricted", last_http_status: 451 },
            coinbase: { connected: true, state: "LIVE", breaker: "closed", last_received_at: updatedAt },
          },
        });
      }
      if (url.startsWith("/api/v1/trading/watchlist")) return json({ symbols: ["BTCUSDT"] });
      if (url.startsWith("/api/v1/auth/me")) return json({ company: { display_currency: "CAD" } });
      if (url.startsWith("/api/v1/trading/quotes")) {
        return json({
          quotes: [
            {
              symbol: "BTC-USDT",
              price: 61990.5,
              change_percent: 1.2,
              high: 63000,
              low: 60000,
              volume: 10,
              updated_at: updatedAt,
              currency: "USDT",
              freshness: "live",
              state: "LIVE",
              source: "coinbase-public",
              fallback_from: "binance",
            },
          ],
          missing: [],
          providers: {},
        });
      }
      return json({}, 503);
    });

    render(
      <LocaleProvider>
        <TradingView />
      </LocaleProvider>,
    );

    const binance = await screen.findByTestId("provider-chip-binance");
    await waitFor(() => expect(binance.getAttribute("data-state")).toBe("UNAVAILABLE"));
    expect(binance.textContent).toContain("Fournisseur non autorisé dans cette région");
    expect(screen.getByTestId("provider-chip-coinbase").getAttribute("data-state")).toBe("LIVE");

    const provenance = await screen.findByText(/Source: coinbase-public/);
    expect(provenance.textContent).toContain("Dernière mise à jour");
    expect(provenance.textContent).toContain("Source de secours");
    expect(provenance.textContent).not.toContain("86421");
    expect(screen.getByTestId("freshness-badge").getAttribute("data-state")).toBe("LIVE");
  });

  it("does not fabricate ticker prices when quotes are missing", async () => {
    apiFetch.mockImplementation((url: string) => {
      if (url.startsWith("/api/v1/trading/watchlist")) return json({ symbols: ["BTCUSDT"] });
      return json({}, 503);
    });
    render(
      <LocaleProvider>
        <TradingView />
      </LocaleProvider>,
    );
    await screen.findByTestId("provider-chip-binance");
    await waitFor(() => expect(screen.getAllByText("Indisponible").length).toBeGreaterThanOrEqual(5));
    for (const label of ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XAU/USD (Or)", "EUR/USD"]) {
      const button = screen.getByText(label).closest("button");
      expect(button, label).not.toBeNull();
      expect(button?.hasAttribute("disabled"), label).toBe(true);
      expect(button?.textContent, label).toContain("Indisponible");
      expect(button?.textContent, label).not.toMatch(/\d{2,}/);
    }
  });
});
